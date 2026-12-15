

import os
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd


VIZ = {
    "surface": "#fcfcfb",
    "ink": "#0b0b0b",
    "ink_2": "#52514e",
    "muted": "#898781",
    "grid": "#e1e0d9",
    "axis": "#c3c2b7",
    "serie_1": "#2a78d6",
    "serie_2": "#eb6834",
}


def _estilo_ejes(ax, titulo="", subtitulo="", xlabel="", ylabel=""):
    """Aplica el estilo comun a los graficos de comparacion de vigencia."""
    ax.set_facecolor(VIZ["surface"])
    ax.grid(True, color=VIZ["grid"], linewidth=0.8, linestyle="-", zorder=0)
    ax.set_axisbelow(True)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    for lado in ("left", "bottom"):
        ax.spines[lado].set_color(VIZ["axis"])
        ax.spines[lado].set_linewidth(1.0)
    ax.tick_params(colors=VIZ["muted"], labelsize=9, length=0)
    for t in ax.get_xticklabels() + ax.get_yticklabels():
        t.set_color(VIZ["ink_2"])
    if titulo:
        ax.set_title(titulo, color=VIZ["ink"], fontsize=13, fontweight="600",
                     loc="left", pad=32 if subtitulo else 10)
    if subtitulo:
        ax.annotate(subtitulo, xy=(0, 1), xycoords="axes fraction",
                    xytext=(0, 8), textcoords="offset points",
                    color=VIZ["ink_2"], fontsize=9.5, va="bottom", ha="left")
    ax.set_xlabel(xlabel, color=VIZ["ink_2"], fontsize=10)
    ax.set_ylabel(ylabel, color=VIZ["ink_2"], fontsize=10)


def _png_tamano(ruta: str) -> tuple[int, int]:
    """Lee el ancho y alto de un PNG sin depender de Pillow."""
    with open(ruta, "rb") as f:
        cab = f.read(24)
    return int.from_bytes(cab[16:20], "big"), int.from_bytes(cab[20:24], "big")

try:  # pragma: no cover
    from control import crono
except Exception:  # pragma: no cover
    class _CronoDummy:
        def inicio(self, *a, **k): pass
        def marca(self, *a, **k): pass
        def resumen(self, *a, **k): pass
    crono = _CronoDummy()


RAIZ = Path(os.environ.get("PRELIQ_RAIZ") or Path(__file__).resolve().parent.parent)


# =====================================================================
# CONFIGURACION
# =====================================================================
from consolidar_tablas import tabla_valor_vigente, VERSION_TABLAS
import insumos

# Cada version de las tablas deja sus salidas en su propia carpeta, para que la
# app y el Excel de versiones puedan comparar unas contra otras.
CARPETA_VERSION = RAIZ / "output" / "versiones" / VERSION_TABLAS
# Una corrida de la ventana que no actualiza los datos de la app (por ejemplo,
# con solo algunas comunas) deja estas salidas en su propia carpeta.
if os.environ.get("PRELIQ_CARPETA_VERSION"):
    CARPETA_VERSION = Path(os.environ["PRELIQ_CARPETA_VERSION"])


CONFIG = {
    "version_tablas": VERSION_TABLAS,
    "parquet_liquidacion": str(CARPETA_VERSION / "LIQUIDACION_TABLAS.parquet"),
    "carpeta_results": str(RAIZ / "output" / "results" / "COMPARACION_VIGENCIA"),
    "parquet_detalle": str(CARPETA_VERSION / "COMPARACION_VIGENCIA_DETALLE.parquet"),
    # El mismo detalle sin identificadores, que es lo que lee app_vigencias.py
    # y lo unico de output/ que se versiona (ver .gitignore).
    "parquet_publico": str(CARPETA_VERSION / "COMPARACION_VIGENCIA_PUBLICO.parquet"),
    # El segundo grano: una fila por PREDIO, con el valor construido y el avaluo.
    "parquet_publico_predio": str(CARPETA_VERSION /
                                  "COMPARACION_VIGENCIA_PUBLICO_PREDIO.parquet"),
    # Los usos que todavia no tienen tabla, solo los nombres: la app los
    # muestra en la hoja Reglas.
    "parquet_sin_tabla": str(CARPETA_VERSION / "USOS_SIN_TABLA.parquet"),
    # Anexos (T10) y parqueaderos (T12), sin identificadores: la app los
    # muestra en su propia hoja porque no tienen PUNTCONS ni se valoran por m2
    # de la misma forma que las demas tablas.
    "parquet_publico_anexos": str(CARPETA_VERSION /
                                  "COMPARACION_VIGENCIA_PUBLICO_ANEXOS.parquet"),
    # Lo rural va en los mismos recortes, con la columna ZONA (URBANO/RURAL).
    # Como quedo liquidado lo rural (conteos) y las reglas de la entrega.
    "parquet_rural_cobertura": str(CARPETA_VERSION / "RURAL_COBERTURA.parquet"),
    "parquet_rural_reglas": str(CARPETA_VERSION / "RURAL_REGLAS.parquet"),

    # Comercial -> catastral.
    # (variable 'confis'). Si alla cambia, cambiar aqui tambien.
    "factor_catastral": 0.7,

    # --- Catastral <-> comercial de la VIGENCIA -------------------------------
    # Se resuelve al arrancar con el consolidado vigente.
    "excel_tablas_valor": None,
    "comunas_7": ["02", "03", "04", "08", "17", "19", "22"],
    "comunas_10": ["01", "07", "09", "10", "11", "12", "14", "15", "20", "21"],
    # Comunas adicionales del reporte.
    "comunas_5": ["05", "06", "13", "16", "18"],
    # Version 2: T2 y T4 parten las 10 comunas en 5C y 5C_N; las 5 extra de
    # esas dos tablas van con 5C_N.
    "comunas_5c": ["01", "09", "10", "11", "12"],
    "comunas_5c_n": ["07", "14", "15", "20", "21"],

    # El terreno de la liquidacion (ZHG y regla por metodo) lo arma
    # avaluo_liquidacion.terreno_liquidacion.

    "comunas_act_2024_2025": [1, 2, 3, 4, 8, 9, 10, 11, 12, 17, 19, 22],
    "factor_comercial_act": 0.7,      # comunas actualizadas 2024-2025
    "factor_comercial_resto": 0.6,    # las demas
    "factor_comercial_rural": 0.6,    # corregimientos (51 a 65): no se actualizaron
    "factor_comercial_terreno": 0.7,  # el terreno no distingue comuna

    # En que base sale el reporte de Excel: "CATASTRAL" o "COMERCIAL".
    "base_valor": "CATASTRAL",

    # Las dos vigencias que se comparan.
    "vigencia_base": 2026,
    "vigencia_liq": 2027,

    # Familias incluidas en el reporte.
    "familias": [("T1_RESIDENCIAL", "RESIDENCIAL"),
                 ("T2_EDIFICIOS", "EDIFICIOS"),
                 ("T3_COMERCIAL", "COMERCIAL"),
                 ("T4_INDUSTRIAL", "INDUSTRIAL"),
                 ("T5_INSTITUCIONAL_ED", "INSTITUCIONAL_ED"),
                 ("T6_INSTITUCIONAL_SA", "INSTITUCIONAL_SA"),
                 # Sin valores todavia: sus construcciones quedan con VM2 = 0
                 # y la comparacion las descarta sola, hasta que llegue la T7.
                 ("T7_INSTITUCIONAL_SER", "INSTITUCIONAL_SER"),
                 ("T8_INSTITUCIONAL_IG", "INSTITUCIONAL_IG"),
                 ("T9_HOTELES", "HOTELES"),
                 ("T11_CCOMERCIALES", "CCOMERCIALES"),
                 ("T13_UNIDAD_DEPORTIVA", "UNIDAD_DEPORTIVA")],

    # Usos que se comparan por modelo según condición.
    "usos_por_modelo": {"Apartamentos_4_y_mas_pisos_en_PH": 8,
                        "Comercio_en_PH": 8,
                        "Oficinas_Consultorios_en_PH": 8},

    # Regla de admision del predio.
    "solo_predios_completos": True,

    # Solo predios SIN anexo. El anexo no se revalora -la T10 no se ha
    # entregado y CONFIG["liquidar_anexos"] es False-, asi que en un predio con
    # anexo el valor construido total y el avaluo llevan una parte identica a
    # los dos lados: las dos vigencias no son comparables. Son 79.795 predios y
    # 100.166 construcciones, y su variacion mediana sale en +6.81% contra
    # +21.65% de los que no tienen, justamente por esa parte inmovil.
    # Cuando entreguen la T10 y liquidar_anexos pase a True, esto vuelve a False.
    "solo_predios_sin_anexo": True,

    # ¿Se liquida tambien el ANEXO? Hoy NO: la tabla T10 no esta aprobada.
    "liquidar_anexos": False,

    # Solo entran las construcciones cuyo valor sale de tabla en las dos vigencias.
    "solo_valor_de_tabla": True,

    # Lo que de verdad se valora POR FUERA DE TABLA, por su destino: 023 son
    # los centros comerciales grandes y 020 su pareja. Antes esto se leia de la
    # marca ESPECIAL, que viene de un Excel de construcciones especiales ajeno
    # al proceso: marcaba 32.915 construcciones cuando los destinos especiales
    # son 3.070. Se mira el destino, que es el dato de la base, y se liquida
    # todo lo demas que tenga tabla.
    "destinos_especiales": ("020", "023"),
    # Metodos de liquidacion 2026 que si son "por tabla".
    "metodos_de_tabla": ("TABLA + TERRENO", "TABLA SIN TERRENO"),

    "tolerancia_pct": 10.0,        # variacion aceptada antes de marcar fuera
    # Los mismos seis cortes del ejercicio 2025.
    # percentil "alto": sirve para ver hasta donde llega la cola de cada tabla.
    "percentiles": [10, 25, 50, 75, 90, 100],
    "min_predios_bloque": 5,       # con menos predios el bloque no se abre
    # El libro COMPARACION_VIGENCIA_<fecha>.xlsx: los agregados del reporte.
    # Apagado: eso mismo lo muestra la app, recalculado sobre lo que se filtre.
    # Encenderlo vuelve a escribirlo, con sus graficos incrustados.
    "excel_reporte": False,
    # Los PNG existen solo para incrustarlos en ese libro; sin el, nadie los
    # lee y cuestan ~20 s por corrida.
    "generar_graficos": False,
    "guardar_detalle": True,
    # Excel del detalle liquidado: una fila por construccion con como se
    # liquido. Es el DETALLE_LIQUIDADOS_<fecha>.xlsx que entrega la hoja
    # Detalle de la app. Apagado en la corrida normal: cuesta ~5 min y trae
    # lo mismo que COMPARACION_VIGENCIA_DETALLE.parquet. Cuando haga falta se
    # saca de ese parquet, sin volver a liquidar:
    #     python src/exportar_detalle.py
    "excel_detalle": False,
    "excel_detalle_muestra": None,   # None = todas las filas
    # COMPARACION_VERSIONES_<V1>_<V2>_<fecha>.xlsx (comparacion_versiones.py).
    # Apagado: por ahora solo se piden el detalle y las tablas de valor.
    "excel_versiones": False,
}

# La ruta del consolidado no va escrita: se toma el mas reciente que haya
# dejado consolidar_tablas.py, para que no queden dos fechas distintas
# entre lo que liquido y lo que se reporta.
_vigente = tabla_valor_vigente()
CONFIG["excel_tablas_valor"] = str(_vigente) if _vigente else ""


# Las series comparables: cada medida en sus dos bases.
SERIES = {
    ("VM2", "CATASTRAL"): {
        "vig": "VM2_CAT_VIGENCIA", "liq": "VM2_CAT_LIQ",
        "dif": "DIF_CAT_ABS", "var": "VARIACION_CAT_PCT",
        "prefijo": "VM2_CAT"},
    ("VM2", "COMERCIAL"): {
        "vig": "VM2_COM_VIGENCIA", "liq": "VM2_COM_LIQ",
        "dif": "DIF_COM_ABS", "var": "VARIACION_COM_PCT", "prefijo": "VM2_COM"},
    ("VALORCONS", "CATASTRAL"): {
        "vig": "VALORCONS_CAT_VIGENCIA", "liq": "VALORCONS_CAT_LIQ",
        "dif": "DIF_VALORCONS_CAT", "var": "VARIACION_VALORCONS_CAT_PCT",
        "prefijo": "VALORCONS_CAT"},
    ("VALORCONS", "COMERCIAL"): {
        "vig": "VALORCONS_COM_VIGENCIA", "liq": "VALORCONS_COM_LIQ",
        "dif": "DIF_VALORCONS_COM", "var": "VARIACION_VALORCONS_COM_PCT",
        "prefijo": "VALORCONS_COM"},
    ("AVALUO", "CATASTRAL"): {
        "vig": "AVALUO_CAT_VIGENCIA", "liq": "AVALUO_CAT_LIQ",
        "dif": "DIF_AVALUO_CAT", "var": "VARIACION_AVALUO_CAT_PCT",
        "prefijo": "AVALÚO_CAT"},
    ("AVALUO", "COMERCIAL"): {
        "vig": "AVALUO_COM_VIGENCIA", "liq": "AVALUO_COM_LIQ",
        "dif": "DIF_AVALUO_COM", "var": "VARIACION_AVALUO_COM_PCT",
        "prefijo": "AVALÚO_COM"},
}


def serie(medida: str) -> dict:
    """Que columnas usar para una medida en la base configurada."""
    return SERIES[(medida, CONFIG["base_valor"])]


def _mapa_tablas_valor(ruta: str) -> dict:
    """{(TABLA_ORIGEN, grupo): nombre real de la columna en el Excel de tablas}"""
    hoja = pd.read_excel(ruta, sheet_name="CONVENCIONALES", nrows=0)
    mapa = {}
    for col in hoja.columns[1:]:                 # la primera es PUNTAJE
        col_str = str(col).strip()
        partes = col_str.split("_")
        idx = num = None
        for i, p in enumerate(partes):
            if re.match(r"^\d+C$", p):           # 7C, 10C...
                idx, num = i, p[:-1]
                break
        if idx is None:
            continue
        grupo = f"{num}C"
        if idx + 1 < len(partes) and partes[idx + 1] == "N":   # 5C_N
            partes.pop(idx + 1)
            grupo = f"{num}C_N"
        resto = [p for p in partes[:idx] + partes[idx + 1:] if p != "COND"]
        if "9" not in resto and "0" in resto:    # COND_0 no va en el nombre
            resto.remove("0")
        if "9" in resto:                         # COND_9 queda de sufijo
            resto.pop(resto.index("9"))
            resto.append("9")
        mapa[("_".join(resto), grupo)] = col_str
    return mapa


def tabla_valor_usada(d: pd.DataFrame) -> pd.Series:
    """De que columna del Excel de tablas salio el VM2 de cada construccion."""
    vacio = pd.Series("", index=d.index, dtype=object)
    # Se vuelve a buscar AQUI y no solo al importar: el main importa este
    # modulo antes del PASO 0, que es el que deja el consolidado del dia, y la
    # ruta quedaba en el de la vispera. El 28/10 eso dejo vacia la TABLA_VALOR
    # de la T8, que no estaba en el consolidado del 27.
    _hoy = tabla_valor_vigente()
    if _hoy:
        CONFIG["excel_tablas_valor"] = str(_hoy)
    ruta = CONFIG["excel_tablas_valor"]
    if not os.path.exists(ruta):
        print(f"   (no se encontro {os.path.basename(ruta)}: la columna "
              f"TABLA_VALOR queda vacia)")
        return vacio
    try:
        mapa = _mapa_tablas_valor(ruta)
    except Exception as e:                                   # pragma: no cover
        print(f"   (no se pudo leer {os.path.basename(ruta)}: {e})")
        return vacio

    comuna = d["COMUNA"].astype(str).str.strip().str.zfill(2)
    # Grupos en que se busca la columna, en orden: el de 7, o el de 10 y, si la
    # tabla no lo trae (T2 y T4 desde la version 2), su mitad 5C o 5C_N; las 5
    # extra caen en 5C_N. Al final, el bloque unico de 17.
    def candidatos(c: str) -> tuple:
        if c in CONFIG["comunas_7"]:
            return ("7C", "17C")
        if c in CONFIG["comunas_5c"]:
            return ("10C", "5C", "17C")
        return ("10C", "5C_N", "17C")
    # Lo rural trae la columna exacta que le asigno la entrega rural.
    rural = (d["TABLA_RURAL"].fillna("").astype(str) if "TABLA_RURAL" in d.columns
             else pd.Series("", index=d.index))
    # Institucionales liquidadas con la residencial: esa es su columna.
    if "TABLA_VALOR_RESIDENCIAL" in d.columns:
        res = d["TABLA_VALOR_RESIDENCIAL"].fillna("").astype(str)
        rural = res.where(res != "", rural)
    valores = []
    for tabla, c, col_rural in zip(d["TABLA_ORIGEN"], comuna, rural):
        if col_rural:
            valores.append(col_rural)
            continue
        valor = ""
        for g in candidatos(c):
            valor = mapa.get((tabla, g), "")
            if valor:
                break
        valores.append(valor)
    return pd.Series(valores, index=d.index, dtype=object)


def factor_comercial(d: pd.DataFrame) -> pd.Series:
    """Por cuanto se divide el catastral para leerlo en comercial: 0.7 o 0.6 segun la comuna."""
    act = CONFIG["comunas_act_2024_2025"]
    if "COMUNA" not in d.columns:
        return pd.Series(CONFIG["factor_comercial_act"], index=d.index)
    numero = pd.to_numeric(d["COMUNA"], errors="coerce")
    return pd.Series(np.select([numero.isin(act), numero > 22],
                               [CONFIG["factor_comercial_act"], CONFIG["factor_comercial_rural"]],
                               CONFIG["factor_comercial_resto"]), index=d.index)


def nombres_series(prefijo: str) -> tuple[str, str, str]:
    """Los tres encabezados de un bloque, nombrados POR VIGENCIA."""
    base, liq = CONFIG["vigencia_base"], CONFIG["vigencia_liq"]
    return (f"{prefijo}_VIG_{base}", f"{prefijo}_VIG_{liq}",
            f"VARIACIÓN_{prefijo}_{liq}_vs_{base}")

