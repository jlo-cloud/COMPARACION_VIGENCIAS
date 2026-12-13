"""
Preliquidacion con el terreno de la ZHG nueva (export_terreno_ZHG) y la
comparacion del valor del suelo de la comuna 22.

  python src/reporte_terreno_zhg.py

Salen dos libros en output/results/PRELIQUIDACION_ZHG/:

  PRELIQUIDACION_ZHG_<fecha>.xlsx
      Los predios que ya se pueden liquidar completos: el terreno con la ZHG
      nueva (todas sus porciones con valor) y todas sus construcciones con
      valor en la liquidacion (las que van por modelo, especiales o sin tabla
      quedan en 0, asi que ese predio todavia no se puede liquidar). Tambien
      los lotes. Avaluo 2027 contra el AVALPRED 2026, por comuna y por predio.

  COMPARACION_SUELO_C22_<fecha>.xlsx
      Comuna 22, un predio por fila: valor m2 del suelo ponderado por area con
      la ZHG nueva contra el m2 de la ZHG con que se liquido la vigencia 2026
      (ZHG_2025, la actualizacion de la comuna), y si el predio estaba marcado
      como suelo protegido en la vigencia 2026.

Terreno 2027 (comercial) = suma de VALOTERR de las porciones del predio
(VALOTERR = AMETTERR x VALOR_M2_SUELO). Catastral = comercial x
factor_comercial_terreno. m2 ponderado = suma VALOTERR / suma AMETTERR.
"""
import os
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from comparacion_vigencia import CONFIG  # noqa: E402
import avaluo_liquidacion as al  # noqa: E402
import vista_zhg  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
ENTRADA = RAIZ / "input" / "export_liq"
RUTA_TERRENO = max(ENTRADA.glob("export_terreno_ZHG_*.parquet"))
RUTA_PREDIO = max(ENTRADA.glob("export_predio_ZHG_*.parquet"))
RUTA_ZHG_ANT = RAIZ / "input" / "otros" / "ZHG_2024_2025.parquet"
RUTA_MARCAS_2026 = (RAIZ.parent / "EXPORT" / "export_2026" / "homologado" / "final"
                    / "predio_20260528_ZHG_marcado.parquet")
RUTA_BASE = RAIZ / "output" / "todas_las_construcciones.parquet"
SALIDA = RAIZ / "output" / "results" / "PRELIQUIDACION_ZHG"

FACTOR_T = CONFIG["factor_comercial_terreno"]
COMUNAS = ["01", "02", "03", "04", "07", "08", "09", "10", "11", "12", "14", "15",
           "17", "19", "20", "21", "22"]
GRUPO = {**{c: "Act. 2024" for c in ["02", "04", "08", "17", "19"]},
         **{c: "Act. 2025" for c in ["01", "03", "09", "10", "11", "12", "22"]},
         **{c: "Sin act." for c in ["07", "14", "15", "20", "21"]}}
# Valor del suelo de proteccion en cada asignacion (el que domina en las zonas
# de proteccion; confirmar con el catalogo de ZHG si hay otros).
PROTECCION_2024 = [246000]
PROTECCION_2025 = [255000]
PROTECCION_2027_ZHG = ["215"]
RANGOS = [-np.inf, -0.2, -0.05, 0.05, 0.2, 0.5, 1, np.inf]
ETQ_RANGOS = ["baja > 20 %", "baja 5-20 %", "estable ±5 %", "sube 5-20 %",
              "sube 20-50 %", "sube 50-100 %", "sube > 100 %"]


def _n(s):
    return pd.to_numeric(s, errors="coerce")


