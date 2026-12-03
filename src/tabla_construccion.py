
import pandas as pd
import numpy as np
import os
import glob
import re
from io import StringIO
import gc
from datetime import datetime

from Homologacion import aplicar_homologacion, cruce_uso_ladm, homologar_rural
from pre_inconsistencias import generar_reporte_inconsistencias
from uso_principal import uso_principal_const
from control import control, acunar_llave
from procesamiento_cambios import (procesar_cambios, procesar_cambios_reconocimiento,
                                   COLUMNAS_RECONOCIMIENTO, POR_CODIGO)


# =====================================================================
# ALCANCE URBANO: que comunas entran a la liquidacion
# =====================================================================
# Cali tiene 22 comunas urbanas y hasta ahora se liquidan 17. Las cinco que
# faltan -05, 06, 13, 16 y 18- se descartan aqui mismo, antes de armar las
# construcciones, asi que no llegan a ninguna etapa posterior: en el parquet
# de salida no hay ni una sola fila de ellas.
#
# Para incluirlas hay que hacer DOS cosas, y este interruptor hace las dos:
#   1. dejar de filtrarlas en este archivo, y
#   2. meterlas en un grupo de las tablas de valor, porque si entran pero no
#      pertenecen a ningun grupo el merge no les encuentra valor y se quedan
#      con VM2 = 0, que es como no haber entrado.
#
#     INCLUIR_COMUNAS_FALTANTES = True   -> entran, y se liquidan leyendo las
#                                           columnas *_10C_* de las tablas
#     INCLUIR_COMUNAS_FALTANTES = False  -> como estaba: quedan fuera
#
# Es una sola linea para prender y apagar. Liquidacion_tablas.py lee de aqui
# los dos grupos, asi que no hay una segunda lista que se pueda desincronizar.
#
# OJO: meterlas en el grupo de 10 es una DECISION, no algo que salga de los
# datos. Significa cobrarles con los valores que se calcularon para las otras
# diez comunas. Si mas adelante les hacen tabla propia, se agrega una columna
# *_5C_* al Excel de tablas y estas cinco pasan a un grupo nuevo.
INCLUIR_COMUNAS_FALTANTES = False

COMUNAS_FALTANTES = ["05", "06", "13", "16", "18"]

# Las que NO entran al proceso (se usa en los dos filtros de este archivo).
COMUNAS_EXCLUIDAS = [] if INCLUIR_COMUNAS_FALTANTES else list(COMUNAS_FALTANTES)

# Cambios fisicos (caracteristicas_unidad): apagado hasta que se apruebe
# usarlos. El archivo del 03/11/2026 trae areas con el decimal perdido.
APLICAR_CAMBIOS_FISICOS = False

# Cambios de Reconocimiento (uso, puntaje, area, pisos, ano de construcciones
# que ya estan en la base). Prendido: si no hay archivo, no hace nada. Se
# reconoce por el nombre (cambios_uso_puntaje o reconocimiento) en la carpeta
# de insumos; puede ser .xlsx, .parquet, .txt o .csv.
APLICAR_CAMBIOS_RECONOCIMIENTO = True

# Grupos con que se leen las tablas de valor (los usa Liquidacion_tablas.py).
COMUNAS_7 = ['02', '03', '04', '08', '17', '19', '22']
COMUNAS_10 = (['01', '07', '09', '10', '11', '12', '14', '15', '20', '21']
              + (COMUNAS_FALTANTES if INCLUIR_COMUNAS_FALTANTES else []))
# Version 2 de las tablas: EDIFICIOS (T2) e INDUSTRIAL (T4) ya no traen 10C,
# sino 5C y 5C_N, que parten las 10 comunas en dos. Las 5 extra de estas dos
# tablas se van con 5C_N; las demas tablas siguen con 10C.
COMUNAS_5 = ['01', '09', '10', '11', '12']
COMUNAS_5N = (['07', '14', '15', '20', '21']
              + (COMUNAS_FALTANTES if INCLUIR_COMUNAS_FALTANTES else []))

def convertir_a_float(df, columnas):
    # Los .txt del export traen coma decimal y los .parquet punto, y tras el
    # concat urbano+rural llegan mezclados en la misma columna: astype(float)
    # reventaba con "17567654,24".
    for col in columnas:
        if col not in df.columns:
            print(f"⚠️ La columna '{col}' no existe en el DataFrame")
            continue
        texto = df[col].astype(str).str.strip().str.replace(",", ".", regex=False)
        valor = pd.to_numeric(texto, errors="coerce")
        perdidos = int(valor.isna().sum() - df[col].isna().sum())
        if perdidos > 0:
            malos = texto[valor.isna() & df[col].notna()].unique()[:3]
            print(f"⚠️ {col}: {perdidos:,} valores no numericos -> NaN. "
                  f"Ejemplos: {list(malos)}")
        df[col] = valor
    return df


def convertir_a_int(df, columnas):
    for columna in columnas:

        print(f"\n--- {columna} ---")
        print("dtype:", df[columna].dtype)

        valores_no_numericos = df[
            pd.to_numeric(df[columna], errors='coerce').isna()
        ][columna].unique()

        print("Cantidad no numéricos:", len(valores_no_numericos))
        print("Ejemplos:", valores_no_numericos[:20])

        df[columna] = (
            pd.to_numeric(df[columna], errors='coerce')
            .fillna(0)
            .round(0)
            .astype(int)
        )

    return df

def convertir_a_string(df, columnas):
    for columna in columnas:
        try:
            df[columna] = df[columna].astype(str)
        except ValueError as e:
            print(f"Error al convertir la columna '{columna}' a string: {e}")
    return df

def convertir_a_cero(df, columnas):
    for columna in columnas:
        try:
            df[columna] = df[columna].fillna(0)
        except Exception as e:
            print(f"Error en la columna '{columna}': {e}")
    return df


import glob
import re
import pandas as pd


def leer_archivo(path, sep="|", decimal="."):
    extension = os.path.splitext(path)[1].lower()

    if extension == ".parquet":
        return pd.read_parquet(path)

    elif extension in [".txt", ".csv"]:
        codificaciones = ["utf-8", "latin1", "ISO-8859-1", "cp1252"]

        for enc in codificaciones:
            try:
                return pd.read_csv(
                    path,
                    sep=sep,
                    encoding=enc,
                    decimal=decimal
                )
            except UnicodeDecodeError:
                continue

        raise ValueError(
            f"No se pudo leer el archivo {path} con las codificaciones probadas."
        )

    else:
        raise ValueError(f"Formato no soportado: {extension}")
import glob
import re
from pathlib import Path
import glob
import os
import re

import insumos

# Clave de cada archivo en el manifiesto de la ventana (insumos.py).
CLAVE_INSUMO = {"predio": "predio_zhf", "no_conv": "construcciones_noconv",
                "conv": "construcciones_conv"}

