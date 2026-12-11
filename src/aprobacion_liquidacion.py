"""
Aprobacion de la liquidacion: compara lo que liquidamos nosotros con lo que
liquido Sistemas, predio por predio.

Regla (como el aprobador 2025, cada una por separado):
        |avaluo liquidado - AVALPRED del export|                    < $1.000
        |terreno liquidado - VTER|                                  < $1.000
        |construcciones + anexos liquidados - (VCONST + VANEXO)|    < $1.000
        las tres                 ->  APROBADO
        cualquier otra cosa      ->  NO APROBADO

Tambien queda NO APROBADO el predio que no esta en el export y el que no se
liquido (excluido por pre-inconsistencias). Y, con VALIDACIONES_BLOQUEAN, el
que cuadra pero falla una validacion (las reglas del aprobador 2025):
  - no se liquidaron todas las construcciones (alguna quedo en $0)
  - mejora con terreno: la mejora (condicion 2, o 5 que no termina en 1) no
    lleva terreno
  - terreno en $0 en un predio que no es mejora ni PH (condicion 8 o 9)
Cada predio lleva ademas su perfil: TIPO_PREDIO (SOLO TERRENO, ESPECIAL,
PARQUEADERO Y MODELO, PARQUEADERO, MODELO, TABLA DE VALOR), MEJORA,
REQUIERE_ESTRATO (residencial con estrato 0) y la variacion contra el avaluo
vigente (VAR_AVALUO, RANGO_VARIACION). MOTIVO dice en que componente esta
la diferencia (terreno, construcciones, anexos) y si el predio tiene
construcciones sin valor (modelo, especial, sin tabla, anexo sin valor).

LAS TANDAS. Sistemas entrega cada tanda en una carpeta con la fecha en el
nombre, dentro de input/export_aprobación/:

    input/export_aprobación/export_txt_03122026/
        export_maestro_predio.txt          AVALPRED, VTER, VCONST, VANEXO
        export_maestro_construccion.txt    VALORCONS por construccion
        export_maestro_anexo.txt           VALOANEX por anexo
        (export_maestro_terreno.txt no se usa)

Con ACTIVO = True, main.py (PASO 8) aprueba la tanda MAS RECIENTE (por la
fecha del nombre) contra la liquidacion que acaba de correr. Tambien se corre
solo, sobre la ultima liquidacion:

    python src/aprobacion_liquidacion.py                 la tanda mas reciente
    python src/aprobacion_liquidacion.py --tanda <carpeta>

Deja en output/results/APROBACION_LIQUIDACION/<fecha de la tanda>/:
    RESUMEN_APROBACION_<fecha>.xlsx     RESUMEN, POR_MOTIVO, POR_COMUNA, POR_CASO
    APROBADOS/APROBADOS_<fecha>.xlsx    un predio por fila
    NO_APROBADOS/NO_APROBADOS_<fecha>.xlsx
                                        PREDIOS (con su MOTIVO) y CONSTRUCCIONES
                                        (cada construccion y anexo de esos
                                        predios: nuestro valor contra el de
                                        Sistemas)
    AVALUO_PREDIOS_VIG_2027.parquet / .txt  todo, para cruzar

Solo se juzgan los predios de las comunas que liquidamos. Lleva
identificadores de predio: NO va al repositorio (output/ esta en .gitignore).
"""
import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Prender para que main.py apruebe la tanda mas reciente despues de liquidar.
ACTIVO = False

TOLERANCIA = 1_000          # pesos
# Con True, un predio que cuadra con Sistemas igual queda NO APROBADO si falla
# una validacion: construcciones sin liquidar, mejora con terreno o terreno en
# $0 (predio que no es mejora ni PH). Con False solo quedan anotadas.
VALIDACIONES_BLOQUEAN = True
RAIZ = Path(__file__).resolve().parent.parent
CARPETA_SALIDA = RAIZ / "output" / "results" / "APROBACION_LIQUIDACION"

# El orden de las columnas del detalle por predio (las que existan).
COLUMNAS = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "COMUNA", "CONDICION", "CASO", "TIPO_PREDIO",
            "REGLA_AVALUO", "ESTADO", "MOTIVO", "VALIDACIONES",
            "AVALUO_LIQ", "AVALPRED_SISTEMAS", "DIFERENCIA",
            "TERRENO_LIQ", "VTER_SISTEMAS", "DIF_TERRENO",
            "CONSTRUCCIONES_LIQ", "VCONST_SISTEMAS", "DIF_CONSTRUCCIONES",
            "ANEXOS_LIQ", "VANEXO_SISTEMAS", "DIF_ANEXOS", "DIF_CONST_Y_ANEXOS",
            "ORIGEN_TERRENO", "N_CONSTRUCCIONES", "SIN_VALOR_MODELO", "SIN_VALOR_ESPECIAL",
            "SIN_VALOR_SIN_TABLA", "SIN_VALOR_ANEXO", "SIN_VALOR_TABLA",
            "MEJORA", "PARQUEADERO", "MODELO", "ESPECIAL", "RESIDENCIAL", "ESTRPRED",
            "REQUIERE_ESTRATO", "AVALPRED_BASE", "VAR_AVALUO", "RANGO_VARIACION"]
