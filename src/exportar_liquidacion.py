"""
Escribe LIQUIDACION_COMPLETA_<version>_<fecha>.xlsx: TODA la liquidacion de la
ultima corrida, una fila por construccion, sin el filtro de la comparacion.

El DETALLE_LIQUIDADOS deja por fuera lo que no es comparable con 2026 (sobre
todo las construcciones de predios con anexo). Este libro no filtra nada:
trae lo que se liquido, con los datos del predio y de la construccion que
deciden la tabla, su VM2 y su valor 2027, el valor que tiene hoy en la base y
la diferencia. Al final de cada fila van los totales del PREDIO (terreno,
construcciones y avaluo, 2026 y 2027), repetidos en cada una de sus
construcciones, para revisar el predio completo sin sumar a mano. Lo que quedo
en $ 0 va con su motivo, el mismo de post-inconsistencias.

Lleva identificadores (ID de predio, numero predial): NO sale del equipo ni
va al repositorio (output/results/ esta en .gitignore).

Uso:  python src/exportar_liquidacion.py
"""
import os
import time
from datetime import datetime

import numpy as np
import pandas as pd

import reglas_rurales
from comparacion_vigencia import CONFIG, grupo_comunas
import avaluo_liquidacion
from post_inconsistencias import motivo, motivo_cero

# Formato de cada columna en el Excel.
TXT, MON, PCT, ENT, AREA, DEC = "txt", "pesos", "pct", "entero", "area", "decimal"