def terreno_2027() -> pd.DataFrame:
    """Un predio por fila con el terreno de la ZHG nueva."""
    t = pd.read_parquet(RUTA_TERRENO)
    # La entrega del 11/12 (tarde) llama ZHGETERR a la ZHG y no trae VALOTERR.
    if "ZHG" not in t.columns and "ZHGETERR" in t.columns:
        t["ZHG"] = t["ZHGETERR"]
    if "VALOTERR" not in t.columns:
        t["VALOTERR"] = _n(t["AMETTERR"]) * _n(t["VALOR_M2_SUELO"])
    t["ID_PREDIO"] = t["ID_PREDIO"].astype(str).str.strip()
    t["CON_VALOR"] = _n(t["VALOR_M2_SUELO"]).gt(0)
    t["VALOTERR"] = _n(t["VALOTERR"]).fillna(0)
    t["AMETTERR"] = _n(t["AMETTERR"]).fillna(0)
    t["_ZHG"] = t["ZHG"].fillna("").astype(object).astype(str).replace({"nan": "", "None": ""})
    t["_AREA_PROT"] = t["AMETTERR"].where(t["_ZHG"].isin(PROTECCION_2027_ZHG), 0.0)
    g = t.groupby("ID_PREDIO", sort=False)
    r = pd.DataFrame({
        "AREA_TERRENO": g["AMETTERR"].sum(),
        "TERRENO_COM_2027": g["VALOTERR"].sum(),
        "N_PORCIONES": g.size(),
        "PORCIONES_SIN_ZHG": (~t["CON_VALOR"]).groupby(t["ID_PREDIO"]).sum(),
        "ZHG_2027": g["_ZHG"].agg(lambda s: ", ".join(sorted({z for z in s if z}))),
        # La ZHG de mayor area: la zona a la que se asigna el predio al resumir.
        "ZHG_2027_PRINCIPAL": t.sort_values("AMETTERR", ascending=False)
                               .drop_duplicates("ID_PREDIO").set_index("ID_PREDIO")["_ZHG"],
        "AREA_PROTECCION_2027": g["_AREA_PROT"].sum(),
    })
    r["PROTECCION_2027"] = r["AREA_PROTECCION_2027"] > 0
    r["%_AREA_PROTECCION_2027"] = (r["AREA_PROTECCION_2027"] / r["AREA_TERRENO"]).where(r["AREA_TERRENO"] > 0)
    r["TIENE_ZHG"] = r["PORCIONES_SIN_ZHG"].eq(0)
    r["VM2_SUELO_POND_2027"] = (r["TERRENO_COM_2027"] / r["AREA_TERRENO"]).where(r["AREA_TERRENO"] > 0)
    r["TERRENO_CAT_2027"] = al.miles(r["TERRENO_COM_2027"] * FACTOR_T).to_numpy()
    return r.reset_index()


def predios() -> pd.DataFrame:
    cols = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "COMUNA", "DIREPRED", "CMINPRED",
            "TIPOPRED", "ESTRPRED", "AREAPRED", "ARECPRED", "AVALPRED", "VIGEPRED",
            "VTER", "VCONST", "VANEXO", "LATITUDE", "LONGITUDE"]
    p = pd.read_parquet(RUTA_PREDIO, columns=cols)
    p["ID_PREDIO"] = p["ID_PREDIO"].astype(str).str.strip()
    p = p.drop_duplicates("ID_PREDIO")
    p["COMUNA"] = p["COMUNA"].astype(str).str.zfill(2)
    for c in ["AREAPRED", "ARECPRED", "AVALPRED", "VTER", "VCONST", "VANEXO"]:
        p[c] = _n(p[c])
    p["CONDICION"] = p["NUMERO_PREDIAL_NACIONAL"].astype(str).str[21]
    p["PH"] = np.where(p["CONDICION"].isin(["8", "9"]), "PH", "NPH")
    p["GRUPO_ACT"] = p["COMUNA"].map(GRUPO).fillna("")
    return p