def procesar_construcciones(base_path=None):
    """
    Carga los archivos de predios y construcciones desde la carpeta input.
    Si no se especifica base_path, utiliza automáticamente la carpeta
    input ubicada en la raíz del proyecto.
    """

    if base_path is None:
        base_path = (Path(os.environ.get("PRELIQ_RAIZ") or Path(__file__).resolve().parent.parent)
                     / "input" / "export_liq")
    else:
        base_path = Path(base_path)

    # Los nombres cambian de una entrega a otra: unas traen
    # "export_construccion_homologado" y "export_anexos_homologado", otras
    # "construccion_convencional" y "construccion_no_convencional". Los
    # patrones cubren las dos formas.
    #
    # ORDEN IMPORTANTE: no_conv va primero y su archivo se descarta de los
    # candidatos a conv. "convencional" tambien casa con "no_convencional" y
    # "construccion" casa con los dos, asi que sin esto 'conv' se quedaba con
    # el archivo equivocado -y ordenando por nombre descendente le tocaba
    # justamente el no convencional- sin que nada avisara.
    file_patterns = {
        "predio": r"export_predio_zhf",
        "no_conv": r"no.?convencional|anexo",
        #
        # "construccion" a secas era demasiado ancho: cuando llego
        # export_construccion_2025.txt -la entrega del anio pasado- le gano al
        # parquet por orden de nombre y el proceso empezo a leer los destinos
        # viejos, sin las columnas ESPECIAL, VALOR_M2 ni INTEGRAL.
        #
        # El lookbehind deja fuera "no_convencional": con dos entregas de
        # anexos en la carpeta, el patron suelto "convencional" se quedaba con
        # el archivo VIEJO de anexos como si fuera el de convencionales.
        "conv": r"(?<!no_)(?<!no-)(?<!no)convencional|construccion_homologado",
    }

    dataframes = {k: None for k in file_patterns}

    if insumos.manifiesto():
        # Con la ventana no se busca en la carpeta: solo los archivos elegidos.
        files = []
        print("📂 Insumos elegidos en la ventana:")
        for clave, ruta in (insumos.manifiesto().get("insumos") or {}).items():
            print(f" - {clave}: {os.path.basename(ruta)}")
    else:
        print(f"📂 Buscando archivos en: {base_path}")

        files = (
            glob.glob(str(base_path / "*.txt")) +
            glob.glob(str(base_path / "*.parquet")) +
            glob.glob(str(base_path / "*.csv"))
        )

        print("📂 Archivos encontrados:")
        if files:
            for f in files:
                print(" -", os.path.basename(f))
        else:
            print("⚠️ No se encontraron archivos en la carpeta.")

    usados = set()
    for name, pattern in file_patterns.items():
        # Ordenado por nombre DESCENDENTE: los export de predio empiezan por la
        # fecha (20260804_, 20260728_), asi que el primero es el mas reciente.
        # Antes se tomaba matched_files[0] del glob, que iba en orden
        # ascendente y se habria quedado con la entrega vieja.
        matched_files = sorted(
            (f for f in files
             if re.search(pattern, os.path.basename(f), re.IGNORECASE)
             and f not in usados),
            key=lambda f: os.path.basename(f), reverse=True)
        # Con manifiesto (la ventana) manda el archivo que se eligio alli, y
        # solo ese: no se busca nada mas en la carpeta.
        if insumos.manifiesto():
            elegido = insumos.ruta(CLAVE_INSUMO[name])
            matched_files = [elegido] if elegido else []
        if matched_files:
            usados.add(matched_files[0])

        if matched_files:
            try:
                dataframes[name] = leer_archivo(matched_files[0])
                print(f"✅ {name}: {os.path.basename(matched_files[0])}")
            except Exception as e:
                print(f"⚠️ Error leyendo {matched_files[0]}: {e}")
        else:
            print(f"⚠️ No se encontró archivo para '{name}'")

    # --- ZHF de la entrega anterior, pegada como ZHF_ANTERIOR ---------------
    # Sirve para ver que predios cambiaron de zona homogenea. Viene de
    # export_predio_<fecha>, que es OTRO archivo: el patron pide la fecha
    # pegada a "export_predio_" y por eso no casa con los
    # <fecha>_export_predio_zhf_<vigencia>, que son el predio principal.
    predios = sorted(
        (f for f in files
         if re.search(r"export_predio_\d{8}", os.path.basename(f), re.IGNORECASE)),
        key=lambda f: os.path.basename(f), reverse=True)
    if insumos.manifiesto():
        predios = [insumos.ruta("predio_anterior")] if insumos.ruta("predio_anterior") else []
    if dataframes["predio"] is not None and predios:
        anterior = predios[0]
        try:
            prev = leer_archivo(anterior)[["ID_PREDIO", "ZHF"]].copy()
            prev = (prev.rename(columns={"ZHF": "ZHF_ANTERIOR"})
                        .drop_duplicates("ID_PREDIO"))
            dataframes["predio"] = dataframes["predio"].merge(
                prev, on="ID_PREDIO", how="left", validate="many_to_one")
            hay = dataframes["predio"]["ZHF_ANTERIOR"].notna().sum()
            print(f"✅ ZHF_ANTERIOR desde {os.path.basename(anterior)}: "
                  f"{hay:,} de {len(dataframes['predio']):,} predios la traen")
        except Exception as e:
            print(f"⚠️ No se pudo agregar ZHF_ANTERIOR desde "
                  f"{os.path.basename(anterior)}: {e}")
    elif dataframes["predio"] is not None:
        print("⚠️ No hay export_predio_<fecha>: no se agrega ZHF_ANTERIOR")

    # Llave propia, acuñada aqui y no deducida de los datos: es la unica forma
    # de que ninguna construccion se confunda con otra mas adelante.
    for nombre, prefijo in (("conv", "C"), ("no_conv", "A")):
        if dataframes[nombre] is not None:
            dataframes[nombre] = dataframes[nombre].copy()
            dataframes[nombre]["LLAVE_CONST"] = acunar_llave(
                dataframes[nombre], prefijo)

    for k, v in dataframes.items():
        print(f"📊 {k}: {'OK' if v is not None else 'None'}")

    return (
        dataframes["predio"],
        dataframes["conv"],
        dataframes["no_conv"]
    )
def leer_cambios(base_path=None):
    """El archivo de cambios fisicos (caracteristicas_unidad_<fecha>) ya
    procesado, o None si no hay. Toma el mas reciente de la carpeta de
    insumos; con la ventana, el que se haya elegido alli."""
    if not APLICAR_CAMBIOS_FISICOS:
        print("ℹ️ Cambios fisicos apagados (APLICAR_CAMBIOS_FISICOS = False)")
        return None
    if insumos.manifiesto():
        ruta = insumos.ruta("cambios_fisicos")
        candidatos = [ruta] if ruta else []
    else:
        base = Path(base_path) if base_path else (
            Path(os.environ.get("PRELIQ_RAIZ") or Path(__file__).resolve().parent.parent)
            / "input" / "export_liq")
        candidatos = sorted(
            (f for f in glob.glob(str(base / "*"))
             if re.search(r"caracteristicas_unidad", os.path.basename(f), re.IGNORECASE)),
            key=lambda f: os.path.basename(f), reverse=True)
    if not candidatos:
        print("ℹ️ Sin archivo de cambios fisicos (caracteristicas_unidad): "
              "la base se usa tal cual")
        return None
    print(f"✅ cambios fisicos: {os.path.basename(candidatos[0])}")
    return procesar_cambios(leer_archivo(candidatos[0]))


