"""Interfaz web del selector de ayudantes (Streamlit).

Ejecutar localmente:   streamlit run app.py
Usa el mismo flujo que la línea de comandos (ayudantias/pipeline.py).
"""
import io
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from ayudantias import costos, modelo, pipeline
from ayudantias.config import CUPOS, MODOS_NO_ELEGIBLES, Parametros

BASE = Path(__file__).parent
DATOS = BASE / "postulaciones_ayudantias_anonimo.xlsx"
OFERTA = BASE / "Horarios Ing_inf.xls"
BASE_P = Parametros.desde_json(BASE / "parametros.json")

ETIQ_CUPOS = {
    "historico": "Histórico: unidades que tuvieron ayudante en 2026-2",
    "todas": "Todas las secciones con ranking del profesor",
    "oferta": "Toda la oferta académica CIT",
}
ETIQ_MODOS = {
    "penalizar": "Penalizar (costo + d)",
    "dos_pasadas": "Dos pasadas (elegibles primero)",
    "excluir": "Excluir (quedan para decisión manual)",
}
METRICAS_CLAVE = ["% cobertura", "alumnos distintos", "choques horarios", "no elegibles asignados",
                  "% 1a prio alumno", "% 1o por notas", "costo (misma función)"]

st.set_page_config(page_title="Selector de ayudantes", page_icon="🎓", layout="wide")


# ---------------------------------------------------------------------------
# Datos y resolución (con caché: cambiar un parámetro solo re-resuelve el flujo)
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner="Leyendo postulaciones y programación académica…")
def cargar(post_bytes, oferta_bytes):
    post_src = io.BytesIO(post_bytes) if post_bytes else DATOS
    if oferta_bytes is False:
        oferta_src = None
    else:
        oferta_src = io.BytesIO(oferta_bytes) if oferta_bytes else OFERTA
    return pipeline.cargar(post_src, oferta_src)


@st.cache_data(show_spinner="Resolviendo flujo máximo de costo mínimo…", max_entries=32)
def resolver(post_bytes, oferta_bytes, params, robustez_n=0):
    post, oferta = cargar(post_bytes, oferta_bytes)
    return pipeline.ejecutar(post, oferta, Parametros(**params), robustez_n=robustez_n)


@st.cache_data(max_entries=8)
def excel(post_bytes, oferta_bytes, params):
    return pipeline.a_excel(resolver(post_bytes, oferta_bytes, params))


def guardar_temporal(subido):
    """Las funciones del modelo leen la elegibilidad manual desde una ruta."""
    destino = Path(tempfile.gettempdir()) / f"elegibilidad_{abs(hash(subido.getvalue()))}.csv"
    destino.write_bytes(subido.getvalue())
    return str(destino)


def leer_externas(texto):
    externas = {}
    for linea in texto.replace(",", "\n").splitlines():
        if not linea.strip():
            continue
        alumno, _, n = linea.partition(":")
        if not n.strip().isdigit():
            raise ValueError(f"Línea inválida en ayudantías externas: {linea!r} (formato P001: 1)")
        externas[alumno.strip()] = int(n)
    return externas


# ---------------------------------------------------------------------------
# Barra lateral: parámetros
# ---------------------------------------------------------------------------