# Columnas del parquet que se necesitan.
# ~77 MB y tiene 83 columnas.
COLUMNAS = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "CONSTRUCCION_ID", "USO_LADM",
            # Codigo de uso como viene en la base (antes de homologar) y el
            # nuevo: sin el anterior no se ve de donde salio el USO_LADM.
            "DESTINOCONS_2026", "DESTANEX_2026", "DESTINOCONS", "DESTANEX",
            "TABLA_ORIGEN", "TIPOLOGIA_ZHF", "ZHF", "COMUNA", "ESTRPRED",
            "ZHF_ANTERIOR", "TIPOLOGIA_ZHF_ANTERIOR", "CAMBIO_TIPOLOGIA",
            # ESPECIAL ya viene mas abajo en esta misma lista: la leia la regla
            # de exclusion que se retiro. Se conserva ahi y ahora se usa solo
            # para subirla a nivel predio y mostrarla en el detalle.
            "PUNTCONS", "ANOCONST",
            "ACONCONS", "AREA_CONST", "VALORCONS", "VM2", "VM2_MOD",
            "VM2_ESP_2026", "ESPECIAL_2026", "VTER", "VALOANEX", "VANEXO",
            "AVALPRED",
            # Marcas de como se valoro la construccion a cada lado.
            # dejan fuera lo que no sale de la tabla (ver preparar()).
            "ESPECIAL", "INTEGRAL", "METODO_LIQUIDACION", "CONDICION",
            # Lo rural: la columna exacta que le asigno la entrega rural.
            "TABLA_RURAL",
            # Institucionales liquidadas con la tabla residencial (5C nuevas y rural)
            "TABLA_VALOR_RESIDENCIAL", "VM2_INSTITUCIONAL"]

# Actividad economica de la ZHF, por los ultimos tres digitos del codigo.
ACTIVIDAD_ZHF = {
    "RESIDENCIAL": ["011", "012", "013", "014", "015", "016"],
    "COMERCIAL":   ["021", "022", "023"],
    "INDUSTRIAL":  ["031", "032", "033"],
}

# Reglas con que la liquidacion 2026 asigna tabla (Liquidacion_tablas.py).
# Van al Excel tal cual, como la hoja "Reglas" del ejercicio anterior.
REGLAS = [
    ("T1_RESIDENCIAL",
     "Apartamentos_4_y_mas_pisos_en_PH (001), Barracas (004), "
     "Vivienda_Hasta_3_Pisos (012), "
     "Vivienda_Hasta_3_Pisos_En_PH (013), Jardin_Infantil_en_Casa (063)",
     "Construcciones residenciales ubicadas en zonas con actividad economica "
     "residencial", "Tipologias 011 a 016"),
    ("", "", "Construcciones residenciales ubicadas en zonas con actividad "
     "economica diferente a residencial",
     "Estratos 1 a 6; sin estrato o cero, la tabla del estrato 6"),
    ("T2_EDIFICIOS", "Apartamentos_4_y_mas_pisos (003)",
     "Construcciones con uso edificios ubicadas en zonas con actividad "
     "economica residencial", "Tipologias 011 a 016"),
    ("", "", "Construcciones con uso edificios ubicadas en zonas con actividad "
     "economica diferente a residencial",
     "Estratos 1 a 6; sin estrato o cero, la tabla del estrato 6"),
    ("T3_COMERCIAL",
     "Bodegas_Comerciales_Grandes_Almacenes (016), Estacion_de_servicio (021), "
     "Clubes_Casinos (024), Comercio (025), Comercio_en_PH (028), Plaza_Mercado (039), "
     "Restaurantes (041), Restaurantes_en_PH (042), Talleres (049)",
     "Construcciones comerciales ubicadas en zonas con actividad economica "
     "comercial", "Tipologias 021 a 023"),
    ("", "", "Construcciones comerciales ubicadas en zonas con actividad "
     "economica residencial", "Tipologia 021"),
    ("", "", "Construcciones comerciales ubicadas en zonas diferentes a la "
     "actividad economica residencial y comercial", "Tipologia 022"),
    ("T3_COMERCIAL_023", "Pensiones_y_Residencias (038)",
     "Tabla fija: no depende de la zona ni del estrato",
     "T3_COMERCIAL_023 en todas las comunas"),
    ("T4_INDUSTRIAL",
     "Salon_Comunal (009), Bodegas_Comerciales_en_PH (018), Industrias (047), "
     "Industrias_en_PH (048)",
     "Construcciones industriales ubicadas en zonas con actividad economica "
     "industrial", "Tipologias 031 a 033"),
    ("", "", "Construcciones industriales ubicadas en zonas con actividad "
     "economica residencial", "Tipologia 031"),
    ("", "", "Construcciones industriales ubicadas en zonas diferentes a la "
     "actividad economica residencial e industrial", "Tipologia 032"),
]



# =====================================================================
# CARGA Y PREPARACION
# =====================================================================
def cargar(df_liq: pd.DataFrame | None = None) -> pd.DataFrame:
    """Toma el df en memoria o lee el parquet, dejando solo las columnas utiles."""
    if df_liq is not None:
        hay = [c for c in COLUMNAS if c in df_liq.columns]
        return df_liq[hay].copy()

    ruta = CONFIG["parquet_liquidacion"]
    if not os.path.exists(ruta):
        raise FileNotFoundError(
            f"No se encontro {ruta}. Ejecute main.py (PASO 4) o pase df_liq."
        )
    print(f"   Leyendo liquidacion: {ruta}")
    try:
        import pyarrow.parquet as pq
        disponibles = set(pq.ParquetFile(ruta).schema_arrow.names)
        usar = [c for c in COLUMNAS if c in disponibles]
        faltan = [c for c in COLUMNAS if c not in disponibles]
        if faltan:
            print(f"   (columnas que no trae el parquet, se omiten: {faltan})")
        return pd.read_parquet(ruta, columns=usar)
    except ImportError:
        return pd.read_parquet(ruta)


def usos_sin_tabla(df_liq: pd.DataFrame | None = None) -> pd.DataFrame:
    """Los usos que todavia no tienen tabla asignada (TABLA_ORIGEN SIN TABLA).
    Solo los nombres: va a la app como recordatorio."""
    cols = ["DESTINOCONS", "DESTANEX", "USO_LADM", "TABLA_ORIGEN", "COMUNA"]
    if df_liq is not None:
        t = df_liq[cols]
    else:
        t = pd.read_parquet(CONFIG["parquet_liquidacion"], columns=cols)
    # Solo lo urbano: lo rural sin regla sale en la cobertura rural, con motivo.
    t = t[t["TABLA_ORIGEN"].eq("SIN TABLA")
          & (pd.to_numeric(t["COMUNA"], errors="coerce") <= 22)]
    # Los anexos traen DESTINOCONS 000: su codigo es el DESTANEX.
    anexo = t["DESTINOCONS"].astype(str).eq("000")
    return (pd.DataFrame({"TIPO": np.where(anexo, "DESTANEX", "DESTINOCONS"),
                          "CODIGO": np.where(anexo, t["DESTANEX"], t["DESTINOCONS"]),
                          "USO_LADM": t["USO_LADM"]})
            .drop_duplicates().sort_values(["TIPO", "CODIGO"], ignore_index=True))


# Anexos y parqueaderos no entran a la comparacion principal: no tienen
# PUNTCONS, el anexo guarda su valor en VALOANEX y no en VALORCONS, y el garaje
# se liquida por cupo. Cada uno se compara con su propia llave y en su unidad:
#   anexo     -> CLAVE DESTANEX_TIPOANEXO, VM2 de la T10 x area
#   garaje    -> LIQ_PARQUEADERO (VM2 por cupo x factor de area), destinos
#                007, 008, 036 y 037
#   deposito  -> VM2 por m2 x area, destinos 006 y 027
COLUMNAS_ANEXOS = ["TABLA_ORIGEN", "COMUNA", "USO_LADM", "DESTINOCONS",
                   "DESTANEX", "TIPOANEXO", "TIPO_PARQ", "AREA_CONST",
                   "VALOANEX", "VALORCONS", "VM2", "LIQ_PARQUEADERO"]
TABLAS_ANEXOS = ("T10_ANEXOS", "T12_PARQUEADEROS")


IDS_ANEXOS = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "CONSTRUCCION_ID"]


def anexos_y_parqueaderos(df_liq: pd.DataFrame | None = None,
                          con_identificadores: bool = False) -> pd.DataFrame:
    """Una fila por anexo o parqueadero, con las dos vigencias.

    Por defecto SIN identificadores, redondeado y reordenado: es el recorte
    publico de la app. Con con_identificadores=True trae ID_PREDIO, numero
    predial y area, con el valor exacto: es el detalle para revisar a mano, y
    NO puede salir del equipo."""
    columnas = COLUMNAS_ANEXOS + (IDS_ANEXOS if con_identificadores else [])
    if df_liq is not None:
        d = df_liq[[c for c in columnas if c in df_liq.columns]]
    else:
        import pyarrow.parquet as pq
        hay = set(pq.ParquetFile(CONFIG["parquet_liquidacion"]).schema_arrow.names)
        d = pd.read_parquet(CONFIG["parquet_liquidacion"],
                            columns=[c for c in columnas if c in hay])
    d = d[d["TABLA_ORIGEN"].astype(str).isin(TABLAS_ANEXOS)].copy()
    for c in ("AREA_CONST", "VALOANEX", "VALORCONS", "VM2", "LIQ_PARQUEADERO",
              "TIPOANEXO"):
        d[c] = (pd.to_numeric(d[c], errors="coerce") if c in d.columns
                else np.nan)

    es_anexo = d["TABLA_ORIGEN"].astype(str).eq("T10_ANEXOS").to_numpy()
    area = d["AREA_CONST"].to_numpy(dtype="float64")
    vm2 = d["VM2"].fillna(0).to_numpy(dtype="float64")
    destino = d["DESTINOCONS"].astype(str).str.strip().str.zfill(3)
    # Por destino y no por LIQ_PARQUEADERO: en el deposito esa columna llega en
    # 0, no vacia. Son los mismos destinos de actualizar_valores() en
    # Liquidacion_tablas.py.
    por_cupo = ~es_anexo & destino.isin(["007", "008", "036", "037"]).to_numpy()
    liq_com = np.where(por_cupo, d["LIQ_PARQUEADERO"].fillna(0), vm2 * area)
    # Sin valor de tabla no hay liquidacion que comparar: vacio, no una baja
    # de -100%.
    liq_com = np.where(vm2 > 0, liq_com, np.nan)
    vig_cat = np.where(es_anexo, d["VALOANEX"], d["VALORCONS"])
    f_com = factor_comercial(d).to_numpy()
    factor = CONFIG["factor_catastral"]

    destanex = d["DESTANEX"].astype(str).str.strip().str.zfill(3)
    tipo_anexo = d["TIPOANEXO"].astype("Int64").astype(str)
    tipo_parq = d["TIPO_PARQ"].astype(str).replace({"nan": "", "None": ""})
    tipo = np.where(es_anexo, tipo_anexo,
                    np.where(por_cupo, tipo_parq.where(tipo_parq != "", "Sin tipo"),
                             "Por m²"))

    out = pd.DataFrame({
        "FAMILIA": np.where(es_anexo, "ANEXOS", "PARQUEADEROS"),
        "TABLA_ORIGEN": d["TABLA_ORIGEN"].astype(str).to_numpy(),
        "COMUNA": d["COMUNA"].astype(str).str.strip().str.zfill(2).to_numpy(),
        "ACTUALIZACION": np.where(f_com == CONFIG["factor_comercial_act"],
                                  "ACT 2024-2025", "SIN ACTUALIZAR"),
        "ZONA": np.where(pd.to_numeric(d["COMUNA"], errors="coerce") > 22, "RURAL", "URBANO"),
        "USO_LADM": d["USO_LADM"].astype(str).to_numpy(),
        # La llave con que la tabla da el valor: DESTANEX_TIPO en el anexo, y
        # destino + tipo de parqueadero en la T12.
        "CLAVE": np.where(es_anexo, destanex + "_" + tipo_anexo,
                          destino + "_" + pd.Series(tipo, index=d.index)),
        "TIPO": tipo,
        "UNIDAD": np.where(por_cupo, "cupo", "m²"),
        # El valor que trae la tabla para esa llave: $/m2 o $/cupo, comercial.
        "VALOR_TABLA": vm2,
        "CON_VALOR": (vm2 > 0).astype(int),
        "VALOR_CAT_VIGENCIA": vig_cat,
        "VALOR_CAT_LIQ": liq_com * factor,
        "VALOR_COM_VIGENCIA": vig_cat / f_com,
        "VALOR_COM_LIQ": liq_com,
    })
    con_area = np.where(area > 0, area, np.nan)
    for b in ("CAT", "COM"):
        out[f"VM2_{b}_VIGENCIA"] = out[f"VALOR_{b}_VIGENCIA"] / con_area
        out[f"VM2_{b}_LIQ"] = out[f"VALOR_{b}_LIQ"] / con_area

    if con_identificadores:
        for c in IDS_ANEXOS:
            out.insert(IDS_ANEXOS.index(c), c, d[c].astype(str).to_numpy())
        out.insert(out.columns.get_loc("UNIDAD") + 1, "AREA", area)
        for pref in ("VALOR", "VM2"):
            for b in ("CAT", "COM"):
                vig = out[f"{pref}_{b}_VIGENCIA"]
                out[f"VARIACION_{pref}_{b}_PCT"] = (
                    (out[f"{pref}_{b}_LIQ"] / vig.where(vig > 0) - 1) * 100
                ).round(2)
        return out.sort_values(["FAMILIA", "COMUNA", "ID_PREDIO"],
                               kind="stable", ignore_index=True)

    # Como en los otros recortes publicos: el valor exacto es una llave igual
    # de buena que el ID, asi que sale redondeado y reordenado. Paso mas fino
    # que el del avaluo porque un anexo de pocos m2 vale menos de $100.000.
    for col, paso in {"VALOR_CAT_VIGENCIA": 10_000, "VALOR_CAT_LIQ": 10_000,
                      "VALOR_COM_VIGENCIA": 10_000, "VALOR_COM_LIQ": 10_000,
                      "VM2_CAT_VIGENCIA": 100, "VM2_CAT_LIQ": 100,
                      "VM2_COM_VIGENCIA": 100, "VM2_COM_LIQ": 100}.items():
        out[col] = (out[col] / paso).round() * paso
    # Por m2, lo liquidado ES el valor de la tabla: va exacto, para que cuadre
    # peso a peso con el Excel. No identifica a nadie, es igual para toda la
    # clave. (En el cupo no: dividido por el area, la delataria.)
    por_m2 = out["UNIDAD"].eq("m²") & out["CON_VALOR"].eq(1)
    out.loc[por_m2, "VM2_COM_LIQ"] = out.loc[por_m2, "VALOR_TABLA"]
    out.loc[por_m2, "VM2_CAT_LIQ"] = (out.loc[por_m2, "VALOR_TABLA"]
                                      * factor).round()
    for pref in ("VALOR", "VM2"):
        for b in ("CAT", "COM"):
            vig = out[f"{pref}_{b}_VIGENCIA"]
            out[f"VARIACION_{pref}_{b}_PCT"] = (
                (out[f"{pref}_{b}_LIQ"] / vig.where(vig > 0) - 1) * 100).round(2)
    return out.sort_values(["FAMILIA", "CLAVE", "COMUNA", "VM2_CAT_VIGENCIA"],
                           kind="stable", ignore_index=True)


def grupo_comunas(d: pd.DataFrame) -> pd.Series:
    """A que grupo pertenece la comuna de cada fila: 7C, 5C, 5C_N o 5C_E, los
    mismos nombres del filtro de la app. Rural y sin comuna: 'sin grupo'."""
    c = d["COMUNA"].astype(str).str.strip().str.zfill(2)
    return pd.Series(
        np.select([c.isin(CONFIG["comunas_7"]), c.isin(CONFIG["comunas_5c"]),
                   c.isin(CONFIG["comunas_5c_n"]), c.isin(CONFIG["comunas_5"])],
                  ["7C", "5C", "5C_N", "5C_E"], default="sin grupo"),
        index=d.index)


def crear_rango_variacion(valor, vigencia_base: int) -> str:
    """Clasifica una variacion porcentual con los rangos del detalle anterior."""
    if pd.isna(valor):
        return f"19. Sin comparación {vigencia_base}"
    if valor < -100:
        return "(1. Menor a menos 100%]"
    if valor <= -50:
        return "(2. Entre -100% y -50%]"
    if valor <= -30:
        return "(3. Entre -50% y -30%]"
    if valor <= -20:
        return "(4. Entre -30% y -20%]"
    if valor <= -10:
        return "(5. Entre -20% y -10%]"
    if valor < -5:
        return "(6. Entre -10% y -5%)"
    if valor < 0:
        return "(7. Entre -5% y 0%)"
    if valor == 0:
        return "[8. Igual a 0%]"
    if valor < 5:
        return "(9. Entre 0% y 5%)"
    if valor <= 10:
        return "(10. Entre 5% y 10%]"
    if valor <= 20:
        return "(11. Entre 10% y 20%]"
    if valor <= 50:
        return "(12. Entre 20% y 50%]"
    if valor <= 80:
        return "(13. Entre 50% y 80%]"
    if valor <= 100:
        return "(14. Entre 80% y 100%]"
    if valor <= 150:
        return "(15. Entre 100% y 150%]"
    if valor <= 200:
        return "(16. Entre 150% y 200%]"
    if valor <= 300:
        return "(17. Entre 200% y 300%]"
    return "(18. Mayor a 300%]"


