"""Pruebas del flujo compartido (pipeline) y de la interfaz web."""
from pathlib import Path

import pandas as pd
import pytest

from ayudantias import pipeline
from ayudantias.config import Parametros

BASE = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def entradas():
    return pipeline.cargar(BASE / "postulaciones_ayudantias_anonimo.xlsx", BASE / "Horarios Ing_inf.xls")


def test_pipeline_resultado_base(entradas):
    post, oferta = entradas
    r = pipeline.ejecutar(post, oferta, Parametros.desde_json(BASE / "parametros.json"))
    flujo = r.comparacion["Flujo costo mínimo"]
    assert flujo["cubiertos"] == flujo["cupos"] == 127
    assert flujo["choques horarios"] == 0
    assert flujo["excesos de tope"] == 0
    assert r.sin_cubrir.empty


def test_excel_en_memoria(entradas, tmp_path):
    post, oferta = entradas
    r = pipeline.ejecutar(post, oferta, Parametros())
    datos = pipeline.a_excel(r)
    ruta = tmp_path / "a.xlsx"
    ruta.write_bytes(datos)
    hojas = pd.read_excel(ruta, sheet_name=None)
    assert {"Asignación", "Comparación", "Decisión manual", "Parámetros"} <= set(hojas)
    assert len(hojas["Asignación"]) == len(r.asign)


def test_app_web_sin_errores():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(BASE / "app.py"), default_timeout=120).run()
    assert not at.exception
    assert at.metric[0].value == "127 / 127"
    at.sidebar.selectbox[1].set_value("excluir").run()  # modo de no elegibles
    assert not at.exception
    assert at.metric[3].value == "0"  # ningún no elegible asignado


def _semestre_nuevo(columnas_quitar):
    """Postulaciones de 2026-2 sin algunas columnas, como vendrían antes de asignar."""
    import io
    df = pd.read_excel(BASE / "postulaciones_ayudantias_anonimo.xlsx").drop(columns=columnas_quitar)
    b = io.BytesIO()
    df.to_excel(b, index=False)
    b.seek(0)
    return b


def test_semestre_nuevo_sin_estado():
    post, oferta = pipeline.cargar(_semestre_nuevo(["Estado"]), BASE / "Horarios Ing_inf.xls")
    assert not post["elegido_historico"].any()
    r = pipeline.ejecutar(post, oferta, Parametros(cupos="oferta"))
    flujo = r.comparacion["Flujo costo mínimo"]
    assert flujo["cupos"] == 218 and flujo["cubiertos"] == 164
    assert r.comparacion.loc["cubiertos", "Histórico (manual)"] == 0


def test_semestre_nuevo_sin_ranking():
    post, oferta = pipeline.cargar(_semestre_nuevo(["Estado", "Ranking del profesor"]), BASE / "Horarios Ing_inf.xls")
    r = pipeline.ejecutar(post, oferta, Parametros(cupos="oferta"))
    assert r.comparacion.loc["cubiertos", "Flujo costo mínimo"] > 0


def test_archivo_con_columnas_faltantes():
    with pytest.raises(ValueError, match="faltan las columnas: Sigla"):
        pipeline.cargar(_semestre_nuevo(["Sigla"]), None)
