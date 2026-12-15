"""
Escribe PRELIQUIDACION_<version>_<fecha>.xlsx, como el PRELIQUIDACION del año
pasado (PRELIQUIDACION_20260115): una hoja Predios (una fila por predio, con el avaluo 2027 y sus
componentes contra la base, catastral y comercial) y una hoja Construcciones (una fila por
construccion, la misma de LIQUIDACION_COMPLETA sin los totales del predio).

PREDIOS sale de avaluo_liquidacion.avaluo_predios, la misma regla de la
aprobacion: terreno de la ZHG (o el VTER si alguna porcion no tiene ZHG), lo
que lleva cada metodo (INTEGRAL y TABLA SIN TERRENO sin terreno; SOLO ANEXOS
sin construcciones...), catastral = comercial x 0,7 a miles. Entran todos los
predios del export_predio_zhf en las comunas liquidadas: tambien los lotes
(SOLO TERRENO) y los que la corrida descarto (sin avaluo).

Lleva identificadores: NO sale del equipo ni va al repositorio.

Uso:  python src/exportar_preliquidacion.py [--rural]
"""
import os
import time
from datetime import datetime

import numpy as np
import pandas as pd

import avaluo_liquidacion as av
import exportar_liquidacion as el
import reglas_rurales
from comparacion_vigencia import CONFIG, crear_rango_variacion, factor_comercial, grupo_comunas

TXT, MON, PCT, ENT, AREA, DEC = el.TXT, el.MON, el.PCT, el.ENT, el.AREA, el.DEC
G_ID, G_UB, G_PR, G_SU = "IDENTIFICACIÓN", "UBICACIÓN", "DATOS DEL PREDIO", "SUELO (ZHG)"
G_LQ, G_MA = "LIQUIDACIÓN", "MARCAS (1 si alguna construcción la tiene)"
G_BA, G_CA, G_CO = "AVALÚO CATASTRAL 2026 (BASE)", "AVALÚO CATASTRAL 2027", "AVALÚO COMERCIAL 2027"
G_BC = "AVALÚO COMERCIAL 2026 (BASE / FACTOR COMERCIAL)"
G_VA = "VARIACIÓN 2027 vs 2026"

