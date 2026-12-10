"""
Liquidacion 2027: el valor de CADA construccion y el avaluo de CADA predio.

Una sola regla para el valor de la construccion, la que usan la aprobacion
contra Sistemas (aprobacion_liquidacion.py) y el libro LIQUIDACION_COMPLETA
(exportar_liquidacion.py):

  garajes y parqueaderos por cupo (T12, destinos 007, 008, 036, 037)
                 LIQ_PARQUEADERO = VM2 del cupo x factor de area
  todo lo demas  VM2 x AREA_CONST: tablas, depositos 006/027 de la T12 (van
                 por m2) y anexos de la T10
  catastral      comercial x 0,7

Avaluo catastral 2027 del predio = terreno + construcciones + anexos, cada
componente redondeado a miles:
  terreno        el proyectado (VTERR_COM_2027 x 0,7) donde el insumo lo trae;
                 si no, el VTER de la base
  construcciones suma del valor catastral de las convencionales
  anexos         suma del valor catastral de los anexos (T10)

Lo llaman aprobacion_liquidacion.py (main.py, PASO 8) y la ventana
(preliquidar_app.py) en una corrida de tipo Liquidacion.
"""
from pathlib import Path

import numpy as np
import pandas as pd

FACTOR = 0.7                # comercial -> catastral
DESTINOS_POR_CUPO = ["007", "008", "036", "037"]


def miles(s) -> pd.Series:
    return (pd.to_numeric(pd.Series(s), errors="coerce").fillna(0) / 1000).round(0) * 1000


def num(s) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0)


def valor_comercial(d: pd.DataFrame) -> pd.Series:
    """Valor comercial 2027 de cada fila de la liquidacion (ver arriba)."""
    destino = (d["DESTINOCONS"].astype(str).str.strip()
               .str.replace(r"\.0$", "", regex=True).str.zfill(3))
    por_cupo = d["TABLA_ORIGEN"].astype(str).str.startswith("T12") & destino.isin(DESTINOS_POR_CUPO)
    cupo = num(d["LIQ_PARQUEADERO"]) if "LIQ_PARQUEADERO" in d.columns else num(d["VM2"])
    return pd.Series(np.where(por_cupo, cupo, num(d["VM2"]) * num(d["AREA_CONST"])), index=d.index)


def universo(ruta_predio: str, comunas=None) -> pd.DataFrame:
    """Todos los predios de la vigencia (del archivo de predios con ZHF), en las
    comunas de la corrida: tambien los lotes, que no tienen construcciones."""
    cols = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "VTER", "VANEXO", "AVALPRED"]
    if str(ruta_predio).lower().endswith(".parquet"):
        u = pd.read_parquet(ruta_predio, columns=cols)
    else:
        u = pd.read_csv(ruta_predio, sep="|", decimal=",", encoding="latin-1", dtype=str, usecols=cols)
    u["ID_PREDIO"] = u["ID_PREDIO"].astype(str).str.strip()
    u = u.drop_duplicates("ID_PREDIO")
    u["COMUNA"] = u["NUMERO_PREDIAL_NACIONAL"].astype(str).str[9:11]
    if comunas:
        u = u[u["COMUNA"].isin(comunas)]
    for c in ("VTER", "VANEXO", "AVALPRED"):
        u[c] = pd.to_numeric(u[c].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    return u


LEER = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "COMUNA", "CONSTRUCCION_ID", "ID_CONSTRUCCION",
        "CONCONS", "CONSANEX", "TABLA_ORIGEN", "AREA_CONST", "VM2", "LIQ_PARQUEADERO", "VTER",
        "VANEXO", "AVALPRED", "DESTINOCONS", "DESTANEX", "USO_LADM", "VALORCONS", "VALOANEX",
        "ESTRPRED", "ACTIVIDAD", "TIPO_PARQ"]


def construcciones(ruta_liquidacion: str) -> pd.DataFrame:
    """La liquidacion, una fila por construccion, con su valor 2027."""
    import pyarrow.parquet as pq
    hay = set(pq.ParquetFile(ruta_liquidacion).schema_arrow.names)
    d = pd.read_parquet(ruta_liquidacion, columns=[c for c in LEER if c in hay])
    d["ID_PREDIO"] = d["ID_PREDIO"].astype(str).str.strip()
    d["ES_ANEXO"] = num(d["DESTANEX"]) > 0
    d["VALOR_COM_LIQ"] = valor_comercial(d)
    d["VALOR_CAT_LIQ"] = d["VALOR_COM_LIQ"] * FACTOR
    tabla = d["TABLA_ORIGEN"].astype(str)
    sin_valor = num(d["VM2"]) <= 0
    d["SIN_VALOR_MODELO"] = sin_valor & tabla.eq("MODELO")
    d["SIN_VALOR_ESPECIAL"] = sin_valor & tabla.isin(["ESPECIALES", "ESPECIAL"])
    d["SIN_VALOR_SIN_TABLA"] = sin_valor & tabla.eq("SIN TABLA")
    d["SIN_VALOR_ANEXO"] = sin_valor & tabla.eq("T10_ANEXOS")
    d["SIN_VALOR_TABLA"] = sin_valor & ~(d["SIN_VALOR_MODELO"] | d["SIN_VALOR_ESPECIAL"]
                                         | d["SIN_VALOR_SIN_TABLA"] | d["SIN_VALOR_ANEXO"])
    return d