def seccion_datos():
    """Carga y validación de las postulaciones y la programación académica del semestre."""
    sb = st.sidebar
    sb.header("Datos del semestre")
    with sb.expander("Subir datos de un semestre nuevo", expanded=False):
        st.caption("Mismo formato que los archivos de 2026-2 (puede descargarlos abajo como ejemplo). "
                   "Las postulaciones pueden venir sin «Estado» (aún sin asignar) y sin «Ranking del "
                   "profesor». Los archivos subidos se usan solo en esta sesión y no se guardan en el servidor.")
        post_up = st.file_uploader("Postulaciones (.xlsx)", type="xlsx")
        oferta_up = st.file_uploader("Programación académica SAP (.xls / .xlsx)", type=["xls", "xlsx"])
        usar_oferta = st.checkbox("Usar la programación académica (bloques horarios)", True,
                                  help="Sin ella no se controlan los topes horarios ni se conoce la oferta.")
        st.download_button("Formato: postulaciones 2026-2", DATOS.read_bytes(), DATOS.name, width="stretch")
        st.download_button("Formato: programación 2026-2", OFERTA.read_bytes(), OFERTA.name, width="stretch")
    post_bytes = post_up.getvalue() if post_up else None
    oferta_bytes = (oferta_up.getvalue() if oferta_up else None) if usar_oferta else False
    try:
        post, oferta = cargar(post_bytes, oferta_bytes)
    except Exception as e:  # columnas faltantes, archivo dañado, etc.
        sb.error(f"No se pudieron leer los datos: {e}")
        st.stop()
    nombre_post = post_up.name if post_up else f"{DATOS.name} (2026-2)"
    nombre_of = (oferta_up.name if oferta_up else f"{OFERTA.name} (2026-2)") if usar_oferta else "sin programación"
    sb.caption(f"**Postulaciones:** {nombre_post} · {len(post):,} filas, {post['alumno'].nunique()} alumnos, "
               f"{post['sigla'].nunique()} cursos  \n**Programación:** {nombre_of}"
               + (f" · {oferta['sigla'].nunique()} cursos CIT, {len(oferta)} unidades" if oferta is not None else ""))
    info = {"hay_historico": bool(post["elegido_historico"].any()), "hay_ranking": bool(post["prio_profe"].notna().any()),
            "hay_oferta": oferta is not None}
    if not info["hay_historico"]:
        sb.info("Las postulaciones no traen asignación previa («Estado»): no hay comparación con el proceso manual.")
    return post_bytes, oferta_bytes, info


def cupos_por_defecto(info):
    if info["hay_historico"]:
        return BASE_P.cupos
    if info["hay_oferta"]:
        return "oferta"
    return "todas"


def barra_lateral():
    post_bytes, oferta_bytes, info = seccion_datos()
    sb = st.sidebar
    sb.header("Parámetros")
    sb.caption("Valores iniciales: `parametros.json` (los del informe).")

    sb.subheader("Pesos del costo")
    pa, pb, pc = BASE_P.proporciones()
    a = sb.slider("Profesor ($P^O$)", 0, 10, round(pa * 10), help="Ranking del profesor de la sección.")
    b = sb.slider("Estudiante ($P^E$)", 0, 10, round(pb * 10), help="Prioridad que el alumno dio a la postulación.")
    c = sb.slider("Asignatura ($P^A$)", 0, 10, round(pc * 10), help="Orden por nota del ramo y promedio.")
    d = sb.slider("Penalización no elegible (d)", 0.0, 0.95, BASE_P.d, 0.05,
                  help="Con d ≥ 0,6 un no elegible solo entra si ningún elegible puede cubrir el cupo.")
    if a + b + c == 0:
        sb.warning("Las tres proporciones son 0: se usan partes iguales.")
        a = b = c = 1

    sb.subheader("Capacidades")
    cupos = sb.selectbox("Cupos a cubrir", CUPOS, CUPOS.index(cupos_por_defecto(info)), format_func=ETIQ_CUPOS.get,
                         help="Histórico requiere la columna «Estado»; «Todas» requiere rankings de los profesores; "
                              "«Toda la oferta» requiere la programación académica.")
    max_ay = sb.number_input("Máximo de ayudantías por alumno", 1, 10, BASE_P.max_ayudantias)
    cap_corr = sb.number_input("Máximo de correcciones por alumno", 0, 10, BASE_P.capacidad_correccion)
    no_rank = sb.checkbox("Incluir postulantes no rankeados por el profesor", BASE_P.incluir_no_rankeados)

    sb.subheader("Elegibilidad")
    prom = sb.number_input("Promedio general mínimo", 1.0, 7.0, BASE_P.promedio_minimo, 0.1)
    nota = sb.number_input("Nota mínima en el ramo", 1.0, 7.0, BASE_P.nota_minima_ramo, 0.1)
    modo = sb.selectbox("Postulantes no elegibles", MODOS_NO_ELEGIBLES,
                        MODOS_NO_ELEGIBLES.index(BASE_P.modo_no_elegibles), format_func=ETIQ_MODOS.get)
    eleg_csv = sb.file_uploader("Elegibilidad manual (CSV, opcional)", type="csv",
                                help="Plantilla de la hoja «Elegibilidad por alumno» del Excel de "
                                     "resultados, con la columna elegible_manual = SI / NO / vacío.")

    with sb.expander("Avanzado"):
        externas_txt = st.text_area("Ayudantías en otros departamentos", placeholder="P001: 1\nP017: 2",
                                    help="Se restan del máximo de ayudantías del alumno.")
        semilla = st.number_input("Semilla de vinculación sección ↔ grupo", 0, 10_000, BASE_P.semilla,
                                  help="Los datos anonimizados no dicen qué sección reconstruida es qué "
                                       "grupo de la programación; la semilla fija esa vinculación.")

    params = BASE_P.con_pesos(a, b, c, d=d, cupos=cupos, max_ayudantias=int(max_ay),
                              capacidad_correccion=int(cap_corr), incluir_no_rankeados=no_rank,
                              promedio_minimo=float(prom), nota_minima_ramo=float(nota),
                              modo_no_elegibles=modo, semilla=int(semilla),
                              externas=leer_externas(externas_txt),
                              archivo_elegibilidad=guardar_temporal(eleg_csv) if eleg_csv else None)
    if cupos == "oferta" and not info["hay_oferta"]:
        sb.error("El escenario «toda la oferta» requiere la programación académica.")
        st.stop()
    sb.caption(f"a = {params.a:.3f} · b = {params.b:.3f} · c = {params.c:.3f} · d = {params.d:.2f}")
    return vars(params), post_bytes, oferta_bytes, info