def construcciones_por_predio():
    d = al.construcciones(CONFIG["parquet_liquidacion"])
    d = d.assign(_CONS=np.where(d["ES_ANEXO"], 0.0, d["VALOR_CAT_LIQ"]),
                 _ANEX=np.where(d["ES_ANEXO"], d["VALOR_CAT_LIQ"], 0.0))
    g = d.groupby("ID_PREDIO", sort=False)
    c = pd.concat([g[["_CONS", "_ANEX"]].sum(), g[al.SIN_VALOR].sum().astype(int),
                   g.size().rename("N_CONSTRUCCIONES")], axis=1)
    c["CONSTRUCCIONES_CAT_2027"] = al.miles(c.pop("_CONS")).to_numpy()
    c["ANEXOS_CAT_2027"] = al.miles(c.pop("_ANEX")).to_numpy()
    c["SIN_VALOR"] = c[al.SIN_VALOR].sum(axis=1)
    base = set(pd.read_parquet(RUTA_BASE, columns=["ID_PREDIO"])["ID_PREDIO"].astype(str))
    return c, base


def motivo(df) -> pd.Series:
    m = np.select(
        [df["EXCLUIDO"], ~df["TIENE_TERRENO"], ~df["TIENE_ZHG"],
         df["SIN_VALOR_MODELO"] > 0, df["SIN_VALOR_ESPECIAL"] > 0,
         df["SIN_VALOR_SIN_TABLA"] > 0, df["SIN_VALOR"] > 0],
        ["excluido por pre-inconsistencias", "sin terreno en el export",
         "porciones de terreno sin ZHG", "construcciones por modelo (en 0)",
         "construcciones especiales (en 0)", "construcciones sin tabla",
         "construcciones sin valor"], "")
    return pd.Series(m, index=df.index)


def resumen(df, por):
    g = df.groupby(por, dropna=False)
    r = pd.DataFrame({
        "PREDIOS": g.size(),
        "AVALUO_2026": g["AVALPRED"].sum(),
        "AVALUO_2027": g["AVALUO_CAT_2027"].sum(),
        "TERRENO_2027": g["TERRENO_CAT_2027"].sum(),
        "CONSTRUCCIONES_2027": g["CONSTRUCCIONES_CAT_2027"].sum(),
        "ANEXOS_2027": g["ANEXOS_CAT_2027"].sum(),
        "VAR_MEDIANA": g["VARIACION"].median(),
    })
    r["VARIACION_TOTAL"] = r["AVALUO_2027"] / r["AVALUO_2026"] - 1
    return r.reset_index()


