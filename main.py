"""Selector de ayudantes: línea de comandos.

Lee los parámetros de parametros.json (editable a mano) y escribe la asignación
propuesta en salidas/asignacion.xlsx. La interfaz web (app.py) usa el mismo
flujo (ayudantias/pipeline.py).

Uso:
  python main.py                              # parámetros de parametros.json
  python main.py --parametros otro.json
  python main.py --cupos oferta               # toda la oferta CIT demanda ayudante
  python main.py --robustez 100               # repite con 100 vinculaciones sección<->grupo
  python main.py --exportar-elegibilidad      # plantilla datos/elegibilidad.csv para revisar a mano
  python main.py --sin-oferta                 # sin programación SAP (sin capa horaria real)
"""
import argparse
from pathlib import Path

from ayudantias import costos, pipeline
from ayudantias.config import Parametros

BASE = Path(__file__).parent


def parsear():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parametros", default=BASE / "parametros.json")
    ap.add_argument("--datos", default=BASE / "postulaciones_ayudantias_anonimo.xlsx")
    ap.add_argument("--oferta", default=BASE / "Horarios Ing_inf.xls", help="programación académica SAP")
    ap.add_argument("--sin-oferta", action="store_true")
    ap.add_argument("--cupos", choices=["historico", "todas", "oferta"], help="sobrescribe el JSON")
    ap.add_argument("--semilla", type=int, help="sobrescribe el JSON")
    ap.add_argument("--robustez", type=int, metavar="N", help="repetir con N semillas de vinculación")
    ap.add_argument("--salida", default=BASE / "salidas" / "asignacion.xlsx")
    ap.add_argument("--exportar-elegibilidad", nargs="?", const=BASE / "datos" / "elegibilidad.csv",
                    metavar="CSV", help="escribe la plantilla de elegibilidad por alumno y termina")
    return ap.parse_args()


def main():
    args = parsear()
    p = Parametros.desde_json(args.parametros)
    p = p.con(**{k: getattr(args, k) for k in ("cupos", "semilla") if getattr(args, k) is not None})

    post, oferta = pipeline.cargar(args.datos, None if args.sin_oferta else args.oferta)
    if args.exportar_elegibilidad:
        ruta = Path(args.exportar_elegibilidad)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        pipeline.plantilla_elegibilidad(costos.anotar(post, p)).to_csv(ruta, index=False)
        print(f"Plantilla de elegibilidad escrita en {ruta}.\n"
              f"Complete la columna elegible_manual (SI / NO / vacío) y apúntela en "
              f"parametros.json -> elegibilidad.archivo_elegibilidad.")
        return

    if args.robustez and oferta is None:
        raise SystemExit("--robustez requiere la oferta académica")
    r = pipeline.ejecutar(post, oferta, p, robustez_n=args.robustez or 0)
    info = r.info

    print(f"Postulaciones: {len(r.post)} | alumnos: {r.post['alumno'].nunique()} | "
          f"secciones: {len(r.secciones)} | con cupo: {int((r.secciones['cupos'] > 0).sum())}")
    print(f"Pesos a/b/c/d = {p.a}/{p.b}/{p.c}/{p.d} | modo no elegibles: {p.modo_no_elegibles} | "
          f"elegibles: promedio >= {p.promedio_minimo}, nota >= {p.nota_minima_ramo} "
          f"({int(r.post['elegible'].sum())} de {len(r.post)} postulaciones)")
    if oferta is not None:
        print(f"Oferta: {oferta['sigla'].nunique()} cursos, {len(oferta)} unidades | "
              f"secciones con bloque: {len(r.horarios)} | semilla de vinculación: {p.semilla}")
    pasadas = f" (1ª pasada {info['flujo_pasada_1']}, 2ª pasada {info['flujo_pasada_2']})" \
        if "flujo_pasada_2" in info else ""
    print(f"Red: {info['nodos']} nodos, {info['aristas']} aristas | flujo={info['flujo']}{pasadas} | "
          f"{info['segundos'] * 1000:.0f} ms\n")
    print(r.comparacion.to_string())

    if len(r.sin_cubrir):
        print(f"\nCupos sin cubrir: {len(r.sin_cubrir)} -> hoja 'Decisión manual' "
              f"({int((r.manual['motivo'] == 'no elegible').sum())} candidatos no elegibles)")
    if r.resumen_robustez is not None:
        print(f"\nRobustez sobre {args.robustez} vinculaciones (media / mín / máx):")
        print(r.resumen_robustez.T.to_string())

    Path(args.salida).parent.mkdir(parents=True, exist_ok=True)
    pipeline.a_excel(r, args.salida)
    print(f"\nResultado escrito en {args.salida}")


if __name__ == "__main__":
    main()