def aplicar_cambios_fisicos(df_const, df_predio, cambios):
    """
    Reemplaza las construcciones de los predios que tuvieron cambio fisico.

    De cada predio del archivo de cambios se BORRA todo lo que la base tenia
    -construcciones y anexos- y se ponen en su lugar las filas del archivo, que
    traen el predio completo como quedo. Va despues de la homologacion porque
    esas filas ya vienen en codigo LADM. Tambien se recalculan el area
    construida (ARECPRED) y la de anexos (ACONANEXT) del predio.

    Esas filas no traen el valor de la vigencia (VALORCONS, VALOANEX): van en
    0, porque la construccion de antes ya no existe. CAMBIO_FISICO = 1 las
    marca.
    """
    if cambios is None or cambios.empty:
        df_const["CAMBIO_FISICO"] = 0
        return df_const, df_predio

    ids_predio = set(df_predio["ID_PREDIO"].astype(str))
    cambios = cambios[cambios["ID_PREDIO"].astype(str).isin(ids_predio)].copy()
    ids = set(cambios["ID_PREDIO"].astype(str))
    if cambios.empty:
        df_const["CAMBIO_FISICO"] = 0
        print("ℹ️ Ningun predio con cambio fisico esta en la base de esta corrida")
        return df_const, df_predio

    quitar = df_const["ID_PREDIO"].astype(str).isin(ids)
    print(f"🔁 Cambios fisicos: {len(ids):,} predios; se quitan "
          f"{int(quitar.sum()):,} construcciones y anexos de la base y se "
          f"agregan {len(cambios):,} del archivo de cambios")

    predio = (df_predio.assign(ID_PREDIO=df_predio["ID_PREDIO"].astype(str))
                       .drop_duplicates("ID_PREDIO").set_index("ID_PREDIO"))
    nuevas = pd.DataFrame({
        "ID_PREDIO": cambios["ID_PREDIO"].astype(str).to_numpy(),
        "DESTINOCONS": cambios["DESTINOCONS"].to_numpy(),
        "DESTANEX": cambios["DESTANEX"].to_numpy(),
        # Ya es LADM: el "original" es el mismo codigo.
        "DESTINOCONS_2026": cambios["DESTINOCONS"].to_numpy(),
        "DESTANEX_2026": cambios["DESTANEX"].to_numpy(),
        "USO_LADM": cambios["USO_LADM"].to_numpy(),
        "PUNTCONS": cambios["PUNTCONS"].to_numpy(),
        "TIPOANEXO": cambios["TIPOANEXO"].to_numpy(),
        "TPISCONS": cambios["TPISCONS"].to_numpy(),
        "ANOCONST": cambios["ANOCONST"].to_numpy(),
        "ACONCONS": cambios["ACONCONS"].to_numpy(),
        "ACONANEX": cambios["ACONANEX"].to_numpy(),
        "VALORCONS": 0.0, "VALOANEX": 0.0, "ESPECIAL": 0, "INTEGRAL": 0,
    })
    npn = nuevas["ID_PREDIO"].map(predio["NUMERO_PREDIAL_NACIONAL"]).astype(str)
    nuevas["NUMERO_PREDIAL_NACIONAL"] = npn
    nuevas["COMUNA"] = npn.str[9:11]
    nuevas["CONDICION"] = npn.str[21:22]
    if "VIGEPRED" in predio.columns:
        nuevas["VIGEPRED"] = nuevas["ID_PREDIO"].map(predio["VIGEPRED"])
    nuevas["AREA_CONST"] = np.where(nuevas["ACONCONS"] == 0, nuevas["ACONANEX"],
                                    nuevas["ACONCONS"])
    nuevas["LLAVE_CONST"] = acunar_llave(nuevas, "F")
    nuevas["CAMBIO_FISICO"] = 1

    base = df_const[~quitar].copy()
    base["CAMBIO_FISICO"] = 0
    # Mismo tipo que la base: ESPECIAL e INTEGRAL llegan como texto ("0"/"1")
    # y mezclados con enteros el parquet de salida no se puede escribir.
    for c in ("ESPECIAL", "INTEGRAL"):
        if c in base.columns and not pd.api.types.is_numeric_dtype(base[c]):
            nuevas[c] = "0"
    df_const = pd.concat([base, nuevas], ignore_index=True)

    # Areas del predio con lo que quedo.
    sumas = nuevas.groupby("ID_PREDIO")[["ACONCONS", "ACONANEX"]].sum()
    dp = df_predio.copy()
    llave = dp["ID_PREDIO"].astype(str)
    con = llave.isin(sumas.index)
    dp.loc[con, "ARECPRED"] = llave[con].map(sumas["ACONCONS"]).to_numpy()
    dp.loc[con, "ACONANEXT"] = llave[con].map(sumas["ACONANEX"]).to_numpy()
    control.marca("cambios fisicos", df_const,
                  baja_ok="construcciones de predios con cambio fisico",
                  alta_ok="filas del archivo de cambios fisicos")
    return df_const, dp


def leer_cambios_reconocimiento(base_path=None):
    """El archivo de cambios de Reconocimiento ya procesado, o None si no hay.
    Toma el mas reciente (por nombre) de la carpeta de insumos; con la
    ventana, el que se haya elegido alli."""
    if not APLICAR_CAMBIOS_RECONOCIMIENTO:
        print("ℹ️ Cambios de reconocimiento apagados (APLICAR_CAMBIOS_RECONOCIMIENTO = False)")
        return None
    if insumos.manifiesto():
        ruta = insumos.ruta("cambios_reconocimiento")
        candidatos = [ruta] if ruta else []
    else:
        base = Path(base_path) if base_path else (
            Path(os.environ.get("PRELIQ_RAIZ") or Path(__file__).resolve().parent.parent)
            / "input" / "export_liq")
        candidatos = sorted(
            (f for f in glob.glob(str(base / "*"))
             if insumos.es_cambios_reconocimiento(os.path.basename(f))
             and not os.path.basename(f).startswith("~$")),
            key=lambda f: os.path.basename(f), reverse=True)
    if not candidatos:
        print("ℹ️ Sin archivo de cambios de reconocimiento (cambios_uso_puntaje): "
              "la base se usa tal cual")
        return None
    print(f"✅ cambios de reconocimiento: {os.path.basename(candidatos[0])}")
    ruta = candidatos[0]
    crudo = (pd.read_excel(ruta) if str(ruta).lower().endswith((".xlsx", ".xls"))
             else leer_archivo(ruta))
    return procesar_cambios_reconocimiento(crudo)