# ---------------------------------------------------------------------------
# Vista de la red para un curso
# ---------------------------------------------------------------------------

def dot_curso(r, sigla, tipos, seccion=None):
    """Subred S -> E -> H -> C -> T de un curso (DOT); en verde las aristas con flujo."""
    post = r.post[(r.post["sigla"] == sigla) & r.post["tipo"].isin(tipos)]
    if seccion:
        post = post[post["seccion"] == seccion]
    if post.empty:
        return None
    hor = r.horarios or {}
    elegidas = set(r.asign["id_postulacion"])
    cupos = r.secciones["cupos"]
    lin = ['digraph G {', 'rankdir=LR; splines=true; nodesep=0.04; ranksep=1.4;',
           'node [fontname="Helvetica", fontsize=9, style=filled, fillcolor="#f4f4f5", color="#a1a1aa", height=0.22, margin="0.06,0.02"];',
           'edge [color="#d4d4d8", arrowsize=0.5];',
           'S [shape=circle, fillcolor="#1e3a8a", fontcolor=white]; T [shape=circle, fillcolor="#1e3a8a", fontcolor=white];']
    verde = 'color="#16a34a", penwidth=2.2'
    alumnos_con_flujo, h_con_flujo = set(), set()
    for f in post.itertuples():
        bloque = hor.get(f.seccion, modelo.CORR)
        h = f'"H|{f.alumno}|{bloque}"'
        if f.id_postulacion in elegidas:
            alumnos_con_flujo.add(f.alumno)
            h_con_flujo.add(h)
        estilo = verde if f.id_postulacion in elegidas else ""
        etiqueta = f'label="{costos.costo_arista(f, r.p)}", fontsize=8'
        lin.append(f'{h} -> "C|{f.seccion}" [{", ".join(x for x in (estilo, etiqueta) if x)}];')
    for alumno in post["alumno"].unique():
        fill = "#fee2e2" if not post.loc[post["alumno"] == alumno, "elegible"].all() else "#f4f4f5"
        lin.append(f'"E|{alumno}" [label="{alumno}", shape=box, fillcolor="{fill}"];')
        lin.append(f'S -> "E|{alumno}" [{verde if alumno in alumnos_con_flujo else ""}];')
    hs = {(f.alumno, hor.get(f.seccion, modelo.CORR)) for f in post.itertuples()}
    for alumno, bloque in sorted(hs):
        h = f'"H|{alumno}|{bloque}"'
        lin.append(f'{h} [label="{bloque}", shape=ellipse, fontsize=8];')
        lin.append(f'"E|{alumno}" -> {h} [{verde if h in h_con_flujo else ""}];')
    for s in post["seccion"].unique():
        n = int(cupos.get(s, 0))
        cubierto = r.asign["seccion"].eq(s).sum()
        fill = "#dcfce7" if n and cubierto >= n else ("#fef9c3" if n else "#e4e4e7")
        lin.append(f'"C|{s}" [label="{s}\\ncupos {n}", shape=box, fillcolor="{fill}"];')
        if n:
            lin.append(f'"C|{s}" -> T [{verde if cubierto else ""}];')
    lin.append("}")
    return "\n".join(lin)