def preliquidacion(t, p, c, base, fecha):
    df = p[p["COMUNA"].isin(COMUNAS)].merge(t, on="ID_PREDIO", how="left").merge(
        c, left_on="ID_PREDIO", right_index=True, how="left")
    df["TIENE_TERRENO"] = df["N_PORCIONES"].notna()
    df["TIENE_ZHG"] = df["TIENE_ZHG"].fillna(False).astype(bool)
    liquidado = df["N_CONSTRUCCIONES"].notna()
    df["EXCLUIDO"] = ~liquidado & df["ID_PREDIO"].isin(base)
    for col in al.SIN_VALOR + ["SIN_VALOR", "N_CONSTRUCCIONES"]:
        df[col] = df[col].fillna(0).astype(int)
    for col in ["CONSTRUCCIONES_CAT_2027", "ANEXOS_CAT_2027"]:
        df[col] = df[col].fillna(0)
    df["CASO"] = np.where(liquidado, "CON CONSTRUCCIONES", "LOTE")
    df["MOTIVO_NO_LIQUIDABLE"] = motivo(df)
    df["LIQUIDABLE"] = df["MOTIVO_NO_LIQUIDABLE"].eq("")
    df["AVALUO_CAT_2027"] = df["TERRENO_CAT_2027"] + df["CONSTRUCCIONES_CAT_2027"] + df["ANEXOS_CAT_2027"]
    df["VARIACION"] = (df["AVALUO_CAT_2027"] / df["AVALPRED"] - 1).where(df["AVALPRED"] > 0)
    df["RANGO_VARIACION"] = pd.cut(df["VARIACION"], RANGOS, labels=ETQ_RANGOS).astype(str).replace("nan", "")

    liq = df[df["LIQUIDABLE"]].copy()
    cobertura = (df.groupby(["GRUPO_ACT", "COMUNA"])
                 .agg(PREDIOS=("ID_PREDIO", "size"), LIQUIDABLES=("LIQUIDABLE", "sum"))
                 .reset_index())
    cobertura["% LIQUIDABLE"] = cobertura["LIQUIDABLES"] / cobertura["PREDIOS"]
    motivos = (df[~df["LIQUIDABLE"]].groupby(["GRUPO_ACT", "MOTIVO_NO_LIQUIDABLE"])
               .size().unstack(0, fill_value=0).reset_index())
    rangos = (liq.groupby(["GRUPO_ACT", "RANGO_VARIACION"]).size().unstack(0, fill_value=0)
              .reindex(ETQ_RANGOS + [""], fill_value=0).reset_index())

    cols_det = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "GRUPO_ACT", "COMUNA", "PH", "CASO",
                "TIPOPRED", "ESTRPRED", "DIREPRED", "CMINPRED", "AREA_TERRENO", "ARECPRED",
                "ZHG_2027", "VM2_SUELO_POND_2027", "N_CONSTRUCCIONES", "VTER", "VCONST",
                "VANEXO", "AVALPRED", "TERRENO_CAT_2027", "CONSTRUCCIONES_CAT_2027",
                "ANEXOS_CAT_2027", "AVALUO_CAT_2027", "VARIACION", "RANGO_VARIACION"]
    cols_no = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "GRUPO_ACT", "COMUNA", "PH", "CASO",
               "MOTIVO_NO_LIQUIDABLE", "PORCIONES_SIN_ZHG", "N_CONSTRUCCIONES"] + al.SIN_VALOR
    archivo = SALIDA / f"PRELIQUIDACION_ZHG_{fecha}.xlsx"
    escribir(archivo, {
        "RESUMEN_GRUPO": resumen(liq, ["GRUPO_ACT"]),
        "RESUMEN_COMUNA": resumen(liq, ["GRUPO_ACT", "COMUNA"]),
        "RESUMEN_COMUNA_PH": resumen(liq, ["GRUPO_ACT", "COMUNA", "PH"]),
        "RANGOS_VARIACION": rangos,
        "COBERTURA": cobertura,
        "MOTIVOS_NO_LIQUIDABLE": motivos,
        "DETALLE_LIQUIDABLES": liq[cols_det].sort_values(["COMUNA", "ID_PREDIO"]),
        "NO_LIQUIDABLES": df.loc[~df["LIQUIDABLE"], cols_no].sort_values(["COMUNA", "ID_PREDIO"]),
        "DICCIONARIO": DICC_PRE,
    })
    return archivo, df