def aplicar_cambios_reconocimiento(df_const, df_predio, cambios):
    """
    Corrige uso, puntaje, area, pisos y ano de las construcciones que trae el
    archivo de Reconocimiento. Es el R de la liquidacion 2025:

      - Cada fila del archivo se cruza con la base por ID_PREDIO + area
        redondeada a entero (en la base, el area de la construccion: ACONCONS,
        o ACONANEX si es anexo).
      - En las que cruzan, cada columna toma el valor del archivo si viene; si
        viene vacia, se queda la de la base. El valor de la vigencia
        (VALORCONS) se conserva: es la misma construccion, solo corregida.
      - Las demas construcciones del predio no se tocan.

    Ademas de lo que hacia el R:
      - Si el uso nuevo cambia de convencional (001-076) a anexo (077-120) o
        al reves, se pasan DESTINOCONS/DESTANEX y el area a su columna.
      - Si dos filas del archivo dan la misma llave se usa la primera, y lo
        que no cruza se reporta (el R lo perdia sin avisar).
      - Los anexos se cruzan por su area (ACONANEX).
      - Las filas con RETIRAR = SI quitan esa construccion de la base.
      - Se recalculan ARECPRED y ACONANEXT de los predios tocados.
    CAMBIO_RECONOCIMIENTO = 1 marca las filas corregidas. Deja el reporte en
    output/cambios/CAMBIOS_RECONOCIMIENTO_<fecha>.xlsx.
    """
    df_const = df_const.copy()
    df_const["CAMBIO_RECONOCIMIENTO"] = 0
    if cambios is None or cambios.empty:
        return df_const, df_predio
    # Las columnas que se van a escribir, en numero (a veces llegan como texto).
    for col in ["DESTINOCONS", "DESTANEX", "ACONANEX"] + COLUMNAS_RECONOCIMIENTO:
        if not pd.api.types.is_numeric_dtype(df_const[col]):
            df_const[col] = pd.to_numeric(df_const[col], errors="coerce").fillna(0)

    aconcons = pd.to_numeric(df_const["ACONCONS"], errors="coerce").fillna(0)
    aconanex = pd.to_numeric(df_const["ACONANEX"], errors="coerce").fillna(0)
    area = pd.Series(np.where(aconcons > 0, aconcons, aconanex), index=df_const.index)
    llave = (df_const["ID_PREDIO"].astype(str) + "_"
             + area.round(0).astype("Int64").astype(str))

    repetidas = cambios[cambios.duplicated("LLAVE_RECONOCIMIENTO", keep="first")]
    cambios = cambios.drop_duplicates("LLAVE_RECONOCIMIENTO", keep="first")
    por_llave = cambios.set_index("LLAVE_RECONOCIMIENTO")
    cruza_todo = llave.isin(por_llave.index)
    # RETIRAR = SI: la construccion se quita de la base.
    retirar = cruza_todo & llave.map(por_llave["RETIRAR"]).fillna(False).astype(bool)
    retiradas = df_const[retirar].copy()
    cruza = cruza_todo & ~retirar
    idx = df_const.index[cruza]
    c = por_llave.loc[llave[cruza].to_numpy()].set_axis(idx)

    antes = df_const.loc[idx, ["ID_PREDIO", "USO_LADM", "DESTINOCONS", "DESTANEX"]
                         + COLUMNAS_RECONOCIMIENTO + ["ACONANEX"]].copy()

    # Uso: solo donde se reconocio. Codigo 001-076 convencional, 077-120 anexo.
    cod = c["COD_USO"]
    con_uso = cod.notna() & (cod > 0)
    iu = cod.index[con_uso]
    nuevo = cod[con_uso].astype(int)
    df_const.loc[iu, "USO_LADM"] = nuevo.map(POR_CODIGO).to_numpy()
    df_const.loc[iu, "DESTINOCONS"] = np.where(nuevo <= 76, nuevo, 0)
    df_const.loc[iu, "DESTANEX"] = np.where(nuevo > 76, nuevo, 0)

    for col in ("PUNTCONS", "TPISCONS", "ANOCONST"):
        v = c[col]
        df_const.loc[v.index[v.notna()], col] = v[v.notna()].to_numpy()

    # Area: a la columna que corresponda al tipo (ya con el uso nuevo).
    es_anexo = pd.to_numeric(df_const.loc[idx, "DESTANEX"], errors="coerce").fillna(0) > 0
    area_nueva = c["ACONCONS"].where(c["ACONCONS"].notna(), area.loc[idx])
    df_const.loc[idx, "ACONANEX"] = np.where(es_anexo, area_nueva, 0.0)
    df_const.loc[idx, "ACONCONS"] = np.where(es_anexo, 0.0, area_nueva)
    df_const.loc[idx, "CAMBIO_RECONOCIMIENTO"] = 1

    # Lo que no cruzo: el predio no esta en la base, o esta pero ninguna
    # construccion tiene esa area.
    en_base = set(df_const["ID_PREDIO"].astype(str))
    sin_cruce = cambios[~cambios["LLAVE_RECONOCIMIENTO"].isin(set(llave[cruza_todo]))].copy()
    sin_cruce["MOTIVO"] = np.where(sin_cruce["ID_PREDIO"].isin(en_base),
                                   "El predio esta, pero ninguna construccion tiene esa area",
                                   "El predio no esta en la base de la corrida")
    print(f"🔧 Cambios de reconocimiento: {len(idx):,} construcciones corregidas en "
          f"{df_const.loc[idx, 'ID_PREDIO'].nunique():,} predios | "
          f"{len(retiradas):,} retiradas | "
          f"{len(sin_cruce):,} filas del archivo sin cruce | "
          f"{len(repetidas):,} llaves repetidas en el archivo")

    df_const = df_const[~retirar]

    # Areas del predio con lo que quedo.
    tocados = (set(df_const.loc[idx, "ID_PREDIO"].astype(str))
               | set(retiradas["ID_PREDIO"].astype(str)))
    dp = df_predio.copy()
    if tocados:
        sub = df_const[df_const["ID_PREDIO"].astype(str).isin(tocados)]
        sumas = (sub.groupby(sub["ID_PREDIO"].astype(str))[["ACONCONS", "ACONANEX"]].sum()
                 .reindex(sorted(tocados), fill_value=0.0))
        llave_p = dp["ID_PREDIO"].astype(str)
        con = llave_p.isin(sumas.index)
        dp.loc[con, "ARECPRED"] = llave_p[con].map(sumas["ACONCONS"]).to_numpy()
        dp.loc[con, "ACONANEXT"] = llave_p[con].map(sumas["ACONANEX"]).to_numpy()

    # Reporte: antes y despues de cada fila corregida, y lo que no cruzo.
    try:
        despues = df_const.loc[idx, antes.columns.drop("ID_PREDIO")]
        aplicados = pd.concat([antes.add_suffix("_ANTES").rename(
                                   columns={"ID_PREDIO_ANTES": "ID_PREDIO"}),
                               despues.add_suffix("_DESPUES")], axis=1)
        if "LLAVE_CONST" in df_const.columns:
            aplicados.insert(1, "LLAVE_CONST", df_const.loc[idx, "LLAVE_CONST"])
        carpeta = Path(__file__).resolve().parent.parent / "output" / "cambios"
        carpeta.mkdir(parents=True, exist_ok=True)
        salida = carpeta / f"CAMBIOS_RECONOCIMIENTO_{datetime.now():%Y%m%d}.xlsx"
        with pd.ExcelWriter(salida) as xl:
            aplicados.to_excel(xl, sheet_name="APLICADOS", index=False)
            retiradas.to_excel(xl, sheet_name="RETIRADAS", index=False)
            sin_cruce.drop(columns=["LLAVE_RECONOCIMIENTO"]).to_excel(
                xl, sheet_name="SIN_CRUCE", index=False)
            repetidas.drop(columns=["LLAVE_RECONOCIMIENTO"]).to_excel(
                xl, sheet_name="LLAVES_REPETIDAS", index=False)
        print(f"   Reporte: {salida}")
    except Exception as e:                       # el reporte no frena la corrida
        print(f"   ⚠️ No se pudo escribir el reporte de cambios de reconocimiento: {e}")

    control.marca("cambios reconocimiento", df_const,
                  baja_ok="construcciones con RETIRAR = SI en el archivo de reconocimiento")
    return df_const, dp


def renombrar_destinos(d):
    """
    Renombra el destino crudo a las columnas que espera Homologacion.

    DESTINOCONS -> DESTINOCONS_2026 y DESTANEX -> DESTANEX_2026. Las entregas
    llegan CRUDAS, sin homologar, porque la homologacion la hace
    Homologacion.py; USO_LADM tampoco viene, lo pone ese modulo al cruzar con
    su tabla de nombres.

    Existe como funcion y no como tres renames sueltos porque el reparto la
    llama tres veces: urbano_24, urbano_25 y rural.
    """
    return d.rename(columns={"DESTINOCONS": "DESTINOCONS_2026",
                             "DESTANEX": "DESTANEX_2026"})


# Las homologadas para consulta, con la MISMA estructura de las que hay en
# TRABAJO/HOMOLOGACION/consulta (construccion_<tipo>_homologado_<fecha>):
# un archivo por export de origen (la convencional trae tambien las que la
# homologacion paso a anexo), el destino del export en _2025 como alla, y
# ORIGEN = ACTUALIZADO (comunas ya en LADM), NO_ACTUALIZADO o RURAL.
CARPETA_HOMOLOGADAS = './output/results/CONSTRUCCIONES_HOMOLOGADAS'
COLUMNAS_HOMOLOGADAS = {
    'convencional': ['ID_PREDIO', 'NUMERO_PREDIAL', 'NUMERO_PREDIAL_NACIONAL', 'ID_CONSTRUCCION',
                     'DESTINOCONS_2025', 'CONCONS', 'ACONCONS', 'PUNTCONS', 'VALORCONS', 'TPISCONS',
                     'ANOCONST', 'ESPECIAL', 'VALOR_M2', 'VIGENCIA_INICIAL', 'INTEGRAL', 'COMUNA',
                     'CONDICION', 'TIPO_CONSTRUCCION', 'CONSANEX', 'DESTANEX_2025', 'TIPOANEXO',
                     'ACONANEX', 'DESTINOCONS', 'DESTANEX', 'USO_LADM', 'ORIGEN'],
    'no_convencional': ['ID_PREDIO', 'DESTINOCONS_2025', 'CONCONS', 'ACONCONS', 'PUNTCONS',
                        'TPISCONS', 'ANOCONST', 'COMUNA', 'CONDICION', 'TIPO_CONSTRUCCION',
                        'CONSANEX', 'DESTANEX_2025', 'TIPOANEXO', 'ACONANEX', 'VALOANEX',
                        'DESTINOCONS', 'DESTANEX', 'USO_LADM', 'ORIGEN'],
}
_ENTEROS_HOMOLOGADAS = ['DESTINOCONS_2025', 'CONCONS', 'PUNTCONS', 'TPISCONS', 'ANOCONST',
                        'CONDICION', 'CONSANEX', 'DESTANEX_2025', 'TIPOANEXO', 'DESTINOCONS',
                        'DESTANEX']
_TEXTO_HOMOLOGADAS = ['ID_PREDIO', 'NUMERO_PREDIAL', 'NUMERO_PREDIAL_NACIONAL', 'ID_CONSTRUCCION',
                      'VALORCONS', 'ESPECIAL', 'VALOR_M2', 'VIGENCIA_INICIAL', 'INTEGRAL', 'COMUNA',
                      'TIPO_CONSTRUCCION', 'VALOANEX', 'USO_LADM', 'ORIGEN']