# (grupo, columna, formato, descripcion). El grupo sale como encabezado
# encima de las columnas; el orden es el del libro.
COLUMNAS = [
    ("IDENTIFICACIÓN", "ID_PREDIO", TXT, "Identificador del predio"),
    ("IDENTIFICACIÓN", "NUMERO_PREDIAL_NACIONAL", TXT, "Numero predial nacional"),
    ("IDENTIFICACIÓN", "CONSTRUCCION_ID", TXT, "Identificador de la construccion en la liquidacion (predio + C/A consecutivo + destino)"),
    ("IDENTIFICACIÓN", "CONCONS", TXT, "Numero de la construccion convencional dentro del predio, segun el export"),
    ("IDENTIFICACIÓN", "CONSANEX", TXT, "Numero del anexo dentro del predio, segun el export"),
    ("IDENTIFICACIÓN", "TIPO_CONSTRUCCION", TXT, "CONVENCIONAL o NO CONVENCIONAL (anexo)"),

    ("UBICACIÓN", "ZONA", TXT, "URBANO (comunas 1 a 22) o RURAL (51 a 65)"),
    ("UBICACIÓN", "COMUNA", TXT, "Comuna o corregimiento"),
    ("UBICACIÓN", "CORREGIMIENTO", TXT, "Solo rural: nombre del corregimiento"),
    ("UBICACIÓN", "GRUPO_COMUNAS", TXT, "Grupo de comunas de las tablas (7C, 10C...)"),
    ("UBICACIÓN", "DIREPRED", TXT, "Direccion del predio"),

    ("DATOS DEL PREDIO", "CONDICION", TXT, "Condicion del predio (posicion 22 del numero predial): 0 no PH, 5 mejora, 8 condominio, 9 PH"),
    ("DATOS DEL PREDIO", "ESTRPRED", ENT, "Estrato del predio"),
    ("DATOS DEL PREDIO", "TIPOUSO", TXT, "Tipo de uso del predio segun el export"),
    ("DATOS DEL PREDIO", "TIPOUSO_AJUSTADO", TXT, "Tipo de uso ajustado segun el uso principal del predio"),
    ("DATOS DEL PREDIO", "ZHF", TXT, "Zona homogenea fisica del predio"),
    ("DATOS DEL PREDIO", "TIPOLOGIA_ZHF", TXT, "Ultimos 3 digitos de la ZHF (urbano)"),
    ("DATOS DEL PREDIO", "CLASIFICACION_SUELO", TXT, "Rural: primer digito de la ZHF"),
    ("DATOS DEL PREDIO", "AREA_MANEJO", TXT, "Rural: digitos 2 y 3 de la ZHF"),
    ("DATOS DEL PREDIO", "AREAPRED", AREA, "Area del terreno del predio (m2)"),

    ("DATOS DE LA CONSTRUCCIÓN", "DESTINOCONS_2026", TXT, "Destino de la construccion convencional tal como viene en el export"),
    ("DATOS DE LA CONSTRUCCIÓN", "DESTANEX_2026", TXT, "Destino del anexo tal como viene en el export"),
    ("DATOS DE LA CONSTRUCCIÓN", "DESTINOCONS", TXT, "Destino de la construccion convencional con el que se liquida (0 si es anexo)"),
    ("DATOS DE LA CONSTRUCCIÓN", "DESTANEX", TXT, "Destino del anexo con el que se liquida (0 si es convencional)"),
    ("DATOS DE LA CONSTRUCCIÓN", "USO_LADM", TXT, "Uso LADM"),
    ("DATOS DE LA CONSTRUCCIÓN", "TIPOANEXO", ENT, "Tipo (calificacion) del anexo: 10, 20, ... 90"),
    ("DATOS DE LA CONSTRUCCIÓN", "TIPO_PARQ", TXT, "Parqueadero Sencillo (<= 50 m2) o Doble"),
    ("DATOS DE LA CONSTRUCCIÓN", "PUNTCONS", ENT, "Puntaje de la construccion"),
    ("DATOS DE LA CONSTRUCCIÓN", "TPISCONS", ENT, "Numero de pisos"),
    ("DATOS DE LA CONSTRUCCIÓN", "ANOCONST", ENT, "Año de construccion"),
    ("DATOS DE LA CONSTRUCCIÓN", "EDAD", ENT, "Edad en años a 2027 (2027 - ANOCONST); vacia si el año no es valido"),
    ("DATOS DE LA CONSTRUCCIÓN", "AREA_CONST", AREA, "Area construida (m2): ACONCONS, o ACONANEX si es anexo"),
    ("DATOS DE LA CONSTRUCCIÓN", "CAMBIO_RECONOCIMIENTO", ENT, "1 si Reconocimiento le corrigio uso, puntaje, area, pisos o año"),

    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "TABLA_ORIGEN", TXT, "Tabla o metodo asignado"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "TABLA_VALOR", TXT, "Columna exacta del Excel de tablas de donde salio el VM2"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "INST_LIQ_RESIDENCIAL", ENT, "1 si es institucional (T5 a T8) liquidada con la tabla residencial (07, 14, 15, 20, 21 y rural, con ZHF residencial)"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "METODO_LIQUIDACION", TXT, "TABLA + TERRENO, TABLA SIN TERRENO, INTEGRAL, MIXTO o SOLO ANEXOS"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VM2_COM_LIQ", MON, "Valor de la tabla 2027, comercial ($/m2, o $/cupo en garajes)"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "FACTOR_AREA", DEC, "Factor de area de garajes y parqueaderos"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VALORCONS_COM_LIQ", MON, "Valor comercial 2027 de la construccion (VM2 x area, o valor del cupo)"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VALORCONS_CAT_LIQ", MON, "Valor catastral 2027 de la construccion (comercial x 0,7)"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VALORCONS_CAT_VIGENCIA", MON, "Valor catastral de la construccion en la base hoy (VALORCONS, o VALOANEX en anexos)"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "DIF_VALORCONS_CAT", MON, "Valor catastral 2027 - valor en la base"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "VAR_VALORCONS_CAT", PCT, "Variacion del valor catastral de la construccion; vacia si quedo en $ 0 o no tiene valor en la base"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "EN_CERO", ENT, "1 si quedo en $ 0"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "MOTIVO_POST", TXT, "Grupo del post: MODELO, ESPECIAL, SIN ZHF o SIN REGLA DE LIQUIDACIÓN"),
    ("LIQUIDACIÓN DE LA CONSTRUCCIÓN", "MOTIVO_CERO", TXT, "Por que quedo en $ 0"),

    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "ZHG_2027", TXT, "ZHG nueva del predio (la de mayor porcentaje), export_predio_ZHG"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "VM2_SUELO_2027", MON, "Valor comercial del m2 de suelo 2027 ponderado por el area de las porciones (export_terreno_ZHG)"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "VM2_SUELO_2025", MON, "Valor del m2 de suelo de la ZHG de la actualizacion 2025"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "VM2_SUELO_2024", MON, "Valor del m2 de suelo de la ZHG de la actualizacion 2024"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "ZHF_2024", TXT, "ZHF del predio en 2024"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "ZHF_2025", TXT, "ZHF del predio en 2025"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "ZHF_2026", TXT, "ZHF del predio en 2026"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "PROTEGIDO_2024", TXT, "V si tenia suelo protegido en 2024, F si no"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "PROTEGIDO_2025", TXT, "V si tenia suelo protegido en 2025, F si no"),
    ("SUELO DEL PREDIO (ZHG, se repite en cada construcción)", "PROTEGIDO_2026", TXT, "V si tenia suelo protegido en 2026, F si no"),

    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_CONSTRUCCIONES", ENT, "Construcciones y anexos del predio en la liquidacion"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_EN_CERO", ENT, "De esas, cuantas quedaron en $ 0"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_COMPLETO", ENT, "1 si todas las construcciones del predio tomaron valor (su avaluo 2027 esta completo)"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_TERRENO_CAT_VIGENCIA", MON, "Terreno catastral en la base hoy (VTER)"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_TERRENO_CAT_LIQ", MON, "Terreno catastral 2027: suma de las porciones de la ZHG (AMETTERR x VALOR_M2_SUELO) x 0,7; si alguna porcion no tiene ZHG, el VTER; 0 si el metodo es INTEGRAL o TABLA SIN TERRENO"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_ORIGEN_TERRENO", TXT, "ZHG (export_terreno_ZHG), BASE (VTER de la base: alguna porcion sin ZHG) o SIN TERRENO (metodo INTEGRAL o TABLA SIN TERRENO)"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_CONSTRUCCIONES_CAT_VIGENCIA", MON, "Construcciones y anexos en la base hoy (VCONST + VANEXO)"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_CONSTRUCCIONES_CAT_LIQ", MON, "Suma del valor catastral 2027 de sus construcciones y anexos"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_AVALUO_CAT_VIGENCIA", MON, "Avaluo del predio en la base hoy (AVALPRED)"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_AVALUO_CAT_LIQ", MON, "Avaluo catastral 2027: terreno 2027 + construcciones 2027"),
    ("TOTAL DEL PREDIO (se repite en cada construcción)", "PREDIO_VAR_AVALUO", PCT, "Variacion del avaluo; solo si el predio esta completo"),
]
NOMBRES = [c for _, c, _, _ in COLUMNAS]