PESOS = {"AVALUO_LIQ", "AVALPRED_SISTEMAS", "DIFERENCIA", "TERRENO_LIQ", "VTER_SISTEMAS",
         "DIF_TERRENO", "CONSTRUCCIONES_LIQ", "VCONST_SISTEMAS", "DIF_CONSTRUCCIONES", "ANEXOS_LIQ",
         "VANEXO_SISTEMAS", "DIF_ANEXOS", "DIF_CONST_Y_ANEXOS", "AVALPRED_BASE", "VALOR_CAT_LIQ", "VALOR_SISTEMAS",
         "VALOR_COM_LIQ", "VM2"}


def num(s) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0)


def _numero(s: pd.Series) -> pd.Series:
    """Numero de un export de Sistemas (coma decimal)."""
    return pd.to_numeric(s.astype(str).str.strip().str.replace(",", ".", regex=False),
                         errors="coerce")


# ---------------------------------------------------------------------------
# Tandas
# ---------------------------------------------------------------------------
def carpeta_tandas() -> Path:
    """input/export_aprobación (con o sin tilde)."""
    c = sorted((RAIZ / "input").glob("export_aprob*"))
    return c[0] if c else RAIZ / "input" / "export_aprobación"


def fecha_tanda(carpeta) -> datetime | None:
    """La fecha del nombre de la tanda: 03122026 (ddmmaaaa) o 20261203."""
    m = re.search(r"(\d{8})", Path(carpeta).name)
    if not m:
        return None
    for fmt in ("%d%m%Y", "%Y%m%d"):
        try:
            f = datetime.strptime(m.group(1), fmt)
            if 2020 <= f.year <= 2100:
                return f
        except ValueError:
            pass
    return None


def tandas() -> list:
    """Las carpetas de tandas con fecha, de la mas vieja a la mas nueva."""
    base = carpeta_tandas()
    if not base.exists():
        return []
    con_fecha = [(fecha_tanda(c), c) for c in base.iterdir() if c.is_dir()]
    return [c for f, c in sorted((x for x in con_fecha if x[0]), key=lambda x: x[0])]


def archivos_tanda(ruta) -> dict:
    """Los export de una tanda. Si `ruta` es un archivo, es el de predios."""
    ruta = Path(ruta)
    if ruta.is_file():
        return {"predio": ruta}
    def uno(clave):
        c = sorted(f for f in ruta.glob(f"*{clave}*") if f.suffix.lower() in (".txt", ".csv", ".parquet"))
        return c[0] if c else None
    return {"predio": uno("predio"), "construccion": uno("construccion"), "anexo": uno("anexo")}


def _leer(ruta, columnas) -> pd.DataFrame:
    """Un export de Sistemas (txt con '|', latin-1, coma decimal) o parquet,
    solo con las columnas pedidas que traiga."""
    ruta = str(ruta)
    if ruta.lower().endswith(".parquet"):
        e = pd.read_parquet(ruta)
        e.columns = [str(c).strip().upper() for c in e.columns]
        return e[[c for c in columnas if c in e.columns]]
    if ruta.lower().endswith(".xlsx"):
        e = pd.read_excel(ruta, dtype=str)
        e.columns = [str(c).strip().upper() for c in e.columns]
        return e[[c for c in columnas if c in e.columns]]
    return pd.read_csv(ruta, sep="|", encoding="latin-1", dtype=str, low_memory=False,
                       usecols=lambda c: str(c).strip().strip('"').upper() in columnas
                       ).rename(columns=lambda c: str(c).strip().strip('"').upper())


def leer_export(ruta) -> pd.DataFrame:
    """El export de predios de Sistemas: AVALPRED y, si los trae, VTER, VCONST
    y VANEXO, con sufijo _SISTEMAS. `ruta` es la carpeta de la tanda o el
    archivo de predios."""
    archivo = archivos_tanda(ruta)["predio"]
    if archivo is None:
        raise ValueError(f"No hay export de predios en {ruta}")
    e = _leer(archivo, ["ID_PREDIO", "AVALPRED", "VTER", "VCONST", "VANEXO", "VIGEPRED"])
    if not {"ID_PREDIO", "AVALPRED"} <= set(e.columns):
        raise ValueError(f"El export de predios no trae ID_PREDIO y AVALPRED: {archivo.name}")
    e["ID_PREDIO"] = e["ID_PREDIO"].astype(str).str.strip()
    vig = e.pop("VIGEPRED") if "VIGEPRED" in e.columns else None
    for c in e.columns[1:]:
        e[c] = _numero(e[c])
    e = e.drop_duplicates("ID_PREDIO").rename(columns={c: f"{c}_SISTEMAS" for c in e.columns[1:]})
    e.attrs["vigencia"] = (vig.astype(str).str.strip().value_counts().index[0]
                           if vig is not None and len(vig) else "")
    return e


