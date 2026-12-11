"""
Liquidacion final 2027: junta terreno, construcciones, anexos y especiales y
saca el avaluo de CADA predio. Sigue el orden de Liquidacion_final.py de la
liquidacion 2026 (liquidacion_completa + calcular_avaluo_2026):

  0. INSUMOS        rutas en un solo lugar (INSUMOS)
  1. TERRENO        por porcion: AMETTERR x VM2 del suelo. El VM2 es el
                    terreno especial del predio si lo hay; si no, el
                    VALOR_M2_SUELO de la ZHG (export_terreno_ZHG, ya
                    comercial: NO se divide por 0,7 como el ano pasado, que
                    traia VALOTERR catastral). Se suma por predio. Si alguna
                    porcion no tiene ZHG, el predio conserva el VTER de la base.
  2. CONSTRUCCIONES VM2_2027_COM = VM2 especial si lo hay; si no, el de la tabla
                    (o el del modelo). Garajes y parqueaderos por cupo (T12,
                    destinos 007, 008, 036, 037): LIQ_PARQUEADERO. Todo lo demas
                    VM2 x AREA_CONST (tablas, depositos 006/027 de la T12 y
                    anexos de la T10).
  3. METODO         la regla del avaluo, en orden de prioridad (REGLAS):
                      SOLO TERRENO (lote)        terreno
                      SOLO ANEXOS                terreno + anexos
                      ESPECIAL NO INTEGRAL       terreno + construcciones + anexos
                      MIXTO                      terreno + construcciones + anexos
                      INTEGRAL                   construcciones + anexos (el VM2
                                                 ya trae el suelo)
                      TABLA SIN TERRENO          construcciones + anexos
                                                 (informalidad: suelo ajeno)
                      TABLA + TERRENO            terreno + construcciones + anexos
  4. AVALUO         comercial = suma de los componentes que lleva la regla;
                    catastral = cada componente x 0,7 redondeado a miles, y el
                    avaluo la suma de esos tres.

La aprobacion contra Sistemas (aprobacion_liquidacion.py), el libro
LIQUIDACION_COMPLETA (exportar_liquidacion.py) y la comparacion
(comparacion_vigencia.py) toman de aqui el terreno y la regla, para que los
tres den el mismo avaluo. Lo llaman main.py (PASO 8) y la ventana
(preliquidar_app.py) en una corrida de tipo Liquidacion.
"""
from pathlib import Path

import numpy as np
import pandas as pd

# ============================================================
# 0. CONFIGURACION E INSUMOS
# ============================================================
FACTOR = 0.7                # comercial -> catastral
DESTINOS_POR_CUPO = ["007", "008", "036", "037"]
RAIZ = Path(__file__).resolve().parent.parent
CARPETA_TERRENO = RAIZ / "input" / "export_liq"


def _mas_reciente(carpeta: Path, patron: str):
    c = sorted(carpeta.glob(patron), key=lambda f: f.name)
    return str(c[-1]) if c else None


def _insumo(clave: str, defecto):
    """La ruta que asigne la ventana (insumos.py) o, sin ventana, la de siempre."""
    try:
        import insumos
        return insumos.ruta(clave, defecto)
    except ImportError:
        return defecto


INSUMOS = {
    # Porciones de terreno con la ZHG (ID_PREDIO, AMETTERR, VALOR_M2_SUELO):
    # el mas reciente de input/export_liq.
    "terreno_zhg": lambda: _insumo("terreno_zhg", _mas_reciente(
        CARPETA_TERRENO, "export_terreno_ZHG_*.parquet")),
    # Terrenos especiales: Excel del formato de especiales con hoja TERRENO
    # (ID_PREDIO, VM2_TERRENO, comercial). Sin el, todo va por la ZHG.
    "terreno_especial": lambda: _insumo("terreno_especial", None),
}


# ============================================================
# Utilidades
# ============================================================
def miles(s) -> pd.Series:
    return (pd.to_numeric(pd.Series(s), errors="coerce").fillna(0) / 1000).round(0) * 1000


def num(s) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0)


def _ids(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)


# ============================================================
# 1. TERRENO
# ============================================================
def ruta_terreno_zhg():
    return INSUMOS["terreno_zhg"]()