def dot_funcionamiento(r, info):
    """Diagrama del flujo completo: entradas -> preparación -> modelo -> salidas, con cifras actuales."""
    n_post, n_alum = len(r.post), r.post["alumno"].nunique()
    n_sec = int((r.secciones["postulantes"] > 0).sum())
    cupos = int(r.secciones["cupos"].sum())
    flujo = r.comparacion["Flujo costo mínimo"]
    p = r.p
    of = r.oferta
    def caja(id_, texto, color="#ffffff"):
        return f'{id_} [label="{texto}", fillcolor="{color}"];'
    lin = ['digraph G {', 'rankdir=LR; compound=true; nodesep=0.25; ranksep=0.45; newrank=true;',
           'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, color="#94a3b8", '
           'margin="0.15,0.08"];', 'edge [color="#64748b", arrowsize=0.6];',
           'subgraph cluster_in { label="1. Entradas"; style="rounded,filled"; fillcolor="#eff6ff"; color="#bfdbfe"; fontname="Helvetica-Bold";',
           caja("post", f"Postulaciones (.xlsx)\\n{n_post:,} postulaciones · {n_alum} alumnos"),
           caja("ofer", (f"Programación SAP (.xls)\\n{of['sigla'].nunique()} cursos CIT · {len(of)} unidades"
                         if of is not None else "Programación SAP\\n(no cargada)")),
           caja("par", f"Parámetros (barra lateral)\\na/b/c/d = {p.a:.2f}/{p.b:.2f}/{p.c:.2f}/{p.d:.2f}\\n"
                       f"tope {p.max_ayudantias} · cupos: {p.cupos}"),
           '}',
           'subgraph cluster_prep { label="2. Preparación de datos"; style="rounded,filled"; fillcolor="#f0fdf4"; color="#bbf7d0"; fontname="Helvetica-Bold";',
           caja("rec", f"Reconstrucción de secciones\\n(backtracking) → {n_sec} secciones"),
           caja("uni", "Unidades de demanda\\ncátedra · corrector · laboratorio\\n+ bloque horario"),
           caja("vin", f"Vinculación sección ↔ grupo\\n(semilla {p.semilla})"),
           caja("pref", "Preferencias normalizadas\\nP^O profesor · P^E alumno · P^A notas"),
           caja("eleg", f"Elegibilidad\\npromedio ≥ {p.promedio_minimo:.1f} · nota ≥ {p.nota_minima_ramo:.1f}\\n"
                        f"{int(r.post['elegible'].sum())} de {n_post} elegibles"),
           '}',
           'subgraph cluster_mod { label="3. Modelo"; style="rounded,filled"; fillcolor="#fefce8"; color="#fde68a"; fontname="Helvetica-Bold";',
           caja("red", f"Red S → E → H → C → T\\n{r.info['nodos']} nodos · {r.info['aristas']} aristas\\n"
                       f"capacidades = reglas · costo = preferencias"),
           caja("ssp", f"Caminos mínimos sucesivos\\n(Dijkstra con potenciales)\\nflujo {r.info['flujo']} en "
                       f"{r.info['segundos'] * 1000:.0f} ms", "#fff7ed"),
           '}',
           'subgraph cluster_out { label="4. Resultados"; style="rounded,filled"; fillcolor="#faf5ff"; color="#e9d5ff"; fontname="Helvetica-Bold";',
           caja("asig", f"Asignación propuesta\\n{int(flujo['cubiertos'])} de {cupos} cupos cubiertos"),
           caja("comp", "Comparación\\n" + ("manual · greedy · flujo" if info["hay_historico"] else "greedy · flujo")),
           caja("man", f"Decisión manual\\n{len(r.sin_cubrir)} cupos sin cubrir"),
           caja("xls", "Excel descargable\\n(asignación + parámetros)"),
           '}',
           'post -> rec; post -> pref; post -> eleg; ofer -> uni; rec -> vin; uni -> vin;',
           'par -> eleg [style=dashed]; par -> red [style=dashed];',
           'vin -> red; pref -> red; eleg -> red; red -> ssp;',
           'ssp -> asig; asig -> comp; asig -> man; asig -> xls;',
           '}']
    return "\n".join(lin)


