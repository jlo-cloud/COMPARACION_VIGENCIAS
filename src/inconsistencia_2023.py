"""
Inconsistencia 2023 (solo rural): la construccion vale menos por m2 que las de
puntaje mas bajo. Es la columna BAJA_A_MAYOR_PUNTAJE (SI/NO) de la hoja MARCADO
del Excel MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL.xlsx: SI cuando el valor por m2
vigente 2026 es menor que la mediana de las construcciones del mismo uso 2023 y
el mismo anio de construccion con el puntaje inmediatamente inferior.

Reemplaza la marca AFECTADOS_2023 (la comparacion de cada fila con la de arriba
en el detalle rural). Aqui no se calcula nada: se lee el Excel y se cruza.

El Excel trae el ID_CONSTRUCCION del export, que no es el CONSTRUCCION_ID del
detalle, asi que el cruce es por ID_PREDIO + puntaje + anio de construccion +
area. Si dos construcciones del mismo predio comparten esos cuatro datos y una
esta marcada, quedan marcadas las dos.

El Excel tiene identificadores: va en input/otros/ (Drive del proyecto), nunca
en el repositorio. Ver INSUMOS.md.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

COLUMNA = "INCONSISTENCIA_2023"
ETIQUETA = "Inconsistencia 2023"
ARCHIVO = "MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL.xlsx"
CARPETA = Path(__file__).resolve().parents[1] / "input" / "otros"
HOJA = "MARCADO"
# Columnas del Excel -> columnas del detalle con las que se cruza.
CRUCE = {"ID_PREDIO": "ID_PREDIO", "PUNTAJE": "PUNTCONS",
         "ANO_CONST": "ANOCONST", "AREA_CONST": "AREA_CONST"}
MARCA = "BAJA_A_MAYOR_PUNTAJE"


def ruta_marcas(carpeta: Path | None = None) -> Path:
    """El Excel de las marcas. Si no esta con el nombre de siempre, el mas
    reciente de input/otros con el mismo comienzo (xlsx o parquet)."""
    carpeta = Path(carpeta) if carpeta else CARPETA
    fija = carpeta / ARCHIVO
    if fija.exists():
        return fija
    otros = sorted(list(carpeta.glob("MARCADO_BAJA_PUNTAJE_RURAL_*.xlsx"))
                   + list(carpeta.glob("MARCADO_BAJA_PUNTAJE_RURAL_*.parquet")),
                   key=lambda p: p.stat().st_mtime)
    if not otros:
        raise FileNotFoundError(f"No esta {fija} (ver INSUMOS.md)")
    return otros[-1]


def _clave(predio, puntaje, anio, area) -> pd.Series:
    num = lambda s: pd.to_numeric(s, errors="coerce").round().astype("Int64").astype(str)  # noqa: E731
    return (pd.Series(predio).astype(str).str.strip() + "|" + num(puntaje) + "|"
            + num(anio) + "|" + num(area))


def claves_marcadas(ruta: Path | None = None) -> set:
    """Las claves (predio|puntaje|anio|area) de las construcciones con SI."""
    ruta = Path(ruta) if ruta else ruta_marcas()
    cols = list(CRUCE) + [MARCA]
    m = (pd.read_parquet(ruta, columns=cols) if ruta.suffix == ".parquet"
         else pd.read_excel(ruta, sheet_name=HOJA, usecols=cols))
    m = m[m[MARCA].astype(str).str.strip().str.upper().eq("SI")]
    return set(_clave(m["ID_PREDIO"], m["PUNTAJE"], m["ANO_CONST"], m["AREA_CONST"]))


def marcar(det: pd.DataFrame, ruta: Path | None = None,
           claves: set | None = None) -> pd.Series:
    """1/0 por fila del detalle en lo rural; vacia en lo urbano."""
    if claves is None:
        claves = claves_marcadas(ruta)
    k = _clave(det["ID_PREDIO"], det["PUNTCONS"], det["ANOCONST"], det["AREA_CONST"])
    rural = det["ZONA"].astype(str).eq("RURAL").to_numpy()
    marca = pd.Series(k.isin(claves).astype(int).to_numpy(), index=det.index)
    return marca.where(rural)