def terrenos_especiales(ruta=None) -> pd.Series:
    """VM2 de terreno especial (comercial) por ID_PREDIO; vacia sin insumo."""
    ruta = ruta or INSUMOS["terreno_especial"]()
    if not ruta or not Path(ruta).exists():
        return pd.Series(dtype="float64", name="VM2_TERRENO_ESPECIAL")
    t = pd.read_excel(ruta, sheet_name="TERRENO", dtype={"ID_PREDIO": str})
    t["ID_PREDIO"] = _ids(t["ID_PREDIO"])
    t["VM2_TERRENO"] = pd.to_numeric(t["VM2_TERRENO"], errors="coerce")
    t = t[t["VM2_TERRENO"] > 0].drop_duplicates("ID_PREDIO", keep="last")
    print(f"   Terrenos especiales: {Path(ruta).name} | {len(t):,} predios")
    return t.set_index("ID_PREDIO")["VM2_TERRENO"].rename("VM2_TERRENO_ESPECIAL")


def porciones_terreno(ruta=None, especiales: pd.Series = None) -> pd.DataFrame:
    """Una fila por porcion con VM2_SUELO_COM (el especial del predio si lo hay;
    si no, VALOR_M2_SUELO de la ZHG) y VALOTERR_COM = AMETTERR x VM2_SUELO_COM."""
    ruta = ruta or ruta_terreno_zhg()
    if not ruta or not Path(ruta).exists():
        return pd.DataFrame(columns=["ID_PREDIO", "AMETTERR", "VM2_SUELO_COM",
                                     "VALOTERR_COM", "ESPECIAL"])
    t = pd.read_parquet(ruta, columns=["ID_PREDIO", "AMETTERR", "VALOR_M2_SUELO"])
    t["ID_PREDIO"] = _ids(t["ID_PREDIO"])
    t["AMETTERR"] = num(t["AMETTERR"])
    esp = terrenos_especiales() if especiales is None else especiales
    vm2_esp = t["ID_PREDIO"].map(esp) if len(esp) else pd.Series(np.nan, index=t.index)
    t["ESPECIAL"] = vm2_esp.gt(0)
    t["VM2_SUELO_COM"] = np.where(t["ESPECIAL"], vm2_esp,
                                  pd.to_numeric(t["VALOR_M2_SUELO"], errors="coerce"))
    t["VALOTERR_COM"] = t["AMETTERR"] * t["VM2_SUELO_COM"]
    t.attrs["ruta"] = ruta
    return t


def terreno_zhg(ruta=None) -> pd.DataFrame:
    """Por ID_PREDIO: TERRENO_COM_ZHG (suma de las porciones, comercial),
    AREA_TERRENO, PORCIONES_SIN_ZHG y TERRENO_ESPECIAL. TERRENO_COM_ZHG queda
    vacio si alguna porcion no tiene valor: ese predio conserva el VTER de la
    base."""
    t = porciones_terreno(ruta)
    if t.empty:
        print("   (sin export_terreno_ZHG: el terreno es el VTER de la base)")
        return pd.DataFrame(columns=["TERRENO_COM_ZHG", "AREA_TERRENO", "PORCIONES_SIN_ZHG",
                                     "TERRENO_ESPECIAL"], dtype="float64")
    t["_SIN"] = ~t["VM2_SUELO_COM"].gt(0)
    g = t.groupby("ID_PREDIO", sort=False)
    r = pd.DataFrame({"TERRENO_COM_ZHG": g["VALOTERR_COM"].sum(min_count=1),
                      "AREA_TERRENO": g["AMETTERR"].sum(),
                      "PORCIONES_SIN_ZHG": g["_SIN"].sum(),
                      "TERRENO_ESPECIAL": g["ESPECIAL"].any()})
    r.loc[r["PORCIONES_SIN_ZHG"] > 0, "TERRENO_COM_ZHG"] = np.nan
    print(f"   Terreno ZHG: {Path(t.attrs['ruta']).name} | {r['TERRENO_COM_ZHG'].notna().sum():,} "
          f"predios con valor, {int((r['PORCIONES_SIN_ZHG'] > 0).sum()):,} con alguna porcion "
          f"sin ZHG, {int(r['TERRENO_ESPECIAL'].sum()):,} con terreno especial")
    return r


