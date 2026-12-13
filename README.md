# Selector de ayudantes: flujo máximo de costo mínimo

**Aplicación web: https://selector-ayudantes-udp-ga.streamlit.app** · Informe final: [informe/informe_final.pdf](informe/informe_final.pdf)

La aplicación web se despliega en Streamlit Community Cloud directamente desde este repositorio (rama `main`,
archivo `app.py`), así que lo que corre en la web es exactamente este código fuente.

Prototipo para asignar ayudantes a las unidades de ayudantía (cátedra, corrector y laboratorio) de la Escuela
de Informática y Telecomunicaciones (UDP). El problema se modela como una red de flujo `S → E → H → C → T` y
se resuelve con **Successive Shortest Paths** (Ford–Fulkerson aumentando por el camino de menor costo, con
Dijkstra y potenciales), implementado desde cero en [ayudantias/flujo.py](ayudantias/flujo.py).

- Las **restricciones duras** son capacidades: máximo de ayudantías por alumno, una ayudantía por bloque
  horario y cupos por unidad.
- El único **costo** está en la arista de postulación `H → C`: `c = a·P^O + b·P^E + c·P^A + d·[no elegible]`,
  con `a + b + c + d = 1`. Combina el ranking del profesor, la prioridad del alumno, el orden por notas y una
  penalización para los postulantes no elegibles.
- El resultado cubre primero la mayor cantidad posible de cupos y, entre esas asignaciones, elige la de menor
  costo.

Los datos de postulación están anonimizados (`P001`, `P002`, ...).

## Uso de la aplicación web

1. Abrir la dirección de arriba. Con los datos de 2026-2 ya cargados, la asignación aparece al instante.
2. En la barra lateral, ajustar los parámetros (pesos del profesor, del estudiante y de la asignatura, penalización
   `d` de los no elegibles, escenario de cupos, tope de ayudantías, umbrales de elegibilidad). El modelo se
   resuelve de nuevo con cada cambio. En **Datos del semestre** (arriba en la barra lateral) se pueden cargar otras
   postulaciones u otra programación con el mismo formato; en **Avanzado**, las ayudantías en otros
   departamentos y la semilla de vinculación sección ↔ grupo.
3. Revisar las pestañas:
   - **Asignación**: ayudante propuesto por unidad, filtrable por curso, tipo y alumno.
   - **Comparación**: métricas del proceso manual, del greedy y del flujo.
   - **Decisión manual**: cupos sin cubrir y sus candidatos, con el motivo.
   - **Red de flujo**: subred `S → E → H → C → T` de una sección, con las aristas con flujo en verde.
   - **Alumnos**: carga por alumno y plantilla de elegibilidad (descargable, editable y subible de nuevo).
   - **Robustez**: repite el modelo con N vinculaciones sección ↔ grupo al azar.
   - **Cómo funciona**: diagrama del flujo completo (con las cifras actuales), red, función de costo y algoritmo.
4. **Descargar resultados (Excel)**: el mismo libro que genera `main.py`.