# ---------------------------------------------------------------------------
# Perfil del predio y validaciones (las reglas del aprobador 2025)
# ---------------------------------------------------------------------------
def perfil_predios(d: pd.DataFrame) -> pd.DataFrame:
    """Por predio, de sus construcciones: si tiene parqueaderos, modelos,
    especiales o usos residenciales, y su estrato."""
    destino = (d["DESTINOCONS"].astype(str).str.strip()
               .str.replace(r"\.0$", "", regex=True).str.zfill(3))
    tabla = d["TABLA_ORIGEN"].astype(str)
    uso = d["USO_LADM"].astype(str) if "USO_LADM" in d.columns else pd.Series("", index=d.index)
    rural = pd.to_numeric(d["COMUNA"], errors="coerce") > 22
    residencial = (tabla.str.startswith(("T1_RESIDENCIAL", "T2_EDIFICIOS"))
                   | uso.str.startswith(("Apartamentos", "Vivienda")))
    # Donde la liquidacion usa el estrato: la vivienda urbana (T1 sin ZHF
    # valida va por estrato) y el garaje sencillo de la T12, que sin estrato
    # toma el uso de la ZHF (11-16 residencial, 21-22 comercial) y con otro
    # uso no tiene regla. La vivienda rural va por el uso de la ZHF rural
    # (reglas_rurales): no necesita estrato.
    act = (d["ACTIVIDAD"].astype(str).str.strip() if "ACTIVIDAD" in d.columns
           else pd.Series("", index=d.index))
    garaje_sin_regla = (tabla.str.startswith("T12") & destino.isin(["007", "008"])
                        & (d["TIPO_PARQ"].astype(str).eq("Sencillo") if "TIPO_PARQ" in d.columns else False)
                        & ~act.isin(["11", "12", "13", "14", "15", "16", "21", "22"]))
    x = pd.DataFrame({
        "ID_PREDIO": d["ID_PREDIO"],
        "PARQUEADERO": destino.isin(["007", "008", "036", "037"]) & ~d["ES_ANEXO"],
        "MODELO": tabla.eq("MODELO"),
        "ESPECIAL": tabla.isin(["ESPECIALES", "ESPECIAL"]),
        "RESIDENCIAL": residencial,
        # La vivienda rural no usa estrato; el garaje de la T12 si, tambien en lo rural.
        "USA_ESTRATO": (residencial & ~rural) | garaje_sin_regla,
    })
    g = x.groupby("ID_PREDIO", sort=False)
    f = g[["PARQUEADERO", "MODELO", "ESPECIAL", "RESIDENCIAL", "USA_ESTRATO"]].any()
    if "ESTRPRED" in d.columns:
        f["ESTRPRED"] = pd.to_numeric(d.groupby("ID_PREDIO", sort=False)["ESTRPRED"].first(),
                                      errors="coerce").fillna(0).astype(int)
    return f.reset_index()


def _tipo_predio(t: pd.DataFrame) -> pd.Series:
    return pd.Series(np.select(
        [t["CASO"].eq("SOLO TERRENO"),
         t["ESPECIAL"],
         t["PARQUEADERO"] & t["MODELO"],
         t["PARQUEADERO"],
         t["MODELO"]],
        ["SOLO TERRENO", "ESPECIAL", "PARQUEADERO Y MODELO", "PARQUEADERO", "MODELO"],
        default="TABLA DE VALOR"), index=t.index)


def _rango_variacion(v: pd.Series) -> pd.Series:
    return pd.Series(np.select(
        [v.isna(), v < 0, v <= 1, v <= 3],
        ["SIN AVALUO ANTERIOR", "MENOR QUE 0%", "ENTRE 0% Y 100%", "ENTRE 100% Y 300%"],
        default="MAYOR QUE 300%"), index=v.index)


