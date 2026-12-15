"""
Inconsistencia 2023 (solo rural): la construccion vale menos por m2 que las de
puntaje mas bajo. Es la columna BAJA_A_MAYOR_PUNTAJE (SI/NO) de la hoja MARCADO
del Excel MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL.xlsx: SI cuando el valor por m2
vigente 2026 es menor que la mediana de las construcciones del mismo uso 2023 y
el mismo anio de construccion con el puntaje inmediatamente inferior.

DETALLE_INCONSISTENCIA_2023 dice como se liquidaba la construccion en 2023 y
como se liquida en 2027, con las columnas METODO_2023 y METODO_2027 de la misma
hoja: "Era modelo y sigue modelo", "Era modelo y ahora tabla", "Era tabla y
sigue tabla", "Era modelo y ahora sin regla rural"... Sale en todas las
construcciones rurales que cruzan con el Excel (marcadas o no), para poder
comparar las marcadas con el total de cada caso.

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

import os
from pathlib import Path

import pandas as pd

COLUMNA = "INCONSISTENCIA_2023"
DETALLE = "DETALLE_INCONSISTENCIA_2023"
ETIQUETA = "Inconsistencia 2023"
ARCHIVO = "MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL.xlsx"
# Igual que comparacion_vigencia.RAIZ: PRELIQ_RAIZ si esta definida.
CARPETA = (Path(os.environ.get("PRELIQ_RAIZ") or Path(__file__).resolve().parents[1])
           / "input" / "otros")
HOJA = "MARCADO"
# Columnas del Excel -> columnas del detalle con las que se cruza.
CRUCE = {"ID_PREDIO": "ID_PREDIO", "PUNTAJE": "PUNTCONS",
         "ANO_CONST": "ANOCONST", "AREA_CONST": "AREA_CONST"}
MARCA = "BAJA_A_MAYOR_PUNTAJE"
METODOS = ("METODO_2023", "METODO_2027")
SEP = " / "  # varios casos en la misma clave o en el mismo predio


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


def _metodo(texto) -> str:
    """'Modelo 2023' -> 'modelo'; 'Tabla 2027' -> 'tabla'; 'Sin regla rural 2027' -> 'sin regla rural'."""
    t = "" if pd.isna(texto) else str(texto).strip().lower()
    for nombre in ("modelo", "tabla", "sin regla rural"):
        if t.startswith(nombre):
            return nombre
    return t or "sin dato"


def categoria(metodo_2023, metodo_2027) -> str:
    """'Era modelo y sigue modelo', 'Era modelo y ahora tabla'..."""
    antes, ahora = _metodo(metodo_2023), _metodo(metodo_2027)
    return f"Era {antes} y {'sigue' if antes == ahora else 'ahora'} {ahora}"


def _unir(valores) -> str:
    """Los casos distintos, ordenados, separados por SEP."""
    casos = {c for v in valores for c in str(v).split(SEP) if c and c != "nan"}
    return SEP.join(sorted(casos))


def leer_marcas(ruta: Path | None = None) -> pd.DataFrame:
    """Una fila por clave (predio|puntaje|anio|area): INCONSISTENCIA_2023 = 1
    si alguna fila de la clave tiene SI, y DETALLE_INCONSISTENCIA_2023 con el
    caso de las filas marcadas (si ninguna lo esta, el de todas). Si el Excel
    no trae METODO_2023 y METODO_2027, el detalle queda vacio."""
    ruta = Path(ruta) if ruta else ruta_marcas()
    quiero = set(CRUCE) | {MARCA, *METODOS}
    m = (pd.read_parquet(ruta) if ruta.suffix == ".parquet"
         else pd.read_excel(ruta, sheet_name=HOJA, usecols=lambda c: c in quiero))
    faltan = [c for c in (*CRUCE, MARCA) if c not in m.columns]
    if faltan:
        raise KeyError(f"{ruta.name}: faltan las columnas {faltan}")
    con_metodo = all(c in m.columns for c in METODOS)
    x = pd.DataFrame({
        "CLAVE": _clave(m["ID_PREDIO"], m["PUNTAJE"], m["ANO_CONST"], m["AREA_CONST"]).to_numpy(),
        COLUMNA: m[MARCA].astype(str).str.strip().str.upper().eq("SI").astype(int).to_numpy(),
        DETALLE: ([categoria(a, b) for a, b in zip(m[METODOS[0]], m[METODOS[1]])]
                  if con_metodo else ""),
    })
    x = x[x[COLUMNA].eq(x.groupby("CLAVE")[COLUMNA].transform("max"))]
    return x.groupby("CLAVE").agg({COLUMNA: "max", DETALLE: _unir})


def claves_marcadas(ruta: Path | None = None) -> set:
    """Las claves (predio|puntaje|anio|area) de las construcciones con SI."""
    marcas = leer_marcas(ruta)
    return set(marcas.index[marcas[COLUMNA].eq(1)])


def _rural(det: pd.DataFrame):
    return det["ZONA"].astype(str).eq("RURAL").to_numpy()


def marcar(det: pd.DataFrame, ruta: Path | None = None,
           claves: set | None = None, marcas: pd.DataFrame | None = None) -> pd.Series:
    """1/0 por fila del detalle en lo rural; vacia en lo urbano."""
    if claves is None:
        claves = (set(marcas.index[marcas[COLUMNA].eq(1)]) if marcas is not None
                  else claves_marcadas(ruta))
    k = _clave(det["ID_PREDIO"], det["PUNTCONS"], det["ANOCONST"], det["AREA_CONST"])
    marca = pd.Series(k.isin(claves).astype(int).to_numpy(), index=det.index)
    return marca.where(_rural(det))


def detallar(det: pd.DataFrame, ruta: Path | None = None,
             marcas: pd.DataFrame | None = None) -> pd.Series:
    """El caso (era modelo y ahora tabla...) por fila del detalle; vacio en lo
    urbano y en las construcciones que no cruzan con el Excel."""
    if marcas is None:
        marcas = leer_marcas(ruta)
    k = _clave(det["ID_PREDIO"], det["PUNTCONS"], det["ANOCONST"], det["AREA_CONST"])
    caso = pd.Series(k.map(marcas[DETALLE]).fillna("").to_numpy(), index=det.index)
    return caso.where(_rural(det), "")


def detalle_predio(det: pd.DataFrame) -> pd.Series:
    """DETALLE_INCONSISTENCIA_2023 del predio (indice ID_PREDIO): los casos de
    sus construcciones marcadas; si ninguna esta marcada, los de todas las que
    cruzan. Si son varios, van separados por ' / '."""
    x = pd.DataFrame({"ID_PREDIO": det["ID_PREDIO"].astype(str).str.strip().to_numpy(),
                      "M": pd.to_numeric(det[COLUMNA], errors="coerce").fillna(0).to_numpy(),
                      "D": det[DETALLE].fillna("").astype(str).to_numpy()})
    x = x[x["D"].ne("")]
    x = x[x["M"].eq(x.groupby("ID_PREDIO")["M"].transform("max"))]
    return x.groupby("ID_PREDIO")["D"].agg(_unir)
