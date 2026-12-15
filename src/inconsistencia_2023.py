"""
Inconsistencia 2023 (solo rural): la construccion vale menos por m2 que las de
puntaje mas bajo. Se calcula aqui, en cada corrida, sin archivos aparte.

Universo: las construcciones convencionales rurales de la base cruzada de la
corrida (output/todas_las_construcciones.parquet, la que escribe
tabla_construccion) con valor 2026 (VALORCONS > 0) y area (ACONCONS > 0).

INCONSISTENCIA_2023 = 1 cuando el valor por m2 vigente 2026 (VALORCONS /
ACONCONS, sin redondear) es MENOR que la mediana del valor por m2 de las
construcciones del mismo uso 2023 y el mismo anio de construccion que tienen el
puntaje inmediatamente inferior (el puntaje mas alto por debajo del suyo que
exista en ese uso y anio). Si no hay puntaje inferior, 0. El uso 2023 es el
destino de la base (DESTINOCONS_2026; antes de homologar). Es la misma regla
del Excel MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL (columna BAJA_A_MAYOR_PUNTAJE):
con el export del 02/12/2026 da las mismas 25.161 marcas en las 80.361 filas.

DETALLE_INCONSISTENCIA_2023 dice como se liquidaba en 2023 y como se liquida en
2027: "Era modelo y sigue modelo", "Era modelo y ahora tabla", "Era tabla y
sigue tabla", "Era tabla y ahora sin regla rural"...
  - 2023: modelo para los usos de USOS_MODELO_2023, tabla para los demas.
  - 2027: por el destino homologado (DESTINOCONS): modelo el 001; tabla los
    destinos que tienen regla en la entrega rural vigente (reglas_rurales);
    "sin regla rural" los que no tienen destino o la regla no cubre.
Sale en todas las construcciones del universo, marcadas o no, para comparar las
marcadas con el total de cada caso. Fuera del universo (urbano, anexos, sin
valor) queda vacio.

El cruce con el detalle, la liquidacion o la preliquidacion es por
CONSTRUCCION_ID, que viene en la base cruzada.

Ojo: con PRELIQ_BASE_CONSTRUCCIONES (corrida de solo algunas comunas) el
universo es el de esa corrida; las medianas cambian si faltan corregimientos.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNA = "INCONSISTENCIA_2023"
DETALLE = "DETALLE_INCONSISTENCIA_2023"
ETIQUETA = "Inconsistencia 2023"
RAIZ = Path(os.environ.get("PRELIQ_RAIZ") or Path(__file__).resolve().parents[1])
BASE_POR_DEFECTO = RAIZ / "output" / "todas_las_construcciones.parquet"
COMUNAS_RURALES = {f"{i:02d}" for i in range(51, 66)}
# Usos que en la actualizacion rural 2023 se valoraron con modelo.
USOS_MODELO_2023 = {"001", "012", "013", "023", "032", "037"}
DESTINO_MODELO_2027 = "001"
# Si no se pueden leer las reglas rurales: los destinos que la regla no cubria
# en la entrega del 19/11/2026 (ademas de los que no traen destino).
SIN_REGLA_POR_DEFECTO = {"014", "062", "064"}
USO_2023 = ("DESTINOCONS_2026", "DESTINOCONS_2025")  # el primero que traiga la base
LEER = ["CONSTRUCCION_ID", "ID_CONSTRUCCION", "COMUNA", "CONCONS", "DESTINOCONS",
        *USO_2023, "PUNTCONS", "ANOCONST", "ACONCONS", "VALORCONS"]
SEP = " / "  # varios casos en el mismo predio


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").astype("float64")


def _codigo(s: pd.Series) -> pd.Series:
    """'1', 1.0 o '001' -> '001'; vacio si no hay codigo."""
    t = s.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    t = t.where(~t.isin(["", "nan", "None", "<NA>"]), "")
    return t.where(t.eq(""), t.str.zfill(3))


def ruta_base() -> Path:
    """La base cruzada de la corrida (la misma que escribe tabla_construccion)."""
    import insumos
    return Path(insumos.base_construcciones(str(BASE_POR_DEFECTO)))


def destinos_con_regla() -> set | None:
    """Destinos de construccion convencional que tienen tabla o modelo en la
    entrega rural vigente (reglas_rurales), o None si no se pueden leer."""
    try:
        import reglas_rurales as rr
        ruta = rr.reglas_vigentes()
        if ruta is None:
            return None
        r = rr.cargar_reglas(ruta)
    except Exception as e:  # noqa: BLE001 -- se usa la lista por defecto
        print(f"   (inconsistencia 2023: sin reglas rurales, se usa la lista por defecto: {e})")
        return None
    conv = r[r["TIPO_CONSTRUCCION"].str.startswith("Conv") & r["ESTADO"].ne(rr.SIN_TABLA)]
    return set(conv["DESTINOCONS"])


def metodo_2023(uso: pd.Series) -> pd.Series:
    return pd.Series(np.where(_codigo(uso).isin(USOS_MODELO_2023), "modelo", "tabla"), index=uso.index)


def metodo_2027(destino: pd.Series, con_regla: set | None = None) -> pd.Series:
    d = _codigo(destino)
    sin_destino = d.isin(["", "000"])
    cubierto = (d.isin(con_regla) if con_regla is not None
                else ~d.isin(SIN_REGLA_POR_DEFECTO))
    return pd.Series(np.select([d.eq(DESTINO_MODELO_2027), ~sin_destino & cubierto],
                               ["modelo", "tabla"], default="sin regla rural"), index=destino.index)


def categoria(antes: pd.Series, ahora: pd.Series) -> pd.Series:
    """'Era modelo y sigue modelo', 'Era modelo y ahora tabla'..."""
    verbo = np.where(antes.to_numpy() == ahora.to_numpy(), "sigue", "ahora")
    return "Era " + antes + " y " + pd.Series(verbo, index=antes.index) + " " + ahora


def _unir(valores) -> str:
    """Los casos distintos, ordenados, separados por SEP."""
    casos = {c for v in valores for c in str(v).split(SEP) if c and c != "nan"}
    return SEP.join(sorted(casos))


def calcular(base: pd.DataFrame, con_regla: set | None = None) -> pd.DataFrame:
    """La marca y el detalle de cada construccion del universo, con las cifras
    de la comparacion. Una fila por fila de la base (sin quitar repetidas: las
    filas que la base trae dos veces cuentan dos veces en la mediana, como en el
    Excel del 11/12)."""
    uso_col = next((c for c in USO_2023 if c in base.columns), None)
    if uso_col is None:
        raise KeyError(f"la base no trae {' ni '.join(USO_2023)}")
    conv = _num(base["CONCONS"]).gt(0) if "CONCONS" in base.columns else True
    rural = base["COMUNA"].astype(str).str.strip().str.zfill(2).isin(COMUNAS_RURALES)
    area, valor = _num(base["ACONCONS"]), _num(base["VALORCONS"])
    u = base[conv & rural & valor.gt(0) & area.gt(0)]
    x = pd.DataFrame({
        "CONSTRUCCION_ID": u["CONSTRUCCION_ID"].astype(str).str.strip().to_numpy(),
        "ID_CONSTRUCCION": u["ID_CONSTRUCCION"].to_numpy() if "ID_CONSTRUCCION" in u else np.nan,
        "USO_2023": _codigo(u[uso_col]).to_numpy(),
        "DESTINO_2027": _codigo(u["DESTINOCONS"]).to_numpy() if "DESTINOCONS" in u else "",
        "ANO_CONST": _num(u["ANOCONST"]).to_numpy(),
        "PUNTAJE": _num(u["PUNTCONS"]).to_numpy(),
        "VM2_VIGENTE_2026": (valor[u.index] / area[u.index]).to_numpy(),
    })
    k = ["USO_2023", "ANO_CONST", "PUNTAJE"]
    g = (x.groupby(k, dropna=False)["VM2_VIGENTE_2026"].agg(["median", "size"])
          .reset_index().sort_values(k))
    anterior = g.groupby(k[:2], dropna=False)
    g["PUNTAJE_INFERIOR"] = anterior["PUNTAJE"].shift(1)
    g["N_PUNTAJE_INFERIOR"] = anterior["size"].shift(1)
    g["VM2_MEDIANA_INFERIOR"] = anterior["median"].shift(1)
    x = x.merge(g[k + ["PUNTAJE_INFERIOR", "N_PUNTAJE_INFERIOR", "VM2_MEDIANA_INFERIOR"]],
                on=k, how="left")
    x[COLUMNA] = (x["VM2_VIGENTE_2026"] < x["VM2_MEDIANA_INFERIOR"]).astype(int)
    x["METODO_2023"] = metodo_2023(x["USO_2023"])
    x["METODO_2027"] = metodo_2027(x["DESTINO_2027"], con_regla)
    x[DETALLE] = categoria(x["METODO_2023"], x["METODO_2027"])
    return x


@lru_cache(maxsize=2)
def _marcas(ruta: str, mtime: float) -> pd.DataFrame:
    import pyarrow.parquet as pq
    hay = set(pq.read_schema(ruta).names)
    base = pd.read_parquet(ruta, columns=[c for c in LEER if c in hay])
    x = calcular(base, destinos_con_regla())
    # Una fila por CONSTRUCCION_ID (por si la base repite alguna).
    return x.groupby("CONSTRUCCION_ID").agg({COLUMNA: "max", DETALLE: _unir})


def calcular_marcas(ruta: Path | str | None = None) -> pd.DataFrame:
    """INCONSISTENCIA_2023 y DETALLE_INCONSISTENCIA_2023 por CONSTRUCCION_ID,
    desde la base cruzada de la corrida. Se calcula una vez por proceso."""
    ruta = Path(ruta) if ruta else ruta_base()
    if not ruta.exists():
        raise FileNotFoundError(f"No esta la base cruzada {ruta}: corra primero src/main.py")
    return _marcas(str(ruta), ruta.stat().st_mtime)


def _ids(det: pd.DataFrame) -> pd.Series:
    if "CONSTRUCCION_ID" not in det.columns:
        raise KeyError("el detalle no trae CONSTRUCCION_ID")
    return det["CONSTRUCCION_ID"].astype(str).str.strip()


def _rural(det: pd.DataFrame):
    if "ZONA" in det.columns:
        return det["ZONA"].astype(str).eq("RURAL").to_numpy()
    return det["COMUNA"].astype(str).str.strip().str.zfill(2).isin(COMUNAS_RURALES).to_numpy()


def marcar(det: pd.DataFrame, marcas: pd.DataFrame | None = None) -> pd.Series:
    """1/0 por fila del detalle en lo rural (0 tambien en anexos y en lo que no
    entra al universo); vacia en lo urbano."""
    if marcas is None:
        marcas = calcular_marcas()
    m = _ids(det).map(marcas[COLUMNA]).fillna(0).astype(int)
    return pd.Series(m.to_numpy(), index=det.index).where(_rural(det))


def detallar(det: pd.DataFrame, marcas: pd.DataFrame | None = None) -> pd.Series:
    """El caso (era modelo y ahora tabla...) por fila del detalle; vacio en lo
    urbano y fuera del universo."""
    if marcas is None:
        marcas = calcular_marcas()
    caso = _ids(det).map(marcas[DETALLE]).fillna("")
    return pd.Series(caso.to_numpy(), index=det.index).where(_rural(det), "")


def agregar(det: pd.DataFrame) -> pd.DataFrame:
    """Pone las dos columnas en det. Si no se pueden calcular, quedan vacias
    con un aviso (la corrida sigue)."""
    try:
        marcas = calcular_marcas()
        det[COLUMNA] = marcar(det, marcas).to_numpy()
        det[DETALLE] = detallar(det, marcas).to_numpy()
        print(f"   {ETIQUETA} (rural): {int((det[COLUMNA] == 1).sum()):,} construcciones marcadas")
    except Exception as e:  # noqa: BLE001
        print(f"   AVISO: {COLUMNA} y {DETALLE} salen VACIAS: {e}")
        det[COLUMNA] = np.nan
        det[DETALLE] = ""
    return det


def detalle_predio(det: pd.DataFrame) -> pd.Series:
    """DETALLE_INCONSISTENCIA_2023 del predio (indice ID_PREDIO): los casos de
    sus construcciones marcadas; si ninguna esta marcada, los de todas las que
    tienen caso. Si son varios, van separados por ' / '."""
    x = pd.DataFrame({"ID_PREDIO": det["ID_PREDIO"].astype(str).str.strip().to_numpy(),
                      "M": pd.to_numeric(det[COLUMNA], errors="coerce").fillna(0).to_numpy(),
                      "D": det[DETALLE].fillna("").astype(str).to_numpy()})
    x = x[x["D"].ne("")]
    x = x[x["M"].eq(x.groupby("ID_PREDIO")["M"].transform("max"))]
    return x.groupby("ID_PREDIO")["D"].agg(_unir)