LEER = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "CONSTRUCCION_ID", "CONCONS",
        "CONSANEX", "COMUNA", "DIREPRED", "ZHF", "TIPOLOGIA_ZHF", "ESTRPRED", "CONDICION", "TIPOUSO", "TIPOUSO_AJUSTADO",
        "AREAPRED", "DESTINOCONS_2026", "DESTANEX_2026", "DESTINOCONS", "DESTANEX", "USO_LADM",
        "TIPOANEXO", "TIPO_PARQ", "PUNTCONS", "TPISCONS", "ANOCONST", "AREA_CONST",
        "CAMBIO_RECONOCIMIENTO", "TABLA_ORIGEN", "TABLA_RURAL", "MOTIVO_RURAL",
        "TABLA_VALOR_RESIDENCIAL", "METODO_LIQUIDACION", "VM2", "FACTOR_AREA", "LIQ_PARQUEADERO",
        "VALORCONS", "VALOANEX", "VTER", "VCONST", "VANEXO", "AVALPRED"]


def _codigo(s: pd.Series) -> pd.Series:
    """Un destino como texto de 3 digitos; vacio si no hay."""
    v = pd.to_numeric(s, errors="coerce")
    return v.where(v > 0).astype("Int64").astype(str).str.zfill(3).replace("<NA>", "").fillna("")