def anteriores(p, t):
    """Predios de las comunas actualizadas con su ZHG 2027 y los valores de la
    ZHG de 2024 y 2025, y la marca de proteccion en cada asignacion."""
    d = p[p["COMUNA"].isin(COMUNAS)].merge(t, on="ID_PREDIO", how="left")
    z = pd.read_parquet(RUTA_ZHG_ANT)
    z["ID_PREDIO"] = z["ID_PREDIO"].astype(str).str.strip()
    d = d.merge(z.drop_duplicates("ID_PREDIO")[["ID_PREDIO", "ZHG_2024", "ZHG_2025"]],
                on="ID_PREDIO", how="left")
    m = pd.read_parquet(RUTA_MARCAS_2026, columns=["ID_PREDIO", "MARCA_SUELO_PROTEGIDO"])
    m["ID_PREDIO"] = m["ID_PREDIO"].astype(str).str.strip()
    d = d.merge(m.drop_duplicates("ID_PREDIO"), on="ID_PREDIO", how="left")
    d["MARCA_SUELO_PROTEGIDO_2026"] = np.select(
        [d["MARCA_SUELO_PROTEGIDO"].eq(1), d["MARCA_SUELO_PROTEGIDO"].eq(0)], ["SI", "NO"], "SIN DATO")
    # Valor anterior: el de la ultima actualizacion de la comuna.
    d["VM2_ANTERIOR"] = np.where(d["GRUPO_ACT"].eq("Act. 2025"), d["ZHG_2025"],
                                 np.where(d["GRUPO_ACT"].eq("Act. 2024"), d["ZHG_2024"], np.nan))
    d["ACTUALIZACION_ANTERIOR"] = d["GRUPO_ACT"].map({"Act. 2024": "2024", "Act. 2025": "2025"}).fillna("")
    d["VAR_VM2_SUELO"] = (d["VM2_SUELO_POND_2027"] / d["VM2_ANTERIOR"] - 1).where(d["VM2_ANTERIOR"] > 0)
    d["RANGO_VARIACION"] = pd.cut(d["VAR_VM2_SUELO"], RANGOS, labels=ETQ_RANGOS).astype(str).replace("nan", "")
    d["PROTECCION_2024"] = d["ZHG_2024"].isin(PROTECCION_2024)
    d["PROTECCION_2025"] = d["ZHG_2025"].isin(PROTECCION_2025)
    d["PROTECCION_2027"] = d["PROTECCION_2027"].fillna(False).astype(bool)
    antes = d["PROTECCION_2024"] | d["PROTECCION_2025"]
    d["CAMBIO_PROTECCION"] = np.select(
        [antes & d["PROTECCION_2027"], antes & ~d["PROTECCION_2027"], ~antes & d["PROTECCION_2027"]],
        ["Protegido antes y ahora", "Tenia proteccion (2024/2025) y ahora no",
         "No tenia y ahora si"], "Sin proteccion")
    for c in ["PROTECCION_2024", "PROTECCION_2025", "PROTECCION_2027"]:
        d[c] = np.where(d[c], "SI", "NO")
    d["VTER_2026_M2"] = (d["VTER"] / d["AREA_TERRENO"]).where((d["VTER"] > 0) & (d["AREA_TERRENO"] > 0))
    d["ZHG"] = d["ZHG_2027_PRINCIPAL"].fillna("")
    d["REVISAR"] = vista_zhg.marcar_revisar(d)
    return d


def publicar_app(d, fecha):
    """Lo que leen las apps: el agrupado y los centroides (sin identificadores)
    en la carpeta de la version, y los predios (con identificadores) en
    output/results, que no sale del equipo."""
    act = d[d["GRUPO_ACT"].isin(["Act. 2024", "Act. 2025"])]
    carpeta = Path(CONFIG["parquet_publico"]).parent
    etiqueta = f"{fecha[6:]}/{fecha[4:6]}/{fecha[:4]}"
    z = vista_zhg.agregar(act).assign(FECHA_ASIGNACION=etiqueta)
    z.to_parquet(carpeta / vista_zhg.NOMBRE_ZONAS, index=False)
    vista_zhg.centroides(act).to_parquet(carpeta / vista_zhg.NOMBRE_CENTROS, index=False)
    SALIDA.mkdir(parents=True, exist_ok=True)
    act.assign(FECHA_ASIGNACION=etiqueta).to_parquet(
        vista_zhg.RUTA_PREDIOS, index=False)
    return carpeta / vista_zhg.NOMBRE_ZONAS