COLUMNAS_PREDIO = [
    (G_ID, "ID_PREDIO", TXT, "Identificador del predio"),
    (G_ID, "NUMERO_PREDIAL_NACIONAL", TXT, "Numero predial nacional"),
    (G_UB, "ZONA", TXT, "URBANO (comunas 1 a 22) o RURAL (51 a 65)"),
    (G_UB, "COMUNA", TXT, "Comuna o corregimiento"),
    (G_UB, "CORREGIMIENTO", TXT, "Solo rural: nombre del corregimiento"),
    (G_UB, "GRUPO_COMUNAS", TXT, "Grupo de comunas de las tablas"),
    (G_UB, "DIREPRED", TXT, "Direccion del predio"),
    (G_UB, "CMINPRED", TXT, "Complemento de la direccion (conjunto, edificio, centro comercial)"),
    (G_PR, "CONDICION", TXT, "Posicion 22 del numero predial: 0 no PH, 5 mejora, 8 condominio, 9 PH"),
    (G_PR, "ESTRPRED", ENT, "Estrato del predio"),
    (G_PR, "TIPOPRED", TXT, "Tipo de predio segun el export"),
    (G_PR, "TIPOUSO", TXT, "Tipo de uso del predio segun el export"),
    (G_PR, "ZHF", TXT, "Zona homogenea fisica del predio"),
    (G_PR, "TIPOLOGIA_ZHF", TXT, "Ultimos 3 digitos de la ZHF (urbano)"),
    (G_PR, "AREAPRED", AREA, "Area del terreno del predio (m2)"),
    (G_PR, "ARECPRED", AREA, "Area construida del predio (m2)"),
    (G_PR, "ACONANEX", AREA, "Area de anexos del predio (m2)"),
    (G_PR, "TERRENO_ID", TXT, "Lote de terreno: primeros 21 digitos del numero predial"),
    (G_PR, "AREA_LOTE_PH", AREA, "Suma del AREAPRED de los predios del mismo lote (PH: area del lote)"),
    (G_PR, "NO_UNIDADES_PH", ENT, "Predios en el mismo lote (unidades del PH)"),
    (G_PR, "CAT_USO", TXT, "Categoria de uso de la construccion de mayor valor"),
    (G_SU, "ZHG_2027", TXT, "ZHG nueva del predio (la de mayor porcentaje)"),
    (G_SU, "VM2_SUELO_2027", MON, "Valor comercial del m2 de suelo 2027 ponderado por las porciones"),
    (G_SU, "VM2_SUELO_2025", MON, "Valor del m2 de suelo de la ZHG de la actualizacion 2025"),
    (G_SU, "VM2_SUELO_2024", MON, "Valor del m2 de suelo de la ZHG de la actualizacion 2024"),
    (G_SU, "ZHF_2024", TXT, "ZHF del predio en 2024"),
    (G_SU, "ZHF_2025", TXT, "ZHF del predio en 2025"),
    (G_SU, "ZHF_2026", TXT, "ZHF del predio en 2026"),
    (G_SU, "PROTEGIDO_2024", TXT, "V si tenia suelo protegido en 2024, F si no"),
    (G_SU, "PROTEGIDO_2025", TXT, "V si tenia suelo protegido en 2025, F si no"),
    (G_SU, "PROTEGIDO_2026", TXT, "V si tenia suelo protegido en 2026, F si no"),
    (G_LQ, "CASO", TXT, "CON CONSTRUCCIONES, SOLO TERRENO (lote) o EXCLUIDO POR INCONSISTENCIAS (sin avaluo)"),
    (G_LQ, "METODO_LIQUIDACION", TXT, "Metodo del predio: TABLA + TERRENO, TABLA SIN TERRENO, INTEGRAL, MIXTO, SOLO ANEXOS, SOLO TERRENO"),
    (G_LQ, "REGLA_AVALUO", TXT, "Regla con la que se suma el avaluo (que componentes lleva)"),
    (G_LQ, "ORIGEN_TERRENO", TXT, "ZHG, ESPECIAL, BASE (alguna porcion sin ZHG: VTER) o SIN TERRENO (por el metodo)"),
    (G_LQ, "TABLA_ORIGEN", TXT, "Tabla de la construccion de mayor valor del predio"),
    (G_LQ, "N_CONSTRUCCIONES", ENT, "Construcciones y anexos del predio en la liquidacion"),
    (G_LQ, "N_EN_CERO", ENT, "De esas, cuantas quedaron en $ 0"),
    (G_LQ, "PREDIO_COMPLETO", ENT, "1 si todas sus construcciones tomaron valor"),
    (G_MA, "PREDIO_ESPECIAL", ENT, "Alguna construccion marcada ESPECIAL en la base"),
    (G_MA, "INTEGRAL_ESPECIAL", ENT, "Integral especial 2026"),
    (G_MA, "INFORMALIDAD", ENT, "Informalidad"),
    (G_MA, "CAMBIO_FISICO", ENT, "Cambio fisico"),
    (G_MA, "CAMBIO_RECONOCIMIENTO", ENT, "Reconocimiento le corrigio uso, puntaje, area, pisos o año"),
    (G_MA, "CAMBIO_TIPOLOGIA_ZHF", ENT, "La tipologia de la ZHF cambio frente a la anterior"),
    (G_MA, "INCONSISTENCIA_2023", ENT, "Solo rural: marca BAJA_A_MAYOR_PUNTAJE"),
    (G_MA, "DETALLE_INCONSISTENCIA_2023", TXT,
     "Solo rural: metodo 2023 frente a metodo 2027 (METODO_2023 y METODO_2027 del Excel de marcas): "
     "era modelo y sigue modelo, era modelo y ahora tabla, era tabla y sigue tabla... En el predio, "
     "los casos de sus construcciones marcadas (si ninguna, los de todas), separados por ' / '"),
    (G_BA, "VTER", MON, "Terreno en la base hoy"),
    (G_BA, "VCONST", MON, "Construcciones en la base hoy"),
    (G_BA, "VANEXO", MON, "Anexos en la base hoy"),
    (G_BA, "AVALPRED", MON, "Avaluo en la base hoy"),
    (G_CA, "TERRENO_LIQ", MON, "Terreno catastral 2027 (comercial x 0,7, a miles)"),
    (G_CA, "CONSTRUCCIONES_LIQ", MON, "Construcciones catastral 2027"),
    (G_CA, "ANEXOS_LIQ", MON, "Anexos catastral 2027"),
    (G_CA, "AVALUO_LIQ", MON, "Avaluo catastral 2027: terreno + construcciones + anexos"),
    (G_BC, "F_COMERCIAL", DEC, "Factor comercial de la construccion: 0,7 en comunas actualizadas 2024-2025, 0,6 en las demas y en lo rural"),
    (G_BC, "VTER_COM_BASE", MON, "Terreno comercial 2026: VTER / 0,7 (el terreno no distingue comuna)"),
    (G_BC, "VCONST_COM_BASE", MON, "Construcciones comercial 2026: VCONST / F_COMERCIAL"),
    (G_BC, "VANEXO_COM_BASE", MON, "Anexos comercial 2026: VANEXO / F_COMERCIAL"),
    (G_BC, "VALOR_CONST_COM_BASE", MON, "Construcciones + anexos comercial 2026"),
    (G_BC, "AVALUO_COM_BASE", MON, "Avaluo comercial 2026: VTER_COM_BASE + VALOR_CONST_COM_BASE"),
    (G_BC, "VM2_TERR_COM_BASE", MON, "Valor comercial del m2 de terreno 2026: VTER_COM_BASE / AREAPRED"),
    (G_CO, "TERRENO_COM_LIQ", MON, "Terreno comercial 2027"),
    (G_CO, "CONSTRUCCIONES_COM_LIQ", MON, "Construcciones comercial 2027"),
    (G_CO, "ANEXOS_COM_LIQ", MON, "Anexos comercial 2027"),
    (G_CO, "VALOR_CONST_COM_LIQ", MON, "Construcciones + anexos comercial 2027"),
    (G_CO, "AVALUO_COM_LIQ", MON, "Avaluo comercial 2027"),
    (G_CO, "VM2_TERR_COM_LIQ", MON, "Valor comercial del m2 de terreno 2027: TERRENO_COM_LIQ / AREAPRED"),
    (G_VA, "DIF_AVALUO", MON, "Avaluo catastral 2027 - avaluo en la base"),
    (G_VA, "VAR_ABSOLUTA", MON, "Avaluo comercial 2027 - avaluo comercial 2026"),
    (G_VA, "VAR_TERRENO", PCT, "Variacion del terreno (si la base tiene terreno)"),
    (G_VA, "VAR_CONSTRUCCIONES", PCT, "Variacion de las construcciones (predio completo y base > 0)"),
    (G_VA, "VAR_ANEXOS", PCT, "Variacion de los anexos (predio completo y base > 0)"),
    (G_VA, "VAR_CONST_TOTAL", PCT, "Variacion de construcciones + anexos (predio completo y base > 0)"),
    (G_VA, "VAR_AVALUO", PCT, "Variacion del avaluo (predio completo y base > 0)"),
    (G_VA, "RANGO_TERR", TXT, "Rango de la variacion del terreno"),
    (G_VA, "RANGO_CONST", TXT, "Rango de la variacion de las construcciones"),
    (G_VA, "RANGO_ANEXO", TXT, "Rango de la variacion de los anexos"),
    (G_VA, "RANGO_CONST_TOTAL", TXT, "Rango de la variacion de construcciones + anexos"),
    (G_VA, "RANGO_AVALUO", TXT, "Rango de la variacion del avaluo"),
    (G_VA, "BAJO_TERR", ENT, "1 si el terreno baja"),
    (G_VA, "BAJO_CONST", ENT, "1 si las construcciones bajan"),
    (G_VA, "BAJO_ANEXO", ENT, "1 si los anexos bajan"),
    (G_VA, "BAJO_CONST_TOTAL", ENT, "1 si construcciones + anexos bajan"),
    (G_VA, "BAJO_AVALUO", ENT, "1 si el avaluo baja"),
]