# ---------------------------------------------------------------------------
# Página
# ---------------------------------------------------------------------------

params, post_bytes, oferta_bytes, info = barra_lateral()
try:
    r = resolver(post_bytes, oferta_bytes, params)
except Exception as e:  # datos subidos con otro formato, parámetros inválidos, etc.
    st.error(f"No se pudo resolver el modelo: {e}")
    st.stop()

st.title("Selector de ayudantes")
st.markdown(
    "Asignación de ayudantes a las unidades de ayudantía (cátedra, corrector y laboratorio) de la Escuela "
    "de Informática y Telecomunicaciones (UDP), con un modelo de **flujo máximo de costo mínimo**. "
    "Primero se cubre la mayor cantidad posible de cupos; entre esas asignaciones, se elige la de menor "
    "costo según las preferencias de profesores, estudiantes y el mérito académico. "
    "Ajuste los parámetros en la barra lateral: el modelo se resuelve de nuevo al instante.")

if int(r.secciones["cupos"].sum()) == 0:
    st.warning("Con el escenario de cupos elegido no hay ninguna unidad que cubrir. Elija otro en "
               "«Cupos a cubrir» (por ejemplo, «Toda la oferta académica CIT»).")
    st.stop()

flujo = r.comparacion["Flujo costo mínimo"]
hist = r.comparacion["Histórico (manual)"]
if not info["hay_historico"]:
    r.comparacion = r.comparacion.drop(columns="Histórico (manual)")


def vs_manual(clave):
    return f"{int(flujo[clave] - hist[clave]):+d} vs. manual" if info["hay_historico"] else None


k = st.columns(5)
k[0].metric("Cupos cubiertos", f"{int(flujo['cubiertos'])} / {int(flujo['cupos'])}",
            f"{flujo['% cobertura']:.1f} % de cobertura", delta_color="off", delta_arrow="off")
k[1].metric("Ayudantes distintos", int(flujo["alumnos distintos"]),
            vs_manual("alumnos distintos"))
k[2].metric("Choques horarios", int(flujo["choques horarios"]),
            vs_manual("choques horarios"), delta_color="inverse")
k[3].metric("No elegibles asignados", int(flujo["no elegibles asignados"]),
            vs_manual("no elegibles asignados"), delta_color="inverse")
k[4].metric("Tiempo de resolución", f"{r.info['segundos'] * 1000:.0f} ms",
            f"{r.info['nodos']} nodos · {r.info['aristas']} aristas", delta_color="off", delta_arrow="off")