def validaciones(t: pd.DataFrame) -> list:
    """Las reglas del terreno que, aunque el valor cuadre con Sistemas, no
    dejan aprobar el predio (con VALIDACIONES_BLOQUEAN). Cada una:
    (mascara, motivo). La otra regla, construcciones sin liquidar, sale de
    las columnas SIN_VALOR_*."""
    hay = t["_merge"].eq("both")
    vter_sis = (num(t["VTER_SISTEMAS"]) if "VTER_SISTEMAS" in t.columns
                else pd.Series(np.nan, index=t.index))
    nph = ~t["CONDICION"].isin(["8", "9"])         # PH y condominio pueden ir sin terreno
    return [
        (hay & t["MEJORA"] & ((num(t["TERRENO_LIQ"]) > 0) | (vter_sis > 0)),
         "mejora con terreno (la mejora no lleva terreno)"),
        (hay & ~t["MEJORA"] & nph & ((num(t["TERRENO_LIQ"]) == 0) | (vter_sis == 0)),
         "terreno en $0 (predio que no es mejora ni PH)"),
    ]


SIN_VALOR = ["SIN_VALOR_MODELO", "SIN_VALOR_ESPECIAL", "SIN_VALOR_SIN_TABLA", "SIN_VALOR_ANEXO",
             "SIN_VALOR_TABLA"]


# ---------------------------------------------------------------------------
# Aprobacion por predio
# ---------------------------------------------------------------------------
def aprobar(p: pd.DataFrame, e: pd.DataFrame, perfil: pd.DataFrame = None) -> pd.DataFrame:
    """p: avaluo por predio (avaluo_liquidacion.avaluo_predios); e: leer_export;
    perfil: perfil_predios(construcciones). Devuelve p con lo de Sistemas
    pegado, DIFERENCIA, ESTADO, MOTIVO, VALIDACIONES y el perfil del predio."""
    # Solo los predios de la corrida (sus comunas): el resto del export no se juzga.
    e = e[e["ID_PREDIO"].isin(p["ID_PREDIO"])]
    t = p.merge(e, on="ID_PREDIO", how="left", indicator=True)
    t["_merge"] = t["_merge"].astype(str)
    t.loc[t["AVALUO_LIQ"].isna(), "_merge"] = "right_only"

    # Perfil del predio (las marcas del aprobador 2025).
    banderas = ["PARQUEADERO", "MODELO", "ESPECIAL", "RESIDENCIAL", "USA_ESTRATO"]
    if perfil is not None:
        t = t.merge(perfil, on="ID_PREDIO", how="left")
    for c in banderas:
        t[c] = t[c].fillna(False).astype(bool) if c in t.columns else False
    npn = t["NUMERO_PREDIAL_NACIONAL"].astype(str).str.strip()
    t["CONDICION"] = npn.str[21:22]
    # Mejora: condicion 2, o condicion 5 cuyo numero no termina en 1.
    t["MEJORA"] = t["CONDICION"].eq("2") | (t["CONDICION"].eq("5") & npn.str[-1:].ne("1"))
    t["TIPO_PREDIO"] = _tipo_predio(t)
    estrato = t["ESTRPRED"] if "ESTRPRED" in t.columns else pd.Series(np.nan, index=t.index)
    t["REQUIERE_ESTRATO"] = np.where(t["USA_ESTRATO"] & estrato.eq(0), "SI", "NO")
    base = pd.to_numeric(t["AVALPRED_BASE"], errors="coerce")
    t["VAR_AVALUO"] = (num(t["AVALUO_LIQ"]) / base.where(base > 0) - 1).where(t["AVALUO_LIQ"].notna())
    t["RANGO_VARIACION"] = np.where(t["AVALUO_LIQ"].isna(), "SIN LIQUIDAR", _rango_variacion(t["VAR_AVALUO"]))

    # Validaciones: construcciones sin liquidar y reglas del terreno.
    sin_valor = sum(t[c].fillna(0) for c in SIN_VALOR) > 0
    reglas = validaciones(t)
    falla = sin_valor & t["_merge"].eq("both")
    v = pd.Series("", index=t.index)
    for mask, texto in [(falla, "no se liquidaron todas las construcciones")] + reglas:
        v = v.where(~mask, v + np.where(v.eq(""), "", "; ") + texto)
        falla = falla | mask
    t["VALIDACIONES"] = v

    t["DIFERENCIA"] = (num(t["AVALUO_LIQ"]) - num(t["AVALPRED_SISTEMAS"])).where(t["_merge"].eq("both"))
    cuadra = t["_merge"].eq("both") & (t["DIFERENCIA"].abs() < TOLERANCIA)

    motivos = []
    for comp, sis in (("TERRENO", "VTER"), ("CONSTRUCCIONES", "VCONST"), ("ANEXOS", "VANEXO")):
        if f"{sis}_SISTEMAS" in t.columns:
            t[f"DIF_{comp}"] = (num(t[f"{comp}_LIQ"]) - num(t[f"{sis}_SISTEMAS"])).where(t["_merge"].eq("both"))
            motivos.append((t[f"DIF_{comp}"].abs() >= TOLERANCIA, f"difiere {comp.lower()}"))
    # Como el aprobador 2025: tambien tienen que cuadrar el terreno y la
    # construccion (convencionales + anexos juntos: VCONST + VANEXO), no solo
    # el total, para que una diferencia no tape a otra.
    if "DIF_TERRENO" in t.columns:
        cuadra &= t["DIF_TERRENO"].abs() < TOLERANCIA
    if {"VCONST_SISTEMAS", "VANEXO_SISTEMAS"} <= set(t.columns):
        t["DIF_CONST_Y_ANEXOS"] = ((num(t["CONSTRUCCIONES_LIQ"]) + num(t["ANEXOS_LIQ"]))
                                   - (num(t["VCONST_SISTEMAS"]) + num(t["VANEXO_SISTEMAS"]))
                                   ).where(t["_merge"].eq("both"))
        cuadra &= t["DIF_CONST_Y_ANEXOS"].abs() < TOLERANCIA
    t["ESTADO"] = np.where(cuadra & ~(falla & VALIDACIONES_BLOQUEAN), "APROBADO", "NO APROBADO")
    motivos += [(t["SIN_VALOR_MODELO"].fillna(0) > 0, "construcciones por modelo en $0"),
                (t["SIN_VALOR_ESPECIAL"].fillna(0) > 0, "especiales en $0"),
                (t["SIN_VALOR_SIN_TABLA"].fillna(0) > 0, "construcciones sin tabla"),
                (t["SIN_VALOR_ANEXO"].fillna(0) > 0, "anexos sin valor en la T10"),
                (t["SIN_VALOR_TABLA"].fillna(0) > 0, "construcciones con tabla sin valor")]
    motivos += reglas

    # Los motivos se pegan en bloque (no fila por fila: son cientos de miles).
    m = pd.Series("", index=t.index)
    for mask, texto in motivos:
        m = m.where(~mask, m + np.where(m.eq(""), "", "; ") + texto)
    m = m.where(m.ne(""), "diferencia sin componente identificado")
    t["MOTIVO"] = np.select(
        [t["_merge"].eq("left_only"), t["_merge"].eq("right_only"), t["ESTADO"].eq("APROBADO")],
        ["no esta en el export de Sistemas", "no se liquido: excluido por inconsistencias (pre-inconsistencias)", ""],
        default=m)
    t["COMUNA"] = t["COMUNA"].fillna("")
    for c in banderas + ["MEJORA"]:
        t[c] = np.where(t[c], "SI", "NO")
    t = t.drop(columns="_merge")
    return t[[c for c in COLUMNAS if c in t.columns]]