MARCAS = {"INTEGRAL_ESPECIAL": "INTEGRAL_ESP_2026", "INFORMALIDAD": "INFORMALIDAD",
          "CAMBIO_FISICO": "CAMBIO_FISICO", "CAMBIO_RECONOCIMIENTO": "CAMBIO_RECONOCIMIENTO"}

# La hoja CONSTRUCCIONES: la de LIQUIDACION_COMPLETA sin el suelo ni los
# totales del predio (estan en PREDIOS), con las marcas de la construccion.
# Lleva las mismas variables del predio que el DETALLE (direccion, tipo, areas,
# suelo ZHG) repetidas en cada construccion.
_EXTRA_PREDIO = {"DIREPRED": [("UBICACIÓN", "CMINPRED", TXT, "Complemento de la direccion")],
                 "AREAPRED": [("DATOS DEL PREDIO", "TIPOPRED", TXT, "Tipo de predio segun el export"),
                              ("DATOS DEL PREDIO", "ARECPRED", AREA, "Area construida del predio (m2)")]}
COLUMNAS_CONS = []
for _c in el.COLUMNAS:
    if _c[0].startswith("TOTAL DEL PREDIO"):
        continue
    COLUMNAS_CONS.append(_c)
    COLUMNAS_CONS += _EXTRA_PREDIO.get(_c[1], [])