# ============================================================
# 2. CONSTRUCCIONES
# ============================================================
def vm2_comercial(d: pd.DataFrame) -> pd.Series:
    """VM2_2027_COM: el especial si lo hay; si no, el de la tabla; y si la
    tabla esta en cero y es MODELO, el del modelo."""
    vm2 = num(d["VM2"])
    if "VM2_MOD" in d.columns:
        vm2 = vm2.where(~(vm2.eq(0) & d["TABLA_ORIGEN"].astype(str).eq("MODELO")), num(d["VM2_MOD"]))
    if "VM2_ESP_2026" in d.columns:
        esp = num(d["VM2_ESP_2026"])
        vm2 = vm2.where(esp.le(0), esp)
    return vm2


def valor_comercial(d: pd.DataFrame) -> pd.Series:
    """Valor comercial 2027 de cada fila de la liquidacion (ver arriba)."""
    destino = (d["DESTINOCONS"].astype(str).str.strip()
               .str.replace(r"\.0$", "", regex=True).str.zfill(3))
    por_cupo = d["TABLA_ORIGEN"].astype(str).str.startswith("T12") & destino.isin(DESTINOS_POR_CUPO)
    if "VM2_ESP_2026" in d.columns:     # el especial va por m2, tambien en parqueaderos
        por_cupo &= num(d["VM2_ESP_2026"]).le(0)
    cupo = num(d["LIQ_PARQUEADERO"]) if "LIQ_PARQUEADERO" in d.columns else num(d["VM2"])
    return pd.Series(np.where(por_cupo, cupo, vm2_comercial(d) * num(d["AREA_CONST"])), index=d.index)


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
        "CONCONS", "CONSANEX", "TABLA_ORIGEN", "AREA_CONST", "VM2", "VM2_MOD", "VM2_ESP_2026",
        "LIQ_PARQUEADERO", "VTER", "VANEXO", "AVALPRED", "DESTINOCONS", "DESTANEX", "USO_LADM",
        "VALORCONS", "VALOANEX", "ESTRPRED", "ACTIVIDAD", "TIPO_PARQ", "METODO_LIQUIDACION",
        "ESPECIAL_2026", "INTEGRAL_ESP_2026"]


def construcciones(ruta_liquidacion: str) -> pd.DataFrame:
    """La liquidacion, una fila por construccion, con su valor 2027."""
    import pyarrow.parquet as pq
    hay = set(pq.ParquetFile(ruta_liquidacion).schema_arrow.names)
    d = pd.read_parquet(ruta_liquidacion, columns=[c for c in LEER if c in hay])
    d["ID_PREDIO"] = d["ID_PREDIO"].astype(str).str.strip()
    d["ES_ANEXO"] = num(d["DESTANEX"]) > 0
    d["VM2_2027_COM"] = vm2_comercial(d)
    d["VALOR_COM_LIQ"] = valor_comercial(d)
    d["VALOR_CAT_LIQ"] = d["VALOR_COM_LIQ"] * FACTOR
    tabla = d["TABLA_ORIGEN"].astype(str)
    sin_valor = d["VM2_2027_COM"] <= 0
    d["SIN_VALOR_MODELO"] = sin_valor & tabla.eq("MODELO")
    d["SIN_VALOR_ESPECIAL"] = sin_valor & tabla.isin(["ESPECIALES", "ESPECIAL"])
    d["SIN_VALOR_SIN_TABLA"] = sin_valor & tabla.eq("SIN TABLA")
    d["SIN_VALOR_ANEXO"] = sin_valor & tabla.eq("T10_ANEXOS")
    d["SIN_VALOR_TABLA"] = sin_valor & ~(d["SIN_VALOR_MODELO"] | d["SIN_VALOR_ESPECIAL"]
                                         | d["SIN_VALOR_SIN_TABLA"] | d["SIN_VALOR_ANEXO"])
    return d


SIN_VALOR = ["SIN_VALOR_MODELO", "SIN_VALOR_ESPECIAL", "SIN_VALOR_SIN_TABLA", "SIN_VALOR_ANEXO",
             "SIN_VALOR_TABLA"]


# ============================================================
# 3. METODO: QUE COMPONENTES LLEVA CADA PREDIO
# ============================================================
# (regla, lleva terreno, lleva construcciones, lleva anexos), en orden de
# prioridad: la primera que cumple el predio es la que se aplica.
REGLAS = [
    ("SOLO TERRENO",          True,  False, False),
    ("SOLO ANEXOS",           True,  False, True),
    ("ESPECIAL NO INTEGRAL",  True,  True,  True),
    ("MIXTO",                 True,  True,  True),
    ("INTEGRAL",              False, True,  True),
    ("TABLA SIN TERRENO",     False, True,  True),
    ("TABLA + TERRENO",       True,  True,  True),
]
SIN_METODO = "TABLA + TERRENO"      # lo que no cae en ninguna: el tradicional
# Como se lee el terreno que la regla quita, en ORIGEN_TERRENO.
ETIQUETA_SIN_TERRENO = {"INTEGRAL": "SIN TERRENO (INTEGRAL)",
                        "TABLA SIN TERRENO": "SIN TERRENO (INFORMAL)"}