def pond(d, por, ant="VM2_ANTERIOR"):
    """Resumen con el m2 ponderado por area (lo que vale el m2 del conjunto)."""
    g = d.groupby(por, dropna=False)
    r = pd.DataFrame({
        "PREDIOS": g.size(),
        "AREA_TERRENO": g["AREA_TERRENO"].sum(),
        "VM2_ANT_MIN": g[ant].min(), "VM2_ANT_MAX": g[ant].max(),
        "VM2_2027_MIN": g["VM2_SUELO_POND_2027"].min(), "VM2_2027_MAX": g["VM2_SUELO_POND_2027"].max(),
        "VAR_MEDIANA": g["VAR_VM2_SUELO"].median(),
        "PREDIOS_BAJAN_>20%": g["VAR_VM2_SUELO"].apply(lambda s: int((s < -0.2).sum())),
        "PREDIOS_SUBEN_>50%": g["VAR_VM2_SUELO"].apply(lambda s: int((s > 0.5).sum())),
    })
    ok = d[ant].notna() & d["VM2_SUELO_POND_2027"].notna() & d["AREA_TERRENO"].gt(0)
    w = d[ok].assign(VA=lambda x: x[ant] * x["AREA_TERRENO"]).groupby(por, dropna=False)
    r["VM2_ANT_POND_AREA"] = w["VA"].sum() / w["AREA_TERRENO"].sum()
    r["VM2_2027_POND_AREA"] = w["TERRENO_COM_2027"].sum() / w["AREA_TERRENO"].sum()
    r["VAR_POND_AREA"] = r["VM2_2027_POND_AREA"] / r["VM2_ANT_POND_AREA"] - 1
    return r.reset_index()


COLS_DET = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "GRUPO_ACT", "COMUNA", "PH", "TIPOPRED",
            "ESTRPRED", "DIREPRED", "CMINPRED", "AREA_TERRENO", "ZHG_2027_PRINCIPAL", "ZHG_2027",
            "ZHG_2024", "ZHG_2025", "ACTUALIZACION_ANTERIOR", "VM2_ANTERIOR",
            "VM2_SUELO_POND_2027", "VAR_VM2_SUELO", "RANGO_VARIACION", "PROTECCION_2024",
            "PROTECCION_2025", "PROTECCION_2027", "%_AREA_PROTECCION_2027", "CAMBIO_PROTECCION",
            "MARCA_SUELO_PROTEGIDO_2026", "VTER", "VTER_2026_M2", "TERRENO_COM_2027", "TERRENO_CAT_2027"]


def comparacion_actualizaciones(d, fecha):
    """Las ZHG 2027 contra la ultima actualizacion de cada comuna (2024 o 2025)."""
    act = d[d["GRUPO_ACT"].isin(["Act. 2024", "Act. 2025"])]
    zonas = pond(act, ["GRUPO_ACT", "COMUNA", "ZHG_2027_PRINCIPAL"])
    zonas["REVISAR"] = np.where(zonas["VAR_POND_AREA"].abs() > 0.2, "variacion > 20 %",
                       np.where(zonas["VM2_ANT_MAX"] > zonas["VM2_ANT_MIN"] * 2,
                                "valores anteriores muy dispersos", ""))
    archivo = SALIDA / f"COMPARACION_ZHG_ACTUALIZACIONES_{fecha}.xlsx"
    escribir(archivo, {
        "RESUMEN_COMUNA": pond(act, ["GRUPO_ACT", "COMUNA"]),
        "ZONAS_ZHG_2027": zonas.sort_values(["COMUNA", "ZHG_2027_PRINCIPAL"]),
        "ZONAS_A_REVISAR": zonas[zonas["REVISAR"].ne("")].sort_values("VAR_POND_AREA"),
        "RANGOS_VARIACION": (act.groupby(["COMUNA", "RANGO_VARIACION"]).size()
                             .unstack(1, fill_value=0).reindex(columns=ETQ_RANGOS + [""], fill_value=0)
                             .reset_index()),
        "CAMBIO_PROTECCION": (act.groupby(["COMUNA", "CAMBIO_PROTECCION"]).size()
                              .unstack(1, fill_value=0).reset_index()),
        "DETALLE_PREDIOS": act[COLS_DET].sort_values(["COMUNA", "ID_PREDIO"]),
        "DICCIONARIO": DICC_C22,
    })
    return archivo