_EXTRA_LIQ = [("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "CAT_USO", TXT, "Categoria de uso"),
              ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "INTEGRAL", TXT, "Marca INTEGRAL de la base"),
              ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VM2_MOD", MON, "VM2 comercial del modelo (MODELO)"),
              ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VM2_ESP_2026", MON, "VM2 comercial especial 2026"),
              ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "LIQ_PARQUEADERO", MON, "Valor comercial del cupo (garajes)"),
              ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VALORCONS_COM_VIGENCIA", MON, "Valor comercial 2026 de la construccion: valor en la base / factor comercial (0,7 comunas actualizadas 2024-2025; 0,6 las demas y lo rural)"),
              ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VM2_COM_VIGENCIA", MON, "VM2 comercial 2026: VALORCONS_COM_VIGENCIA / AREA_CONST")]
_i = next(i for i, c in enumerate(COLUMNAS_CONS) if c[1] == "VALORCONS_CAT_VIGENCIA") + 1
COLUMNAS_CONS[_i:_i] = _EXTRA_LIQ
COLUMNAS_CONS += [("MARCAS", "ESPECIAL", ENT, "1 si la construccion esta marcada ESPECIAL en la base")]
COLUMNAS_CONS += [("MARCAS", m, fmt, d) for _, m, fmt, d in COLUMNAS_PREDIO
                  if m in (*MARCAS, "CAMBIO_TIPOLOGIA_ZHF", "INCONSISTENCIA_2023",
                           "DETALLE_INCONSISTENCIA_2023")]


def _var(liq, base, cond=True):
    return ((liq - base) / base).where(cond & (base > 0) & liq.notna())