# ---------------------------------------------------------------------------
# Detalle por construccion (de los no aprobados)
# ---------------------------------------------------------------------------
def _con_orden(df: pd.DataFrame, claves: list, orden: list) -> pd.DataFrame:
    """Agrega N_REPETIDO: 1, 2... cuando la llave se repite en el predio (hay
    ID_CONSTRUCCION y CONSANEX repetidos), para cruzar uno a uno."""
    df = df.sort_values(claves + orden, kind="mergesort")
    df["N_REPETIDO"] = df.groupby(claves).cumcount() + 1
    return df


def comparar_construcciones(d: pd.DataFrame, archivos: dict, ids) -> pd.DataFrame:
    """Cada construccion y anexo de los predios `ids`: el valor catastral que
    liquidamos contra el de Sistemas. Convencionales por ID_CONSTRUCCION;
    anexos (no traen ID) por CONSANEX."""
    ids = set(ids)
    d = d[d["ID_PREDIO"].isin(ids)].copy()
    d["ID_CONSTRUCCION"] = (pd.to_numeric(d.get("ID_CONSTRUCCION"), errors="coerce")
                            .astype("Int64").astype(str).replace("<NA>", "").fillna(""))
    d["CONSANEX"] = pd.to_numeric(d.get("CONSANEX"), errors="coerce").astype("Int64").astype(str) \
        .replace("<NA>", "").fillna("")
    de_conv = d["ID_CONSTRUCCION"].ne("")
    partes = []

    def cruzar(nuestra, sis, clave, tipo):
        sis = sis[sis["ID_PREDIO"].isin(ids)].copy()
        sis[clave] = pd.to_numeric(sis[clave], errors="coerce").astype("Int64").astype(str)
        sis["VALOR_SISTEMAS"] = _numero(sis.pop("VALOR"))
        nuestra = _con_orden(nuestra, ["ID_PREDIO", clave], ["AREA_CONST"])
        sis = _con_orden(sis, ["ID_PREDIO", clave], ["VALOR_SISTEMAS"])
        x = nuestra.merge(sis, on=["ID_PREDIO", clave, "N_REPETIDO"], how="outer", indicator=True)
        x["TIPO"] = tipo
        x["CRUCE"] = x["_merge"].astype(str).map({"both": "EN LOS DOS", "left_only": "SOLO LIQUIDACION",
                                                  "right_only": "SOLO SISTEMAS"})
        partes.append(x.drop(columns="_merge"))

    if archivos.get("construccion") is not None:
        s = _leer(archivos["construccion"], ["ID_PREDIO", "ID_CONSTRUCCION", "CONSCONS", "VALORCONS"])
        s["ID_PREDIO"] = s["ID_PREDIO"].astype(str).str.strip()
        cruzar(d[de_conv], s.rename(columns={"VALORCONS": "VALOR", "CONSCONS": "CONCONS_SISTEMAS"}),
               "ID_CONSTRUCCION", "CONVENCIONAL")
    if archivos.get("anexo") is not None:
        s = _leer(archivos["anexo"], ["ID_PREDIO", "CONSANEX", "DESTANEX", "VALOANEX"])
        s["ID_PREDIO"] = s["ID_PREDIO"].astype(str).str.strip()
        cruzar(d[~de_conv], s.rename(columns={"VALOANEX": "VALOR", "DESTANEX": "DESTANEX_SISTEMAS"}),
               "CONSANEX", "ANEXO")
    if not partes:
        return pd.DataFrame()
    x = pd.concat(partes, ignore_index=True)
    x["DIFERENCIA"] = (num(x["VALOR_CAT_LIQ"]) - num(x["VALOR_SISTEMAS"])).where(x["CRUCE"].eq("EN LOS DOS"))
    x["IGUAL"] = np.where(x["DIFERENCIA"].abs() < TOLERANCIA, "SI", "NO")
    cols = ["ID_PREDIO", "TIPO", "CRUCE", "IGUAL", "CONSTRUCCION_ID", "ID_CONSTRUCCION", "CONSANEX",
            "USO_LADM", "TABLA_ORIGEN", "AREA_CONST", "VM2", "VALOR_CAT_LIQ", "VALOR_SISTEMAS",
            "DIFERENCIA"]
    return x[[c for c in cols if c in x.columns]].sort_values(["ID_PREDIO", "TIPO", "CONSTRUCCION_ID"],
                                                              ignore_index=True)


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
LIMITE_EXCEL = 1_048_575