def armar() -> pd.DataFrame:
    import pyarrow.parquet as pq
    ruta = CONFIG["parquet_liquidacion"]
    hay = set(pq.ParquetFile(ruta).schema_arrow.names)
    d = pd.read_parquet(ruta, columns=[c for c in LEER if c in hay])
    num = lambda c: pd.to_numeric(d[c], errors="coerce") if c in d.columns \
        else pd.Series(np.nan, index=d.index)

    d["ID_PREDIO"] = d["ID_PREDIO"].astype(str).str.strip()
    d["COMUNA"] = d["COMUNA"].astype(str).str.strip().str.zfill(2)
    rural = pd.to_numeric(d["COMUNA"], errors="coerce") > 22
    d["ZONA"] = np.where(rural, "RURAL", "URBANO")
    d["CORREGIMIENTO"] = reglas_rurales.corregimiento(d["COMUNA"])
    anio = num("ANOCONST")
    d["EDAD"] = (2027 - anio).where(anio.between(1800, 2027))
    d["GRUPO_COMUNAS"] = grupo_comunas(d)
    zhf = d["ZHF"].astype(str)
    d["CLASIFICACION_SUELO"] = reglas_rurales.clasificacion_suelo(zhf).where(rural, "")
    d["AREA_MANEJO"] = reglas_rurales.area_manejo(zhf).where(rural, "")

    anexo = num("DESTANEX").fillna(0) > 0
    d["TIPO_CONSTRUCCION"] = np.where(anexo, "NO CONVENCIONAL", "CONVENCIONAL")
    # Los destinos como texto de 3 digitos (001, 012...), con su nombre de
    # siempre; el que no aplica (convencional en un anexo y al reves) va en 0.
    destino_liq = {c: num(c) for c in ("DESTINOCONS", "DESTANEX")}
    for c in ("DESTINOCONS_2026", "DESTANEX_2026"):
        d[c] = _codigo(num(c))
    for c, v in destino_liq.items():
        d[c] = _codigo(v).replace("", "0")
    for c, es in (("CONCONS", ~anexo), ("CONSANEX", anexo)):
        d[c] = num(c).astype("Int64").astype(str).replace("<NA>", "").where(es, "")

    # La columna exacta del Excel de tablas: la misma regla del detalle
    # (rural: la de la entrega; institucional-residencial: la residencial).
    from comparacion_vigencia import tabla_valor_usada
    d["TABLA_VALOR"] = tabla_valor_usada(d).to_numpy()
    d["INST_LIQ_RESIDENCIAL"] = (d["TABLA_VALOR_RESIDENCIAL"].fillna("").astype(str).ne("").astype(int)
                                 if "TABLA_VALOR_RESIDENCIAL" in d.columns else 0)

    # El valor 2027 con la MISMA regla de la aprobacion contra Sistemas
    # (avaluo_liquidacion.valor_comercial): garajes por cupo con su factor de
    # area (LIQ_PARQUEADERO); todo lo demas VM2 x area.
    from avaluo_liquidacion import valor_comercial
    vm2 = num("VM2").fillna(0)
    com = valor_comercial(d).to_numpy()
    d["VM2_COM_LIQ"] = vm2
    d["VALORCONS_COM_LIQ"] = com
    d["VALORCONS_CAT_LIQ"] = com * CONFIG["factor_catastral"]
    vig = pd.Series(np.where(anexo, num("VALOANEX"), num("VALORCONS")), index=d.index).fillna(0)
    d["VALORCONS_CAT_VIGENCIA"] = vig

    cero = vm2 <= 0
    d["EN_CERO"] = cero.astype(int)
    d["DIF_VALORCONS_CAT"] = (d["VALORCONS_CAT_LIQ"] - vig).where(~cero)
    d["VAR_VALORCONS_CAT"] = (d["DIF_VALORCONS_CAT"] / vig).where(~cero & (vig > 0))
    d["MOTIVO_POST"] = np.where(cero, motivo(d), "")
    d["MOTIVO_CERO"] = np.where(cero, motivo_cero(d), "")

    # Totales del predio, repetidos en cada una de sus construcciones.
    g = d.groupby("ID_PREDIO", sort=False)
    d["PREDIO_CONSTRUCCIONES"] = g["ID_PREDIO"].transform("size")
    d["PREDIO_EN_CERO"] = g["EN_CERO"].transform("sum")
    d["PREDIO_COMPLETO"] = (d["PREDIO_EN_CERO"] == 0).astype(int)
    d["PREDIO_CONSTRUCCIONES_CAT_LIQ"] = g["VALORCONS_CAT_LIQ"].transform("sum")
    vter = num("VTER").fillna(0)
    d["PREDIO_TERRENO_CAT_VIGENCIA"] = vter
    # El terreno 2027 y si el metodo lo lleva: avaluo_liquidacion.
    metodo = d["METODO_LIQUIDACION"] if "METODO_LIQUIDACION" in d.columns else pd.Series("", index=d.index)
    ter = avaluo_liquidacion.terreno_liquidacion(d["ID_PREDIO"], vter, metodo,
                                                 avaluo_liquidacion.terreno_zhg())
    d["PREDIO_ORIGEN_TERRENO"] = ter["ORIGEN_TERRENO"]
    d["PREDIO_TERRENO_CAT_LIQ"] = ter["TERRENO_CAT"]
    # El suelo del predio (ZHG 2027, m2 2024-2027, ZHF y proteccion): la misma
    # regla del detalle (exportar_detalle.completar_predio).
    from exportar_detalle import completar_predio
    suelo = completar_predio(d[["ID_PREDIO"]].copy())
    for c in ("ZHG_2027", "VM2_SUELO_2027", "VM2_SUELO_2025", "VM2_SUELO_2024", "ZHF_2024",
              "ZHF_2025", "ZHF_2026", "PROTEGIDO_2024", "PROTEGIDO_2025", "PROTEGIDO_2026"):
        if c in suelo.columns:
            d[c] = suelo[c].to_numpy()
    d["PREDIO_CONSTRUCCIONES_CAT_VIGENCIA"] = num("VCONST").fillna(0) + num("VANEXO").fillna(0)
    aval = num("AVALPRED")
    d["PREDIO_AVALUO_CAT_VIGENCIA"] = aval
    d["PREDIO_AVALUO_CAT_LIQ"] = d["PREDIO_TERRENO_CAT_LIQ"] + d["PREDIO_CONSTRUCCIONES_CAT_LIQ"]
    d["PREDIO_VAR_AVALUO"] = ((d["PREDIO_AVALUO_CAT_LIQ"] - aval) / aval).where(
        (d["PREDIO_COMPLETO"] == 1) & (aval > 0))

    for c in NOMBRES:
        if c not in d.columns:
            d[c] = ""
    # Lo de texto, como texto (la ZHF o la condicion llegan como numero y
    # Excel las mostraria en notacion cientifica o con decimales).
    for _, c, fmt, _ in COLUMNAS:
        if fmt == TXT:
            s = d[c]
            if pd.api.types.is_float_dtype(s):
                try:
                    s = s.astype("Int64")
                except (TypeError, ValueError):
                    pass
            d[c] = s.astype(str).replace({"nan": "", "None": "", "<NA>": ""}).fillna("")
    return d[NOMBRES].sort_values(["ZONA", "COMUNA", "ID_PREDIO", "CONSTRUCCION_ID"],
                                  ascending=[False, True, True, True], ignore_index=True)