def construcciones_con_marcas() -> pd.DataFrame:
    """Las filas de LIQUIDACION_COMPLETA con las marcas de cada construccion."""
    import pyarrow.parquet as pq
    import inconsistencia_2023 as inc
    d = el.armar()
    hay = set(pq.read_schema(CONFIG["parquet_liquidacion"]).names)
    cols = (["CONSTRUCCION_ID", "CAMBIO_TIPOLOGIA", "ESPECIAL", "CAT_USO", "INTEGRAL", "VM2_MOD",
             "VM2_ESP_2026", "LIQ_PARQUEADERO"] + list(MARCAS.values()))
    liq = (pd.read_parquet(CONFIG["parquet_liquidacion"], columns=[c for c in cols if c in hay])
             .drop_duplicates("CONSTRUCCION_ID").set_index("CONSTRUCCION_ID"))
    ids = d["CONSTRUCCION_ID"].astype(str)
    for col, origen in MARCAS.items():
        v = pd.to_numeric(liq[origen], errors="coerce").fillna(0).astype(int) if origen in liq else None
        d[col] = ids.map(v).fillna(0).astype(int).to_numpy() if v is not None else 0
    for col in ("CAT_USO", "INTEGRAL"):
        d[col] = (ids.map(liq[col].astype(str).replace({"nan": "", "None": ""})).fillna("").to_numpy()
                  if col in liq else "")
    for col in ("VM2_MOD", "VM2_ESP_2026", "LIQ_PARQUEADERO"):
        d[col] = ids.map(pd.to_numeric(liq[col], errors="coerce")).to_numpy() if col in liq else np.nan
    d["VALORCONS_COM_VIGENCIA"] = d["VALORCONS_CAT_VIGENCIA"] / factor_comercial(d).to_numpy()
    area = pd.to_numeric(d["AREA_CONST"], errors="coerce")
    d["VM2_COM_VIGENCIA"] = (d["VALORCONS_COM_VIGENCIA"] / area).where(area > 0)
    esp = pd.to_numeric(liq["ESPECIAL"], errors="coerce").fillna(0).astype(int) if "ESPECIAL" in liq else None
    d["ESPECIAL"] = ids.map(esp).fillna(0).astype(int).to_numpy() if esp is not None else 0
    if "CAMBIO_TIPOLOGIA" in liq:
        cambio = liq["CAMBIO_TIPOLOGIA"].astype(str).str.strip().str.upper()
        d["CAMBIO_TIPOLOGIA_ZHF"] = ids.map(cambio.isin(["SI", "1", "TRUE"]).astype(int)).fillna(0).astype(int).to_numpy()
    else:
        d["CAMBIO_TIPOLOGIA_ZHF"] = 0
    try:
        marcas = inc.leer_marcas()
        d[inc.COLUMNA] = inc.marcar(d, marcas=marcas).to_numpy()
        d[inc.DETALLE] = inc.detallar(d, marcas=marcas).to_numpy()
        print(f"   Inconsistencia 2023 (rural): {int((d[inc.COLUMNA] == 1).sum()):,} construcciones marcadas")
    except Exception as e:  # noqa: BLE001 -- la marca es opcional, pero se avisa
        print(f"   AVISO: INCONSISTENCIA_2023 y su detalle salen VACIOS: {e}\n"
              f"   Ponga {inc.ARCHIVO} en {inc.CARPETA} y vuelva a correr.")
        d[inc.COLUMNA] = np.nan
        d[inc.DETALLE] = ""
    return d