def exportar_homologadas(d, fecha=None):
    """Escribe construccion_convencional_homologado_<fecha>.parquet y
    construccion_no_convencional_homologado_<fecha>.parquet (antes de
    pre-inconsistencias: estan todas)."""
    from datetime import datetime
    fecha = fecha or datetime.now().strftime('%Y%m%d')
    os.makedirs(CARPETA_HOMOLOGADAS, exist_ok=True)
    h = pd.DataFrame(index=d.index)
    h['ID_PREDIO'] = d['ID_PREDIO']
    h['NUMERO_PREDIAL'] = d['NUMERO_PREDIAL_x'] if 'NUMERO_PREDIAL_x' in d else d.get('NUMERO_PREDIAL')
    for c in ('NUMERO_PREDIAL_NACIONAL', 'ID_CONSTRUCCION', 'CONCONS', 'ACONCONS', 'PUNTCONS',
              'VALORCONS', 'TPISCONS', 'ANOCONST', 'ESPECIAL', 'VALOR_M2', 'VIGENCIA_INICIAL',
              'INTEGRAL', 'CONSANEX', 'TIPOANEXO', 'ACONANEX', 'VALOANEX', 'DESTINOCONS',
              'DESTANEX', 'USO_LADM', 'CONDICION'):
        h[c] = d[c] if c in d.columns else pd.NA
    h['DESTINOCONS_2025'] = d['DESTINOCONS_2026']
    h['DESTANEX_2025'] = d['DESTANEX_2026']
    comuna = d['COMUNA'].astype(str).str.strip().str.zfill(2)
    h['COMUNA'] = comuna
    actualizadas = sorted(set(COMUNAS_7) | {'01', '03', '09', '10', '11', '12', '22'})
    h['ORIGEN'] = np.select([pd.to_numeric(comuna, errors='coerce') > 22, comuna.isin(actualizadas)],
                            ['RURAL', 'ACTUALIZADO'], default='NO_ACTUALIZADO')
    # El archivo de donde vino: la llave empieza por C (convencional) o A (anexo).
    de_conv = d['LLAVE_CONST'].astype(str).str.startswith('C')
    h['TIPO_CONSTRUCCION'] = np.where(de_conv, 'CONVENCIONAL', 'NO_CONVENCIONAL')
    for c in _ENTEROS_HOMOLOGADAS:
        h[c] = pd.to_numeric(h[c], errors='coerce').fillna(0).astype('int64')
    for c in ('ACONCONS', 'ACONANEX'):
        h[c] = pd.to_numeric(h[c], errors='coerce').fillna(0).astype('float64')
    for c in _TEXTO_HOMOLOGADAS:
        h[c] = h[c].astype('string')
    for tipo, filas in (('convencional', de_conv), ('no_convencional', ~de_conv)):
        ruta = f'{CARPETA_HOMOLOGADAS}/construccion_{tipo}_homologado_{fecha}.parquet'
        h.loc[filas, COLUMNAS_HOMOLOGADAS[tipo]].to_parquet(ruta, index=False)
        print(f"✅ Homologadas ({tipo}): {int(filas.sum()):,} -> {ruta}")


def cruces_const_predio(df_predio, df_conv, df_noconv, df_cambios=None):


    print(f"Filas: {len(df_predio)}")
    print(f"Predios únicos: {df_predio['ID_PREDIO'].nunique()}")

    # Ver duplicados
    print(df_predio[df_predio.duplicated('ID_PREDIO', keep=False)].sort_values('ID_PREDIO'))

    # Eliminar duplicados (conserva el primero)
    df_predio = df_predio.drop_duplicates(subset='ID_PREDIO')

    # Contar nuevamente
    print(f"Filas: {len(df_predio)}")
    print(f"Predios únicos: {df_predio['ID_PREDIO'].nunique()}")

    df_conv.columns = df_conv.columns.str.strip()
    df_noconv.columns = df_noconv.columns.str.strip()
    df_predio.columns = df_predio.columns.str.strip()
    ### Transformar las variables 

    df_predio = convertir_a_cero(df_predio, ['AREAPRED','ACONANEX', 'ARECPRED','VTER','AVALPRED','VCONST','VANEXO','ESTRPRED','LATITUDE','LONGITUDE'])
    df_predio = convertir_a_float(df_predio, ['AREAPRED', 'ARECPRED','ACONANEX','VTER','AVALPRED','VCONST','VANEXO','LATITUDE','LONGITUDE'])
    df_predio = convertir_a_int(df_predio,['ESTRPRED','ZHF'])
    df_predio = convertir_a_string(df_predio,['ID_PREDIO','NUMERO_PREDIAL_NACIONAL'])
    df_conv = convertir_a_string(df_conv,['ID_PREDIO','NUMERO_PREDIAL_NACIONAL'])

    df_predio['ZHF'] = (
        pd.to_numeric(df_predio['ZHF'], errors='coerce')
        .fillna(0)
        .astype(int)
    )
    
    df_predio['CONDICION'] = df_predio['NUMERO_PREDIAL_NACIONAL'].str[21:22].astype(int)
    df_predio['COMUNA'] = df_predio['NUMERO_PREDIAL_NACIONAL'].str[9:11].astype(str)
    # Predios que si estan en el export pero quedan fuera por comuna. Sus
    # construcciones se quitan antes del cruce: no son "sin predio".
    ids_todos = set(df_predio['ID_PREDIO'].astype(str))
    df_predio = df_predio[~df_predio['COMUNA'].isin(COMUNAS_EXCLUIDAS)]
    # Las comunas marcadas en la ventana; sin manifiesto entran todas.
    if insumos.comunas():
        df_predio = df_predio[df_predio['COMUNA'].isin(insumos.comunas())]
        print(f"Comunas elegidas ({len(insumos.comunas())}): {', '.join(insumos.comunas())}")
    ids_fuera_alcance = ids_todos - set(df_predio['ID_PREDIO'].astype(str))
    print("Total de predios:", df_predio.shape)

           
    df_conv = df_conv[df_conv['ID_PREDIO'].notna()]
    df_noconv = df_noconv[df_noconv['ID_PREDIO'].notna()]


    df_conv['ID_TERR'] = df_conv['NUMERO_PREDIAL_NACIONAL'].astype(str).str[1:21]
    df_predio['ID_TERR'] = df_predio['NUMERO_PREDIAL_NACIONAL'].astype(str).str[1:21]
    
    df_conv['NUM_CONST_TERR'] = df_conv.groupby('ID_TERR')['ID_TERR'].transform('count')

    df_num_const = (
    df_conv[['ID_PREDIO','NUM_CONST_TERR']]
    .drop_duplicates(subset='ID_PREDIO', keep='first'))
    
    print(f"Convencionales: {df_conv.shape}, No convencionales: {df_noconv.shape}")
    
    df_predio['AREA_TERR'] = df_predio.groupby('ID_TERR')['ID_TERR'].transform('count')
    
    df_predio = pd.merge(df_predio,df_num_const, on='ID_PREDIO',how='left')
    df_predio = df_predio.rename(columns={'ACONANEX': 'ACONANEXT'})

    ####### 

    

    print("🚀 INICIO USO PRINCIPAL")
    df_conv['DESTINOCONS'] = (
    df_conv['DESTINOCONS']
    .astype(str)
    .str.strip()
    )

    df_conv['DESTINOCONS'] = pd.to_numeric(
        df_conv['DESTINOCONS'],
        errors='coerce'
    )

    df_predio_usop = uso_principal_const(df_predio, df_conv)
    

    print("✅ TERMINÓ USO PRINCIPAL")
    print(f'✅ LAS VARIABLES CON USO P {df_predio_usop.dtypes}')
    print("➡️ SIGUE DESPUÉS DE USO PRINCIPAL")
    print(f'✅ CAMBIAN DE TIPOUSO {df_predio_usop['CAMBIA_TIPOUSO'].value_counts()}')
    print(f'✅ CAMBIAN DE TIPOPRED {df_predio_usop['CAMBIA_TIPOPRED'].value_counts()}')