def resumen(d: pd.DataFrame) -> pd.DataFrame:
    g = d.assign(N=1).groupby(["ZONA", "TIPO_CONSTRUCCION", "TABLA_ORIGEN"], dropna=False)
    t = g.agg(CONSTRUCCIONES=("N", "sum"), PREDIOS=("ID_PREDIO", "nunique"),
              EN_CERO=("EN_CERO", "sum"),
              VALOR_COM_2027=("VALORCONS_COM_LIQ", "sum"),
              VALOR_CAT_2027=("VALORCONS_CAT_LIQ", "sum"),
              VALOR_CAT_VIGENCIA=("VALORCONS_CAT_VIGENCIA", "sum")).reset_index()
    return t.sort_values(["ZONA", "TIPO_CONSTRUCCION", "CONSTRUCCIONES"],
                         ascending=[False, True, False], ignore_index=True)


def _formatos(libro):
    base = {"font_size": 10}
    return {
        "grupo": libro.add_format({"bold": True, "font_color": "white", "bg_color": "#1F4E78",
                                   "align": "center", "valign": "vcenter", "border": 1}),
        "head": libro.add_format({"bold": True, "font_color": "white", "bg_color": "#2E75B6",
                                  "align": "center", "valign": "vcenter", "text_wrap": True,
                                  "border": 1}),
        TXT: libro.add_format(base),
        MON: libro.add_format({**base, "num_format": '"$"#,##0'}),
        PCT: libro.add_format({**base, "num_format": "0.0%"}),
        ENT: libro.add_format({**base, "num_format": "#,##0"}),
        AREA: libro.add_format({**base, "num_format": "#,##0.00"}),
        DEC: libro.add_format({**base, "num_format": "0.00"}),
        "dic": libro.add_format({**base, "text_wrap": True, "valign": "top", "border": 1}),
    }


def _ancho(col: str, fmt: str) -> int:
    if fmt == MON:
        return 17
    if col in ("MOTIVO_CERO", "TABLA_VALOR", "DIREPRED", "USO_LADM"):
        return 30
    return max(11, min(22, len(col) * 0.9))