def predios(cons: pd.DataFrame) -> pd.DataFrame:
    from aprobacion_liquidacion import _predio_mas_reciente
    from exportar_detalle import completar_predio
    ruta_liq = CONFIG["parquet_liquidacion"]
    comunas = sorted(pd.read_parquet(ruta_liq, columns=["COMUNA"])["COMUNA"]
                     .astype(str).str.strip().str.zfill(2).unique())
    ruta_predio = _predio_mas_reciente()
    print(f"   Universo: {ruta_predio.name}")
    u = av.universo(str(ruta_predio), comunas)
    ruta_base = av.RAIZ / "output" / "todas_las_construcciones.parquet"
    ids_base = (set(pd.read_parquet(ruta_base, columns=["ID_PREDIO"])["ID_PREDIO"].astype(str).str.strip())
                if ruta_base.exists() else set())
    p = av.avaluo_predios(ruta_liq, av.terreno_zhg(), u, ids_base)

    # Datos del predio, del mismo export (una fila por predio).
    cols = ["ID_PREDIO", "DIREPRED", "ESTRPRED", "TIPOPRED", "TIPOUSO", "ZHF", "AREAPRED",
            "ARECPRED", "ACONANEX", "VTER", "VCONST", "VANEXO", "AVALPRED", "PORCENTAJE"]
    import pyarrow.parquet as pq
    hay = set(pq.read_schema(ruta_predio).names)
    x = pd.read_parquet(ruta_predio, columns=[c for c in cols if c in hay])
    x["ID_PREDIO"] = x["ID_PREDIO"].astype(str).str.strip()
    if "PORCENTAJE" in x:
        x = x.sort_values("PORCENTAJE", ascending=False)
    x = x.drop_duplicates("ID_PREDIO").drop(columns=["PORCENTAJE"], errors="ignore")
    p = p.merge(x, on="ID_PREDIO", how="left")
    for c in ("VTER", "VCONST", "VANEXO", "AVALPRED", "AREAPRED", "ARECPRED", "ACONANEX", "ESTRPRED"):
        p[c] = pd.to_numeric(p[c].astype(str).str.replace(",", ".", regex=False), errors="coerce")

    p["COMUNA"] = p["COMUNA"].astype(str).str.strip().str.zfill(2)
    rural = pd.to_numeric(p["COMUNA"], errors="coerce") > 22
    p["ZONA"] = np.where(rural, "RURAL", "URBANO")
    p["CORREGIMIENTO"] = reglas_rurales.corregimiento(p["COMUNA"])
    p["GRUPO_COMUNAS"] = grupo_comunas(p)
    p["CONDICION"] = p["NUMERO_PREDIAL_NACIONAL"].astype(str).str[21]
    zhf = p["ZHF"].astype(str).str.replace(r"\.0$", "", regex=True)
    p["ZHF"] = zhf.replace({"nan": "", "None": ""})
    p["TIPOLOGIA_ZHF"] = p["ZHF"].str[-3:].where(~rural & p["ZHF"].ne(""), "")

    # Lo que viene de las construcciones: tabla de la de mayor valor, en cero, marcas.
    c = cons.assign(_V=pd.to_numeric(cons["VALORCONS_COM_LIQ"], errors="coerce").fillna(0))
    g = c.sort_values("_V", ascending=False).groupby("ID_PREDIO", sort=False)
    por = pd.concat([g["TABLA_ORIGEN"].first(), g["CAT_USO"].first(), g["EN_CERO"].sum().rename("N_EN_CERO"),
                     g[[*MARCAS, "CAMBIO_TIPOLOGIA_ZHF"]].max(),
                     g["ESPECIAL"].max().rename("PREDIO_ESPECIAL"),
                     g["INCONSISTENCIA_2023"].max()], axis=1)
    p = p.merge(por, left_on="ID_PREDIO", right_index=True, how="left")
    p["N_EN_CERO"] = p["N_EN_CERO"].fillna(0).astype(int)
    p["PREDIO_COMPLETO"] = (p["N_EN_CERO"] == 0).astype(int)
    for m in (*MARCAS, "CAMBIO_TIPOLOGIA_ZHF", "PREDIO_ESPECIAL"):
        p[m] = p[m].fillna(0).astype(int)
    p["INCONSISTENCIA_2023"] = p["INCONSISTENCIA_2023"].where(rural)
    import inconsistencia_2023 as inc
    casos = inc.detalle_predio(cons)
    p[inc.DETALLE] = p["ID_PREDIO"].astype(str).str.strip().map(casos).fillna("").where(rural, "")

    # Suelo: la misma regla del detalle.
    suelo = completar_predio(p[["ID_PREDIO"]].copy())
    if "CMINPRED" in suelo.columns:
        p["CMINPRED"] = suelo["CMINPRED"].to_numpy()
    for s in ("ZHG_2027", "VM2_SUELO_2027", "VM2_SUELO_2025", "VM2_SUELO_2024", "ZHF_2024",
              "ZHF_2025", "ZHF_2026", "PROTEGIDO_2024", "PROTEGIDO_2025", "PROTEGIDO_2026"):
        p[s] = suelo[s].to_numpy() if s in suelo.columns else ""

    # Lote (PH): el numero predial hasta la posicion 21.
    p["TERRENO_ID"] = p["NUMERO_PREDIAL_NACIONAL"].astype(str).str[:21]
    lote = p.groupby("TERRENO_ID")["AREAPRED"]
    p["AREA_LOTE_PH"] = lote.transform("sum")
    p["NO_UNIDADES_PH"] = lote.transform("size")

    # Comercial 2026, para comparar con el comercial 2027. Como en la
    # comparacion (comparacion_vigencia.factor_comercial): las construcciones y
    # anexos se dividen por 0,7 en las comunas actualizadas 2024-2025 y por
    # 0,6 en las demas y en lo rural; el terreno siempre por 0,7.
    p["F_COMERCIAL"] = factor_comercial(p).to_numpy()
    p["VTER_COM_BASE"] = p["VTER"] / CONFIG["factor_comercial_terreno"]
    p["VCONST_COM_BASE"] = p["VCONST"] / p["F_COMERCIAL"]
    p["VANEXO_COM_BASE"] = p["VANEXO"] / p["F_COMERCIAL"]
    p["VALOR_CONST_COM_BASE"] = p["VCONST_COM_BASE"].fillna(0) + p["VANEXO_COM_BASE"].fillna(0)
    p["AVALUO_COM_BASE"] = (p["VTER_COM_BASE"].fillna(0) + p["VALOR_CONST_COM_BASE"]).where(p["AVALPRED"].notna())
    p["VALOR_CONST_COM_LIQ"] = p["CONSTRUCCIONES_COM_LIQ"] + p["ANEXOS_COM_LIQ"]
    areap = p["AREAPRED"].where(p["AREAPRED"] > 0)
    p["VM2_TERR_COM_BASE"] = p["VTER_COM_BASE"] / areap
    p["VM2_TERR_COM_LIQ"] = p["TERRENO_COM_LIQ"] / areap
    p["VAR_ABSOLUTA"] = p["AVALUO_COM_LIQ"] - p["AVALUO_COM_BASE"]

    # Variaciones (catastral 2027 contra la base).
    completo = p["PREDIO_COMPLETO"].eq(1)
    p["DIF_AVALUO"] = p["AVALUO_LIQ"] - p["AVALPRED"]
    p["VAR_TERRENO"] = _var(p["TERRENO_LIQ"], p["VTER"])
    p["VAR_CONSTRUCCIONES"] = _var(p["CONSTRUCCIONES_LIQ"], p["VCONST"], completo)
    p["VAR_ANEXOS"] = _var(p["ANEXOS_LIQ"], p["VANEXO"], completo)
    p["VAR_CONST_TOTAL"] = _var(p["CONSTRUCCIONES_LIQ"] + p["ANEXOS_LIQ"],
                                p["VCONST"].fillna(0) + p["VANEXO"].fillna(0), completo)
    p["VAR_AVALUO"] = _var(p["AVALUO_LIQ"], p["AVALPRED"], completo)
    base = CONFIG["vigencia_base"]
    for var, rango in (("VAR_TERRENO", "RANGO_TERR"), ("VAR_CONSTRUCCIONES", "RANGO_CONST"),
                       ("VAR_ANEXOS", "RANGO_ANEXO"), ("VAR_CONST_TOTAL", "RANGO_CONST_TOTAL"),
                       ("VAR_AVALUO", "RANGO_AVALUO")):
        p[rango] = (p[var] * 100).round(2).apply(lambda v: crear_rango_variacion(v, base))
    for var, bajo in (("VAR_TERRENO", "BAJO_TERR"), ("VAR_CONSTRUCCIONES", "BAJO_CONST"),
                      ("VAR_ANEXOS", "BAJO_ANEXO"), ("VAR_CONST_TOTAL", "BAJO_CONST_TOTAL"),
                      ("VAR_AVALUO", "BAJO_AVALUO")):
        p[bajo] = (p[var] < 0).astype(int)

    nombres = [c for _, c, _, _ in COLUMNAS_PREDIO]
    for col in nombres:
        if col not in p.columns:
            p[col] = ""
    for _, col, fmt, _ in COLUMNAS_PREDIO:
        if fmt == TXT:
            p[col] = p[col].astype(str).replace({"nan": "", "None": "", "<NA>": ""}).fillna("")
    return p[nombres].sort_values(["ZONA", "COMUNA", "ID_PREDIO"], ascending=[False, True, True],
                                  ignore_index=True)