def comparacion_c22(d, fecha):
    """Comuna 22: valores y proteccion en 2024, 2025 y la asignacion nueva."""
    c22 = d[d["COMUNA"].eq("22")].copy()
    zonas = pond(c22, ["ZHG_2027_PRINCIPAL"])
    z24 = pond(c22.assign(VAR_VM2_SUELO=(c22["VM2_SUELO_POND_2027"] / c22["ZHG_2024"] - 1)),
               ["ZHG_2027_PRINCIPAL"], ant="ZHG_2024")
    cambio = c22[c22["CAMBIO_PROTECCION"].isin(["Tenia proteccion (2024/2025) y ahora no",
                                                 "No tenia y ahora si"])]
    archivo = SALIDA / f"COMPARACION_SUELO_C22_{fecha}.xlsx"
    escribir(archivo, {
        "RESUMEN_PROTECCION": pond(c22, ["CAMBIO_PROTECCION"]),
        "PROTECCION_POR_AÑO": (c22.groupby(["PROTECCION_2024", "PROTECCION_2025", "PROTECCION_2027"])
                               .size().rename("PREDIOS").reset_index()),
        "ZONAS_VS_2025": zonas,
        "ZONAS_VS_2024": z24,
        "CAMBIO_PROTECCION_ZONA": (cambio.groupby(["CAMBIO_PROTECCION", "ZHG_2027_PRINCIPAL"])
                                   .agg(PREDIOS=("ID_PREDIO", "size"),
                                        AREA_TERRENO=("AREA_TERRENO", "sum"),
                                        VM2_2025=("ZHG_2025", "median"),
                                        VM2_2027=("VM2_SUELO_POND_2027", "median"))
                                   .reset_index()),
        "PREDIOS_CAMBIO_PROTECCION": cambio[COLS_DET].sort_values(["CAMBIO_PROTECCION", "ID_PREDIO"]),
        "DETALLE_PREDIOS": c22[COLS_DET].sort_values("ID_PREDIO"),
        "DICCIONARIO": DICC_C22,
    })
    return archivo, c22


DICC_PRE = pd.DataFrame([
    ("Universo", "Predios de las 17 comunas oficiales en el export de predios con ZHG (11/12/2026)."),
    ("LIQUIDABLE", "Todas las porciones de terreno con ZHG y, si tiene construcciones, todas con valor "
                   "en la liquidacion (no por modelo, especiales ni sin tabla). Los lotes entran solo con la ZHG."),
    ("AREA_TERRENO", "Suma de AMETTERR de las porciones del predio."),
    ("VM2_SUELO_POND_2027", "Valor comercial del suelo por m2 ponderado por area: suma VALOTERR / suma AMETTERR."),
    ("TERRENO_CAT_2027", f"Suma de VALOTERR (AMETTERR x VALOR_M2_SUELO) x {FACTOR_T}, redondeado a miles."),
    ("CONSTRUCCIONES_CAT_2027", "Valor catastral de las construcciones convencionales de la liquidacion (V2), a miles."),
    ("ANEXOS_CAT_2027", "Valor catastral de los anexos (T10) de la liquidacion, a miles."),
    ("AVALUO_CAT_2027", "TERRENO + CONSTRUCCIONES + ANEXOS."),
    ("AVALPRED", "Avaluo catastral vigencia 2026 del export."),
    ("VARIACION", "AVALUO_CAT_2027 / AVALPRED - 1."),
    ("VAR_MEDIANA", "Mediana de la variacion de los predios del grupo."),
    ("VARIACION_TOTAL", "Suma avaluo 2027 / suma avaluo 2026 - 1."),
    ("PH", "PH si la condicion (digito 22 del NPN) es 8 o 9."),
    ("MOTIVO_NO_LIQUIDABLE", "Por que el predio todavia no se puede liquidar completo."),
], columns=["VARIABLE", "DESCRIPCION"])