def _hoja_liquidacion(libro, f, d: pd.DataFrame, columnas=None, nombre="LIQUIDACION") -> None:
    """Fila 1: grupos; fila 2: columnas; de ahi para abajo una fila por
    construccion (o por predio). Se escribe fila a fila (constant_memory) con
    el formato de cada columna. `d` trae las columnas en el orden de `columnas`."""
    COLUMNAS_H = COLUMNAS if columnas is None else columnas
    h = libro.add_worksheet(nombre)
    fmts = [f[fmt] for _, _, fmt, _ in COLUMNAS_H]
    # Encabezado de grupos, fusionado sobre sus columnas.
    ini = 0
    grupos = [g for g, _, _, _ in COLUMNAS_H]
    for j in range(1, len(grupos) + 1):
        if j == len(grupos) or grupos[j] != grupos[ini]:
            if j - 1 > ini:
                h.merge_range(0, ini, 0, j - 1, grupos[ini], f["grupo"])
            else:
                h.write(0, ini, grupos[ini], f["grupo"])
            ini = j
    h.set_row(1, 42)
    for j, (_, col, fmt, _) in enumerate(COLUMNAS_H):
        h.set_column(j, j, _ancho(col, fmt))
        h.write(1, j, col, f["head"])
    h.freeze_panes(2, 3 if columnas is None else 2)
    h.autofilter(1, 0, len(d) + 1, len(COLUMNAS_H) - 1)

    # Sin NaN (xlsxwriter no los escribe): None deja la celda vacia.
    valores = d.astype(object).where(d.notna(), None).to_numpy()
    for i, fila in enumerate(valores, start=2):
        for j, v in enumerate(fila):
            if v is None or v == "":
                continue
            h.write(i, j, v, fmts[j])


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    p.add_argument("--rural", action="store_true",
                   help="solo lo rural (ZONA = RURAL), en un archivo aparte "
                        "LIQUIDACION_COMPLETA_<version>_RURAL_<fecha>.xlsx")
    a = p.parse_args()
    t0 = time.time()
    d = armar()
    sufijo = ""
    if a.rural:
        d = d[d["ZONA"] == "RURAL"].reset_index(drop=True)
        sufijo = "_RURAL"
    salida = os.path.join(RAIZ_RESULTS, f"LIQUIDACION_COMPLETA_{CONFIG['version_tablas']}"
                                        f"{sufijo}_{datetime.now():%Y%m%d}.xlsx")
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    print(f"Escribiendo {len(d):,} construcciones de {d['ID_PREDIO'].nunique():,} predios "
          f"({int((d['ZONA'] == 'URBANO').sum()):,} urbanas y "
          f"{int((d['ZONA'] == 'RURAL').sum()):,} rurales; "
          f"{int(d['EN_CERO'].sum()):,} en $ 0)...")
    import xlsxwriter
    libro = xlsxwriter.Workbook(salida, {"constant_memory": True, "strings_to_numbers": False,
                                         "strings_to_urls": False})
    f = _formatos(libro)

    # RESUMEN primero (constant_memory escribe cada hoja en orden).
    res = resumen(d)
    h = libro.add_worksheet("RESUMEN")
    fmt_res = [TXT, TXT, TXT, ENT, ENT, ENT, MON, MON, MON]
    h.set_row(0, 30)
    for j, c in enumerate(res.columns):
        h.set_column(j, j, 26 if j == 2 else 18)
        h.write(0, j, c, f["head"])
    for i, fila in enumerate(res.itertuples(index=False), start=1):
        for j, v in enumerate(fila):
            h.write(i, j, v, f[fmt_res[j]])
    tot = len(res) + 1
    h.write(tot, 0, "TOTAL", f["head"])
    for j in range(3, len(res.columns)):
        h.write(tot, j, res.iloc[:, j].sum(), f[fmt_res[j]])
    h.freeze_panes(1, 0)

    _hoja_liquidacion(libro, f, d)

    h = libro.add_worksheet("DICCIONARIO")
    for j, c in enumerate(("GRUPO", "COLUMNA", "DESCRIPCION")):
        h.write(0, j, c, f["head"])
    h.set_column(0, 0, 34)
    h.set_column(1, 1, 36)
    h.set_column(2, 2, 100)
    for i, (g, c, _, desc) in enumerate(COLUMNAS, start=1):
        h.write(i, 0, g, f["dic"])
        h.write(i, 1, c, f["dic"])
        h.write(i, 2, desc, f["dic"])
    h.freeze_panes(1, 0)
    libro.close()
    print(f"Listo: {salida}\n   {time.time() - t0:.0f} s")


RAIZ_RESULTS = os.path.join(os.path.dirname(CONFIG["carpeta_results"]), "LIQUIDACION_CONSTRUCCIONES")

if __name__ == "__main__":
    main()