Para ejecutarla localmente: `.venv/bin/streamlit run app.py` (abre http://localhost:8501).

## Datos de un semestre nuevo

Hay dos formas de usar una nueva oferta académica y nuevas postulaciones:

**1. Subirlos en la aplicación (inmediato, sin tocar el código).** En la barra lateral, *Datos del semestre →
Subir datos de un semestre nuevo*: postulaciones (`.xlsx`) y programación SAP (`.xls`/`.xlsx`). Los archivos
se validan al subirlos (si falta una columna, se indica cuál), se usan solo durante esa sesión y **no se guardan
en el servidor**: al recargar la página se vuelve a los datos de 2026-2. Los botones *Formato* descargan los
archivos de 2026-2 como ejemplo.

**2. Dejarlos como datos por defecto (permanente).** Reemplazar en el repositorio los archivos
`postulaciones_ayudantias_anonimo.xlsx` y `Horarios Ing_inf.xls` por los nuevos (mismos nombres), hacer commit y
push; Streamlit Cloud vuelve a desplegar la aplicación sola en un par de minutos. **El repositorio es público:
subir solo datos anonimizados.**

Formato esperado:

| Archivo | Columnas obligatorias | Opcionales |
|---|---|---|
| Postulaciones | `ID anónimo`, `Sigla`, `Curso`, `Tipo ayudante`, `Nota en el ramo`, `Promedio general`, `Ranking del alumno`, `Total postulaciones del alumno`, `Postulantes en la sección (mismo tipo)` | `Ranking del profesor`, `Estado` |
| Programación SAP | `Asignatura`, `Nombre Asig.`, `Sección`, `Descrip. Evento`, `Horario`, `Profesor` | el resto |

Antes de asignar, las postulaciones no traen `Estado` (Elegido / Rechazado): la aplicación lo detecta, usa por
defecto el escenario *toda la oferta* y no muestra la comparación con el proceso manual. Si los profesores aún no
rankean, los postulantes se ordenan por notas.

## Requisitos

Python 3.10 o superior (los resultados se generaron con Python 3.12).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Ejecución

Todos los comandos se ejecutan desde la raíz del repositorio.

```bash
.venv/bin/streamlit run app.py                    # aplicación web -> http://localhost:8501
.venv/bin/python main.py                          # asignación propuesta -> salidas/asignacion.xlsx
.venv/bin/python main.py --exportar-elegibilidad  # plantilla de elegibilidad -> datos/elegibilidad.csv
.venv/bin/python experimentos.py                  # experimentos E1–E7 -> salidas/resultados.xlsx (~6 min)
.venv/bin/python informe/generar_figuras.py       # figuras y tablas del informe (~3 min)
.venv/bin/python -m pytest tests                  # 37 pruebas
```

Para compilar el informe (requiere una distribución de LaTeX):

```bash
cd informe && latexmk -pdf informe.tex
```

Opciones de `main.py`:

| Opción | Efecto |
|---|---|
| `--parametros otro.json` | Usa otro archivo de parámetros |
| `--cupos historico\|todas\|oferta` | Escenario de cupos: unidades con ayudante en 2026-2, secciones con ranking, o toda la oferta |
| `--semilla N` | Vinculación entre secciones reconstruidas y grupos reales |
| `--robustez 100` | Repite con 100 vinculaciones y agrega una hoja de robustez |
| `--exportar-elegibilidad [CSV]` | Escribe la plantilla de elegibilidad por alumno y termina |
| `--sin-oferta` | Ejecuta sin la programación académica (sin capa horaria real) |

## Parámetros (`parametros.json`)

Todo lo que no viene en los datos se configura en este archivo. El programa valida que los pesos sean no
negativos y sumen 1, y que los modos sean válidos.

| Clave | Valor base | Qué controla |
|---|---|---|
| `pesos.a`, `pesos.b`, `pesos.c` | 0,16 / 0,12 / 0,12 | Peso del profesor, del estudiante y de la asignatura |
| `pesos.d` | 0,6 | Penalización de los no elegibles (modo `penalizar`) |
| `capacidades.max_ayudantias` | 3 | Máximo de ayudantías por alumno |
| `capacidades.capacidad_correccion` | 3 | Correcciones por alumno (bloque ficticio, sin horario) |
| `capacidades.cupos` | `historico` | Escenario de cupos |
| `capacidades.incluir_no_rankeados` | `true` | Usa el orden por notas si el profesor no rankeó |
| `elegibilidad.promedio_minimo`, `nota_minima_ramo` | 5,0 / 5,0 | Umbrales de elegibilidad |
| `elegibilidad.modo_no_elegibles` | `penalizar` | `penalizar`, `dos_pasadas` o `excluir` |
| `elegibilidad.archivo_elegibilidad` | `null` | CSV con la decisión manual por alumno (`SI` / `NO`) |
| `externas` | vacío | Ayudantías en otros departamentos, p. ej. `"P001": 1` |
| `semilla` | 0 | Vinculación sección ↔ grupo |

## Entradas y salidas

| Archivo | Tipo | Contenido |
|---|---|---|
| `postulaciones_ayudantias_anonimo.xlsx` | Entrada | Postulaciones 2026-2 anonimizadas (1.245 postulaciones, 149 alumnos) |
| `Horarios Ing_inf.xls` | Entrada | Programación académica 2026-2 exportada de SAP |
| `parametros.json` | Entrada | Parámetros del modelo |
| `datos/elegibilidad.csv` | Entrada / salida | Plantilla de elegibilidad por alumno, editable |
| `salidas/asignacion.xlsx` | Salida | Asignación propuesta, comparación con el proceso manual y el greedy, cupos para decisión manual |
| `salidas/resultados.xlsx`, `salidas/resultados.txt` | Salida | Resultados de los experimentos E1–E7 |
| `informe/figuras/`, `informe/tablas/` | Salida | Figuras y tablas generadas para el informe |
| `informe/informe.tex`, `informe/informe_final.pdf` | Informe | Fuente y PDF del informe final |

## Estructura

```
├── app.py                  aplicación web (Streamlit)
├── main.py                 línea de comandos: asignación -> salidas/asignacion.xlsx
├── experimentos.py         experimentos E1–E7 -> salidas/resultados.xlsx
├── parametros.json         parámetros del modelo
├── requirements.txt
├── .streamlit/config.toml  tema y opciones de la aplicación web
├── ayudantias/
│   ├── pipeline.py         flujo completo compartido por app.py y main.py
│   ├── config.py           lectura y validación de parametros.json
│   ├── flujo.py            Successive Shortest Paths
│   ├── datos.py            postulaciones, reconstrucción de secciones, oferta SAP
│   ├── costos.py           rankings normalizados, orden por defecto, elegibilidad, costo
│   ├── modelo.py           red, modos de no elegibles, greedy, decisión manual
│   ├── metricas.py         métricas de evaluación
│   └── robustez.py         análisis sobre múltiples vinculaciones sección ↔ grupo
├── tests/                  37 pruebas (modelo, pipeline, app web y semestre nuevo)
├── datos/                  plantilla de elegibilidad
├── salidas/                resultados obtenidos
└── informe/                fuente LaTeX, generador de figuras, figuras, tablas y PDF final
```