def resumen(p: pd.DataFrame) -> pd.DataFrame:
    t = p.assign(N=1).groupby(["ZONA", "CASO", "METODO_LIQUIDACION"], dropna=False).agg(
        PREDIOS=("N", "sum"), AVALUO_BASE=("AVALPRED", "sum"), TERRENO_2027=("TERRENO_LIQ", "sum"),
        CONSTRUCCIONES_2027=("CONSTRUCCIONES_LIQ", "sum"), ANEXOS_2027=("ANEXOS_LIQ", "sum"),
        AVALUO_2027=("AVALUO_LIQ", "sum")).reset_index()
    return t.sort_values(["ZONA", "PREDIOS"], ascending=[False, False], ignore_index=True)


def main():
    import argparse
    import xlsxwriter
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--rural", action="store_true", help="solo lo rural, en un archivo aparte")
    a = ap.parse_args()
    t0 = time.time()
    cons = construcciones_con_marcas()
    p = predios(cons)
    sufijo = ""
    if a.rural:
        cons = cons[cons["ZONA"] == "RURAL"].reset_index(drop=True)
        p = p[p["ZONA"] == "RURAL"].reset_index(drop=True)
        sufijo = "_RURAL"
    # Las variables del predio que el detalle trae y la liquidacion no.
    extra = p.set_index("ID_PREDIO")[["CMINPRED", "TIPOPRED", "ARECPRED"]]
    ids = cons["ID_PREDIO"].astype(str)
    for c in extra.columns:
        cons[c] = ids.map(extra[c]).to_numpy()
    cons["CMINPRED"] = cons["CMINPRED"].fillna("").astype(str)
    cons["TIPOPRED"] = cons["TIPOPRED"].fillna("").astype(str)
    cons = cons[[c for _, c, _, _ in COLUMNAS_CONS]]
    salida = os.path.join(el.RAIZ_RESULTS, f"PRELIQUIDACION_{CONFIG['version_tablas']}"
                                           f"{sufijo}_{datetime.now():%Y%m%d}.xlsx")
    print(f"Escribiendo {len(p):,} predios y {len(cons):,} construcciones...")
    libro = xlsxwriter.Workbook(salida, {"constant_memory": True, "strings_to_numbers": False,
                                         "strings_to_urls": False, "use_zip64": True})
    f = el._formatos(libro)

    res = resumen(p)
    h = libro.add_worksheet("RESUMEN")
    fmt_res = [TXT, TXT, TXT, ENT, MON, MON, MON, MON, MON]
    h.set_row(0, 30)
    for j, c in enumerate(res.columns):
        h.set_column(j, j, 26 if j < 3 else 20)
        h.write(0, j, c, f["head"])
    for i, fila in enumerate(res.itertuples(index=False), start=1):
        for j, v in enumerate(fila):
            if not (isinstance(v, float) and np.isnan(v)):
                h.write(i, j, v, f[fmt_res[j]])
    tot = len(res) + 1
    h.write(tot, 0, "TOTAL", f["head"])
    for j in range(3, len(res.columns)):
        h.write(tot, j, res.iloc[:, j].sum(), f[fmt_res[j]])
    h.freeze_panes(1, 0)

    el._hoja_liquidacion(libro, f, cons, COLUMNAS_CONS, "Construcciones")
    el._hoja_liquidacion(libro, f, p, COLUMNAS_PREDIO, "Predios")

    h = libro.add_worksheet("DICCIONARIO")
    for j, c in enumerate(("HOJA", "GRUPO", "COLUMNA", "DESCRIPCION")):
        h.write(0, j, c, f["head"])
    for j, w in enumerate((16, 34, 30, 100)):
        h.set_column(j, j, w)
    i = 1
    for hoja, columnas in (("Construcciones", COLUMNAS_CONS), ("Predios", COLUMNAS_PREDIO)):
        for g, c, _, desc in columnas:
            for j, v in enumerate((hoja, g, c, desc)):
                h.write(i, j, v, f["dic"])
            i += 1
    h.freeze_panes(1, 0)
    libro.close()
    print(f"Listo: {salida}\n   {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