def preparar(df: pd.DataFrame) -> pd.DataFrame:
    """Deja una fila por construccion con los dos VM2 comparables y su variacion."""
    d = df.copy()
    d["TABLA_ORIGEN"] = d["TABLA_ORIGEN"].astype(str)

    # Cuantas construcciones tiene el PREDIO COMPLETO.
    prefijos = tuple(p for p, _ in CONFIG["familias"])

    if "CONSTRUCCION_ID" in d.columns:
        es_const = d["TABLA_ORIGEN"] != "T10_ANEXOS"
        n_const = d.loc[es_const].groupby("ID_PREDIO")["CONSTRUCCION_ID"].nunique()
        d["N_CONST_PREDIO"] = d["ID_PREDIO"].map(n_const).fillna(0).astype(int)

        # Cuantas de esas se liquidan por alguna de las tablas activas.
        vm2 = pd.to_numeric(d["VM2"], errors="coerce").fillna(0) if "VM2" in d.columns             else pd.Series(0, index=d.index)
        con_tabla = es_const & d["TABLA_ORIGEN"].str.startswith(prefijos) & (vm2 > 0)
        n_ok = (d.loc[con_tabla].groupby("ID_PREDIO")["CONSTRUCCION_ID"].nunique())
        d["N_CONST_CON_TABLA"] = d["ID_PREDIO"].map(n_ok).fillna(0).astype(int)
        d["PREDIO_COMPLETO"] = (
            (d["N_CONST_PREDIO"] > 0)
            & (d["N_CONST_CON_TABLA"] == d["N_CONST_PREDIO"])).astype(int)

    # Predios con alguna construccion de destino especial: hoy ese predio no se
    # valora por tabla, asi que sale entero. Se marca AQUI y no en las reglas
    # porque esas construcciones salen de la liquidacion con TABLA_ORIGEN =
    # ESPECIALES, y para cuando se recorta a las familias ya no estan: mirandolo
    # despues, el predio pareceria normal.
    if {"DESTINOCONS", "ID_PREDIO"} <= set(d.columns):
        destino = d["DESTINOCONS"].astype(str).str.strip().str.zfill(3)
        predios_esp = set(d.loc[destino.isin(CONFIG["destinos_especiales"]),
                                "ID_PREDIO"])
        d["PREDIO_DESTINO_ESPECIAL"] = d["ID_PREDIO"].isin(predios_esp).astype(int)
    else:
        d["PREDIO_DESTINO_ESPECIAL"] = 0

    # La marca ESPECIAL de la base de convencionales, subida a nivel PREDIO: si
    # UNA sola de sus construcciones viene marcada, el predio queda marcado y la
    # marca baja a todas sus construcciones.
    #
    # NO excluye ni cambia la liquidacion: es informativa, para poder identificar
    # esos predios en el detalle. Se calcula aqui, antes de recortar a las
    # familias, para que cuente tambien las construcciones especiales que salen
    # con TABLA_ORIGEN = ESPECIALES y no llegarian al recorte.
    if {"ESPECIAL", "ID_PREDIO"} <= set(d.columns):
        marcada = pd.to_numeric(d["ESPECIAL"], errors="coerce").fillna(0) == 1
        predios_marcados = set(d.loc[marcada, "ID_PREDIO"])
        d["PREDIO_ESPECIAL"] = d["ID_PREDIO"].isin(predios_marcados).astype(int)
    else:
        d["PREDIO_ESPECIAL"] = 0

    total = len(d)
    d = d[d["TABLA_ORIGEN"].str.startswith(prefijos)].copy()
    print(f"   Construcciones en {', '.join(prefijos)}: {len(d):,} "
          f"(de {total:,} liquidadas)")
    if d.empty:
        return d

    for c in ["ACONCONS", "AREA_CONST", "VALORCONS", "VM2", "VM2_MOD",
              "VM2_ESP_2026", "VTER", "VALOANEX", "VANEXO", "AVALPRED",
              "PUNTCONS"]:
        if c in d.columns:
            d[c] = pd.to_numeric(d[c], errors="coerce")

    # Solo el VM2 que salio de la TABLA DE VALOR.
    solo_esp = (int(((d["VM2"] <= 0) & (d["VM2_ESP_2026"] > 0)).sum())
                if "VM2_ESP_2026" in d.columns else 0)

    # --- Las dos bases, calculadas siempre ----------------------------------
    factor = CONFIG["factor_catastral"]
    d["F_COMERCIAL"] = factor_comercial(d)
    d["ACTUALIZACION"] = np.where(
        d["F_COMERCIAL"] == CONFIG["factor_comercial_act"],
        "ACT 2024-2025", "SIN ACTUALIZAR")
    d["ZONA"] = np.where(pd.to_numeric(d["COMUNA"], errors="coerce") > 22, "RURAL", "URBANO")

    d["VM2_COM_LIQ"] = d["VM2"]                                  # comercial, 2027
    d["VM2_CAT_LIQ"] = d["VM2_COM_LIQ"] * factor                 # catastral, 2027
    d["VM2_CAT_VIGENCIA"] = d["VALORCONS"] / d["ACONCONS"]       # catastral, hoy
    d["VM2_COM_VIGENCIA"] = d["VM2_CAT_VIGENCIA"] / d["F_COMERCIAL"]  # com., hoy

    # Cuantas se caen por familia por no tener VM2 de tabla.
    sin_vm2 = d.loc[d["VM2_CAT_LIQ"] <= 0, "TABLA_ORIGEN"]
    por_familia = {}
    for prefijo, _ in CONFIG["familias"]:
        n = int(sin_vm2.str.startswith(prefijo).sum())
        if n:
            por_familia[prefijo] = n

    antes = len(d)
    d, descartes = filtrar_comparables(d)
    d.attrs["excluidas_sin_vm2"] = por_familia
    d.attrs["descartes"] = descartes
    print(f"   Comparables (predio con TODAS sus construcciones valoradas por "
          f"tabla en las dos vigencias): {len(d):,} de {antes:,}")
    for motivo, n in descartes.items():
        if n:
            print(f"      - {motivo}: {n:,}")
    if solo_esp:
        print(f"      (de las que no traen VM2 de tabla, {solo_esp:,} si tienen "
              f"valor especial 2026; tampoco entran)")
    if d.empty:
        return d

    # La variacion en comercial NO es la misma que en catastral: otro factor.
    for base in ("_CAT", "_COM"):
        vig, liq = f"VM2{base}_VIGENCIA", f"VM2{base}_LIQ"
        d[f"DIF{base}_ABS"] = d[liq] - d[vig]
        d[f"VARIACION{base}_PCT"] = d[f"DIF{base}_ABS"] / d[vig] * 100

    # Sentido, tolerancia y rangos van sobre la base que se este reportando.
    activa = serie("VM2")
    d["VARIACION_PCT_ABS"] = d[activa["var"]].abs()
    d["SENTIDO"] = np.select(
        [d[activa["dif"]] > 0, d[activa["dif"]] < 0],
        ["SUBE con la liquidacion", "BAJA con la liquidacion"], default="IGUAL")
    d["FUERA_TOLERANCIA"] = d["VARIACION_PCT_ABS"] > CONFIG["tolerancia_pct"]
    d["RANGO_VARIACION"] = pd.cut(
        d[activa["var"]],
        bins=[-np.inf, -50, -25, -10, 10, 25, 50, np.inf],
        labels=["baja mas de 50%", "baja 25-50%", "baja 10-25%",
                "estable (±10%)", "sube 10-25%", "sube 25-50%", "sube mas de 50%"])

    # Valor total de la construccion: el area por el VM2.
    d["VALORCONS_COM_LIQ"] = d["AREA_CONST"] * d["VM2_COM_LIQ"]
    d["VALORCONS_CAT_LIQ"] = d["VALORCONS_COM_LIQ"] * factor
    d["VALORCONS_CAT_VIGENCIA"] = d["VALORCONS"]
    d["VALORCONS_COM_VIGENCIA"] = d["VALORCONS"] / d["F_COMERCIAL"]
    for base in ("_CAT", "_COM"):
        vig, liq = f"VALORCONS{base}_VIGENCIA", f"VALORCONS{base}_LIQ"
        d[f"DIF_VALORCONS{base}"] = d[liq] - d[vig]
        d[f"VARIACION_VALORCONS{base}_PCT"] = (d[f"DIF_VALORCONS{base}"]
                                               / d[vig] * 100)

    # Llave de los bloques del reporte: tabla + actividad economica de la ZHF.
    d["GRUPO_COMUNAS"] = grupo_comunas(d)
    d["ACTIVIDAD_ECONOMICA"] = actividad_economica(d)
    # Solo rural: clasificacion del suelo y area de manejo de la ZHF rural.
    import reglas_rurales
    rural = d["ZONA"].eq("RURAL") if "ZONA" in d.columns else \
        pd.to_numeric(d["COMUNA"], errors="coerce").gt(22)
    zhf = d["ZHF"] if "ZHF" in d.columns else pd.Series("", index=d.index)
    d["CLASIFICACION_SUELO"] = reglas_rurales.clasificacion_suelo(zhf).where(rural, "")
    d["AREA_MANEJO"] = reglas_rurales.area_manejo(zhf).where(rural, "")
    d["CLAVE"] = d["TABLA_ORIGEN"] + "_" + d["ACTIVIDAD_ECONOMICA"]
    d["TABLA_VALOR"] = tabla_valor_usada(d)
    d["INST_LIQ_RESIDENCIAL"] = (d["TABLA_VALOR_RESIDENCIAL"].fillna("").astype(str).ne("").astype(int)
                                 if "TABLA_VALOR_RESIDENCIAL" in d.columns else 0)
    print(f"   Bloques (tabla x actividad): {d['CLAVE'].nunique()}")
    return d