st.download_button("Descargar resultados (Excel)", excel(post_bytes, oferta_bytes, params),
                   "asignacion.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   type="primary")

tabs = st.tabs(["Asignación", "Comparación", "Decisión manual", "Red de flujo", "Alumnos",
                "Robustez", "Cómo funciona"])

with tabs[0]:
    tabla = modelo.a_tabla(r.asign, r.secciones)
    if "bloque" in tabla:
        tabla["bloque"] = tabla["bloque"].fillna("sin bloque (corrige)")
    f1, f2, f3 = st.columns([2, 2, 1])
    cursos = f1.multiselect("Curso", sorted(tabla["sigla"].unique()),
                            format_func=lambda s: f"{s} · {tabla.loc[tabla['sigla'] == s, 'curso'].iloc[0]}",
                            placeholder="Todos")
    tipos = f2.multiselect("Tipo", sorted(tabla["tipo"].unique()), placeholder="Todos")
    alumno = f3.text_input("Alumno", placeholder="P001")
    vista = tabla
    if cursos:
        vista = vista[vista["sigla"].isin(cursos)]
    if tipos:
        vista = vista[vista["tipo"].isin(tipos)]
    if alumno:
        vista = vista[vista["alumno"].str.contains(alumno.strip(), case=False)]
    columnas = {"sigla": "Sigla", "curso": "Curso", "tipo": "Tipo", "unidad": "Unidad", "bloque": "Bloque",
                "alumno": "Ayudante", "rank_profe_ef": "Ranking profesor", "prio_alumno": "Prioridad alumno",
                "orden_defecto": "Orden por notas", "nota": "Nota ramo", "promedio": "Promedio",
                "elegible": "Elegible"}
    columnas = {k: v for k, v in columnas.items() if k in vista}
    st.dataframe(vista[list(columnas)].rename(columns=columnas), hide_index=True, width="stretch",
                 column_config={"Ranking profesor": st.column_config.NumberColumn(format="%d")})
    st.caption(f"{len(vista)} de {len(tabla)} asignaciones. «Ranking profesor» = 1 es su primera "
               "preferencia; los no rankeados van después, en orden por notas.")

with tabs[1]:
    st.markdown("Las asignaciones se evalúan con las mismas métricas y la misma función de costo. "
                "**Histórico** = la selección manual real (columna «Estado» de las postulaciones); "
                "**Greedy** = cada sección toma, en orden, al mejor de su ranking que siga disponible.")
    if not info["hay_historico"]:
        st.info("Las postulaciones cargadas no traen la asignación manual: se compara solo con el greedy.")
    st.dataframe(r.comparacion, width="stretch")
    elegida = st.selectbox("Métrica para graficar", METRICAS_CLAVE, index=1)
    st.bar_chart(r.comparacion.loc[elegida], horizontal=True, height=200)

with tabs[2]:
    if r.sin_cubrir.empty:
        st.success("Todos los cupos quedaron cubiertos: no hay decisiones manuales pendientes.")
    else:
        st.warning(f"{len(r.sin_cubrir)} cupos sin cubrir. Abajo, sus candidatos y por qué el modelo no "
                   "los asignó, ordenados por costo (sin penalización).")
        st.dataframe(r.manual, hide_index=True, width="stretch")

with tabs[3]:
    st.markdown("Subred de un curso: **S → alumno (E) → bloque horario (H) → sección (C) → T**. "
                "En verde, las aristas por las que pasa flujo (las asignaciones). La etiqueta de cada "
                "arista de postulación es su costo en milésimas. Alumnos en rojo: no elegibles.")
    con_cupo = r.secciones[r.secciones["cupos"] > 0]
    siglas = sorted(set(con_cupo["sigla"]) & set(r.post["sigla"]))
    g1, g2, g3 = st.columns([3, 2, 2])
    sigla = g1.selectbox("Curso", siglas, index=0 if siglas else None,
                         format_func=lambda s: f"{s} · {r.post.loc[r.post['sigla'] == s, 'curso'].iloc[0]}")
    tipos_c = sorted(r.post.loc[r.post["sigla"] == sigla, "tipo"].unique()) if sigla else []
    tsel = g2.multiselect("Tipos", tipos_c, default=tipos_c[:1], placeholder="Elija tipos")
    secs = sorted(r.post.loc[(r.post["sigla"] == sigla) & r.post["tipo"].isin(tsel), "seccion"].unique())
    con_c = [x for x in secs if r.secciones["cupos"].get(x, 0) > 0]
    opciones = [None] + secs
    ssel = g3.selectbox("Sección", opciones, index=opciones.index(con_c[0]) if con_c else 0,
                        format_func=lambda s: "Todas (grafo grande)" if s is None else s)
    dot = dot_curso(r, sigla, tsel, ssel) if sigla and tsel else None
    if dot:
        st.graphviz_chart(dot, width="stretch")
    else:
        st.info("Elija un curso y al menos un tipo.")
    st.caption("Las capacidades S → E (máximo de ayudantías) y E → H (una por bloque) son las restricciones "
               "duras; la red completa se resuelve de una vez para todos los cursos.")

with tabs[4]:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Ayudantías por alumno**")
        st.bar_chart(r.carga["asignadas"].value_counts().sort_index().rename("alumnos"), height=220)
        st.dataframe(r.carga, width="stretch", height=320)
    with c2:
        st.markdown("**Elegibilidad por alumno**")
        st.caption("Puede descargarla, completar «elegible_manual» y subirla en la barra lateral.")
        plantilla = pipeline.plantilla_elegibilidad(r.post)
        st.dataframe(plantilla, hide_index=True, width="stretch", height=380)
        st.download_button("Descargar plantilla (CSV)", plantilla.to_csv(index=False).encode(),
                           "elegibilidad.csv", "text/csv")

with tabs[5]:
    st.markdown("Los datos anonimizados no permiten saber qué sección reconstruida corresponde a qué grupo "
                "de la programación académica (y por lo tanto a qué bloque horario). Este análisis "
                "resuelve el modelo con muchas vinculaciones al azar y muestra cuánto cambian las métricas.")
    if oferta_bytes is False:
        st.info("Requiere la programación académica (ver «Avanzado»).")
    else:
        n = st.slider("Número de vinculaciones", 5, 100, 20, 5)
        if st.button("Ejecutar análisis de robustez"):
            rr = resolver(post_bytes, oferta_bytes, params, robustez_n=n)
            st.dataframe(rr.resumen_robustez.T, width="stretch")
            st.caption("mean / min / max de cada métrica sobre las vinculaciones.")

with tabs[6]:
    st.markdown("#### Flujo completo de la aplicación")
    st.caption("Las cifras corresponden a los datos y parámetros cargados ahora mismo.")
    st.graphviz_chart(dot_funcionamiento(r, info), width="stretch")
    st.markdown("""
**Ciclo de uso por semestre**
1. **Datos**: subir las postulaciones exportadas de la plataforma (con los rankings de los profesores) y la
   programación académica de SAP, o usar los de 2026-2.
2. **Criterios**: ajustar pesos, tope de ayudantías, umbrales de elegibilidad y ayudantías externas.
3. **Revisión**: la pestaña *Asignación* trae la propuesta; *Decisión manual*, los cupos que el Secretario
   debe resolver; *Red de flujo*, la explicación de cada caso.
4. **Resultado**: descargar el Excel, que registra también los parámetros usados.
""")
    st.markdown(r"""
---
**Red de flujo.** `S → E_i → H_{i,h} → C_j → T`

| Arista | Capacidad | Costo | Qué representa |
|---|---|---|---|
| S → E_i | máximo de ayudantías del alumno *i* (menos las externas) | 0 | carga máxima |
| E_i → H_{i,h} | 1 (o el máximo de correcciones, para el bloque ficticio de corrección) | 0 | una ayudantía por bloque horario |
| H_{i,h} → C_j | 1 | c_ij | postulación del alumno *i* a la unidad *j* |
| C_j → T | cupos de la unidad *j* | 0 | demanda de ayudantes |

**Costo de la postulación** (todo normalizado a [0, 1], con a + b + c + d = 1):
""")
    st.latex(r"c_{ij} = a\,P^O_{ij} + b\,P^E_{ij} + c\,P^A_{ij} + d\,[\,i \text{ no elegible para } j\,]")
    st.markdown(r"""
- $P^O$: posición del alumno en el ranking del profesor (0 = primera opción).
- $P^E$: prioridad que el alumno le dio a esa postulación.
- $P^A$: orden de la sección por nota del ramo y promedio general.
- $d$: penalización por inelegibilidad (promedio o nota bajo el mínimo).

**Algoritmo.** Caminos mínimos sucesivos (Ford–Fulkerson aumentando siempre por el camino de menor costo,
con Dijkstra y potenciales), implementado desde cero en `ayudantias/flujo.py`. El resultado es un flujo
máximo (máxima cobertura) y, entre todos los flujos máximos, el de menor costo.

Código fuente, datos y documentación: ver el README del repositorio.
""")