def regla_avaluo(metodo: pd.Series, especial_no_integral: pd.Series = None) -> pd.Series:
    """La regla de REGLAS que le toca a cada predio, segun su METODO_LIQUIDACION
    (SOLO TERRENO para los lotes) y la marca de especial no integral."""
    m = metodo.fillna("").astype(str).str.strip().str.upper()
    esp = (pd.Series(False, index=m.index) if especial_no_integral is None
           else especial_no_integral.reindex(m.index).fillna(False).astype(bool))
    condiciones = []
    for regla, *_ in REGLAS:
        c = m.eq(regla)
        if regla == "ESPECIAL NO INTEGRAL":
            c = esp & ~m.isin(["SOLO TERRENO", "SOLO ANEXOS"])
        condiciones.append(c)
    return pd.Series(np.select(condiciones, [r for r, *_ in REGLAS], default=SIN_METODO),
                     index=m.index)


def lleva(regla: pd.Series, componente: str) -> pd.Series:
    """True donde la regla lleva el componente (terreno, construcciones, anexos)."""
    i = {"terreno": 1, "construcciones": 2, "anexos": 3}[componente]
    return regla.map({r[0]: r[i] for r in REGLAS}).fillna(True).astype(bool)


def terreno_liquidacion(ids: pd.Series, vter_base: pd.Series, metodo: pd.Series,
                        terreno: pd.DataFrame, especial_no_integral: pd.Series = None) -> pd.DataFrame:
    """El terreno 2027 de cada predio, alineado con ids: TERRENO_COM y
    TERRENO_CAT (sin redondear), ORIGEN_TERRENO (ZHG / ESPECIAL / BASE / SIN
    TERRENO (...)) y REGLA_AVALUO. vter_base es el VTER catastral de la base."""
    ids = _ids(ids)
    if terreno.empty:
        zhg = pd.Series(np.nan, index=ids.index)
        especial = pd.Series(False, index=ids.index)
    else:
        zhg = ids.map(terreno["TERRENO_COM_ZHG"])
        especial = ids.map(terreno.get("TERRENO_ESPECIAL", pd.Series(dtype=bool))).fillna(False).astype(bool)
    com = zhg.fillna(num(vter_base) / FACTOR)
    origen = pd.Series(np.where(zhg.notna(), np.where(especial, "ESPECIAL", "ZHG"), "BASE"),
                       index=ids.index)
    regla = regla_avaluo(metodo, especial_no_integral)
    sin = ~lleva(regla, "terreno")
    com = com.where(~sin, 0.0)
    origen = origen.where(~sin, regla.map(ETIQUETA_SIN_TERRENO).fillna("SIN TERRENO"))
    return pd.DataFrame({"TERRENO_COM": com, "TERRENO_CAT": com * FACTOR,
                         "ORIGEN_TERRENO": origen, "REGLA_AVALUO": regla}, index=ids.index)