def filtrar_comparables(d: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Deja solo lo comparable contra la tabla; devuelve (df, motivos de descarte)."""
    def _marca(col: str) -> pd.Series:
        """La columna leida como bandera 0/1; todo en False si no viene."""
        if col not in d.columns:
            return pd.Series(False, index=d.index)
        return pd.to_numeric(d[col], errors="coerce").fillna(0) == 1

    def _falta(col: str) -> pd.Series:
        """True donde la columna no es un numero positivo."""
        if col not in d.columns:
            return pd.Series(False, index=d.index)
        return ~(pd.to_numeric(d[col], errors="coerce") > 0)

    reglas = []
    if "PREDIO_DESTINO_ESPECIAL" in d.columns:
        reglas.append(("el predio tiene una construccion de destino especial ("
                       + ", ".join(CONFIG["destinos_especiales"]) + "): no se "
                       "valora por tabla",
                       d["PREDIO_DESTINO_ESPECIAL"] == 1))
    if CONFIG["solo_predios_sin_anexo"] and "VANEXO" in d.columns:
        # VANEXO es el total del PREDIO, repetido en cada una de sus
        # construcciones, asi que mirar la fila basta para saber si el predio
        # tiene anexo.
        anexo = pd.to_numeric(d["VANEXO"], errors="coerce").fillna(0)
        reglas.append(("el predio tiene anexo: su valor no se revalora, asi "
                       "que el valor construido total y el avaluo no son "
                       "comparables", anexo > 0))
    if CONFIG["solo_predios_completos"] and "PREDIO_COMPLETO" in d.columns:
        reglas.append(("el predio tiene construcciones sin valor de tabla "
                       "(su valor total saldria incompleto)",
                       d["PREDIO_COMPLETO"] != 1))
    # Lo que se liquida por modelo no dice nada de la tabla que se revisa.
    if CONFIG["usos_por_modelo"] and "USO_LADM" in d.columns:
        cond = (pd.to_numeric(d["CONDICION"], errors="coerce")
                if "CONDICION" in d.columns
                else pd.Series(np.nan, index=d.index))
        uso = d["USO_LADM"].astype(str)
        por_modelo = pd.Series(False, index=d.index)
        for nombre, condicion_tabla in CONFIG["usos_por_modelo"].items():
            por_modelo |= (uso == nombre) & (cond != condicion_tabla)
        # Lo que de verdad quedo por tabla no se descarta por su uso: en lo
        # rural Comercio_en_PH y Oficinas_Consultorios_en_PH van por tabla
        # (reglas_rurales.RURAL_PH_COMO_NO_PH) y se perdian 151 comparables.
        if "TABLA_ORIGEN" in d.columns:
            por_modelo &= d["TABLA_ORIGEN"].astype(str).eq("MODELO")
        reglas.append(("se liquida por modelo, no por tabla ("
                       + ", ".join(f"{u} salvo CONDICION {c}"
                                   for u, c in CONFIG["usos_por_modelo"].items())
                       + ")", por_modelo))

    reglas += [
        ("sin area de construccion (ACONCONS <= 0)", _falta("ACONCONS")),
        ("sin valor de construccion en la base (VALORCONS <= 0)",
         _falta("VALORCONS")),
        ("sin puntaje de construccion (PUNTCONS <= 0)", _falta("PUNTCONS")),
        ("sin VM2 de tabla en 2026 (VM2 <= 0)", _falta("VM2_CAT_LIQ")),
    ]

    if CONFIG["solo_valor_de_tabla"]:
        if "METODO_LIQUIDACION" in d.columns:
            metodo = d["METODO_LIQUIDACION"].astype(str).str.strip().str.upper()
            validos = [m.upper() for m in CONFIG["metodos_de_tabla"]]
            fuera_metodo = ~metodo.isin(validos)
        else:
            fuera_metodo = pd.Series(False, index=d.index)
        # ESPECIAL y ESPECIAL_2026 ya no excluyen: las dos marcas vienen del
        # Excel de construcciones especiales, ajeno al proceso. Lo unico
        # especial hoy son los predios con destino 020 o 023, y eso se decide
        # arriba, con el destino de la base.
        reglas += [
            ("predio no liquidado por tabla (METODO_LIQUIDACION INTEGRAL/MIXTO)",
             fuera_metodo),
        ]

    vivos = pd.Series(True, index=d.index)
    motivos: dict[str, int] = {}
    for motivo, fuera in reglas:
        cae = vivos & fuera.fillna(True)
        motivos[motivo] = int(cae.sum())
        vivos &= ~cae
    return d[vivos].copy(), motivos


def actividad_economica(d: pd.DataFrame) -> pd.Series:
    """RESIDENCIAL / COMERCIAL / INDUSTRIAL / OTRAS segun la tipologia de la ZHF."""
    indice = d.index
    codigo = pd.Series("", index=indice, dtype=object)
    if "ZHF" in d.columns:
        z = d["ZHF"].astype(str).str.strip()
        # Menos de 11 caracteres no es un codigo de ZHF (hay filas en '0')
        usable = z.str.len() >= 11
        codigo = codigo.mask(usable, z.str[-3:])
    if "TIPOLOGIA_ZHF" in d.columns:
        respaldo = d["TIPOLOGIA_ZHF"].astype(str).str.strip().str.zfill(3)
        codigo = codigo.where(codigo != "", respaldo)

    condiciones = [codigo.isin(v) for v in ACTIVIDAD_ZHF.values()]
    act = pd.Series(np.select(condiciones, list(ACTIVIDAD_ZHF), default="OTRAS"),
                    index=indice)
    # Lo rural no tiene tipologia urbana: su actividad es el uso de la ZHF
    # rural (2 ultimos digitos), con la descripcion del dominio rural.
    if "COMUNA" in d.columns and "ZHF" in d.columns:
        rural = pd.to_numeric(d["COMUNA"], errors="coerce") > 22
        if rural.any():
            import reglas_rurales
            act = act.where(~rural, reglas_rurales.actividad_rural(d["ZHF"]))
    return act


def preparar_avaluo(d: pd.DataFrame) -> pd.DataFrame:
    """Avaluo POR PREDIO: una fila por predio, no una por construccion."""
    col_anexo = "VANEXO" if "VANEXO" in d.columns else "VALOANEX"
    faltan = [c for c in ("VTER", col_anexo) if c not in d.columns]
    if faltan or d.empty:
        if faltan:
            print(f"   (sin columnas {faltan}: no se compara avaluo)")
        return pd.DataFrame()

    d = d.copy()
    d["VTER"] = pd.to_numeric(d["VTER"], errors="coerce").fillna(0)
    d[col_anexo] = pd.to_numeric(d[col_anexo], errors="coerce").fillna(0)

    # --- La tabla dominante del predio: la de la construccion mas grande -----
    area = (pd.to_numeric(d["AREA_CONST"], errors="coerce").fillna(0)
            if "AREA_CONST" in d.columns else pd.Series(0, index=d.index))
    # Con empate de area gana la primera por CONSTRUCCION_ID: sin desempate,
    # sort_values (no estable) elegia segun el orden de las filas y la tabla
    # del predio cambiaba de una corrida a otra sin que cambiara nada.
    desempate = ["CONSTRUCCION_ID"] if "CONSTRUCCION_ID" in d.columns else []
    principal = (d.assign(_A=area)
                  .sort_values(["_A"] + desempate, ascending=[False] + [True] * len(desempate),
                               kind="stable")
                  .drop_duplicates("ID_PREDIO")
                  .set_index("ID_PREDIO"))

    # --- Lo que se suma y lo que se toma una sola vez ------------------------
    suma = ["VALORCONS", "VALORCONS_CAT_LIQ", "VALORCONS_COM_LIQ"]
    if "AREA_CONST" in d.columns:
        suma.append("AREA_CONST")
    una_vez = [c for c in ("VTER", col_anexo, "AVALPRED", "F_COMERCIAL",
                           "COMUNA", "ZONA", "GRUPO_COMUNAS", "ACTUALIZACION",
                           "ESTRPRED", "NUMERO_PREDIAL_NACIONAL",
                           "N_CONST_PREDIO", "PREDIO_ESPECIAL",
                           "METODO_LIQUIDACION")
               if c in d.columns]

    g = d.groupby("ID_PREDIO", sort=False)
    uni = pd.concat(
        [g[suma].sum(),
         g[una_vez].first(),
         g["TABLA_ORIGEN"].nunique().rename("N_TABLAS_PREDIO")],
        axis=1)
    # El cambio de tipologia NO se toma de la construccion dominante como los de
    # abajo: basta con que UNA se haya movido de zona para que el predio deje de
    # servir como comparacion limpia, asi que se marca el predio entero.
    # Marcas por fila y un any() por predio: con un lambda en el agg eran
    # ~276 mil llamadas a Python (~165 s).
    if "CAMBIO_TIPOLOGIA" in d.columns:
        hay = (pd.DataFrame({"ID_PREDIO": d["ID_PREDIO"],
                             "UNO": d["CAMBIO_TIPOLOGIA"] == "1",
                             "SIN": d["CAMBIO_TIPOLOGIA"] == "SIN COMPARACIÓN"})
                 .groupby("ID_PREDIO", sort=False)[["UNO", "SIN"]].any())
        uni["CAMBIO_TIPOLOGIA"] = pd.Series(
            np.where(hay["UNO"], "1",
                     np.where(hay["SIN"], "SIN COMPARACIÓN", "0")),
            index=hay.index)

    # Mismos nombres que a nivel construccion, pero de la construccion dominante.
    for c in ("TABLA_ORIGEN", "ACTIVIDAD_ECONOMICA", "CLAVE", "USO_LADM",
              "CONDICION", "CLASIFICACION_SUELO", "AREA_MANEJO"):
        if c in principal.columns:
            uni[c] = principal[c]
    uni = uni.reset_index()

    varias = int((uni["N_CONST_PREDIO"] > 1).sum()) if "N_CONST_PREDIO" in uni else 0
    mixtos = int((uni["N_TABLAS_PREDIO"] > 1).sum())
    print(f"   Avaluo: {len(uni):,} predios"
          + (f" ({varias:,} con mas de una construccion, sumadas)" if varias
             else " (todos de una sola construccion)"))
    if mixtos:
        print(f"      (de esos, {mixtos:,} mezclan mas de una tabla; se "
              f"clasifican por la construccion de mayor area)")
    if uni.empty:
        return uni

    anexo = uni[col_anexo]

    # --- El anexo, a los dos lados -------------------------------------------
    if CONFIG["liquidar_anexos"] and "VANEXO_LIQ" in uni.columns:
        anexo_liq = pd.to_numeric(uni["VANEXO_LIQ"], errors="coerce").fillna(0)
        anexo_liq_com = anexo_liq                    # ya viene comercial
    else:
        anexo_liq = anexo
        anexo_liq_com = anexo / uni["F_COMERCIAL"]

    # --- Terreno de la liquidacion: lo arma avaluo_liquidacion -------------
    # ZHG nueva (o el VTER de la base) y cero si el metodo no lleva terreno.
    import avaluo_liquidacion
    f_ter = CONFIG["factor_comercial_terreno"]
    metodo = (uni["METODO_LIQUIDACION"] if "METODO_LIQUIDACION" in uni.columns
              else pd.Series("", index=uni.index))
    ter = avaluo_liquidacion.terreno_liquidacion(
        uni["ID_PREDIO"], uni["VTER"], metodo, avaluo_liquidacion.terreno_zhg())
    uni["VTER_CAT_BASE"] = uni["VTER"]
    uni["VTER_COM_BASE"] = uni["VTER"] / f_ter
    uni["VTER_COM_LIQ"] = ter["TERRENO_COM"]
    uni["VTER_CAT_LIQ"] = ter["TERRENO_CAT"]
    uni["ORIGEN_TERRENO_LIQ"] = ter["ORIGEN_TERRENO"]
    # Cuanto cambia el terreno frente a la base, en puntos enteros (5 = 5%).
    uni["INCREMENTO_TERRENO_PCT"] = (
        (uni["VTER_CAT_LIQ"] / uni["VTER_CAT_BASE"] - 1) * 100).round(0).where(
        ter["ORIGEN_TERRENO"].eq("ZHG") & (uni["VTER_CAT_BASE"] > 0))
    print(f"   Terreno 2027: " + ", ".join(
        f"{k} {v:,}" for k, v in ter["ORIGEN_TERRENO"].value_counts().items()))

    # --- Catastral: los tres componentes tal como los trae la base ----------
    uni["AVALUO_CAT_VIGENCIA"] = uni["VTER_CAT_BASE"] + uni["VALORCONS"] + anexo
    uni["AVALUO_CAT_LIQ"] = (uni["VTER_CAT_LIQ"] + uni["VALORCONS_CAT_LIQ"]
                             + anexo_liq)

    # --- Comercial: cada componente dividido por su factor -------------------
    f_com = uni["F_COMERCIAL"]
    uni["AVALUO_COM_VIGENCIA"] = (uni["VTER_COM_BASE"] + anexo / f_com
                                  + uni["VALORCONS"] / f_com)
    uni["AVALUO_COM_LIQ"] = (uni["VTER_COM_LIQ"] + anexo_liq_com
                             + uni["VALORCONS_COM_LIQ"])

    # --- Valor construido del predio, en las dos bases -----------------------
    uni["VALORCONS_CAT_VIGENCIA"] = uni["VALORCONS"]
    uni["VALORCONS_COM_VIGENCIA"] = uni["VALORCONS"] / f_com
    for base in ("_CAT", "_COM"):
        vig, liq = f"VALORCONS{base}_VIGENCIA", f"VALORCONS{base}_LIQ"
        uni[f"DIF_VALORCONS{base}"] = uni[liq] - uni[vig]
        uni[f"VARIACION_VALORCONS{base}_PCT"] = np.where(
            uni[vig] > 0, uni[f"DIF_VALORCONS{base}"] / uni[vig] * 100, np.nan)

    for base in ("_CAT", "_COM"):
        vig, liq = f"AVALUO{base}_VIGENCIA", f"AVALUO{base}_LIQ"
        uni[f"DIF_AVALUO{base}"] = uni[liq] - uni[vig]
        uni[f"VARIACION_AVALUO{base}_PCT"] = np.where(
            uni[vig] > 0, uni[f"DIF_AVALUO{base}"] / uni[vig] * 100, np.nan)

    # Control: el avaluo reconstruido deberia parecerse al AVALPRED de la base.
    # Si no se parece, la base trae componentes que aqui no se estan sumando.
    if "AVALPRED" in uni.columns:
        ap = pd.to_numeric(uni["AVALPRED"], errors="coerce")
        ok = ap > 0
        if ok.any():
            desvio = ((uni.loc[ok, "AVALUO_CAT_VIGENCIA"] - ap[ok]).abs() / ap[ok])
            print(f"   (control: el avaluo reconstruido queda a menos de 1% del "
                  f"AVALPRED de la base en {(desvio <= 0.01).mean() * 100:.1f}% "
                  f"de los predios)")
    return uni


# =====================================================================
# TABLAS DEL REPORTE
# =====================================================================
def resumen_por_tabla(d: pd.DataFrame) -> pd.DataFrame:
    """Una fila por tabla de liquidacion: cuanto se mueve y cuanto se sale."""
    if d.empty:
        return pd.DataFrame()
    s = serie("VM2")
    g = d.groupby("TABLA_ORIGEN")
    out = pd.DataFrame({
        "CONSTRUCCIONES": g.size(),
        "PREDIOS": g["ID_PREDIO"].nunique(),
        "VM2_VIGENCIA_P50": g[s["vig"]].median(),
        "VM2_LIQ_P50": g[s["liq"]].median(),
        "VAR_PCT_P50": g[s["var"]].median(),
        "VAR_PCT_PROM": g[s["var"]].mean(),
        "PCT_SUBEN": g[s["dif"]].apply(lambda x: (x > 0).mean() * 100),
        "PCT_BAJAN": g[s["dif"]].apply(lambda x: (x < 0).mean() * 100),
        "FUERA_TOLERANCIA": g["FUERA_TOLERANCIA"].sum(),
        "IMPACTO_TOTAL": g[serie("VALORCONS")["dif"]].sum(),
    })
    out["PCT_FUERA_TOLERANCIA"] = out["FUERA_TOLERANCIA"] / out["CONSTRUCCIONES"] * 100
    return out.reset_index()


def bloques_percentiles(d: pd.DataFrame, col_vig: str, col_liq: str,
                        nombres: tuple[str, str, str]) -> dict:
    """Un DataFrame de percentiles por bloque (tabla x actividad economica)."""
    bloques = {}
    if d.empty:
        return bloques
    c_base, c_liq, c_var = nombres
    minimo = CONFIG["min_predios_bloque"]
    chicos = []
    for clave, s in d.groupby("CLAVE"):
        v = pd.to_numeric(s[col_vig], errors="coerce").dropna()
        l = pd.to_numeric(s[col_liq], errors="coerce").dropna()
        predios = int(s["ID_PREDIO"].nunique())
        if v.empty or l.empty:
            continue
        if predios < minimo:
            chicos.append(f"{clave} (n={predios})")
            continue
        filas = []
        for p in CONFIG["percentiles"]:
            pv, pl = float(np.percentile(v, p)), float(np.percentile(l, p))
            filas.append({
                "PERCENTIL": f"{p}%",
                c_base: pv,
                c_liq: pl,
                # Fraccion y no porcentaje: Excel la formatea con 0.0%.
                c_var: (pl / pv - 1) if pv else np.nan,
                "NUM_PREDIOS": int(round(p / 100 * predios)),
            })
        bloques[str(clave)] = pd.DataFrame(filas)
    if chicos:
        print(f"      (bloques con menos de {minimo} predios, no se abren: "
              f"{', '.join(chicos)})")
    return bloques


def resumen_general(d: pd.DataFrame, aval: pd.DataFrame) -> pd.DataFrame:
    """La hoja General: una fila por tabla y actividad."""
    if d.empty:
        return pd.DataFrame()

    s_vm2, s_aval = serie("VM2"), serie("AVALUO")
    g = d.groupby(["TABLA_ORIGEN", "ACTIVIDAD_ECONOMICA"])
    out = pd.DataFrame({
        "TOTAL": g.size(),
        "PREDIOS": g["ID_PREDIO"].nunique(),
        "BAJARON": g[s_vm2["dif"]].apply(lambda x: int((x < 0).sum())),
        "SUBIERON": g[s_vm2["dif"]].apply(lambda x: int((x > 0).sum())),
        "VARIACION_VM2_P50": g[s_vm2["var"]].median().round(1),
    })
    out["%_BAJARON"] = (out["BAJARON"] / out["TOTAL"] * 100).round(1)
    out["%_SUBIERON"] = (out["SUBIERON"] / out["TOTAL"] * 100).round(1)

    if aval is not None and not aval.empty:
        ga = aval.groupby(["TABLA_ORIGEN", "ACTIVIDAD_ECONOMICA"])
        out["PREDIOS_AVALUO"] = ga.size()
        out["BAJARON_AVALUO"] = ga[s_aval["dif"]].apply(
            lambda x: int((x < 0).sum()))
        out["VARIACION_AVALUO_P50"] = ga[s_aval["var"]].median().round(1)
        out["%_BAJARON_AVALUO"] = (out["BAJARON_AVALUO"]
                                   / out["PREDIOS_AVALUO"] * 100).round(1)

    out = out.reset_index().rename(columns={"TABLA_ORIGEN": "CATEGORIA"})
    orden = ["CATEGORIA", "ACTIVIDAD_ECONOMICA", "TOTAL", "PREDIOS",
             "BAJARON", "%_BAJARON", "SUBIERON", "%_SUBIERON",
             "VARIACION_VM2_P50", "PREDIOS_AVALUO", "BAJARON_AVALUO",
             "%_BAJARON_AVALUO", "VARIACION_AVALUO_P50"]
    return out[[c for c in orden if c in out.columns]]


def conclusiones(d: pd.DataFrame, aval: pd.DataFrame) -> list[tuple[str, str]]:
    """La hoja Conclusiones, redactada con los numeros de la corrida."""
    filas: list[tuple[str, str]] = []
    v_base, v_liq = CONFIG["vigencia_base"], CONFIG["vigencia_liq"]

    def _lectura(sub: pd.DataFrame, col_var: str, unidad: str) -> str:
        var = pd.to_numeric(sub[col_var], errors="coerce").dropna()
        if var.empty:
            return "sin datos suficientes."
        p50 = var.median()
        baja = (var < 0).mean() * 100
        # Medio punto de decima no es "sube": con volumenes de este tamano la
        # mediana casi nunca da cero exacto y decirlo asi seria sobreleer.
        sentido = (f"practicamente no se mueve frente a la vigencia {v_base}"
                   if abs(p50) < 0.05
                   else f"queda por debajo de la vigencia {v_base}" if p50 < 0
                   else f"queda por encima de la vigencia {v_base}")
        # Que categoria se mueve mas, para no dejar la conclusion solo en el promedio.
        por_cat = sub.groupby("CLAVE")[col_var].median().sort_values()
        extremos = ""
        if len(por_cat) > 1:
            extremos = (f" El extremo bajo es {por_cat.index[0]} "
                        f"({por_cat.iloc[0]:+.2f}%) y el alto "
                        f"{por_cat.index[-1]} ({por_cat.iloc[-1]:+.2f}%).")
        return (f"*El valor de la vigencia {v_liq} {sentido}: variacion mediana "
                f"caso a caso {p50:+.2f}% sobre {len(var):,} {unidad}, y baja "
                f"en el {baja:.1f}% de los casos.{extremos}")

    filas.append(("VM2 CATASTRAL", ""))
    for prefijo, familia in CONFIG["familias"]:
        sub = d[d["TABLA_ORIGEN"].str.startswith(prefijo)]
        if sub.empty:
            continue
        filas.append((familia,
                      _lectura(sub, serie("VM2")["var"], "construcciones")))
    filas.append(("TOTAL",
                  _lectura(d, serie("VM2")["var"], "construcciones")))

    if aval is not None and not aval.empty:
        filas.append(("AVALUO CATASTRAL", ""))
        for prefijo, familia in CONFIG["familias"]:
            sub = aval[aval["TABLA_ORIGEN"].str.startswith(prefijo)]
            if sub.empty:
                continue
            filas.append((familia,
                          _lectura(sub, serie("AVALUO")["var"], "predios")))
        filas.append(("TOTAL",
                      _lectura(aval, serie("AVALUO")["var"], "predios")))
        filas.append(("NOTA", "*El avaluo solo se lee en predios de una sola "
                              "construccion: en los de varias, el terreno y el "
                              "anexo no se pueden repartir por tabla."))
    return filas


def seleccion_por_comuna(d: pd.DataFrame) -> pd.DataFrame:
    """Que quedo seleccionado y donde esta: una fila por comuna."""
    if d.empty or "COMUNA" not in d.columns:
        return pd.DataFrame()
    s = serie("VM2")
    g = d.groupby("COMUNA")
    out = pd.DataFrame({
        "CONSTRUCCIONES": g.size(),
        "PREDIOS": g["ID_PREDIO"].nunique(),
        "ACTUALIZACION": g["ACTUALIZACION"].first(),
        "FACTOR_COMERCIAL": g["F_COMERCIAL"].first(),
        "T1_RESIDENCIAL": g["TABLA_ORIGEN"].apply(
            lambda x: int(x.str.startswith("T1_RESIDENCIAL").sum())),
        "T2_EDIFICIOS": g["TABLA_ORIGEN"].apply(
            lambda x: int(x.str.startswith("T2_EDIFICIOS").sum())),
        "VM2_VIGENCIA_P50": g[s["vig"]].median().round(0),
        "VM2_LIQ_P50": g[s["liq"]].median().round(0),
        "VAR_PCT_P50": g[s["var"]].median().round(2),
        "PCT_BAJAN": g[s["dif"]].apply(lambda x: round((x < 0).mean() * 100, 1)),
    })
    out["%_DEL_TOTAL"] = (out["CONSTRUCCIONES"] / len(d) * 100).round(2)
    return out.reset_index().sort_values("CONSTRUCCIONES", ascending=False)


def rangos_variacion(d: pd.DataFrame) -> pd.DataFrame:
    """Como se reparten las construcciones entre los rangos de variacion."""
    if d.empty:
        return pd.DataFrame()
    t = (pd.crosstab(d["TABLA_ORIGEN"], d["RANGO_VARIACION"])
           .reset_index().rename_axis(None, axis=1))
    cols = [c for c in t.columns if c != "TABLA_ORIGEN"]
    t["TOTAL"] = t[cols].sum(axis=1)
    return t


# =====================================================================
# EXCEL
# =====================================================================
def _sin_tildes(texto: str) -> str:
    """Para comparar encabezados sin depender de si traen tilde."""
    return (str(texto).upper()
            .replace("Á", "A").replace("É", "E").replace("Í", "I")
            .replace("Ó", "O").replace("Ú", "U"))


def _hoja_bloques(libro, hoja, bloques: dict) -> None:
    """Escribe un bloque por tabla y actividad: titulo, encabezados y percentiles."""
    f_tit = libro.add_format({"bold": True, "font_size": 12})
    f_head = libro.add_format({"bold": True, "align": "center", "valign": "vcenter",
                               "text_wrap": True, "border": 1, "bg_color": "#DDEBF7"})
    base = {"align": "center", "valign": "vcenter", "border": 1}
    f_txt = libro.add_format(base)
    f_money = libro.add_format({**base, "num_format": '"$"#,##0'})
    f_pct = libro.add_format({**base, "num_format": "0.0%"})
    f_int = libro.add_format({**base, "num_format": "#,##0"})

    def _formato(col: str):
        c = _sin_tildes(col)
        if "VARIACION" in c:
            return f_pct
        if "PREDIOS" in c:
            return f_int
        if "VM2" in c or "AVALUO" in c:
            return f_money
        return f_txt

    hoja.hide_gridlines(2)
    fila = 0
    for _, claves in _por_tabla(bloques):
        col, alto = 0, 0
        for clave in claves:
            df = bloques[clave]
            hoja.write(fila, col, clave, f_tit)
            for j, h in enumerate(df.columns):
                hoja.write(fila + 1, col + j, str(h), f_head)
                hoja.set_column(col + j, col + j, 17)
            for r, (_, row) in enumerate(df.iterrows(), start=2):
                for j, h in enumerate(df.columns):
                    v = row[h]
                    if pd.isna(v):
                        hoja.write_blank(fila + r, col + j, None, _formato(h))
                    else:
                        hoja.write(fila + r, col + j, v, _formato(h))
            alto = max(alto, 2 + len(df))
            col += len(df.columns) + 1        # una columna de aire entre bloques
        fila += alto + 3                      # y tres filas entre tablas


def _por_tabla(claves) -> list:
    """Agrupa las claves por numero de tabla (T1, T2, ...) y las devuelve ordenadas."""
    grupos: dict = {}
    for clave in claves:
        m = re.match(r"T(\d+)", str(clave))
        grupos.setdefault(int(m.group(1)) if m else 999, []).append(str(clave))
    return [(n, sorted(v)) for n, v in sorted(grupos.items())]


def _hoja_graficos(libro, hoja, secciones: dict, ancho_px: int = 430,
                   por_fila: int = 3) -> None:
    """Pega los PNG en grilla, con el nombre del bloque encima de cada imagen."""
    f_sec = libro.add_format({"bold": True, "font_size": 14, "font_color": "#2F5496"})
    f_tit = libro.add_format({"bold": True, "font_size": 9})
    ANCHO_COL = 12                       # caracteres; ~89 px
    PX_COL = ANCHO_COL * 7.5
    hoja.hide_gridlines(2)

    fila = 0
    for titulo, imagenes in secciones.items():
        imagenes = [(n, r) for n, r in imagenes if os.path.exists(r)]
        if not imagenes:
            continue
        hoja.write(fila, 0, f"GRÁFICOS {titulo}", f_sec)
        fila += 2
        col = 0
        alto_fila_bloque = 0
        for k, (nombre, ruta) in enumerate(imagenes):
            ancho_px_img, alto_px_img = _png_tamano(ruta)
            escala = ancho_px / ancho_px_img
            hoja.write(fila, col, nombre, f_tit)
            hoja.insert_image(fila + 1, col, ruta,
                              {"x_scale": escala, "y_scale": escala})
            paso_col = int(np.ceil(ancho_px / PX_COL)) + 1
            for c in range(col, col + paso_col):
                hoja.set_column(c, c, ANCHO_COL)
            alto_fila_bloque = max(alto_fila_bloque,
                                   int(np.ceil(alto_px_img * escala / 20)) + 3)
            col += paso_col
            if (k + 1) % por_fila == 0:      # salto de renglon de la grilla
                col = 0
                fila += alto_fila_bloque
                alto_fila_bloque = 0
        if alto_fila_bloque:
            fila += alto_fila_bloque
        fila += 2


def _hoja_reglas(libro, hoja, parametros: pd.DataFrame) -> None:
    """Los parametros con que corrio la comparacion y las reglas de asignacion."""
    f_sec = libro.add_format({"bold": True, "font_size": 14, "font_color": "#2F5496"})
    f_head = libro.add_format({"bold": True, "align": "center", "valign": "vcenter",
                               "text_wrap": True, "border": 1, "bg_color": "#DDEBF7"})
    f_txt = libro.add_format({"valign": "top", "text_wrap": True, "border": 1})
    f_cat = libro.add_format({"bold": True, "valign": "top", "border": 1})
    f_lbl = libro.add_format({"bold": True, "valign": "top", "text_wrap": True,
                              "border": 1})

    hoja.hide_gridlines(2)
    hoja.set_column(0, 0, 34)
    hoja.set_column(1, 1, 46)
    hoja.set_column(2, 2, 52)
    hoja.set_column(3, 3, 26)

    hoja.write(0, 0, "PARÁMETROS DE LA COMPARACIÓN", f_sec)
    fila = 2
    for _, row in parametros.iterrows():
        hoja.write(fila, 0, str(row["CONCEPTO"]), f_lbl)
        valor = row["VALOR"]
        if pd.isna(valor):
            valor = ""
        elif isinstance(valor, np.integer):      # xlsxwriter no traga np.int64
            valor = int(valor)
        elif isinstance(valor, np.floating):
            valor = float(valor)
        hoja.write(fila, 1, valor, f_txt)
        fila += 1

    fila += 2
    hoja.write(fila, 0, "REGLAS DE ASIGNACIÓN DE TABLA (liquidación vigencia "
                        f"{CONFIG['vigencia_liq']})", f_sec)
    fila += 2
    for j, h in enumerate(["CATEGORÍA", "USOS", "CONDICIÓN", "CRITERIO"]):
        hoja.write(fila, j, h, f_head)
    fila += 1
    for categoria, usos, condicion, criterio in REGLAS:
        hoja.write(fila, 0, categoria, f_cat)
        hoja.write(fila, 1, usos, f_txt)
        hoja.write(fila, 2, condicion, f_txt)
        hoja.write(fila, 3, criterio, f_txt)
        fila += 1


def _hoja_conclusiones(libro, hoja, filas: list) -> None:
    """Las conclusiones, con las bandas VM2 / AVALUO como titulo de seccion."""
    f_sec = libro.add_format({"bold": True, "font_size": 14, "font_color": "#2F5496"})
    f_lbl = libro.add_format({"bold": True, "valign": "top", "border": 1,
                              "bg_color": "#DDEBF7"})
    f_txt = libro.add_format({"valign": "top", "text_wrap": True, "border": 1})

    hoja.hide_gridlines(2)
    hoja.set_column(0, 0, 22)
    hoja.set_column(1, 1, 130)
    hoja.write(0, 0, "CONCLUSIONES", f_sec)

    fila = 2
    for etiqueta, texto in filas:
        if not texto:                     # titulo de banda (VM2 / AVALUO)
            fila += 1 if fila > 2 else 0
            hoja.write(fila, 0, etiqueta, f_sec)
            fila += 1
            continue
        hoja.write(fila, 0, etiqueta, f_lbl)
        hoja.write(fila, 1, texto, f_txt)
        hoja.set_row(fila, 30)
        fila += 1


# Que es cada columna del detalle y de donde sale.
DICCIONARIO_DETALLE = [
    ("ID_PREDIO", "Identificador del predio en la base", ""),
    ("NUMERO_PREDIAL_NACIONAL", "Numero predial nacional", ""),
    ("CONSTRUCCION_ID", "Identificador de la construccion", ""),
    ("N_CONST_PREDIO", "Construcciones del predio completo (sin anexos)",
     "puede ser mayor que 1: entran los predios con TODAS sus construcciones "
     "liquidadas. El avaluo de la fila es el del PREDIO y viene repetido en "
     "cada una de sus construcciones"),
    ("CON_ANEXO", "1 si el predio tiene anexo, 0 si no",
     "de VANEXO > 0. La comparacion de construcciones y de avaluo solo admite "
     "predios SIN anexo; los anexos se liquidan con la T10 y salen en sus "
     "propias filas (TABLA_ORIGEN = T10_ANEXOS)"),
    ("COMUNA", "Comuna del predio",
     "posiciones 10 y 11 del numero predial nacional. 01 a 22 son las "
     "comunas urbanas; 51 a 65 son rurales (corregimientos): se liquidan "
     "con la entrega rural (reglas_rurales.py) cuando LIQUIDAR_RURAL esta "
     "prendido en Liquidacion_tablas.py; su vigencia comercial es catastral / 0,6"),
    ("INST_LIQ_RESIDENCIAL", "1 si es institucional (T5 a T8) liquidada con la tabla residencial",
     "regla aprobada el 27/11/2026: institucionales en ZHF residencial de las 5C nuevas "
     "(07, 14, 15, 20, 21; tipologia 011-016) y de lo rural (uso de la ZHF 11-16). "
     "TABLA_ORIGEN sigue institucional y TABLA_VALOR es la columna residencial"),
    ("CONSTRUCCION_ID", "Identificador de la construccion", "ID_PREDIO + tipo (C convencional, A anexo) + consecutivo"),
    ("CORREGIMIENTO", "Solo rural: nombre del corregimiento",
     "51 Navarro ... 65 Golondrinas (reglas_rurales.CORREGIMIENTOS). Vacia en lo urbano"),
    ("ZONA", "URBANO (comunas 01 a 22) o RURAL (corregimientos 51 a 65)",
     "de la comuna. Lo rural se liquida con la entrega rural y su vigencia "
     "comercial es catastral / 0,6"),
    ("GRUPO_COMUNAS", "Grupo de comunas con que se lee la tabla de valor",
     "7C (02,03,04,08,17,19,22), 5C (01,09,10,11,12) o 5C_N "
     "(07,14,15,20,21). 5C y 5C_N juntas son la 10C de las tablas, y "
     "7C y 10C juntas, la 17C. 'sin grupo' son las rurales"),
    ("ESTRPRED", "Estrato del predio", "de la base; 0 donde no viene"),
    ("TIPOUSO", "Tipo de uso del predio", "tal como viene en el export"),
    ("TIPOUSO_AJUSTADO", "Tipo de uso ajustado", "segun el uso principal del predio"),
    ("ACTUALIZACION", "Si la comuna se actualizo en 2024-2025", ""),
    ("F_COMERCIAL", "Factor con que se pasa el catastral a comercial",
     "0.7 en comunas actualizadas 2024-2025, 0.6 en las demas"),
    ("CODIGO_ANTERIOR", "Codigo de uso como viene en la base, antes de homologar",
     "DESTINOCONS de la base; en los anexos, DESTANEX. En lo rural es el codigo del catalogo rural"),
    ("CODIGO_NUEVO", "Codigo de uso despues de la homologacion (catalogo LADM)",
     "DESTINOCONS homologado; en los anexos, DESTANEX"),
    ("USO_LADM", "Uso de la construccion", "de la base"),
    # Solo se dice DE DONDE sale. El significado de cada codigo no esta
    # documentado y el entregable no es el sitio para deducirlo.
    ("CONDICION",
     "Condicion juridica del predio, digito 22 del numero predial nacional",
     "de la base; define si un uso va por tabla o por modelo"),
    ("N_TABLAS_PREDIO",
     "Tablas de valor distintas que usan las construcciones del predio. "
     "Si es mayor que 1, el predio se clasifica por la construccion de "
     "mayor area",
     "solo en el grano por PREDIO; sale de TABLA_ORIGEN.nunique() por "
     "predio y es lo que cuenta los predios mixtos"),
    ("TABLA_ORIGEN", "Tabla de valor que le asigno la liquidacion",
     "nombre normalizado: no distingue el grupo de comunas ni la condicion. "
     "T10_ANEXOS y T12_PARQUEADEROS son filas de anexo y de parqueadero: no "
     "pasan por la comparacion de construcciones, solo entran las que tienen "
     "valor en la tabla, y lo que no les aplica (puntaje, ZHF, terreno, "
     "avaluo, rangos) va en 0 o vacio"),
    ("EN_CERO", "1 si la construccion quedo en $ 0 en la liquidacion 2027, 0 si tomo valor",
     "las de $ 0 no se comparan: van solo con sus datos de identificacion y el "
     "valor vigente, y no entran a la app ni a los resumenes. Las mismas del "
     "reporte de post-inconsistencias"),
    ("MOTIVO_CERO", "Por que quedo en $ 0",
     "MODELO, ESPECIAL, SIN ZHF o SIN REGLA DE LIQUIDACIÓN, como en el reporte "
     "de post-inconsistencias"),
    ("TABLA_VALOR", "Columna EXACTA del Excel de tablas de la que salio el VM2",
     "por (TABLA_ORIGEN, PUNTCONS, COMUNA); el grupo 7C o 10C lo decide la "
     "comuna. Abriendo esa columna en la fila del PUNTCONS sale el VM2. En "
     "los anexos es T10_NO_CONVENCIONAL_17C (se busca por CLAVE, no por "
     "puntaje) y en los parqueaderos T12_PARQUEADEROS (valor fijo por "
     "destino, estrato y actividad)"),
    ("ZHF", "Codigo de la zona homogenea fisica", "de la base"),
    ("TIPOLOGIA_ZHF", "Tipologia de la ZHF",
     "de la base; son los ultimos 3 digitos del ZHF y coinciden en el 100% "
     "de este universo. Vacia donde el predio no trae ZHF"),
    ("ZHF_ANTERIOR", "Codigo de la ZHF en la entrega anterior",
     "de export_predio_<fecha>, la exportacion previa de predios"),
    ("TIPOLOGIA_ZHF_ANTERIOR", "Tipologia de la ZHF en la entrega anterior",
     "los ultimos 3 digitos de ZHF_ANTERIOR, con la misma regla"),
    ("ESPECIAL", "1 si la construccion viene marcada como especial",
     "de la base de convencionales, tal como llega. No cambia como se liquida: "
     "es informativa"),
    ("PREDIO_ESPECIAL", "1 si ALGUNA construccion del predio es especial",
     "la marca ESPECIAL subida a nivel predio: basta con que una construccion "
     "venga marcada para que el predio quede marcado, y el 1 aparece en todas "
     "sus construcciones. Cuenta tambien las especiales que no llegan al "
     "reporte. Tampoco cambia como se liquida"),
    ("METODO_LIQUIDACION", "Metodo de liquidacion del predio: TABLA + TERRENO, TABLA SIN TERRENO, INTEGRAL, MIXTO o SOLO ANEXOS",
     "Liquidacion_tablas: INTEGRAL si todas sus construcciones son integrales (modelo, parqueaderos T12, especial integral); MIXTO si mezcla integral y tabla; TABLA SIN TERRENO si alguna es informal"),
    ("INTEGRAL_ESPECIAL", "1 si la construccion es especial integral (el VM2 especial ya trae el suelo)", "INTEGRAL_ESP_2026 de la liquidacion"),
    ("DIREPRED", "Direccion del predio", "export_predio_ZHG"),
    ("CMINPRED", "Destino economico del predio", "export_predio_ZHG"),
    ("TIPOPRED", "Tipo de predio", "export_predio_ZHG"),
    ("AREAPRED", "Area del terreno del predio (m2)", "export_predio_ZHG"),
    ("ARECPRED", "Area construida del predio (m2)", "export_predio_ZHG"),
    ("ZHG_2027", "ZHG nueva del predio (la de mayor porcentaje)", "export_predio_ZHG"),
    ("VM2_SUELO_2027", "Valor comercial del m2 de suelo 2027, ponderado por el area de las porciones",
     "suma (AMETTERR x VALOR_M2_SUELO) / suma AMETTERR del export_terreno_ZHG"),
    ("VM2_SUELO_2025", "Valor del m2 de suelo de la ZHG de la actualizacion 2025", "input/otros/ZHG_2024_2025"),
    ("VM2_SUELO_2024", "Valor del m2 de suelo de la ZHG de la actualizacion 2024", "input/otros/ZHG_2024_2025"),
    ("ZHF_2024", "ZHF del predio en 2024", "export_predio_ZHG"),
    ("ZHF_2025", "ZHF del predio en 2025", "export_predio_ZHG"),
    ("ZHF_2026", "ZHF del predio en 2026", "export_predio_ZHG"),
    ("PROTEGIDO_2024", "V si el predio tenia suelo protegido en 2024, F si no, vacio si no aplica", "export_predio_ZHG"),
    ("PROTEGIDO_2025", "V si el predio tenia suelo protegido en 2025, F si no, vacio si no aplica", "export_predio_ZHG"),
    ("PROTEGIDO_2026", "V si el predio tenia suelo protegido en 2026, F si no, vacio si no aplica", "export_predio_ZHG"),
    ("INFORMALIDAD", "1 si la construccion es informal (mejora en suelo ajeno)", "de la liquidacion"),
    ("CAMBIO_FISICO", "1 si Cartografia mando el predio completo (caracteristicas_unidad)", "de la liquidacion"),
    ("CAMBIO_RECONOCIMIENTO", "1 si Reconocimiento corrigio uso, puntaje, area, pisos o anio", "de la liquidacion"),
    ("CAMBIO_TIPOLOGIA_ZHF", "1 si la tipologia de la ZHF cambio, 0 si no, SIN COMPARACION "
     "si no se puede comparar",
     "1 y 0 solo cuando las DOS tipologias existen. Si a alguna le falta "
     "-vacia o en cero- no hay con que comparar y dice SIN COMPARACION: no es "
     "un cambio, es que antes o ahora no habia dato"),
    ("USO_ZHF", "Uso de la ZHF donde esta la construccion (en la app: actividad economica de la ZHF)",
     "residencial 011-016, comercial 021-023, industrial 031-033, el resto "
     "OTRAS; se lee de los ultimos 3 digitos del ZHF, no de TIPOLOGIA_ZHF. En lo rural "
     "es el uso de la ZHF rural (2 ultimos digitos con su nombre, p. ej. 12 "
     "Residencial_tipo2) y va en TODAS las filas rurales, tambien anexos, parqueaderos "
     "y las de $ 0 (con la ZHF del predio)"),
    ("CLASIFICACION_SUELO", "Solo rural: clasificacion del suelo de la ZHF rural",
     "1er digito de la ZHF de 12 digitos: 1 Rural, 2 Expansion urbana "
     "(ESTRUCTURA_ZHF_RURAL_2026_Ajust_V5). Vacia en lo urbano"),
    ("AREA_MANEJO", "Solo rural: area de manejo / plan parcial de la ZHF rural",
     "digitos 2 y 3 de la ZHF de 12 digitos: 01 PNN Los Farallones ... 07 Centros "
     "poblados ... 12 Otras zonas con plan parcial. Vacia en lo urbano"),
    ("CLAVE", "TABLA_ORIGEN + ACTIVIDAD_ECONOMICA",
     "bloque del reporte. En los anexos es la llave de la T10, DESTANEX_TIPO "
     "(101_40 = Ramadas tipo 40); en los parqueaderos, destino_tipo "
     "(008_Sencillo = garaje en PH sencillo; 006_Por m2 = deposito)"),
    ("PUNTCONS", "Puntaje de la construccion",
     "de la base; con el se busca en la tabla. 0 en anexos y parqueaderos, "
     "que no se liquidan por puntaje"),
    ("ANOCONST", "Año de construcción", "de la base de construcciones, tal como llega"),
    ("EDAD_2023", "Solo rural: edad de la construcción a 2023 (2023 - ANOCONST), la de la liquidación de la actualización rural 2023", ""),
    ("EDAD", "Edad de la construcción en años, a 2027 (2027 - ANOCONST); vacía si no hay año válido", ""),
    ("INCONSISTENCIA_2023", "Solo rural: 1 si la construcción vale menos por m² que las de puntaje más bajo",
     "Se calcula en cada corrida (inconsistencia_2023.py): valor m² vigente 2026 (VALORCONS / ACONCONS) "
     "menor que la mediana del mismo uso 2023 y año de construcción con el puntaje inmediatamente inferior, "
     "sobre las convencionales rurales con valor de la base cruzada. Vacía en lo urbano"),
    ("DETALLE_INCONSISTENCIA_2023", "Solo rural: cómo se liquidaba en 2023 y cómo se liquida en 2027",
     "Era modelo y sigue modelo, era modelo y ahora tabla, era tabla y sigue tabla, ... 2023: modelo en los "
     "usos 001, 012, 013, 023, 032 y 037. 2027: modelo el destino 001, tabla los destinos con regla rural, "
     "sin regla rural los demás. Vacío en lo urbano y en anexos"),
    ("ACONCONS", "Area construida segun la base",
     "0 en anexos y parqueaderos: su area va en AREA_CONST"),
    ("AREA_CONST", "Area construida con que liquida 2026",
     "igual a ACONCONS; en los anexos es el area del anexo (ACONANEX)"),
    ("VTER_CAT_BASE", "Terreno catastral 2026: el VTER de la base", "de la base"),
    ("VTER_COM_BASE", "Terreno comercial 2026: VTER / 0.7", "calculado"),
    ("VTER_CAT_LIQ", "Terreno catastral 2027: suma de VALOTERR (AMETTERR x VALOR_M2_SUELO) del export_terreno_ZHG x 0.7; si alguna porcion no tiene ZHG, VTER_CAT_BASE; 0 si el metodo es INTEGRAL o TABLA SIN TERRENO", "calculado"),
    ("VTER_COM_LIQ", "Terreno comercial 2027: suma de VALOTERR del export_terreno_ZHG; si alguna porcion no tiene ZHG, VTER_COM_BASE; 0 si el metodo es INTEGRAL o TABLA SIN TERRENO", "calculado"),
    ("ORIGEN_TERRENO_LIQ", "ZHG, BASE (alguna porcion sin ZHG) o SIN TERRENO (INTEGRAL / INFORMAL)", "calculado"),
    ("INCREMENTO_TERRENO_PCT", "Variacion % del terreno catastral 2027 (ZHG) frente al VTER de la base; vacio si no sale de la ZHG", "calculado"),
    ("VANEXO", "Valor de los anexos del predio (catastral)",
     "de la base; es el total del predio, no el de una fila de anexo"),
    ("VALORCONS", "Valor de la construccion HOY (catastral)", "de la base"),
    ("VALORCONS_CAT_VIGENCIA", "Valor TOTAL de la construccion HOY (catastral)",
     "el mismo VALORCONS de la base, repetido con este nombre para leer la "
     "medida en paralelo con las otras. En los anexos es VALOANEX, el valor "
     "del anexo en la base"),
    ("VALORCONS_CAT_LIQ", "Valor total de la construccion liquidado (catastral)",
     "AREA_CONST x VM2 x 0.7. Anexo: valor de la T10 x area x 0.7. Garaje y "
     "parqueadero (007, 008, 036, 037): valor del cupo x factor de area x "
     "0.7. Deposito (006, 027): valor por m2 x area x 0.7"),
    ("DIF_VALORCONS_CAT", "Diferencia del valor total (catastral)",
     "VALORCONS_CAT_LIQ - VALORCONS_CAT_VIGENCIA"),
    ("VARIACION_VALORCONS_CAT_PCT", "Variacion del valor total catastral (%)",
     ""),
    ("VALORCONS_COM_VIGENCIA", "Valor total de la construccion HOY (comercial)",
     "VALORCONS / F_COMERCIAL"),
    ("DIF_VALORCONS_COM", "Diferencia del valor total (comercial)",
     "VALORCONS_COM_LIQ - VALORCONS_COM_VIGENCIA"),
    ("VARIACION_VALORCONS_COM_PCT", "Variacion del valor total comercial (%)",
     ""),
    ("VALORCONS_COM_LIQ", "Valor de la construccion liquidado (comercial)",
     "AREA_CONST x VM2; en anexos y parqueaderos, la misma regla de "
     "VALORCONS_CAT_LIQ sin el 0.7"),
    ("VM2_CAT_VIGENCIA", "VM2 catastral de la vigencia base",
     "VALORCONS / ACONCONS; en anexos y parqueaderos, el valor total / "
     "AREA_CONST"),
    ("VM2_CAT_LIQ", "VM2 catastral que daria la liquidacion",
     "VM2 de tabla x 0.7. En el garaje, que la tabla da por cupo, es el valor "
     "liquidado / AREA_CONST"),
    ("DIF_CAT_ABS", "Diferencia de VM2 catastral",
     "VM2_CAT_LIQ - VM2_CAT_VIGENCIA"),
    ("VARIACION_CAT_PCT", "Variacion del VM2 catastral (%)",
     "DIF_CAT_ABS / VM2_CAT_VIGENCIA x 100"),
    ("VM2_COM_VIGENCIA", "VM2 comercial de la vigencia base",
     "VALORCONS / ACONCONS / F_COMERCIAL"),
    ("VM2_COM_LIQ", "VM2 comercial que daria la liquidacion",
     "VM2 de tabla tal cual: ya viene comercial"),
    ("DIF_COM_ABS", "Diferencia de VM2 comercial",
     "VM2_COM_LIQ - VM2_COM_VIGENCIA"),
    ("VARIACION_COM_PCT", "Variacion del VM2 comercial (%)",
     "DIF_COM_ABS / VM2_COM_VIGENCIA x 100"),
    ("SENTIDO", "Si sube, baja o queda igual", "sobre la base que se reporto"),
    ("RANGO_VARIACION", "Rango de la variacion, en 7 rangos anchos",
     "sobre la base que se reporto; pd.cut con cortes en -50, -25, -10, 10, "
     "25 y 50"),
    # Los cuatro de abajo son los rangos de crear_rango_variacion(): 18
    # numerados mas el '19. Sin comparacion' cuando no hay dato. No son lo
    # mismo que RANGO_VARIACION, que tiene 7 rangos anchos. Van siempre sobre
    # el catastral, aunque el reporte salga en comercial. El rango 1 -menor a
    # -100%- no se usa nunca: la variacion no puede bajar de -100% porque
    # ningun valor liquidado es negativo.
    ("RANGO_VM2", "Rango de la variacion del VM2 catastral",
     "crear_rango_variacion() sobre VARIACION_CAT_PCT"),
    ("RANGO_CONS_TOTAL",
     "Rango de la variacion del valor construido catastral",
     "crear_rango_variacion() sobre VARIACION_VALORCONS_CAT_PCT"),
    ("RANGO_AVALUO", "Rango de la variacion del avaluo catastral",
     "crear_rango_variacion() sobre VARIACION_AVALUO_CAT_PCT"),
    ("RANGO_TERR", "Rango de la variacion del terreno catastral 2027 contra "
     "la vigencia", "crear_rango_variacion() sobre VTER_CAT_LIQ / "
     "VTER_CAT_BASE - 1; el terreno que no esta en el insumo sale 'Igual a "
     "0%' y el que no tiene VTER en la base, '19. Sin comparacion'"),
    ("RANGO_ANEXO", "Rango de la variacion del valor del anexo",
     "en las filas de anexo (TABLA_ORIGEN = T10_ANEXOS), crear_rango_variacion() "
     "sobre la variacion del valor catastral del anexo: VALORCONS_CAT_LIQ "
     "contra VALORCONS_CAT_VIGENCIA. En las construcciones y parqueaderos "
     "sale '19. Sin comparacion', porque solo entran predios sin anexo"),
    ("FUERA_TOLERANCIA", "Si se pasa de la tolerancia configurada", ""),
    ("AVALUO_CAT_VIGENCIA", "Avaluo catastral de la vigencia base",
     "VTER_CAT_BASE + VALORCONS + VANEXO"),
    ("AVALUO_CAT_LIQ", "Avaluo catastral que daria la liquidacion",
     "VTER_CAT_LIQ + VALORCONS_CAT_LIQ + VANEXO"),
    ("DIF_AVALUO_CAT", "Diferencia de avaluo catastral",
     "AVALUO_CAT_LIQ - AVALUO_CAT_VIGENCIA"),
    ("VARIACION_AVALUO_CAT_PCT", "Variacion del avaluo catastral (%)", ""),
    ("AVALUO_COM_VIGENCIA", "Avaluo comercial de la vigencia base",
     "VTER_COM_BASE + (VALORCONS + VANEXO) / F_COMERCIAL"),
    ("AVALUO_COM_LIQ", "Avaluo comercial que daria la liquidacion",
     "VTER_COM_LIQ + VALORCONS_COM_LIQ + VANEXO / F_COMERCIAL"),
    ("AVALPRED", "Avaluo del predio tal como lo trae la base",
     "control: deberia coincidir con AVALUO_CAT_VIGENCIA"),
    ("DIF_AVALUO_COM", "Diferencia de avaluo comercial",
     "AVALUO_COM_LIQ - AVALUO_COM_VIGENCIA"),
    ("VARIACION_AVALUO_COM_PCT", "Variacion del avaluo comercial (%)", ""),
]


COLUMNAS_EXCEL_DETALLE = [
    "ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "CONSTRUCCION_ID", "N_CONST_PREDIO",
    "COMUNA", "CORREGIMIENTO", "ZONA", "ESTRPRED",
    # Del predio (export_predio_ZHG): exportar_detalle.completar_predio.
    "DIREPRED", "CMINPRED", "TIPOPRED", "AREAPRED", "ARECPRED",
    "CODIGO_ANTERIOR", "CODIGO_NUEVO", "USO_LADM", "CONDICION", "TIPOUSO", "TIPOUSO_AJUSTADO",
    "GRUPO_COMUNAS", "TABLA_ORIGEN", "TABLA_VALOR", "INST_LIQ_RESIDENCIAL",
    # Lo que quedo en $ 0 tambien va al Excel, marcado: no entra a la app ni a
    # los resumenes (el R lo excluye), pero el detalle queda completo.
    "EN_CERO", "MOTIVO_CERO",
    # Como se liquida el predio: el metodo dice si lleva terreno.
    "METODO_LIQUIDACION",
    "ZHF", "TIPOLOGIA_ZHF",
    # ZHF_ANTERIOR va tambien al Excel, no solo al parquet: sin el codigo
    # completo no se puede verificar de donde salio TIPOLOGIA_ZHF_ANTERIOR.
    "ZHF_ANTERIOR", "TIPOLOGIA_ZHF_ANTERIOR", "CAMBIO_TIPOLOGIA_ZHF",
    # Marcas (las mismas de los filtros de la app de revision).
    "ESPECIAL", "PREDIO_ESPECIAL", "INTEGRAL_ESPECIAL", "INFORMALIDAD",
    "CAMBIO_FISICO", "CAMBIO_RECONOCIMIENTO", "INCONSISTENCIA_2023",
    "DETALLE_INCONSISTENCIA_2023",
    "USO_ZHF", "CLASIFICACION_SUELO", "AREA_MANEJO", "CLAVE",
    "PUNTCONS", "ANOCONST", "EDAD_2023", "EDAD", "ACONCONS", "AREA_CONST",
    "VTER_CAT_BASE", "VTER_CAT_LIQ", "VTER_COM_BASE", "VTER_COM_LIQ",
    "ORIGEN_TERRENO_LIQ", "INCREMENTO_TERRENO_PCT",
    # Suelo: ZHG 2027 y las de las actualizaciones anteriores, y la proteccion.
    "ZHG_2027", "VM2_SUELO_2027", "VM2_SUELO_2025", "VM2_SUELO_2024",
    "ZHF_2024", "ZHF_2025", "ZHF_2026", "PROTEGIDO_2024", "PROTEGIDO_2025", "PROTEGIDO_2026",
    "VANEXO",
    "VALORCONS_CAT_VIGENCIA", "VALORCONS_CAT_LIQ",
    "DIF_VALORCONS_CAT", "VARIACION_VALORCONS_CAT_PCT",
    "VALORCONS_COM_VIGENCIA", "VALORCONS_COM_LIQ",
    "DIF_VALORCONS_COM", "VARIACION_VALORCONS_COM_PCT",
    "VM2_CAT_VIGENCIA", "VM2_CAT_LIQ", "DIF_CAT_ABS", "VARIACION_CAT_PCT",
    "RANGO_VM2", "RANGO_ANEXO", "RANGO_CONS_TOTAL", "RANGO_TERR", "RANGO_AVALUO",
    "VM2_COM_VIGENCIA", "VM2_COM_LIQ", "DIF_COM_ABS", "VARIACION_COM_PCT",
    "AVALUO_CAT_VIGENCIA", "AVALUO_CAT_LIQ",
    "DIF_AVALUO_CAT", "VARIACION_AVALUO_CAT_PCT",
    "AVALUO_COM_VIGENCIA", "AVALUO_COM_LIQ",
    "DIF_AVALUO_COM", "VARIACION_AVALUO_COM_PCT",
]


def exportar_detalle_excel(det: pd.DataFrame, ruta: str,
                           muestra: int | None = None,
                           extras: dict | None = None) -> str:
    """El detalle liquidado a Excel, para revisar casos a mano. 'extras' son
    hojas adicionales {nombre: DataFrame} que van despues de Detalle, como los
    anexos y parqueaderos, que no pasan por la comparacion principal."""
    # Solo las columnas de COLUMNAS_EXCEL_DETALLE y en ese orden. El parquet
    # lleva mas (SENTIDO, RANGO_VARIACION, FUERA_TOLERANCIA, CONSTRUCCION_ID,
    # AVALPRED) porque los usa el explorador de la app.
    d = det[[c for c in COLUMNAS_EXCEL_DETALLE if c in det.columns]].copy()
    faltan = [c for c in COLUMNAS_EXCEL_DETALLE if c not in det.columns]
    if faltan:
        print(f"   (al Excel del detalle le faltan columnas: {faltan})")
    if muestra:
        # Repartida por tabla y no las primeras N filas: asi la muestra trae
        # residenciales y edificios, y no solo lo que quedo arriba al ordenar.
        por_tabla = max(1, muestra // max(1, d["TABLA_ORIGEN"].nunique()))
        d = (d.groupby("TABLA_ORIGEN", group_keys=False)
               .apply(lambda s: s.sample(min(len(s), por_tabla), random_state=0))
               .reset_index(drop=True))
        print(f"   Muestra repartida entre tablas: {len(d):,} filas")

    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    if os.path.exists(ruta):
        try:
            with open(ruta, "a+b"):
                pass
        except PermissionError:
            raise PermissionError(
                f"No se pudo sobrescribir '{os.path.basename(ruta)}': el archivo "
                f"esta abierto en Excel.\n   Cierrelo y vuelva a correr."
            ) from None

    for c in d.columns:
        if isinstance(d[c].dtype, pd.CategoricalDtype):
            d[c] = d[c].astype(str)

    # constant_memory obliga a escribir en orden de fila; por eso no se usa to_excel.
    import xlsxwriter                                     # solo para el libro

    libro = xlsxwriter.Workbook(ruta, {"constant_memory": True,
                                       "nan_inf_to_errors": True,
                                       "use_zip64": True})  # el detalle pasa de 4 GB sin comprimir
    try:
        f_head = libro.add_format({"bold": True, "bg_color": "#1F4E78",
                                   "font_color": "white", "border": 1,
                                   "align": "center", "valign": "vcenter",
                                   "text_wrap": True})
        f_money = libro.add_format({"num_format": '"$"#,##0'})
        f_pct = libro.add_format({"num_format": '0.00"%"'})
        f_num = libro.add_format({"num_format": "#,##0.##"})

        def _formato_col(col: str):
            c = _sin_tildes(col)
            if "PCT" in c or "VARIACION" in c:
                return f_pct, 15
            if c.startswith(("VM2", "VALORCONS", "AVALUO", "AVALPRED", "DIF",
                             "VTER", "VANEXO", "VALOR_")):
                return f_money, 19
            if c in ("ACONCONS", "AREA_CONST", "PUNTCONS", "N_CONST_PREDIO",
                     "F_COMERCIAL", "AREA"):
                return f_num, 12
            return None, max(14, min(len(str(col)) + 4, 26))

        # El diccionario describe EXACTAMENTE las columnas de la hoja Detalle y
        # en su mismo orden: si listara las que no estan, mandaria a buscar
        # columnas que el archivo no trae.
        desc = {c: (q, n) for c, q, n in DICCIONARIO_DETALLE}
        dic = pd.DataFrame([(c, desc.get(c, ("", ""))[0]) for c in d.columns],
                           columns=["VARIABLE", "DESCRIPCIÓN"])
        hojas_extra = []
        for nombre_x, tabla_x in (extras or {}).items():
            tabla_x = tabla_x.copy()
            for c in tabla_x.columns:
                if isinstance(tabla_x[c].dtype, pd.CategoricalDtype):
                    tabla_x[c] = tabla_x[c].astype(str)
            hojas_extra.append((nombre_x[:31], tabla_x, None))
        for nombre, tabla, anchos in ([("Detalle", d, None)] + hojas_extra
                                      + [("Diccionario", dic, (34, 90))]):
            hoja = libro.add_worksheet(nombre)
            for i, col in enumerate(tabla.columns):
                fmt, ancho = (_formato_col(col) if anchos is None
                              else (None, anchos[i]))
                hoja.set_column(i, i, ancho, fmt)
                hoja.write(0, i, str(col), f_head)
            hoja.freeze_panes(1, 0 if nombre == "Diccionario" else 2)
            hoja.autofilter(0, 0, len(tabla), len(tabla.columns) - 1)

            fila = 1
            for ini in range(0, len(tabla), 20_000):
                bloque = tabla.iloc[ini:ini + 20_000]
                # astype(object): xlsxwriter no acepta tipos de numpy.
                for valores in (bloque.astype(object)
                                      .where(pd.notna(bloque), None)
                                      .values.tolist()):
                    hoja.write_row(fila, 0, valores)
                    fila += 1
    finally:
        libro.close()
    return ruta


def escribir_excel(general: pd.DataFrame, bloques_vm2: dict, bloques_aval: dict,
                   graficos: dict, parametros: pd.DataFrame, concl: list,
                   anexos: dict, ruta: str) -> str:
    """Arma el libro en el orden del ejercicio 2025."""
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    if os.path.exists(ruta):
        try:
            with open(ruta, "a+b"):
                pass
        except PermissionError:
            raise PermissionError(
                f"No se pudo sobrescribir '{os.path.basename(ruta)}': el archivo "
                f"esta abierto en Excel.\n   Cierrelo y vuelva a correr el proceso."
            ) from None

    with pd.ExcelWriter(ruta, engine="xlsxwriter") as xw:
        libro = xw.book
        f_head = libro.add_format({"bold": True, "bg_color": "#1F4E78",
                                   "font_color": "white", "border": 1,
                                   "align": "center", "valign": "vcenter",
                                   "text_wrap": True})

        def _tabla(nombre: str, df: pd.DataFrame, filtro: bool = True) -> None:
            if df is None or df.empty:
                return
            d = df.copy()
            for c in d.columns:
                if isinstance(d[c].dtype, pd.CategoricalDtype):
                    d[c] = d[c].astype(str)
            d.to_excel(xw, sheet_name=nombre[:31], index=False)
            ws = xw.sheets[nombre[:31]]
            ws.freeze_panes(1, 0)
            for i, col in enumerate(d.columns):
                ws.write(0, i, str(col), f_head)
                largo = int(d[col].astype(str).str.len().head(500).max() or 12)
                ws.set_column(i, i, min(max(14, largo + 3, len(str(col)) + 3), 40))
            if filtro:
                ws.autofilter(0, 0, len(d), len(d.columns) - 1)

        _tabla("General", general, filtro=False)
        if bloques_vm2:
            _hoja_bloques(libro, libro.add_worksheet("Resumen VM2"), bloques_vm2)
        if bloques_aval:
            _hoja_bloques(libro, libro.add_worksheet("Resumen Avalúos"), bloques_aval)
        if graficos:
            _hoja_graficos(libro, libro.add_worksheet("Gráficos"), graficos)
        _hoja_reglas(libro, libro.add_worksheet("Reglas"), parametros)
        if concl:
            _hoja_conclusiones(libro, libro.add_worksheet("Conclusiones"), concl)
        for nombre, df in anexos.items():
            _tabla(nombre, df)
    return ruta


# =====================================================================
# GRAFICOS
# =====================================================================
def graficos_vigencia(bloques_vm2: dict, bloques_aval: dict,
                      carpeta_base: str, fecha: str) -> dict:
    """Un cuadro por bloque, en dos tandas (VM2 y avaluo) y en carpetas separadas."""
    v_base, v_liq = CONFIG["vigencia_base"], CONFIG["vigencia_liq"]
    base = CONFIG["base_valor"]              # CATASTRAL o COMERCIAL
    etiqueta = base.lower()
    salida = {}
    # Los nombres de columnas y curvas salen del mismo sitio que el resto.
    cb, cl, cvar = nombres_series(serie("VM2")["prefijo"])
    vm2 = _tanda_graficos(bloques_vm2, cb, cl, cvar,
                          f"Comparación VM2 {etiqueta}",
                          f"VM2 vigencia {v_base}", f"VM2 vigencia {v_liq}",
                          f"Valor por m² {etiqueta} (millones de pesos)", "VM2",
                          os.path.join(carpeta_base, "VM2"), fecha)
    if vm2:
        salida[f"VM2 {base}"] = vm2
    cb, cl, cvar = nombres_series(serie("AVALUO")["prefijo"])
    aval = _tanda_graficos(bloques_aval, cb, cl, cvar,
                           f"Comparación Avalúo {etiqueta}",
                           f"Avalúo vigencia {v_base}",
                           f"Avalúo vigencia {v_liq}",
                           f"Avalúo {etiqueta} (millones de pesos)", "AVALUO",
                           os.path.join(carpeta_base, "AVALUO"), fecha)
    if aval:
        salida[f"AVALÚO {base}"] = aval
    return salida


def _tanda_graficos(bloques: dict, col_base: str, col_liq: str, col_var: str,
                    titulo: str, serie_base: str, serie_liq: str, ylabel: str,
                    sufijo: str, carpeta: str, fecha: str) -> list:
    """Las dos curvas de percentiles de un bloque, una encima de la otra."""
    if not bloques:
        return []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter
    except ImportError:
        print("   ! matplotlib no esta instalado: se omiten los graficos "
              "(pip install matplotlib)")
        return []

    os.makedirs(carpeta, exist_ok=True)
    # Los nombres llevan consecutivo, que cambia si cambia el conjunto de bloques.
    for viejo in os.listdir(carpeta):
        if viejo.lower().endswith(".png"):
            os.remove(os.path.join(carpeta, viejo))

    plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans", "sans-serif"]
    millones = FuncFormatter(lambda v, _: f"{v / 1e6:,.1f}".replace(",", "."))

    generados = []
    orden = [c for _, claves in _por_tabla(bloques) for c in claves]
    for i, clave in enumerate(orden, start=1):
        df = bloques[clave]
        y_base = pd.to_numeric(df[col_base], errors="coerce").to_numpy(dtype=float)
        y_liq = pd.to_numeric(df[col_liq], errors="coerce").to_numpy(dtype=float)
        x = np.arange(len(df))

        predios = int(df["NUM_PREDIOS"].iloc[-1])
        mediana = df.loc[df["PERCENTIL"] == "50%", col_var]
        pie = ("" if mediana.empty or pd.isna(mediana.iloc[0])
               else f"  ·  en la mediana {mediana.iloc[0] * 100:+.1f}%")

        fig, ax = plt.subplots(figsize=(8, 5), facecolor=VIZ["surface"])
        _estilo_ejes(ax, f"{titulo} - {clave}",
                     f"{predios:,} predios{pie}", "Percentil", ylabel)
        # Azul = liquidacion en todo el proyecto (igual que en el reporte de
        # ofertas), naranja = el valor contra el que se compara.
        for y, color, etiqueta in ((y_base, VIZ["serie_2"], serie_base),
                                   (y_liq, VIZ["serie_1"], serie_liq)):
            ax.plot(x, y, color=color, linewidth=2, marker="o", markersize=6,
                    solid_capstyle="round", zorder=3, label=etiqueta,
                    markeredgecolor=VIZ["surface"], markeredgewidth=1.5)

        ax.set_xticks(x)
        ax.set_xticklabels(df["PERCENTIL"], fontsize=10)
        ax.set_xlim(-0.35, len(df) - 0.65)
        tope = float(np.nanmax([y_base.max(), y_liq.max()])) * 1.18
        ax.set_ylim(0, tope if tope > 0 else 1)
        ax.yaxis.set_major_formatter(millones)
        leg = ax.legend(frameon=False, loc="upper left", fontsize=10)
        for t in leg.get_texts():
            t.set_color(VIZ["ink_2"])

        ruta = os.path.join(carpeta, f"{i:02d}_{clave}_{sufijo}_{fecha}.png")
        fig.savefig(ruta, dpi=120, facecolor=VIZ["surface"], bbox_inches="tight")
        plt.close(fig)
        generados.append((clave, ruta))

    print(f"   {len(generados)} graficos en {carpeta}")
    return generados


# =====================================================================
# ORQUESTADOR
# =====================================================================
def comparacion_vigencia(df_liq: pd.DataFrame | None = None,
                         tolerancia_pct: float | None = None,
                         familias: list | None = None,
                         base_valor: str | None = None,
                         excel_detalle: bool | None = None,
                         muestra: int | None = None,
                         solo_predios_completos: bool | None = None,
                         solo_valor_de_tabla: bool | None = None,
                         exportar: bool = True) -> pd.DataFrame:
    """Compara el VM2 que daria la liquidacion contra el que hoy trae la base."""
    if tolerancia_pct is not None:
        CONFIG["tolerancia_pct"] = float(tolerancia_pct)
    if familias:
        CONFIG["familias"] = [(p, p.split("_", 1)[-1]) for p in familias]
    if excel_detalle is not None:
        CONFIG["excel_detalle"] = bool(excel_detalle)
    if muestra is not None:
        CONFIG["excel_detalle_muestra"] = int(muestra)
        CONFIG["excel_detalle"] = True
    if base_valor is not None:
        if base_valor.upper() not in ("CATASTRAL", "COMERCIAL"):
            raise ValueError("base_valor debe ser CATASTRAL o COMERCIAL, "
                             f"no {base_valor!r}")
        CONFIG["base_valor"] = base_valor.upper()
    if solo_predios_completos is not None:
        CONFIG["solo_predios_completos"] = bool(solo_predios_completos)
    if solo_valor_de_tabla is not None:
        CONFIG["solo_valor_de_tabla"] = bool(solo_valor_de_tabla)

    if df_liq is None:
        crono.inicio("COMPARACION VIGENCIA")

    print("\n" + "=" * 60)
    print("=== COMPARACION VM2: LIQUIDACION 2026 vs VIGENCIA 2026 ===")
    print("=" * 60)
    print(f"\n-- PASO 1: carga y preparacion "
          f"(factor comercial->catastral {CONFIG['factor_catastral']})")

    d = preparar(cargar(df_liq))
    crono.marca("VIGENCIA: carga y preparacion")
    if d.empty:
        print("   ** No hay construcciones comparables. Revise que el parquet "
              "traiga TABLA_ORIGEN de las familias configuradas.")
        return d

    tol = CONFIG["tolerancia_pct"]
    fuera = int(d["FUERA_TOLERANCIA"].sum())
    s_vm2 = serie("VM2")
    print(f"\n-- PASO 2: variaciones (base {CONFIG['base_valor']})")
    print(f"   VM2 vigencia mediano   : {d[s_vm2['vig']].median():,.0f}")
    print(f"   VM2 liquidacion mediano: {d[s_vm2['liq']].median():,.0f}")
    print(f"   Variacion mediana      : {d[s_vm2['var']].median():+.2f}%")
    print(f"   Variacion promedio     : {d[s_vm2['var']].mean():+.2f}%")
    print(f"   Suben / bajan          : "
          f"{(d[s_vm2['dif']] > 0).mean() * 100:.1f}% / "
          f"{(d[s_vm2['dif']] < 0).mean() * 100:.1f}%")
    print(f"   Fuera de tolerancia (±{tol:.1f}%): {fuera:,} "
          f"({fuera / len(d) * 100:.2f}%)")
    print(f"   Impacto en valor de construccion: "
          f"{d[serie('VALORCONS')['dif']].sum() / 1e12:,.2f} billones")

    aval = preparar_avaluo(d)
    crono.marca("VIGENCIA: variaciones y avaluo")

    if not exportar:
        return d

    # --- Tablas del reporte -------------------------------------------------
    print("\n-- PASO 3: tablas del reporte")
    por_tabla = resumen_por_tabla(d)
    s_vm2, s_aval = serie("VM2"), serie("AVALUO")
    bloques_vm2 = bloques_percentiles(d, s_vm2["vig"], s_vm2["liq"],
                                      nombres_series(s_vm2["prefijo"]))
    bloques_aval = (bloques_percentiles(aval, s_aval["vig"], s_aval["liq"],
                                        nombres_series(s_aval["prefijo"]))
                    if not aval.empty else {})
    general = resumen_general(d, aval)
    rangos = rangos_variacion(d)
    seleccion = seleccion_por_comuna(d)
    concl = conclusiones(d, aval)
    print(f"   Bloques de percentiles: {len(bloques_vm2)} de VM2, "
          f"{len(bloques_aval)} de avaluo")

    fecha = datetime.now().strftime("%Y%m%d")
    # Las salidas de la base comercial llevan sufijo para que las dos
    # corridas puedan convivir en la carpeta sin pisarse.
    sufijo = "" if CONFIG["base_valor"] == "CATASTRAL" else "_COMERCIAL"
    os.makedirs(CONFIG["carpeta_results"], exist_ok=True)
    os.makedirs(os.path.dirname(CONFIG["parquet_detalle"]), exist_ok=True)

    v_base, v_liq = CONFIG["vigencia_base"], CONFIG["vigencia_liq"]
    comercial = CONFIG["base_valor"] == "COMERCIAL"
    f_act, f_resto = CONFIG["factor_comercial_act"], CONFIG["factor_comercial_resto"]
    vm2_base, vm2_liq, _ = nombres_series(s_vm2["prefijo"])
    av_base, av_liq, _ = nombres_series(s_aval["prefijo"])
    filas_resumen = [
        ("Fecha de ejecucion", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Fuente", CONFIG["parquet_liquidacion"]),
        ("Base de valor", CONFIG["base_valor"]),
        ("Que se compara",
         f"lo que daria la liquidacion para la vigencia {v_liq} contra lo que "
         f"trae hoy la base, que es la vigencia {v_base}; los dos en "
         f"{CONFIG['base_valor'].lower()}"),
        ("Nombres de las series",
         f"el numero es LA VIGENCIA, no el ano de la corrida: _VIG_{v_base} es "
         f"lo que cobra hoy la base y _VIG_{v_liq} lo que quedaria con la "
         f"liquidacion (el ejercicio anterior los llamaba VM2_2025 / VM2_2026)"),
        (f"{vm2_base} (base)",
         f"VALORCONS / ACONCONS / factor de la comuna" if comercial
         else "VALORCONS / ACONCONS"),
        (f"{vm2_liq} (liquidacion)",
         "VM2 de tabla, que ya viene comercial" if comercial else
         f"VM2 de tabla x {CONFIG['factor_catastral']}"),
        (f"{av_base} (base)",
         f"VTER_COM_BASE + (VALORCONS + VANEXO) / "
         f"factor de la comuna" if comercial
         else "VTER_CAT_BASE + VALORCONS + VANEXO"),
        (f"{av_liq} (liquidacion)",
         f"VTER_COM_LIQ + (AREA_CONST x VM2) + "
         f"VANEXO / factor de la comuna" if comercial
         else f"VTER_CAT_LIQ + (AREA_CONST x VM2 x {CONFIG['factor_catastral']}) + VANEXO"),
        ("Factor catastral -> comercial de la vigencia",
         f"{f_act} en las comunas actualizadas 2024-2025 "
         f"({', '.join(f'{c:02d}' for c in CONFIG['comunas_act_2024_2025'])}) y "
         f"{f_resto} en las demas; el TERRENO va siempre por "
         f"{CONFIG['factor_comercial_terreno']}"),
        ("Predios por factor comercial",
         "; ".join(f"{k}: {v:,}" for k, v in
                   d["ACTUALIZACION"].value_counts().items())
         if "ACTUALIZACION" in d.columns else "n/d"),
        ("NOTA anexo",
         "el avaluo suma VANEXO (el total de anexos del predio) y no VALOANEX "
         "(el valor de UNA fila de anexo, que en la fila de la construccion "
         "viene en cero): con VALOANEX, 41.824 predios entraban sin su anexo y "
         "el avaluo reconstruido solo cuadraba con el AVALPRED de la base en el "
         "89.1% de los casos, contra el 99.99% con VANEXO"),
        ("Familias", ", ".join(p for p, _ in CONFIG["familias"])),
        ("Que predios entran",
         "predios con TODAS sus construcciones liquidadas por alguna de las "
         "tablas de arriba (contadas sobre el predio completo, sin anexos), "
         "cada una valorada (ACONCONS, VALORCONS y PUNTCONS > 0) y saliendo "
         "de la tabla de valor EN LAS DOS VIGENCIAS"
         + ("" if CONFIG["solo_predios_completos"]
            else " -- FILTRO DE PREDIO COMPLETO DESACTIVADO en esta corrida")
         + ("" if CONFIG["solo_valor_de_tabla"]
            else " -- FILTRO DE TABLA DESACTIVADO en esta corrida")),
        ("Que predios NO entran",
         "todo lo que no se liquida con las tablas de arriba: los predios a "
         "los que les falta liquidar alguna construccion (su valor total "
         "saldria corto), lo que va por MODELO "
         + ", ".join(f"({u}, salvo CONDICION {c})"
                     for u, c in CONFIG["usos_por_modelo"].items())
         + ", y lo valorado por fuera de tabla: ESPECIAL = 1 en la base "
           "(incluye los integrales, donde VALORCONS trae terreno y "
           "construccion juntos), ESPECIAL_2026 = 1, y los predios con "
           "METODO_LIQUIDACION INTEGRAL o MIXTO"),
        ("Descartadas por motivo (en cascada)",
         "; ".join(f"{m}: {n:,}"
                   for m, n in d.attrs.get("descartes", {}).items() if n)
         or "ninguna"),
        ("Bloques del resumen", "TABLA_ORIGEN x ACTIVIDAD_ECONOMICA de la ZHF "
                                "(residencial 011-016, comercial 021-023, "
                                "industrial 031-033, el resto OTRAS)"),
        ("ACTIVIDAD_ECONOMICA", "ultimos 3 digitos del codigo de ZHF; NO se usa "
                                "la columna TIPOLOGIA_ZHF del parquet, que sale "
                                "de una posicion fija (ZHF[9:11]) y queda "
                                "corrida en los codigos de 13 caracteres"),
        ("Percentiles", ", ".join(f"{p}%" for p in CONFIG["percentiles"])),
        ("Minimo de predios por bloque", CONFIG["min_predios_bloque"]),
        ("Tolerancia (%)", tol),
        ("Construcciones comparadas", len(d)),
        ("Predios", d["ID_PREDIO"].nunique()),
        ("Excluidas por no tener VM2 de tabla",
         ", ".join(f"{fam}: {n:,}"
                   for fam, n in d.attrs.get("excluidas_sin_vm2", {}).items())
         or "ninguna"),
        ("Tablas presentes en el reporte",
         ", ".join(sorted(d["TABLA_ORIGEN"].unique()))),
        ("VM2 vigencia mediano", round(d[s_vm2["vig"]].median())),
        ("VM2 liquidacion mediano", round(d[s_vm2["liq"]].median())),
        ("Variacion mediana (%)", round(d[s_vm2["var"]].median(), 2)),
        ("Variacion promedio (%)", round(d[s_vm2["var"]].mean(), 2)),
        ("Construcciones que suben (%)",
         round((d[s_vm2["dif"]] > 0).mean() * 100, 2)),
        ("Construcciones que bajan (%)",
         round((d[s_vm2["dif"]] < 0).mean() * 100, 2)),
        ("Fuera de tolerancia", fuera),
        ("Fuera de tolerancia (%)", round(fuera / len(d) * 100, 2)),
        ("Impacto en valor de construccion",
         round(d[serie("VALORCONS")["dif"]].sum())),
        ("Predios en la comparacion de avaluo", len(aval)),
        ("NOTA percentiles",
         "cada serie se ordena por separado: compara distribuciones, no casos"),
        ("NOTA NUM_PREDIOS",
         "conteo acumulado de predios del bloque (percentil x total de predios); "
         "el VM2 se ordena sobre construcciones, el avaluo sobre predios"),
        ("NOTA avaluo",
         "sale de los mismos predios que el VM2, pero AGREGADO POR PREDIO: el "
         "valor de construccion se suma y el terreno y el anexo se toman una "
         "sola vez. Un predio de tres construcciones ocupa tres filas en la "
         "comparacion de VM2 y UNA en la de avaluo"),
    ]
    resumen = pd.DataFrame(filas_resumen, columns=["CONCEPTO", "VALOR"])

    # --- Graficos (antes del Excel: si el xlsx esta abierto, no se pierden) --
    graficos = {}
    if CONFIG["generar_graficos"]:
        print("\n-- PASO 4: graficos")
        # Carpeta propia por base: cada tanda borra los PNG que encuentra.
        graficos = graficos_vigencia(
            bloques_vm2, bloques_aval,
            os.path.join(CONFIG["carpeta_results"], f"GRAFICOS{sufijo}"), fecha)
    crono.marca("VIGENCIA: graficos")

    # --- Detalle fila a fila: a parquet, no a Excel -------------------------
    if CONFIG["guardar_detalle"]:
        # El avaluo va por PREDIO: se cruza por ID_PREDIO, NUNCA por indice.
        cols_aval = [c for c in ("VTER_CAT_BASE", "VTER_CAT_LIQ",
                                 "VTER_COM_BASE", "VTER_COM_LIQ",
                                 "ORIGEN_TERRENO_LIQ", "INCREMENTO_TERRENO_PCT",
                                 "AVALUO_CAT_VIGENCIA", "AVALUO_CAT_LIQ",
                                 "DIF_AVALUO_CAT", "VARIACION_AVALUO_CAT_PCT",
                                 "AVALUO_COM_VIGENCIA", "AVALUO_COM_LIQ",
                                 "DIF_AVALUO_COM", "VARIACION_AVALUO_COM_PCT")
                     if not aval.empty and c in aval.columns]
        if cols_aval:
            d = d.merge(aval[["ID_PREDIO"] + cols_aval], on="ID_PREDIO",
                        how="left", validate="many_to_one")
        # Predios CON anexo. El anexo no se esta liquidando -la T10 no esta
        # aprobada, CONFIG["liquidar_anexos"] = False-, asi que su valor entra
        # al avaluo igual a los dos lados y amortigua la variacion del predio
        # con una parte que nadie aprobo. Con esta marca la app puede mostrar
        # solo predios cuyo avaluo esta liquidado entero. Va aqui, antes de
        # armar el detalle, para que la lleven los tres archivos: el detalle,
        # su Excel y los dos recortes publicos. Es 0/1 y no el valor porque
        # VANEXO exacto seria una llave para reidentificar el predio.
        for marco in (d, aval):
            if marco is not None and "VANEXO" in getattr(marco, "columns", []):
                marco["CON_ANEXO"] = (
                    pd.to_numeric(marco["VANEXO"], errors="coerce").fillna(0)
                    > 0).astype(int)

        cols = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "CONSTRUCCION_ID",
                "N_CONST_PREDIO", "CON_ANEXO",
                "COMUNA", "ZONA", "GRUPO_COMUNAS", "ESTRPRED",
                "ACTUALIZACION",
                "F_COMERCIAL", "CODIGO_ANTERIOR", "CODIGO_NUEVO",
                "USO_LADM", "CONDICION", "TABLA_ORIGEN",
                "TABLA_VALOR", "INST_LIQ_RESIDENCIAL", "ZHF", "TIPOLOGIA_ZHF",
                "ZHF_ANTERIOR", "TIPOLOGIA_ZHF_ANTERIOR", "CAMBIO_TIPOLOGIA",
                "ESPECIAL", "PREDIO_ESPECIAL",
                "ACTIVIDAD_ECONOMICA", "CLASIFICACION_SUELO", "AREA_MANEJO", "CLAVE",
                "PUNTCONS", "ANOCONST", "ACONCONS", "AREA_CONST",
                "VTER_CAT_BASE", "VTER_CAT_LIQ",
                "VTER_COM_BASE", "VTER_COM_LIQ",
                "ORIGEN_TERRENO_LIQ", "INCREMENTO_TERRENO_PCT", "VANEXO",
                "VALORCONS",
                "VALORCONS_CAT_VIGENCIA", "VALORCONS_CAT_LIQ",
                "DIF_VALORCONS_CAT", "VARIACION_VALORCONS_CAT_PCT",
                "VALORCONS_COM_VIGENCIA", "VALORCONS_COM_LIQ",
                "DIF_VALORCONS_COM", "VARIACION_VALORCONS_COM_PCT",
                "VM2_CAT_VIGENCIA", "VM2_CAT_LIQ", "DIF_CAT_ABS",
                "VARIACION_CAT_PCT",
                "VM2_COM_VIGENCIA", "VM2_COM_LIQ", "DIF_COM_ABS",
                "VARIACION_COM_PCT",
                "SENTIDO", "RANGO_VARIACION", "FUERA_TOLERANCIA",
                "AVALPRED", "AVALUO_CAT_VIGENCIA", "AVALUO_CAT_LIQ",
                "DIF_AVALUO_CAT", "VARIACION_AVALUO_CAT_PCT",
                "AVALUO_COM_VIGENCIA", "AVALUO_COM_LIQ", "DIF_AVALUO_COM",
                "VARIACION_AVALUO_COM_PCT"]
        # Codigo anterior (base) y nuevo (homologado); el anexo lleva el suyo.
        if {"DESTINOCONS", "DESTANEX"} <= set(d.columns):
            def _cod(v):
                n = pd.to_numeric(v, errors="coerce")
                return n.round().astype("Int64").astype(str).str.zfill(3).replace("<NA>", "")
            nuevo_c, nuevo_a = _cod(d["DESTINOCONS"]), _cod(d["DESTANEX"])
            es_anexo = nuevo_c.isin(["000", ""]) & ~nuevo_a.isin(["000", ""])
            d["CODIGO_NUEVO"] = nuevo_c.where(~es_anexo, nuevo_a)
            if {"DESTINOCONS_2026", "DESTANEX_2026"} <= set(d.columns):
                ant_c, ant_a = _cod(d["DESTINOCONS_2026"]), _cod(d["DESTANEX_2026"])
                d["CODIGO_ANTERIOR"] = ant_c.where(~es_anexo & (ant_c != ""), ant_a)
        det = d[[c for c in cols if c in d.columns]].copy()
        det["RANGO_VARIACION"] = det["RANGO_VARIACION"].astype(str)
        det["RANGO_VM2"] = det["VARIACION_CAT_PCT"].apply(
            lambda v: crear_rango_variacion(v, CONFIG["vigencia_base"]))
        det["RANGO_CONS_TOTAL"] = det["VARIACION_VALORCONS_CAT_PCT"].apply(
            lambda v: crear_rango_variacion(v, CONFIG["vigencia_base"]))
        det["RANGO_AVALUO"] = det["VARIACION_AVALUO_CAT_PCT"].apply(
            lambda v: crear_rango_variacion(v, CONFIG["vigencia_base"]))
        if {"VTER_CAT_BASE", "VTER_CAT_LIQ"} <= set(det.columns):
            ter_base = pd.to_numeric(det["VTER_CAT_BASE"], errors="coerce")
            ter_liq = pd.to_numeric(det["VTER_CAT_LIQ"], errors="coerce")
            ter_var = ((ter_liq / ter_base.where(ter_base > 0) - 1) * 100
                       ).round(6)
            det["RANGO_TERR"] = ter_var.apply(
                lambda v: crear_rango_variacion(v, CONFIG["vigencia_base"]))
        anexo_var = pd.Series(np.nan, index=det.index)
        if "VANEXO" in det.columns:
            anexo_var = pd.Series(
                np.where(pd.to_numeric(det["VANEXO"], errors="coerce").fillna(0) > 0,
                         0, np.nan), index=det.index)
        det["RANGO_ANEXO"] = anexo_var.apply(
            lambda v: crear_rango_variacion(v, CONFIG["vigencia_base"]))
        det.to_parquet(CONFIG["parquet_detalle"], index=False)
        print(f"\n   Detalle fila a fila: {CONFIG['parquet_detalle']} "
              f"({len(det):,} construcciones)")

        # Inconsistencia 2023 (solo rural) y su detalle (era modelo y ahora
        # tabla...): se calculan en inconsistencia_2023.py con la base cruzada
        # de esta corrida, sin archivos aparte. Van al detalle (y de ahi a la
        # comparacion de versiones); la marca va tambien a los recortes de la
        # app: por construccion, y por predio con 1 si alguna de sus
        # construcciones la tiene. En lo urbano quedan vacias.
        try:
            import inconsistencia_2023 as inc
            det = inc.agregar(det)
            det.to_parquet(CONFIG["parquet_detalle"], index=False)
            if aval is not None and not aval.empty:
                rural_aval = aval["ZONA"].astype(str) == "RURAL"
                predios_inc = set(det.loc[det[inc.COLUMNA] == 1, "ID_PREDIO"].astype(str))
                aval[inc.COLUMNA] = (aval["ID_PREDIO"].astype(str).isin(predios_inc)
                                     .astype(int).where(rural_aval))
                casos = inc.detalle_predio(det)
                aval[inc.DETALLE] = (aval["ID_PREDIO"].astype(str).str.strip().map(casos)
                                     .fillna("").where(rural_aval, ""))
        except Exception as e:                           # pragma: no cover
            print(f"   (no se pudo marcar INCONSISTENCIA_2023: {e})")

        if CONFIG["excel_detalle"]:
            ruta_det = os.path.join(
                CONFIG["carpeta_results"],
                f"DETALLE_LIQUIDADOS_{CONFIG['version_tablas']}{sufijo}_{fecha}.xlsx")
            print("   Escribiendo el detalle a Excel (puede tardar)...")
            exportar_detalle_excel(det, ruta_det,
                                   CONFIG["excel_detalle_muestra"])
            print(f"   Detalle en Excel: {ruta_det}")

        # --- Recorte anonimo: es lo unico que sube al repositorio publico ---
        publicas = ["COMUNA", "ZONA", "ACTUALIZACION", "TABLA_ORIGEN",
                    "TABLA_VALOR", "INST_LIQ_RESIDENCIAL", "USO_LADM",
                    "ACTIVIDAD_ECONOMICA", "CLASIFICACION_SUELO", "AREA_MANEJO", "CLAVE",
                    # Cuantas construcciones tiene el predio de esta fila. Va
                    # en el recorte publico porque la app filtra por el; no
                    # abre ninguna puerta que el recorte por predio no tuviera
                    # ya abierta, que publica esta misma columna.
                    "N_CONST_PREDIO", "CON_ANEXO",
                    # Marca de la construccion: corresponde a la columna P
                    # del detalle y es la que usa el filtro de la app.
                    "ESPECIAL",
                    # Marca de predio especial: la app la usa para el filtro
                    # "Excluir predios especiales"; como es la misma para todas
                    # las construcciones del predio, queda disponible aqui.
                    "PREDIO_ESPECIAL",
                    # La condicion juridica: la 9 es la propiedad horizontal
                    # propiamente dicha. Va al recorte porque es el corte que
                    # mas se pide, y no dice mas de lo que ya dice USO_LADM,
                    # que va desde el principio.
                    "CONDICION",
                    # Si la construccion se movio de zona entre entregas. La app
                    # filtra por ella: una que cambio de tipologia no compara lo
                    # mismo en las dos vigencias.
                    "CAMBIO_TIPOLOGIA",
                    # Solo rural: inconsistencia 2023 (inconsistencia_2023.py).
                    # Es una marca 0/1; la app filtra por ella.
                    "INCONSISTENCIA_2023",
                    "PUNTCONS",
                    "VALORCONS_CAT_VIGENCIA", "VALORCONS_CAT_LIQ",
                    "VARIACION_VALORCONS_CAT_PCT",
                    "VALORCONS_COM_VIGENCIA", "VALORCONS_COM_LIQ",
                    "VARIACION_VALORCONS_COM_PCT",
                    "VM2_CAT_VIGENCIA", "VM2_CAT_LIQ", "VARIACION_CAT_PCT",
                    "VM2_COM_VIGENCIA", "VM2_COM_LIQ", "VARIACION_COM_PCT"]

        # A nivel predio, la tabla y la actividad son las de la construccion mayor.
        publicas_predio = ["COMUNA", "ZONA", "ACTUALIZACION", "TABLA_ORIGEN",
                           "ORIGEN_TERRENO_LIQ",
                           "USO_LADM", "ACTIVIDAD_ECONOMICA",
                           "CLASIFICACION_SUELO", "AREA_MANEJO", "CLAVE",
                           "N_CONST_PREDIO", "N_TABLAS_PREDIO", "CON_ANEXO",
                           "PREDIO_ESPECIAL",
                           # Como la tabla y la actividad: la de la
                           # construccion de mayor area del predio.
                           "CONDICION",
                           # Esta NO es la de la construccion dominante: marca 1
                           # si CUALQUIERA de las del predio cambio de zona.
                           "CAMBIO_TIPOLOGIA",
                           # 1 si CUALQUIERA de las del predio tiene la
                           # inconsistencia 2023 (solo rural).
                           "INCONSISTENCIA_2023",
                           "VALORCONS_CAT_VIGENCIA", "VALORCONS_CAT_LIQ",
                           "VARIACION_VALORCONS_CAT_PCT",
                           "VALORCONS_COM_VIGENCIA", "VALORCONS_COM_LIQ",
                           "VARIACION_VALORCONS_COM_PCT",
                           "AVALUO_CAT_VIGENCIA", "AVALUO_CAT_LIQ",
                           "VARIACION_AVALUO_CAT_PCT",
                           "AVALUO_COM_VIGENCIA", "AVALUO_COM_LIQ",
                           "VARIACION_AVALUO_COM_PCT"]

        # Quitar el ID no basta: el valor exacto es una llave igual de buena.
        REDONDEO = {"VALORCONS_CAT_VIGENCIA": 100_000,
                    "VALORCONS_CAT_LIQ": 100_000,
                    "VALORCONS_COM_VIGENCIA": 100_000,
                    "VALORCONS_COM_LIQ": 100_000,
                    "VM2_CAT_VIGENCIA": 100, "VM2_CAT_LIQ": 100,
                    "VM2_COM_VIGENCIA": 100, "VM2_COM_LIQ": 100,
                    "AVALUO_CAT_VIGENCIA": 100_000, "AVALUO_CAT_LIQ": 100_000,
                    "AVALUO_COM_VIGENCIA": 100_000, "AVALUO_COM_LIQ": 100_000}
        TRIOS = (("VALORCONS_CAT_VIGENCIA", "VALORCONS_CAT_LIQ",
                  "VARIACION_VALORCONS_CAT_PCT"),
                 ("VALORCONS_COM_VIGENCIA", "VALORCONS_COM_LIQ",
                  "VARIACION_VALORCONS_COM_PCT"),
                 ("VM2_CAT_VIGENCIA", "VM2_CAT_LIQ", "VARIACION_CAT_PCT"),
                 ("VM2_COM_VIGENCIA", "VM2_COM_LIQ", "VARIACION_COM_PCT"),
                 ("AVALUO_CAT_VIGENCIA", "AVALUO_CAT_LIQ",
                  "VARIACION_AVALUO_CAT_PCT"),
                 ("AVALUO_COM_VIGENCIA", "AVALUO_COM_LIQ",
                  "VARIACION_AVALUO_COM_PCT"))

        def anonimizar(origen, columnas, orden):
            """El recorte que sale a la app: sin identificadores, redondeado y reordenado."""
            t = origen[[c for c in columnas if c in origen.columns]].copy()
            for col, paso in REDONDEO.items():
                if col in t.columns:
                    t[col] = (t[col] / paso).round() * paso
            # Las variaciones se rehacen sobre los valores ya redondeados.
            for vig, liq, var in TRIOS:
                if {vig, liq} <= set(t.columns):
                    t[var] = ((t[liq] / t[vig] - 1) * 100).round(2)
            # Se reordena por valor: el orden original corre junto al ID_PREDIO.
            hay = [c for c in orden if c in t.columns]
            return t.sort_values(hay, kind="stable", ignore_index=True)

        pub = anonimizar(det, publicas,
                         ["COMUNA", "TABLA_ORIGEN", "VM2_CAT_VIGENCIA"])
        pub.to_parquet(CONFIG["parquet_publico"], index=False)
        print(f"   Recorte publico por CONSTRUCCION: "
              f"{CONFIG['parquet_publico']} ({len(pub):,} filas, "
              f"{len(pub.columns)} columnas)")

        if aval is not None and not aval.empty:
            pub_p = anonimizar(aval, publicas_predio,
                               ["COMUNA", "TABLA_ORIGEN", "AVALUO_CAT_VIGENCIA"])
            pub_p.to_parquet(CONFIG["parquet_publico_predio"], index=False)
            print(f"   Recorte publico por PREDIO:       "
                  f"{CONFIG['parquet_publico_predio']} ({len(pub_p):,} filas, "
                  f"{len(pub_p.columns)} columnas)")

        # Los usos sin tabla quedan en $ 0: no van a la app (estan en el
        # reporte de post-inconsistencias). El archivo viejo se borra.
        sin_tabla = usos_sin_tabla(df_liq)
        if os.path.exists(CONFIG["parquet_sin_tabla"]):
            os.remove(CONFIG["parquet_sin_tabla"])
        print(f"   Usos sin tabla:                   "
              f"no se publica ({len(sin_tabla)} usos; ver post-inconsistencias)")

        # Solo los que tienen valor de tabla: lo que queda en $ 0 no va a la
        # app (esta en el reporte de post-inconsistencias).
        pub_anexos = anexos_y_parqueaderos(df_liq)
        pub_anexos = pub_anexos[pub_anexos["CON_VALOR"] == 1].reset_index(drop=True)
        pub_anexos.to_parquet(CONFIG["parquet_publico_anexos"], index=False)

        # Cobertura rural (conteos por via y motivo) y las reglas de la
        # entrega: la app no tiene la carpeta input/, asi que van aqui.
        try:
            import reglas_rurales
            cols_cob = reglas_rurales.COLUMNAS_COBERTURA
            liq_cob = (df_liq[[c for c in cols_cob if c in df_liq.columns]] if df_liq is not None
                       else pd.read_parquet(CONFIG["parquet_liquidacion"], columns=cols_cob))
            reglas_rurales.cobertura_con_valor(liq_cob).to_parquet(
                CONFIG["parquet_rural_cobertura"], index=False)
            reglas = reglas_rurales.cargar_reglas()
            reglas[reglas_rurales.COLUMNAS_LIMPIO].to_parquet(
                CONFIG["parquet_rural_reglas"], index=False)
            print(f"   Rural: cobertura y reglas ({reglas.attrs['archivo']})")
        except Exception as e:                           # pragma: no cover
            print(f"   (no se pudo escribir la cobertura rural: {e})")
        print(f"   Anexos y parqueaderos:            "
              f"{CONFIG['parquet_publico_anexos']} ({len(pub_anexos):,} filas, "
              f"{int(pub_anexos['CON_VALOR'].sum()):,} con valor de tabla)")

        # Con dos o mas versiones guardadas, el libro que las compara.
        if not CONFIG["excel_versiones"]:
            print("\n   Comparacion de versiones: APAGADA "
                  "(CONFIG['excel_versiones'] en comparacion_vigencia.py)")
        else:
            try:
                from comparacion_versiones import comparar_versiones
                comparar_versiones()
            except Exception as e:                       # pragma: no cover
                print(f"   (no se pudo armar la comparacion de versiones: {e})")

    # --- Excel de agregados (apagado por defecto) ---------------------------
    if not CONFIG["excel_reporte"]:
        print("\n   Libro de agregados: APAGADO (lo muestra la app). "
              "Se enciende con CONFIG['excel_reporte'] = True.")
        crono.marca("VIGENCIA: exportar excel")
        if df_liq is None:
            crono.resumen()
        return d

    ruta = os.path.join(CONFIG["carpeta_results"],
                        f"COMPARACION_VIGENCIA{sufijo}_{fecha}.xlsx")
    # Los anexos van despues de Conclusiones, como en el ejercicio anterior.
    anexos = {
        "Seleccion por comuna": seleccion,
        "Comparacion tablas": por_tabla,
        "Rangos variacion": rangos,
    }
    escribir_excel(general, bloques_vm2, bloques_aval, graficos, resumen,
                   concl, anexos, ruta)
    print(f"\n   Excel generado: {ruta}")

    print(f"     General                {len(general):>7,} filas")
    print(f"     Resumen VM2            {len(bloques_vm2):>7,} bloques")
    print(f"     Resumen Avaluos        {len(bloques_aval):>7,} bloques")
    print(f"     Graficos               "
          f"{sum(len(v) for v in graficos.values()):>7,} imagenes")
    print(f"     Reglas                 {len(resumen):>7,} parametros")
    print(f"     Conclusiones           {len(concl):>7,} filas")
    print(f"     Seleccion por comuna   {len(seleccion):>7,} filas")
    print(f"     Comparacion tablas     {len(por_tabla):>7,} filas")
    print(f"     Rangos variacion       {len(rangos):>7,} filas")
    crono.marca("VIGENCIA: exportar excel")

    if df_liq is None:
        crono.resumen()
    return d


def _cli():
    import argparse
    p = argparse.ArgumentParser(
        description="Compara el VM2 liquidado contra el que trae hoy la base.")
    p.add_argument("--tolerancia", type=float, default=None,
                   help="%% de variacion aceptada (default 10)")
    p.add_argument("--familias", default=None,
                   help="prefijos separados por coma, p.ej. T1_RESIDENCIAL,T2_EDIFICIOS")
    p.add_argument("--base", default=None, choices=["catastral", "comercial"],
                   help="en que base sale el reporte (default catastral)")
    p.add_argument("--excel-detalle", action="store_true",
                   help="escribe tambien el detalle liquidado a Excel, con "
                        "ID_PREDIO y numero predial, para revisar a mano")
    p.add_argument("--muestra", type=int, default=None,
                   help="filas del Excel de detalle, repartidas entre las "
                        "tablas (por defecto salen todas)")
    p.add_argument("--sin-graficos", action="store_true")
    p.add_argument("--sin-filtro-tablas", action="store_true",
                   help="deja entrar tambien los especiales e integrales, cuyo "
                        "valor de base no sale de la tabla (no recomendado)")
    p.add_argument("--con-predios-incompletos", action="store_true",
                   help="deja entrar tambien los predios con construcciones "
                        "sin liquidar, cuyo valor total queda corto (solo "
                        "para diagnosticar)")
    p.add_argument("--solo-anexos", action="store_true",
                   help="solo rehace el recorte de anexos y parqueaderos "
                        "desde LIQUIDACION_TABLAS.parquet, sin la comparacion")
    a = p.parse_args()
    if a.solo_anexos:
        pub_anexos = anexos_y_parqueaderos()
        pub_anexos.to_parquet(CONFIG["parquet_publico_anexos"], index=False)
        print(f"{CONFIG['parquet_publico_anexos']}: {len(pub_anexos):,} filas, "
              f"{int(pub_anexos['CON_VALOR'].sum()):,} con valor de tabla")
        return
    if a.sin_graficos:
        CONFIG["generar_graficos"] = False
    if a.sin_filtro_tablas:
        CONFIG["solo_valor_de_tabla"] = False
    if a.con_predios_incompletos:
        CONFIG["solo_predios_completos"] = False
    fam = [s.strip() for s in a.familias.split(",")] if a.familias else None
    comparacion_vigencia(tolerancia_pct=a.tolerancia, familias=fam,
                         base_valor=a.base,
                         excel_detalle=a.excel_detalle or None,
                         muestra=a.muestra)


if __name__ == "__main__":
    _cli()