####


    # # Columnas que quieres revisar
    # cols = [
    #     'ID_PREDIO',
    #     'CAT_USO',
    #     'IPU',
    #     'DESTINOCONS',
    #     'CONDICION',
    #     'TIPOPRED',
    #     'TIPOUSO',
    #     'TIPOUSO_AJUSTADO',
    #     'CAMBIA_TIPOUSO'
    # ]

    # # Cantidad de categorías
    # n_cat = df_predio_usop['TIPOUSO_AJUSTADO'].nunique(dropna=False)
    # print(f"Categorías de TIPOUSO_AJUSTADO: {n_cat}")

    # # Aproximadamente 1000 registros repartidos entre las categorías
    # n_por_grupo = max(1, 1000 // n_cat)

    # muestra = (
    #     df_predio_usop
    #     .groupby('TIPOUSO_AJUSTADO', dropna=False, group_keys=False)
    #     .apply(lambda x: x.sample(min(len(x), n_por_grupo), random_state=42))
    # )

    # print(muestra['TIPOUSO_AJUSTADO'].value_counts())

    # muestra[cols].to_excel(
    #     r"C:\Users\USUARIO\Desktop\CATASTRO 2026\TRABAJO\LIQUIDACION\LIQUIDACION\muestra_tipouso_ajustado.xlsx",
    #     index=False
    # )

    # print(f"Registros exportados: {len(muestra)}")