def _excel(ruta, hojas: dict) -> None:
    """Hojas con encabezado azul, pesos con $ y filtros. Se escribe fila a fila
    (constant_memory) para que no se coma la memoria con cientos de miles."""
    import xlsxwriter
    libro = xlsxwriter.Workbook(str(ruta), {"constant_memory": True, "strings_to_numbers": False,
                                            "strings_to_urls": False})
    f_head = libro.add_format({"bold": True, "font_color": "white", "bg_color": "#1F4E78",
                               "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1})
    f_peso = libro.add_format({"num_format": '"$"#,##0', "font_size": 10})
    f_ent = libro.add_format({"num_format": "#,##0", "font_size": 10})
    f_pct = libro.add_format({"num_format": "0.0%", "font_size": 10})
    f_txt = libro.add_format({"font_size": 10})
    for nombre, df in hojas.items():
        h = libro.add_worksheet(nombre)
        if len(df) > LIMITE_EXCEL:
            print(f"   (la hoja {nombre} tiene {len(df):,} filas: van las primeras {LIMITE_EXCEL:,}; "
                  "el total esta en el parquet)")
            df = df.head(LIMITE_EXCEL)
        fmts = []
        for j, c in enumerate(df.columns):
            es_num = pd.api.types.is_numeric_dtype(df[c])
            fmts.append(f_peso if c in PESOS else f_pct if c.startswith("VAR_")
                        else (f_ent if es_num else f_txt))
            h.set_column(j, j, 18 if c in PESOS else max(10, min(40, len(str(c)) + 2)))
            h.write(0, j, c, f_head)
        h.set_row(0, 32)
        h.freeze_panes(1, 1)
        if len(df):
            h.autofilter(0, 0, len(df), len(df.columns) - 1)
        valores = df.astype(object).where(df.notna(), None).to_numpy()
        for i, fila in enumerate(valores, start=1):
            for j, v in enumerate(fila):
                if v is None or v == "":
                    continue
                h.write(i, j, v, fmts[j])
    libro.close()


def escribir_reporte(t: pd.DataFrame, ruta_export, carpeta_salida, comp: pd.DataFrame = None,
                     etiqueta: str = "", vigencia: str = "") -> Path:
    """RESUMEN a la raiz de la carpeta; APROBADOS/ y NO_APROBADOS/ aparte."""
    carpeta = Path(carpeta_salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    etiqueta = etiqueta or datetime.now().strftime("%Y%m%d")
    est = t["ESTADO"].value_counts()
    resumen = pd.DataFrame({
        "DATO": ["Tanda de Sistemas", "Vigencia del export (VIGEPRED)", "Predios liquidados",
                 "Predios en el export de Sistemas (de las comunas liquidadas)",
                 "APROBADOS", "NO APROBADOS", "Tolerancia (pesos)"],
        "VALOR": [Path(ruta_export).name, vigencia, int(t["AVALUO_LIQ"].notna().sum()),
                  int(t["AVALPRED_SISTEMAS"].notna().sum()), int(est.get("APROBADO", 0)),
                  int(est.get("NO APROBADO", 0)), TOLERANCIA]})
    no = t[t["ESTADO"] == "NO APROBADO"]
    si = t[t["ESTADO"] == "APROBADO"]
    por_motivo = no["MOTIVO"].value_counts().rename_axis("MOTIVO").reset_index(name="PREDIOS")
    por_comuna = t.groupby(["COMUNA", "ESTADO"]).size().unstack(fill_value=0).reset_index()
    por_caso = t.groupby(["CASO", "ESTADO"]).size().unstack(fill_value=0).reset_index()
    hojas = {"RESUMEN": resumen, "POR_MOTIVO": por_motivo, "POR_COMUNA": por_comuna,
             "POR_CASO": por_caso}
    if "TIPO_PREDIO" in t.columns:
        hojas["POR_TIPO_PREDIO"] = t.groupby(["TIPO_PREDIO", "ESTADO"]).size().unstack(fill_value=0).reset_index()
    if "VALIDACIONES" in t.columns:
        val = t["VALIDACIONES"].str.split("; ").explode()
        val = val[val.ne("")]
        hojas["POR_VALIDACION"] = (val.value_counts().rename_axis("VALIDACION").reset_index(name="PREDIOS")
                                   if len(val) else pd.DataFrame({"VALIDACION": [], "PREDIOS": []}))
    if "RANGO_VARIACION" in t.columns:
        orden = ["MENOR QUE 0%", "ENTRE 0% Y 100%", "ENTRE 100% Y 300%", "MAYOR QUE 300%",
                 "SIN AVALUO ANTERIOR", "SIN LIQUIDAR"]
        r = t.groupby(["RANGO_VARIACION", "ESTADO"]).size().unstack(fill_value=0)
        hojas["POR_RANGO_VARIACION"] = r.reindex([o for o in orden if o in r.index]).reset_index()
    if "REQUIERE_ESTRATO" in t.columns:
        hojas["REQUIERE_ESTRATO"] = (t[t["REQUIERE_ESTRATO"].eq("SI")].groupby("COMUNA").size()
                                     .rename("PREDIOS").reset_index())

    ruta_res = carpeta / f"RESUMEN_APROBACION_{etiqueta}.xlsx"
    _excel(ruta_res, hojas)
    (carpeta / "APROBADOS").mkdir(parents=True, exist_ok=True)
    (carpeta / "NO_APROBADOS").mkdir(parents=True, exist_ok=True)
    _excel(carpeta / "APROBADOS" / f"APROBADOS_{etiqueta}.xlsx", {"APROBADOS": si})
    hojas_no = {"PREDIOS": no}
    if comp is not None and len(comp):
        hojas_no["CONSTRUCCIONES"] = comp
    _excel(carpeta / "NO_APROBADOS" / f"NO_APROBADOS_{etiqueta}.xlsx", hojas_no)
    print(f"APROBADOS: {int(est.get('APROBADO', 0)):,} | NO APROBADOS: {int(est.get('NO APROBADO', 0)):,}")
    print(f"Escrito: {carpeta}")
    return ruta_res


def aprobar_y_escribir(ruta_liquidacion, ruta_export, terreno: pd.DataFrame, carpeta_salida,
                       ruta_predio=None, comunas=None, ruta_base=None, etiqueta="") -> pd.DataFrame:
    """Avaluo por predio -> aprobacion contra la tanda -> detalle por
    construccion de los no aprobados -> archivos."""
    import avaluo_liquidacion as av
    carpeta = Path(carpeta_salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    print("\n" + "=" * 66)
    print("=== APROBACION DE LA LIQUIDACION contra Sistemas (|dif| < $1.000) ===")
    print("=" * 66)
    u = av.universo(ruta_predio, comunas) if ruta_predio else None
    ids_base = (set(pd.read_parquet(ruta_base, columns=["ID_PREDIO"])["ID_PREDIO"].astype(str).str.strip())
                if ruta_base and Path(ruta_base).exists() else set())
    d = av.construcciones(ruta_liquidacion)
    p = av.avaluo_predios(ruta_liquidacion, terreno, u, ids_base, d=d)
    if u is None and comunas:
        p = p[p["COMUNA"].astype(str).str.zfill(2).isin(comunas)]
    print(f"Avaluo liquidado: {len(p):,} predios")
    e = leer_export(ruta_export)
    vigencia = e.attrs.get("vigencia", "")
    print(f"Export de Sistemas: {len(e):,} predios ({Path(ruta_export).name}; VIGEPRED {vigencia or '?'})")
    if vigencia and not vigencia.endswith(("27", "2027")):
        print(f"   ⚠️ El export trae VIGEPRED {vigencia}: no parece la liquidacion 2027 de Sistemas.")
    t = aprobar(p, e, perfil_predios(d))
    t.to_parquet(carpeta / "AVALUO_PREDIOS_VIG_2027.parquet", index=False)
    av.escribir_txt(t, carpeta / "AVALUO_PREDIOS_VIG_2027.txt")

    no = t.loc[t["ESTADO"].eq("NO APROBADO") & t["AVALUO_LIQ"].notna(), "ID_PREDIO"]
    comp = comparar_construcciones(d, archivos_tanda(ruta_export), no)
    if len(comp):
        comp.to_parquet(carpeta / "CONSTRUCCIONES_NO_APROBADOS.parquet", index=False)
        print(f"Detalle por construccion de los no aprobados: {len(comp):,} filas "
              f"({int((comp['IGUAL'] == 'NO').sum()):,} con diferencia o sin pareja)")
    escribir_reporte(t, ruta_export, carpeta, comp, etiqueta, vigencia)
    return t


# ---------------------------------------------------------------------------
# Corrida: la tanda mas reciente (main.py) o la que se pida
# ---------------------------------------------------------------------------
def _predio_mas_reciente():
    """El export_predio_zhf mas reciente de input/export_liq (el mismo criterio
    de tabla_construccion: nombre descendente)."""
    carpeta = RAIZ / "input" / "export_liq"
    c = sorted((f for f in carpeta.glob("*") if re.search(r"export_predio_zhf", f.name, re.I)
                and f.suffix.lower() in (".parquet", ".txt", ".csv")),
               key=lambda f: f.name, reverse=True)
    return c[0] if c else None


def aprobar_tanda(tanda=None, comunas=None, salida=None):
    """Aprueba la liquidacion de output/versiones contra una tanda (por
    defecto la mas reciente). Devuelve la tabla por predio, o None si no hay
    tanda."""
    from comparacion_vigencia import CONFIG
    from avaluo_liquidacion import terreno_zhg
    if tanda is None:
        todas = tandas()
        if not todas:
            print(f"   (no hay tandas con fecha en {carpeta_tandas()}: no se aprueba nada)")
            return None
        tanda = todas[-1]
    tanda = Path(tanda)
    f = fecha_tanda(tanda)
    etiqueta = f.strftime("%Y%m%d") if f else datetime.now().strftime("%Y%m%d")
    ruta_liq = CONFIG["parquet_liquidacion"]
    if not os.path.exists(ruta_liq):
        raise FileNotFoundError(f"No hay liquidacion en {ruta_liq}: corra primero python src/main.py")
    if comunas is None:
        com = pd.read_parquet(ruta_liq, columns=["COMUNA"])["COMUNA"]
        comunas = sorted(com.astype(str).str.strip().str.zfill(2).unique())
    predio = _predio_mas_reciente()
    print(f"Tanda: {tanda.name} ({etiqueta}) | comunas: {', '.join(comunas)}")
    print(f"Universo de predios: {predio.name if predio else '(sin export_predio_zhf: solo los que tienen construcciones)'}")
    carpeta = Path(salida) if salida else CARPETA_SALIDA / etiqueta
    return aprobar_y_escribir(ruta_liq, tanda, terreno_zhg(), carpeta,
                              ruta_predio=str(predio) if predio else None, comunas=comunas,
                              ruta_base=str(RAIZ / "output" / "todas_las_construcciones.parquet"),
                              etiqueta=etiqueta)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Aprueba la liquidacion contra una tanda de Sistemas "
                                             f"(|diferencia| < ${TOLERANCIA:,}).")
    ap.add_argument("--tanda", help="Carpeta de la tanda (por defecto la mas reciente de "
                                    "input/export_aprobación) o el archivo de predios")
    ap.add_argument("--comunas", help="Comunas a juzgar, separadas por coma (por defecto las "
                                      "que trae la ultima liquidacion)")
    ap.add_argument("--salida", help="Carpeta de salida (por defecto "
                                     "output/results/APROBACION_LIQUIDACION/<fecha de la tanda>)")
    a = ap.parse_args(argv)
    comunas = [c.strip().zfill(2) for c in a.comunas.split(",") if c.strip()] if a.comunas else None
    if a.tanda and not os.path.exists(a.tanda):
        sys.exit(f"No existe la tanda: {a.tanda}")
    aprobar_tanda(a.tanda, comunas, a.salida)


if __name__ == "__main__":
    main()