# ============================================================
# 4. AVALUO POR PREDIO
# ============================================================
def avaluo_predios(ruta_liquidacion, terreno: pd.DataFrame, u: pd.DataFrame = None,
                   ids_base=None, d: pd.DataFrame = None) -> pd.DataFrame:
    """Una fila por predio con el avaluo 2027 y sus componentes, comercial y
    catastral. Con `u` (universo) entran tambien los lotes y los predios que la
    corrida descarto; `ids_base` son los predios que tenian construcciones en
    la base. `d` (construcciones()) evita leer la liquidacion dos veces."""
    d = construcciones(ruta_liquidacion) if d is None else d
    if {"ESPECIAL_2026", "INTEGRAL_ESP_2026"} <= set(d.columns):
        esp_no_int = num(d["ESPECIAL_2026"]).eq(1) & num(d["INTEGRAL_ESP_2026"]).eq(0)
    else:
        esp_no_int = pd.Series(False, index=d.index)
    d = d.assign(_CONS=np.where(d["ES_ANEXO"], 0.0, d["VALOR_COM_LIQ"]),
                 _ANEX=np.where(d["ES_ANEXO"], d["VALOR_COM_LIQ"], 0.0),
                 _ESP_NO_INT=esp_no_int)
    g = d.groupby("ID_PREDIO", sort=False)
    p = pd.concat([
        g[[c for c in ("NUMERO_PREDIAL_NACIONAL", "COMUNA", "VTER", "AVALPRED",
                       "METODO_LIQUIDACION") if c in d.columns]].first(),
        g[["_CONS", "_ANEX"]].sum(),
        g["_ESP_NO_INT"].any(),
        g[SIN_VALOR].sum().astype(int),
        g.size().rename("N_CONSTRUCCIONES"),
    ], axis=1).reset_index()
    p["CASO"] = "CON CONSTRUCCIONES"
    if "METODO_LIQUIDACION" not in p.columns:
        p["METODO_LIQUIDACION"] = ""
    if u is not None:
        # Los que no salieron de la liquidacion por construccion: lotes (solo
        # terreno) o predios que la corrida descarto por inconsistencias.
        resto = u[~u["ID_PREDIO"].isin(p["ID_PREDIO"])].copy()
        tenia = resto["ID_PREDIO"].isin(set(ids_base or []))
        resto["CASO"] = np.where(tenia, "EXCLUIDO POR INCONSISTENCIAS", "SOLO TERRENO")
        resto["METODO_LIQUIDACION"] = np.where(tenia, "", "SOLO TERRENO")
        resto["_CONS"] = 0.0
        resto["_ANEX"] = 0.0
        resto["_ESP_NO_INT"] = False
        resto["N_CONSTRUCCIONES"] = 0
        for c in SIN_VALOR:
            resto[c] = 0
        p = pd.concat([p, resto[p.columns]], ignore_index=True)
        p = p[p["ID_PREDIO"].isin(u["ID_PREDIO"])]
    p["METODO_LIQUIDACION"] = p["METODO_LIQUIDACION"].fillna("").astype(str)

    # Terreno (ZHG, especial o base) y la regla del metodo.
    ter = terreno_liquidacion(p["ID_PREDIO"], p["VTER"], p["METODO_LIQUIDACION"], terreno,
                              p["_ESP_NO_INT"])
    p["REGLA_AVALUO"] = ter["REGLA_AVALUO"]
    p["ORIGEN_TERRENO"] = ter["ORIGEN_TERRENO"]
    cons = p["_CONS"].where(lleva(p["REGLA_AVALUO"], "construcciones"), 0.0)
    anex = p["_ANEX"].where(lleva(p["REGLA_AVALUO"], "anexos"), 0.0)

    # Comercial: los componentes tal cual. Catastral: cada uno x 0,7 a miles.
    p["TERRENO_COM_LIQ"] = ter["TERRENO_COM"]
    p["CONSTRUCCIONES_COM_LIQ"] = cons
    p["ANEXOS_COM_LIQ"] = anex
    p["AVALUO_COM_LIQ"] = p["TERRENO_COM_LIQ"] + cons + anex
    p["TERRENO_LIQ"] = miles(ter["TERRENO_CAT"]).to_numpy()
    p["CONSTRUCCIONES_LIQ"] = miles(cons * FACTOR).to_numpy()
    p["ANEXOS_LIQ"] = miles(anex * FACTOR).to_numpy()
    p["AVALUO_LIQ"] = p["TERRENO_LIQ"] + p["CONSTRUCCIONES_LIQ"] + p["ANEXOS_LIQ"]
    # El excluido no se liquido: no tiene avaluo, no se puede aprobar.
    p.loc[p["CASO"].eq("EXCLUIDO POR INCONSISTENCIAS"),
          ["TERRENO_LIQ", "CONSTRUCCIONES_LIQ", "ANEXOS_LIQ", "AVALUO_LIQ", "TERRENO_COM_LIQ",
           "CONSTRUCCIONES_COM_LIQ", "ANEXOS_COM_LIQ", "AVALUO_COM_LIQ", "REGLA_AVALUO"]] = np.nan
    return (p.drop(columns=["_CONS", "_ANEX", "_ESP_NO_INT", "VTER"])
             .rename(columns={"AVALPRED": "AVALPRED_BASE"}))


# ============================================================
# 5. SALIDAS
# ============================================================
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