####
    ##Borrar destinocons
    df_predio_usop.drop(columns='DESTINOCONS', inplace=True)

    ## Unifica las construcciones convencionaales y  no convencionales
    df_const = pd.concat([df_conv, df_noconv], ignore_index=True)

    if ids_fuera_alcance:
        fuera = df_const['ID_PREDIO'].astype(str).isin(ids_fuera_alcance)
        print(f"Construcciones de comunas fuera del alcance: {int(fuera.sum()):,}")
        df_const = df_const[~fuera]
        control.marca("comunas fuera del alcance", df_const,
                      baja_ok="predios de comunas excluidas o no elegidas")

    
    # El NPN de la construccion se reemplaza por el del predio, pero se guarda
    # aparte para el archivo de construcciones sin predio.
    if 'NUMERO_PREDIAL_NACIONAL' in df_const.columns:
        df_const.rename(columns={'NUMERO_PREDIAL_NACIONAL': '_NPN_EXPORT'},
                        inplace=True)
    else:
        print("ℹ️ NUMERO_PREDIAL_NACIONAL no existe en df_const")
        
    df_const = df_const.merge(
        df_predio[['ID_PREDIO', 'VIGEPRED','NUMERO_PREDIAL_NACIONAL']],
        on='ID_PREDIO',
        how='left'
    )
    print("Antes:", len(df_const))

    # Construcciones cuyo predio no esta en el export de predios: sin predio no
    # hay comuna, ZHF ni estrato con que liquidarlas. No se pierden en silencio:
    # salen en la hoja PREDIO de pre-inconsistencias, con las columnas tal
    # como llegaron en los exports, y el control las cuenta.
    sin_predio = (df_const[df_const['NUMERO_PREDIAL_NACIONAL'].isna()]
                  .drop(columns=['NUMERO_PREDIAL_NACIONAL', 'VIGEPRED',
                                 'LLAVE_CONST', 'ID_TERR', 'NUM_CONST_TERR'],
                        errors='ignore')
                  .rename(columns={'_NPN_EXPORT': 'NUMERO_PREDIAL_NACIONAL'}))
    if len(sin_predio):
        print(f"⚠️ {len(sin_predio):,} construcciones de "
              f"{sin_predio['ID_PREDIO'].nunique():,} predios que no estan en "
              f"el export de predios (hoja PREDIO de pre-inconsistencias)")
    df_const = (df_const.dropna(subset=['NUMERO_PREDIAL_NACIONAL'])
                .drop(columns=['_NPN_EXPORT'], errors='ignore').copy())
    control.marca("cruce con export de predios", df_const,
                  baja_ok="construcciones sin predio en el export de predios")

    print("Después filtro comunas:", len(df_const))
   
    print("NPN nulos construcciones :", df_const['NUMERO_PREDIAL_NACIONAL'].isna().sum())
    df_const.drop(columns=['COMUNA'], errors='ignore', inplace=True)
    df_const['COMUNA'] = df_const['NUMERO_PREDIAL_NACIONAL'].str[9:11].astype(str)
    
    print("Antes:", len(df_const))

  

    df_const = df_const[
        df_const['COMUNA'].notna() &
        ~df_const['COMUNA'].isin(COMUNAS_EXCLUIDAS)
    ]
    if insumos.comunas():
        df_const = df_const[df_const['COMUNA'].isin(insumos.comunas())]

    print("Después:", len(df_const))
    print(f"Convencionales: {df_conv.shape}, No convencionales: {df_noconv.shape}")


    print("Total de construcciones:", df_const.shape)
    
   
    if 'COMUNA' not in df_const.columns:
        df_const['COMUNA'] = df_const['NUMERO_PREDIAL_NACIONAL'].str[9:11].astype(str)
    if 'CONDICION' not in df_const.columns:
        df_const['CONDICION'] = df_const['NUMERO_PREDIAL_NACIONAL'].str[21:22].astype(str)
        
    #Asegurar COMUNA como numérico para filtrar
   
    aconcons = pd.to_numeric(df_const['ACONCONS'], errors='coerce').fillna(0)
    aconanex = pd.to_numeric(df_const['ACONANEX'], errors='coerce').fillna(0)
    df_const['AREA_CONST'] = np.where(aconcons == 0, aconanex, aconcons)
    

    # ============================================================
    # SEPARAR URBANO Y RURAL
    # ============================================================
    df_const['COMUNA'] = pd.to_numeric(df_const['COMUNA'], errors='coerce')
    urbano = df_const[df_const['COMUNA'] <= 22].copy()
    rural = df_const[df_const['COMUNA'] > 22].copy()
    

    print(f'✅ Construcciones zona urbana: {urbano.shape}')
    print(f'✅ Construcciones zona rural: {rural.shape}')

    # ============================================================
    # HOMOLOGACIÓN URBANO - SEPARAR POR AÑO DE ACTUALIZACIÓN
    # ============================================================
    urbano['COMUNA'] = (
    urbano['COMUNA']
    .astype('Int64')   # conserva los NaN
    .astype(str)
    .str.zfill(2)
    )
    
    # Las comunas de la actualizacion 2024 son COMUNAS_7, arriba en este mismo
    # archivo. Antes habia una segunda lista identica declarada aqui: dos copias
    # del mismo dato es como se desincronizan.
    actualizacion_2025 = ['01','03','09','10','11','12','22']

    # EL CORTE ES SOLO POR COMUNA:
    #   comuna actualizada    -> ya viene homologada, solo se le pone USO_LADM
    #   comuna sin actualizar -> hay que traducirle el destino
    #
    # Antes se exigia ademas VIGEPRED == '2026-01-01 00:00:00'. Esa igualdad
    # exacta sobre texto excluia a los predios de vigencia 2027 -los MAS
    # actualizados, no los menos- y les traducia un destino que ya estaba en la
    # codificacion nueva: aplicar_homologacion mapea 3->12 y 5->13, asi que
    # salian con el destino equivocado. Y siendo texto, bastaba con que un
    # export trajera la fecha sin la hora para que la condicion fuera falsa en
    # todas las filas y se retradujeran las 436.000 construcciones de estas
    # comunas sin que nada avisara.
    #
    # Cortar solo por comuna cuesta 3 predios: el 121852 y el 122303 de la
    # comuna 09, que traen destino 114 de la codificacion vieja, y el 305368 de
    # la 12. No se liquidan mal, se descartan: cruce_uso_ladm solo procesa
    # convencionales de destino 1 a 76 y anexos por encima de 76, asi que lo que
    # no encaja se cae y queda contado en "descartadas (no 1-76 ni anexo>76)",
    # que pasa de 6 a 10 construcciones.
    #
    # Las comunas 03 y 22 estan en las dos actualizaciones; la union las deja
    # una sola vez.
    COMUNAS_ACTUALIZADAS = sorted(set(COMUNAS_7) | set(actualizacion_2025))

    urbano_24 = urbano[urbano['COMUNA'].isin(COMUNAS_ACTUALIZADAS)].copy()
    urbano_25 = urbano.drop(urbano_24.index).copy()

    print("Total urbano:", len(urbano))
    print("Urbano 2024:", len(urbano_24))
    print("Urbano 2025:", len(urbano_25))
    print("Suma:", len(urbano_24) + len(urbano_25))
    # ============================================================
    # PREPARAR COLUMNAS PARA HOMOLOGACIÓN
    # ============================================================
    
    # Extraer CONDICION del predial nacional (para 2025 y rural)
    urbano_25['CONDICION'] = urbano_25['NUMERO_PREDIAL_NACIONAL'].str[21:22].astype(str)
    
    # Renombrar para las funciones de homologación
    urbano_24 = renombrar_destinos(urbano_24)
    urbano_25 = renombrar_destinos(urbano_25)
    
    cols = ['DESTANEX_2026', 'DESTINOCONS_2026']

    for df in [urbano_24, urbano_25]:
        df[cols] = (
            df[cols]
            .apply(pd.to_numeric, errors='coerce')
            .astype('Int64')
        )
    
    # Convertir a numérico
    urbano_24['DESTINOCONS_2026'] = pd.to_numeric(urbano_24['DESTINOCONS_2026'], errors='coerce')
    urbano_24['DESTANEX_2026'] = pd.to_numeric(urbano_24['DESTANEX_2026'], errors='coerce')
    urbano_25['DESTINOCONS_2026'] = pd.to_numeric(urbano_25['DESTINOCONS_2026'], errors='coerce')
    urbano_25['DESTANEX_2026'] = pd.to_numeric(urbano_25['DESTANEX_2026'], errors='coerce')

    # ============================================================
    # PREPARAR COLUMNAS PARA HOMOLOGACIÓN
    # ============================================================

    # Extraer CONDICION del predial nacional (para 2025 y rural)
    urbano_25['CONDICION'] = urbano_25['NUMERO_PREDIAL_NACIONAL'].str[21:22].astype(str)

    # Renombrar para las funciones de homologación
    urbano_24 = renombrar_destinos(urbano_24)
    urbano_25 = renombrar_destinos(urbano_25)


    # Convertir a numérico
    urbano_24['DESTINOCONS_2026'] = pd.to_numeric(urbano_24['DESTINOCONS_2026'], errors='coerce')
    urbano_24['DESTANEX_2026'] = pd.to_numeric(urbano_24['DESTANEX_2026'], errors='coerce')
    urbano_25['DESTINOCONS_2026'] = pd.to_numeric(urbano_25['DESTINOCONS_2026'], errors='coerce')
    urbano_25['DESTANEX_2026'] = pd.to_numeric(urbano_25['DESTANEX_2026'], errors='coerce')
    

    # ============================================================
    # APLICAR HOMOLOGACIÓN URBANO
    # ============================================================

    # 2025: usa aplicar_homologacion() con np.select y condiciones complejas
    if len(urbano_25) > 0:
        urbano_25 = aplicar_homologacion(urbano_25)
        print(f"✅ Homologación 2025 aplicada: {len(urbano_25)} registros")

    # 2024: usa cruce_uso_ladm() con merge directo a tablas LADM
    if len(urbano_24) > 0:
        urbano_24 = cruce_uso_ladm(urbano_24)
        print(f"✅ Homologación 2024 aplicada: {len(urbano_24)} registros")

    # Unir urbano homologado
    urbano = pd.concat([urbano_25, urbano_24], ignore_index=True, join='outer')

    # ============================================================
    # RURAL: HOMOLOGACIÓN LADM
    # ============================================================

    if len(rural) > 0:
        # Preparar columnas rural igual que urbano
        rural = renombrar_destinos(rural)
        rural['DESTINOCONS_2026'] = pd.to_numeric(rural['DESTINOCONS_2026'], errors='coerce')
        rural['DESTANEX_2026'] = pd.to_numeric(rural['DESTANEX_2026'], errors='coerce')
        rural['CONDICION'] = rural['NUMERO_PREDIAL_NACIONAL'].str[21:22].astype(str)
            

        
        # Aplicar homologación rural
        rural = homologar_rural(rural)
        print(f"✅ Homologación rural aplicada: {len(rural)} registros")

    # ============================================================
    # UNIR URBANO Y RURAL
    # ============================================================

    # Asegurar mismas columnas antes del concat
    all_cols = set(urbano.columns) | set(rural.columns)
    for col in all_cols:
        if col not in urbano.columns:
            urbano[col] = np.nan
        if col not in rural.columns:
            rural[col] = np.nan

    # Alinear tipos de columnas comunes
    for col in urbano.columns:
        if col in rural.columns and urbano[col].dtype != rural[col].dtype:
            if urbano[col].dtype == 'object' or rural[col].dtype == 'object':
                urbano[col] = urbano[col].astype(str).replace('nan', np.nan)
                rural[col] = rural[col].astype(str).replace('nan', np.nan)
            elif urbano[col].dtype in ['int64', 'float64'] and rural[col].dtype in ['int64', 'float64']:
                urbano[col] = urbano[col].astype(float)
                rural[col] = rural[col].astype(float)

    df_const = pd.concat([urbano, rural], ignore_index=True)

    control.marca("homologacion", df_const)

    print(f"✅ Total después de homologación: {len(df_const)}")
    print(f"✅ Columnas disponibles: {list(df_const.columns)}")

    # Asegurar COMUNA y CONDICION existan y sean string limpio
    if 'COMUNA' not in df_const.columns:
        df_const['COMUNA'] = df_const['NUMERO_PREDIAL_NACIONAL'].str[9:11]
    df_const['COMUNA'] = df_const['COMUNA'].fillna('00').astype(str)

    if 'CONDICION' not in df_const.columns:
        df_const['CONDICION'] = df_const['NUMERO_PREDIAL_NACIONAL'].str[21:22]
    df_const['CONDICION'] = df_const['CONDICION'].fillna('0').astype(str)

    df_const = df_const.drop(columns='NUM_CONST_TERR') ### Aqui se elimina para luego cruzarla

    # Predios con cambio fisico: su base se reemplaza por el archivo de cambios.
    df_const, df_predio_usop = aplicar_cambios_fisicos(df_const, df_predio_usop,
                                                       df_cambios)

    df_const = convertir_a_cero(df_const,['PUNTCONS', 'ACONCONS', 'TPISCONS', 'ANOCONST', 'ACONANEX', 'TIPOANEXO'])
    df_const = convertir_a_float(df_const, ['ACONCONS', 'ACONANEX'])
    df_const = convertir_a_int(df_const, ['PUNTCONS', 'TIPOANEXO','ANOCONST','TPISCONS'])
    df_predio_usop = convertir_a_string(df_predio_usop,['ID_PREDIO'])

   
    df_predio_usop = convertir_a_cero(df_predio_usop, ['AREAPRED','ACONANEXT', 'ARECPRED','VTER','AVALPRED','VCONST','VANEXO','ESTRPRED','LATITUDE','LONGITUDE'])
    df_predio_usop = convertir_a_float(df_predio_usop, ['AREAPRED', 'ARECPRED','ACONANEXT','VTER','AVALPRED','VCONST','VANEXO','LATITUDE','LONGITUDE'])
    df_predio_usop = convertir_a_int(df_predio_usop,['ESTRPRED','NUM_CONST_TERR','CONDICION'])
    df_predio_usop = convertir_a_string(df_predio_usop,['ID_PREDIO','NUMERO_PREDIAL_NACIONAL','COMUNA'])

    df_predio_usop['INFORMALIDAD'] = np.where(
        ((df_predio_usop['CONDICION'] == 5) & 
         (df_predio_usop["NUMERO_PREDIAL_NACIONAL"].astype(str).str[-1] != "1")) | 
        (df_predio_usop['CONDICION'] == 2),
        1, 0
    ).astype(int)

    # Cambios de Reconocimiento: corrigen uso, puntaje y area de construcciones
    # que ya estan (despues de Cartografia, que reemplaza predios enteros).
    df_const, df_predio_usop = aplicar_cambios_reconocimiento(
        df_const, df_predio_usop, leer_cambios_reconocimiento())

    df_const['AREA_CONST'] = np.where(df_const['ACONCONS']==0, df_const['ACONANEX'], df_const['ACONCONS'])


    df_const = convertir_a_cero(df_const,['PUNTCONS', 'ACONCONS', 'VALORCONS', 'TPISCONS', 'ANOCONST','DESTINOCONS','DESTANEX', 'TIPOANEXO','ACONANEX', 'VALOANEX','AREA_CONST'])
    df_const = convertir_a_float(df_const, ['ACONCONS', 'VALORCONS', 'VALOANEX','AREA_CONST'])
    df_const = convertir_a_int(df_const, ['PUNTCONS', 'ANOCONST','TPISCONS','DESTINOCONS','TIPOANEXO','DESTANEX'])
    df_const = convertir_a_string(df_const,['ID_PREDIO','NUMERO_PREDIAL_NACIONAL'])
    df_const.drop(columns='NUMERO_PREDIAL_NACIONAL', inplace=True)
    
    # Merge construccion y predio
    df_const_predio = pd.merge(df_const, df_predio_usop, on='ID_PREDIO', how='left')

    control.marca("cruce con predio", df_const_predio)

    print(f'✅ REVISION CRUCE ENTRE CONSTRUCCION Y PREDIO {len(df_const)-len(df_const_predio)}')

    # 🔎 DIAGNÓSTICO DEL CRUCE (por qué -2 y por qué se recrea COMUNA)
    _dups = df_predio_usop['ID_PREDIO'].duplicated(keep=False)
    print(f"🔎 ID_PREDIO duplicados en df_predio_usop: {int(_dups.sum())} filas "
          f"/ {df_predio_usop.loc[_dups, 'ID_PREDIO'].nunique()} predios")
    if _dups.any():
        print(df_predio_usop.loc[_dups, ['ID_PREDIO', 'NUMERO_PREDIAL_NACIONAL', 'COMUNA']]
              .sort_values('ID_PREDIO').head(20).to_string())
    # ¿Colisionaron las COMUNA en el merge?
    print(f"🔎 Columnas COMUNA tras merge: {[c for c in df_const_predio.columns if c.startswith('COMUNA')]}")
    # Construcciones que NO cruzaron con predio (NPN del lado predio queda NaN)
    if 'NUMERO_PREDIAL_NACIONAL' in df_const_predio.columns:
        _sin_predio = df_const_predio['NUMERO_PREDIAL_NACIONAL'].isna().sum()
        print(f"🔎 Construcciones sin predio en el cruce (NPN NaN → COMUNA='nan'): {int(_sin_predio)}")

    # ⚠️ RECREAR COMUNA SI SE PERDIÓ EN EL MERGE
    if 'COMUNA' not in df_const_predio.columns:
        df_const_predio['COMUNA'] = df_const_predio['NUMERO_PREDIAL_NACIONAL'].str[9:11].astype(str)
        print("⚠️ COMUNA recreada en df_const_predio después del merge")
    
    # Asegurar que CONDICION también exista
    if 'CONDICION' not in df_const_predio.columns:
        df_const_predio['CONDICION'] = df_const_predio['NUMERO_PREDIAL_NACIONAL'].str[21:22].astype(str)


    #### Aplicar formatos

    df_const_predio = convertir_a_cero(df_const_predio,['PUNTCONS', 'ACONCONS', 'VALORCONS', 'TPISCONS', 'ANOCONST','DESTINOCONS','DESTANEX', 'TIPOANEXO', 'VALOANEX','AREA_CONST','VTER','VCONST','VANEXO','AVALPRED','AREAPRED','ARECPRED','ACONANEXT'])
    df_const_predio = convertir_a_float(df_const_predio, ['ACONCONS', 'VALORCONS', 'VALOANEX','AREA_CONST','ACONANEX','AREAPRED','ARECPRED','ACONANEXT'])
    df_const_predio = convertir_a_int(df_const_predio, ['ANOCONST'])
    df_const_predio = convertir_a_string(df_const_predio,['ID_PREDIO','NUMERO_PREDIAL_NACIONAL','COMUNA'])

    
    

    # print(df_predio_final['ESPECIAL'].unique())
    # ============================================================
    # CONTINUAR CON EL PROCESAMIENTO (AHORA CON DATOS LIMPIOS)
    # ============================================================
    
    ### Ordenar los convencionales
    df_conv_ord = df_const_predio[df_const_predio['DESTINOCONS'] > 0].copy()

    print(f'✅construcciones convencionales {df_conv_ord.shape}')

    # Desempate: CONCONS y, si tambien se repite (212 veces dentro del
    # predio), la fila del insumo (LLAVE_CONST, unica). mergesort es estable:
    # con el mismo insumo cada construccion recibe siempre el mismo
    # consecutivo. Sin esto, 934 construcciones empatadas en destino, area y
    # puntaje quedaban en el orden que decidiera quicksort.
    df_conv_ord = df_conv_ord.sort_values(
        ['DESTINOCONS', 'AREA_CONST', 'PUNTCONS', 'CONCONS', 'LLAVE_CONST'],
        ascending=[True, False, False, True, True], kind='mergesort'
    )

    df_conv_ord['CONSECUTIVO'] = df_conv_ord.groupby('ID_PREDIO').cumcount() + 1

    ### Ordenar los no convecionales

    df_noconv_ord = df_const_predio[df_const_predio['DESTINOCONS'] == 0].copy()
    print(f'✅construcciones  NO convencionales {df_noconv_ord.shape}')

    # Mismo desempate: CONSANEX (vacio en 704, repetido 53 veces) y la fila
    # del insumo.
    df_noconv_ord = df_noconv_ord.sort_values(
        ['DESTANEX', 'AREA_CONST', 'TIPOANEXO', 'CONSANEX', 'LLAVE_CONST'],
        ascending=[True, False, False, True, True], kind='mergesort'
    )

    df_noconv_ord['CONSECUTIVO'] = df_noconv_ord.groupby('ID_PREDIO').cumcount() + 1

    del df_const_predio
    gc.collect()

    df_const_predio = pd.concat([df_conv_ord, df_noconv_ord], ignore_index=True)

    
    # CONSTRUCCION_ID = ID_PREDIO-<C|A><consecutivo 2>-<destino 3>, p. ej.
    # 123456-C01-012 (un predio no pasa de 50 construcciones; con 2 digitos
    # llega a 99). Con separadores y ancho fijo no se repite: pegado sin
    # guiones, la 1 con destino 12 y la 11 con destino 2 daban la misma llave
    # (31 repetidas en el export del 03/11/2026).
    # Por columnas y no con apply(axis=1), que iba fila por fila (~30 s).
    def _destino_txt(col):
        v = pd.to_numeric(df_const_predio[col], errors='coerce')
        ok = v.notna() & (v > 0)
        return ok, np.trunc(v.where(ok, 0)).astype('int64').astype(str).str.zfill(3)
    _ok_cons, _txt_cons = _destino_txt('DESTINOCONS')
    _ok_anex, _txt_anex = _destino_txt('DESTANEX')
    _idx = df_const_predio.index
    df_const_predio['CONSTRUCCION_ID'] = (
        df_const_predio['ID_PREDIO'].astype(str) + '-' +
        pd.Series(np.where(_ok_cons, 'C', 'A'), index=_idx) +
        df_const_predio['CONSECUTIVO'].astype(int).astype(str).str.zfill(2) + '-' +
        pd.Series(np.select([_ok_cons, _ok_anex], [_txt_cons, _txt_anex], '000'),
                  index=_idx)
    )

   
    control.marca("llave CONSTRUCCION_ID", df_const_predio)
    df_const_predio.to_parquet(insumos.base_construcciones("./output/todas_las_construcciones.parquet"))
    exportar_homologadas(df_const_predio)
    del df_predio_usop, df_const, df_conv, df_noconv
    gc.collect()

    # Activado: genera el reporte y devuelve la base SIN los predios
    # inconsistentes, que es lo pedido -no se liquidan hasta que los ajusten-.
    # Con los criterios de hoy son ~64.000 predios, el 8.8%. Para volver a
    # correr sin descontar, comente la primera linea y descomente la segunda.
    df_const_predio_clean = generar_reporte_inconsistencias(
        df_const_predio, sin_predio=sin_predio)
    control.marca("pre_inconsistencias", df_const_predio_clean,
                  baja_ok="predios a los que les falta informacion")
    # df_const_predio_clean = df_const_predio.copy()

    print(f'PREDIOS DESCONTADOS POR INCONSISTENCIAS {df_const_predio['ID_PREDIO'].nunique()-df_const_predio_clean['ID_PREDIO'].nunique()}')


    return df_const_predio_clean

    