SIN_VALOR = ["SIN_VALOR_MODELO", "SIN_VALOR_ESPECIAL", "SIN_VALOR_SIN_TABLA", "SIN_VALOR_ANEXO",
             "SIN_VALOR_TABLA"]


def avaluo_predios(ruta_liquidacion, terreno: pd.DataFrame, u: pd.DataFrame = None,
                   ids_base=None, d: pd.DataFrame = None) -> pd.DataFrame:
    """Una fila por predio con el avaluo catastral 2027 y sus componentes. Con
    `u` (universo) entran tambien los lotes y los predios que la corrida
    descarto; `ids_base` son los predios que tenian construcciones en la base.
    `d` (construcciones()) evita leer la liquidacion dos veces."""
    d = construcciones(ruta_liquidacion) if d is None else d
    d = d.assign(_CONS=np.where(d["ES_ANEXO"], 0.0, d["VALOR_CAT_LIQ"]),
                 _ANEX=np.where(d["ES_ANEXO"], d["VALOR_CAT_LIQ"], 0.0))
    g = d.groupby("ID_PREDIO", sort=False)
    p = pd.concat([
        g[["NUMERO_PREDIAL_NACIONAL", "COMUNA", "VTER", "AVALPRED"]].first(),
        g[["_CONS", "_ANEX"]].sum(),
        g[SIN_VALOR].sum().astype(int),
        g.size().rename("N_CONSTRUCCIONES"),
    ], axis=1).reset_index()
    p["CASO"] = "CON CONSTRUCCIONES"
    if u is not None:
        # Los que no salieron de la liquidacion por construccion: lotes (solo
        # terreno) o predios que la corrida descarto por inconsistencias.
        resto = u[~u["ID_PREDIO"].isin(p["ID_PREDIO"])].copy()
        tenia = resto["ID_PREDIO"].isin(set(ids_base or []))
        resto["CASO"] = np.where(tenia, "EXCLUIDO POR INCONSISTENCIAS", "SOLO TERRENO")
        resto["_CONS"] = 0.0
        resto["_ANEX"] = 0.0
        resto["N_CONSTRUCCIONES"] = 0
        for c in SIN_VALOR:
            resto[c] = 0
        p = pd.concat([p, resto[p.columns]], ignore_index=True)
        p = p[p["ID_PREDIO"].isin(u["ID_PREDIO"])]

    # Terreno: el proyectado donde el insumo lo trae; si no, el de la base.
    proy = (p["ID_PREDIO"].map(terreno["VTERR_COM_2027"]) if not terreno.empty
            else pd.Series(np.nan, index=p.index))
    p["ORIGEN_TERRENO"] = np.where(proy.notna(), "PROYECTADO", "BASE")
    p["TERRENO_LIQ"] = miles(np.where(proy.notna(), proy * FACTOR, num(p["VTER"])))
    p["CONSTRUCCIONES_LIQ"] = miles(p["_CONS"])
    p["ANEXOS_LIQ"] = miles(p["_ANEX"])
    p["AVALUO_LIQ"] = p["TERRENO_LIQ"] + p["CONSTRUCCIONES_LIQ"] + p["ANEXOS_LIQ"]
    # El excluido no se liquido: no tiene avaluo, no se puede aprobar.
    p.loc[p["CASO"].eq("EXCLUIDO POR INCONSISTENCIAS"),
          ["TERRENO_LIQ", "CONSTRUCCIONES_LIQ", "ANEXOS_LIQ", "AVALUO_LIQ"]] = np.nan
    return p.drop(columns=["_CONS", "_ANEX", "VTER"]).rename(columns={"AVALPRED": "AVALPRED_BASE"})


def escribir_txt(t: pd.DataFrame, ruta) -> None:
    """El avaluo por predio en el formato de los export de Sistemas."""
    txt = t[t["AVALUO_LIQ"].notna()][["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "COMUNA", "TERRENO_LIQ",
                                      "CONSTRUCCIONES_LIQ", "ANEXOS_LIQ", "AVALUO_LIQ"]].copy()
    txt.columns = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "COMUNA", "VTER", "VCONST", "VANEXO", "AVALPRED"]
    for c in ("ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "COMUNA"):
        txt[c] = txt[c].astype("string")
    txt.to_csv(ruta, sep="|", decimal=",", index=False, encoding="latin-1", errors="replace")


def correr(ruta_liquidacion, ruta_export, terreno: pd.DataFrame, carpeta_salida,
           ruta_predio=None, comunas=None, ruta_base=None) -> pd.DataFrame:
    """Arma el avaluo por predio, lo aprueba contra el export de Sistemas
    (aprobacion_liquidacion) y deja el resultado en carpeta_salida.
    ruta_export: la carpeta de una tanda (export_maestro_*.txt) o el archivo
    de predios del export."""
    from aprobacion_liquidacion import aprobar_y_escribir
    return aprobar_y_escribir(ruta_liquidacion, ruta_export, terreno, carpeta_salida,
                              ruta_predio=ruta_predio, comunas=comunas, ruta_base=ruta_base)