DICC_C22 = pd.DataFrame([
    ("Universo", "Predios urbanos de las comunas actualizadas en 2024 y 2025 (export de predios con ZHG, 11/12/2026)."),
    ("ZHG_2027 / ZHG_2027_PRINCIPAL", "Codigos de la ZHG nueva de las porciones del predio / el de mayor area (la zona del predio en los resumenes)."),
    ("VM2_SUELO_POND_2027", "Valor del suelo por m2 de la ZHG nueva, ponderado por el area de cada porcion: suma VALOTERR / suma AMETTERR."),
    ("ZHG_2024 / ZHG_2025", "Valor del suelo por m2 asignado en la actualizacion 2024 / 2025 (ZHG_2024_2025)."),
    ("VM2_ANTERIOR", "El de la ultima actualizacion de la comuna: ZHG_2025 en las de 2025, ZHG_2024 en las de 2024."),
    ("VAR_VM2_SUELO", "VM2_SUELO_POND_2027 / VM2_ANTERIOR - 1."),
    ("..._POND_AREA", "En los resumenes: valor por m2 del conjunto, ponderado por el area de terreno de cada predio."),
    ("PROTECCION_2024", f"SI si el valor ZHG_2024 es el de proteccion ({PROTECCION_2024})."),
    ("PROTECCION_2025", f"SI si el valor ZHG_2025 es el de proteccion ({PROTECCION_2025})."),
    ("PROTECCION_2027", f"SI si alguna porcion del predio esta en la ZHG de proteccion {PROTECCION_2027_ZHG} (260.000)."),
    ("%_AREA_PROTECCION_2027", "Parte del area de terreno del predio en la ZHG de proteccion."),
    ("CAMBIO_PROTECCION", "Proteccion en 2024 o 2025 frente a la asignacion nueva."),
    ("MARCA_SUELO_PROTEGIDO_2026", "Marca de suelo protegido de la base 2026 (predio_20260528_ZHG_marcado); SIN DATO si no esta."),
    ("REVISAR", "Zona con variacion ponderada mayor a 20 % o con valores anteriores que van de un valor a mas del doble."),
    ("VTER / VTER_2026_M2", "Terreno catastral 2026 del export y su valor por m2 (0 en los integrales)."),
    ("TERRENO_COM_2027 / TERRENO_CAT_2027", f"Terreno con la ZHG nueva, comercial y catastral (x {FACTOR_T})."),
], columns=["VARIABLE", "DESCRIPCION"])


def escribir(archivo, hojas):
    SALIDA.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(archivo, engine="xlsxwriter") as w:
        libro = w.book
        pesos = libro.add_format({"num_format": "#,##0"})
        pct = libro.add_format({"num_format": "0.0%"})
        for nombre, d in hojas.items():
            d.to_excel(w, sheet_name=nombre, index=False)
            ws = w.sheets[nombre]
            ws.freeze_panes(1, 0)
            for i, col in enumerate(d.columns):
                fmt = (pct if str(col).startswith(("VAR", "%")) else
                       pesos if pd.api.types.is_numeric_dtype(d[col]) else None)
                ws.set_column(i, i, max(12, min(45, len(str(col)) + 2)), fmt)


def main():
    fecha = datetime.now().strftime("%Y%m%d")
    t = terreno_2027()
    p = predios()
    c, base = construcciones_por_predio()
    a1, df = preliquidacion(t, p, c, base, fecha)
    d = anteriores(p, t)
    a3 = comparacion_actualizaciones(d, fecha)
    a2, c22 = comparacion_c22(d, fecha)
    a4 = publicar_app(d, fecha)
    liq = df[df["LIQUIDABLE"]]
    print(f"Preliquidacion: {len(liq):,} de {len(df):,} predios liquidables")
    print(resumen(liq, ["GRUPO_ACT"]).to_string(index=False))
    print(f"   {a1}")
    print(f"Comparacion con las actualizaciones: {a3}")
    print(f"Comuna 22: {len(c22):,} predios; {c22['CAMBIO_PROTECCION'].value_counts().to_dict()}")
    print(f"   {a2}")
    print(f"Para las apps: {a4}")


if __name__ == "__main__":
    main()
