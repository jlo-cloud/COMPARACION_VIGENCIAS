"""
Opcion "Sensibilidad" de la ventana inicial (src/inicio.py) de app_vigencias.

Dos modos, segun donde corra la app:

  - EQUIPO LOCAL con los archivos con identificadores
    (output/versiones/V2/COMPARACION_VIGENCIA_DETALLE.parquet y
    LIQUIDACION_TABLAS.parquet): abre la app de revision completa,
    src/app_revision.py, tal cual (resumen, detalle con ID_PREDIO y marcas).

  - NUBE (Streamlit Community Cloud): esos archivos no estan -output/ no va a
    GitHub salvo los recortes anonimos- y se muestra el resumen con el recorte
    publico por predio (COMPARACION_VIGENCIA_PUBLICO_PREDIO), SIN
    identificadores: avaluo total, que varia mas, rangos por predio, mapa y
    tabla por comuna.

El recorte publico trae una fila por predio con avaluo y construccion de las
dos vigencias, y solo predios sin anexo (CON_ANEXO = 0) con todas sus
construcciones con valor: ahi el terreno es exactamente avaluo - construccion.
Su universo es mas chico que el de app_revision, que suma tambien anexos,
parqueaderos y predios con anexo, asi que las cifras no son iguales; la
pagina lo dice. Los rangos, colores y la forma de leer la variacion son los
mismos de app_revision.
"""
import runpy
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import mapa_comunas

SRC = Path(__file__).resolve().parent
RAIZ = SRC.parent
# Los mismos archivos que pide app_revision.py para arrancar.
RUTA_DET = RAIZ / "output" / "versiones" / "V2" / "COMPARACION_VIGENCIA_DETALLE.parquet"
RUTA_LIQ = RAIZ / "output" / "versiones" / "V2" / "LIQUIDACION_TABLAS.parquet"
APP_REVISION = SRC / "app_revision.py"

AZUL_TXT, ROJO_TXT, GRIS_TXT = "#1565C0", "#C62828", "#5f6368"
COMPONENTES = [("TERR", "Terreno"), ("CONS", "Construcción"), ("AVAL", "Avalúo")]
CORTES = [-np.inf, -50, -20, -5, -0.05, 0.05, 5, 10, 20, 50, 100, np.inf]
RANGOS = ["Baja más de 50 %", "Baja 20 a 50 %", "Baja 5 a 20 %", "Baja hasta 5 %",
          "Sin cambio", "Sube hasta 5 %", "Sube 5 a 10 %", "Sube 10 a 20 %",
          "Sube 20 a 50 %", "Sube 50 a 100 %", "Sube más de 100 %"]
OPCIONES = ["Todos", "Solo con", "Sin"]
CSS = """<style>
.tarjeta{border:1px solid #e0e3e7;border-radius:10px;padding:10px 14px;height:100%}
.t-tit{font-size:.82rem;color:#5f6368;margin-bottom:2px}
.t-val{font-size:1.25rem;font-weight:700;line-height:1.3;white-space:nowrap}
.t-sub{font-size:.85rem;margin-top:2px}
</style>"""


# ---------------------------------------------------------------- entrada
def hay_datos_locales() -> bool:
    return RUTA_DET.exists() and RUTA_LIQ.exists()


def mostrar(versiones: list, ruta_version, nombre_predio: str, v_base, v_liq) -> None:
    """Local con identificadores: app_revision. Si no: el resumen publico."""
    if hay_datos_locales():
        runpy.run_path(str(APP_REVISION), run_name="app_revision_desde_inicio")
        return
    con_predio = [v for v in versiones if ruta_version(v, nombre_predio).exists()]
    if not con_predio:
        st.warning("Todavía no hay datos publicados para la sensibilidad.")
        return
    mostrar_publica(con_predio, ruta_version, nombre_predio, v_base, v_liq)


# ---------------------------------------------------------------- formato
def _n(x) -> str:
    return "" if pd.isna(x) else f"{int(x):,}".replace(",", ".")


def _pesos(v) -> str:
    return "" if pd.isna(v) else "$ " + f"{v:,.0f}".replace(",", ".")


def _pct(v, signo: bool = True) -> str:
    if pd.isna(v):
        return ""
    t = f"{v:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"+{t} %" if signo and v > 0 else f"{t} %"


def _pesos_dif(v) -> str:
    return "" if pd.isna(v) else ("+" if v > 0 else "") + _pesos(v).replace("$ -", "-$ ")


def _corto(v) -> str:
    """$ 56.034.130.240.822 -> "≈ 56,0 billones"."""
    if pd.isna(v):
        return ""
    for div, txt in ((1e12, "billones"), (1e9, "mil millones"), (1e6, "millones")):
        if abs(v) >= div:
            return "≈ " + f"{v / div:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".") + f" {txt}"
    return ""


def _var(nuevo, viejo):
    nuevo, viejo = np.asarray(nuevo, dtype=float), np.asarray(viejo, dtype=float)
    return np.where(viejo > 0, (nuevo / np.where(viejo > 0, viejo, 1) - 1) * 100, np.nan)


def _color(v) -> str:
    if pd.isna(v) or abs(v) < 0.05:
        return GRIS_TXT
    return AZUL_TXT if v > 0 else ROJO_TXT


def _estilo_var(v):
    return f"color:{_color(v)};font-weight:600" if pd.notna(v) else ""


def _tarjeta(col, titulo: str, valor: str, sub: str = "", color: str = "#202124",
             color_sub: str = GRIS_TXT) -> None:
    col.markdown(f'<div class="tarjeta"><div class="t-tit">{titulo}</div>'
                 f'<div class="t-val" style="color:{color}">{valor}</div>'
                 f'<div class="t-sub" style="color:{color_sub}">{sub}</div></div>',
                 unsafe_allow_html=True)


def _etiqueta(cod: str, zona: str) -> str:
    if zona == "URBANO":
        return cod
    return f"{cod} · {mapa_comunas.nombres().get(cod, '')}".rstrip(" ·")


# ---------------------------------------------------------------- datos
# Inconsistencia 2023 (solo rural): la escribe comparacion_vigencia.py desde el
# Excel MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL (inconsistencia_2023.py).
INCONSISTENCIA = "INCONSISTENCIA_2023"
EXCEL_INCONSISTENCIA = "MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL"
COLUMNAS = ["COMUNA", "ZONA", "CON_ANEXO", "PREDIO_ESPECIAL", "CAMBIO_TIPOLOGIA",
            INCONSISTENCIA] + [f"{k}_{b}_{s}" for k in ("AVALUO", "VALORCONS")
                               for b in ("CAT", "COM") for s in ("VIGENCIA", "LIQ")]


def tiene_columna(ruta: str, columna: str) -> bool:
    import pyarrow.parquet as pq
    return columna in pq.read_schema(ruta).names


@st.cache_data(show_spinner="Leyendo el recorte público por predio…", max_entries=2)
def leer_predios(ruta: str, marca: float) -> pd.DataFrame:
    import pyarrow.parquet as pq
    hay = set(pq.read_schema(ruta).names)
    d = pd.read_parquet(ruta, columns=[c for c in COLUMNAS if c in hay])
    d["COMUNA"] = d["COMUNA"].astype(str).str.zfill(2)
    if "ZONA" not in d.columns:          # versiones viejas: como solo_zona de app_vigencias
        d["ZONA"] = np.where(pd.to_numeric(d["COMUNA"], errors="coerce") > 22, "RURAL", "URBANO")
    for c in ("CON_ANEXO", "PREDIO_ESPECIAL", "CAMBIO_TIPOLOGIA", INCONSISTENCIA):
        if c in d.columns:
            d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0).eq(1)
        elif c != INCONSISTENCIA:        # si los datos no la traen, no se inventa
            d[c] = False
    return d


def por_predio(d: pd.DataFrame, b: str) -> pd.DataFrame:
    """Terreno, construccion y avaluo de las dos vigencias. Solo predios sin
    anexo: ahi terreno = avaluo - construccion (con anexo, la resta lo mezclaria)."""
    d = d[~d["CON_ANEXO"]]
    num = lambda c: pd.to_numeric(d[c], errors="coerce").fillna(0)  # noqa: E731
    p = pd.DataFrame({"COMUNA": d["COMUNA"],
                      "AVAL_B": num(f"AVALUO_{b}_VIGENCIA"), "AVAL_L": num(f"AVALUO_{b}_LIQ"),
                      "CONS_B": num(f"VALORCONS_{b}_VIGENCIA"),
                      "CONS_L": num(f"VALORCONS_{b}_LIQ")})
    if INCONSISTENCIA in d.columns:
        p["INCONS"] = d[INCONSISTENCIA]
    p["TERR_B"] = p["AVAL_B"] - p["CONS_B"]
    p["TERR_L"] = p["AVAL_L"] - p["CONS_L"]
    return p[p["AVAL_B"] > 0]


def rango(b: pd.Series, l: pd.Series, v_base) -> pd.Series:
    """Rango de variacion de cada predio; vacio si no tiene el componente."""
    var = pd.Series(_var(l, b), index=b.index)
    r = pd.cut(var, CORTES, labels=RANGOS).astype(object)
    return r.where(b > 0, np.where(l > 0, f"Sin valor en {v_base}", None))


def resumen_por_comuna(p: pd.DataFrame) -> pd.DataFrame:
    extra = {"INCONS": ("INCONS", "sum")} if "INCONS" in p.columns else {}
    t = p.groupby("COMUNA").agg(PREDIOS=("AVAL_B", "size"),
                                **{f"{k}_{s}": (f"{k}_{s}", "sum")
                                   for k, _ in COMPONENTES for s in "BL"}, **extra)
    t.loc["TOTAL"] = t.sum(numeric_only=True)
    for k, _ in COMPONENTES:
        t[f"{k}_VAR"] = _var(t[f"{k}_L"], t[f"{k}_B"])
    return t


# ---------------------------------------------------------------- vista publica
def mostrar_publica(versiones: list, ruta_version, nombre_predio: str, v_base, v_liq) -> None:
    st.set_page_config(page_title=f"Sensibilidad {v_liq}", page_icon="🗺️", layout="wide")
    with st.sidebar:
        st.header(f"Sensibilidad {v_liq}")
        version = (st.selectbox("Versión de las tablas", versiones, index=len(versiones) - 1,
                                key="sen_version") if len(versiones) > 1 else versiones[-1])
        zona = {"Urbano": "URBANO", "Rural": "RURAL"}[
            st.segmented_control("Zona", ["Urbano", "Rural"], default="Urbano",
                                 key="sen_zona") or "Urbano"]
        b = {"Catastral": "CAT", "Comercial": "COM"}[
            st.segmented_control("Base de valor", ["Catastral", "Comercial"],
                                 default="Catastral", key="sen_base") or "Catastral"]
        ruta = ruta_version(version, nombre_predio)
        hay_inc = tiene_columna(str(ruta), INCONSISTENCIA)
        st.divider()
        st.caption("Filtros especiales")
        f_esp = st.radio("Predios especiales", OPCIONES, horizontal=True, key="sen_f_esp")
        f_zhf = st.radio("Cambio tipología ZHF", OPCIONES, horizontal=True, key="sen_f_zhf",
                         help="Alguna construcción del predio cambió de tipología de ZHF.")
        f_inc = st.radio("Inconsistencia 2023", OPCIONES, horizontal=True,
                         key="sen_f_inc", disabled=zona != "RURAL" or not hay_inc,
                         help="Alguna construcción del predio vale menos por m² (vigente "
                              "2026) que la mediana de las del mismo uso 2023 y año con el "
                              "puntaje inmediatamente inferior: sube el puntaje y baja el "
                              f"valor. Solo hay en lo rural. Cuáles son: en el Excel "
                              f"{EXCEL_INCONSISTENCIA}.")
        if zona == "RURAL" and not hay_inc:
            st.caption("Inconsistencia 2023: los datos de esta versión todavía no traen "
                       "la marca. Sale cuando se vuelva a correr comparacion_vigencia.py.")
        if zona != "RURAL" or not hay_inc:
            f_inc = "Todos"

    d = leer_predios(str(ruta), ruta.stat().st_mtime)
    d = d[d["ZONA"].astype(str) == zona]
    for col, op in (("PREDIO_ESPECIAL", f_esp), ("CAMBIO_TIPOLOGIA", f_zhf),
                    (INCONSISTENCIA, f_inc)):
        if op == "Todos" or col not in d.columns:
            continue
        if op == "Solo con":
            d = d[d[col]]
        elif op == "Sin":
            d = d[~d[col]]
    p = por_predio(d, b)

    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f'<div class="app-hero"><h1>Sensibilidad {v_liq} · resumen por '
                f'{"comuna" if zona == "URBANO" else "corregimiento"}</h1>'
                f'<p>Versión {version} de las tablas · sin identificadores</p></div>',
                unsafe_allow_html=True)
    if p.empty:
        st.info("Ningún predio cumple los filtros de la barra lateral.")
        return
    resumen(p, zona, b, v_base, v_liq)
    st.caption(
        f"Universo: los {_n(len(p))} predios del recorte público con avalúo en {v_base}, sin "
        "anexo y con todas sus construcciones con valor en "
        f"{v_liq}; el terreno es avalúo − construcción. No entran anexos, parqueaderos, "
        "lotes sin construcción ni predios con alguna construcción en $ 0 (pendientes "
        "de modelo), así que las cifras no son las mismas de la revisión local. El "
        "detalle con identificadores y las marcas de revisión solo están en el equipo "
        "local (src/app_revision.py).")


def resumen(p: pd.DataFrame, zona: str, b: str, v_base, v_liq) -> None:
    nombre = "comuna" if zona == "URBANO" else "corregimiento"
    tot = {k: (p[f"{k}_B"].sum(), p[f"{k}_L"].sum()) for k, _ in COMPONENTES}
    ab, al = tot["AVAL"]
    var = (al / ab - 1) * 100 if ab else np.nan

    st.markdown(f"#### Avalúo total {v_base} y {v_liq} "
                f"({'catastral' if b == 'CAT' else 'comercial'})")
    c1, c2, c3, c4 = st.columns([3, 3, 3, 2])
    _tarjeta(c1, f"Cuánto vale ({v_base})", _pesos(ab), _corto(ab))
    _tarjeta(c2, f"Cuánto va a valer ({v_liq})", _pesos(al), _corto(al))
    _tarjeta(c3, "Variación", _pct(var), f"{_pesos_dif(al - ab)} ({_corto(al - ab)})",
             color=_color(var), color_sub=_color(var))
    _tarjeta(c4, "Predios comparados", _n(len(p)), "recorte público")

    st.markdown("#### Qué varía más: terreno o construcción")
    dif_total = al - ab
    comp = pd.DataFrame([{
        "Componente": n, f"{v_base}": tot[k][0], f"{v_liq}": tot[k][1],
        "Diferencia": tot[k][1] - tot[k][0],
        "Variación %": (tot[k][1] / tot[k][0] - 1) * 100 if tot[k][0] else np.nan,
        # Terreno + construccion = 100 % (la fila del avaluo es la suma).
        "Peso en la variación %": ((tot[k][1] - tot[k][0]) / dif_total * 100
                                   if dif_total else np.nan),
    } for k, n in COMPONENTES])
    st.dataframe(
        comp.style.format({f"{v_base}": _pesos, f"{v_liq}": _pesos, "Diferencia": _pesos_dif,
                           "Variación %": _pct, "Peso en la variación %": lambda v: _pct(v, False)})
            .map(_estilo_var, subset=["Variación %"])
            .map(lambda v: f"color:{_color(v)}" if pd.notna(v) else "", subset=["Diferencia"])
            .apply(lambda f: ["font-weight:700" if f["Componente"] == "Avalúo" else ""] * len(f),
                   axis=1),
        hide_index=True, width="stretch")
    partes = comp[comp["Componente"] != "Avalúo"]
    if partes["Diferencia"].abs().gt(0).any():
        mayor = partes.loc[partes["Diferencia"].abs().idxmax()]
        st.caption(f"Lo que más mueve el avalúo es **{mayor['Componente'].lower()}** "
                   f"({_pesos_dif(mayor['Diferencia'])}, {_pct(mayor['Variación %'])}). "
                   "Peso en la variación: qué parte de la diferencia total aporta cada componente.")

    st.markdown("#### Rangos de variación por predio")
    como = st.segmented_control("Mostrar", ["Predios", "% de predios"], default="Predios",
                                key="sen_rangos_como") or "Predios"
    nuevo = f"Sin valor en {v_base}"
    rangos = pd.DataFrame({n: rango(p[f"{k}_B"], p[f"{k}_L"], v_base).value_counts()
                           for k, n in COMPONENTES}).reindex(RANGOS + [nuevo]).fillna(0)
    rangos = rangos[["Avalúo", "Terreno", "Construcción"]]
    if como == "% de predios":
        rangos = rangos / rangos.sum().replace(0, np.nan) * 100
        fmt = lambda v: _pct(v, False)  # noqa: E731
    else:
        fmt = _n
    color_fila = {r: (ROJO_TXT if r.startswith("Baja") else AZUL_TXT if r.startswith("Sube")
                      else GRIS_TXT) for r in rangos.index}
    st.dataframe(
        rangos.rename_axis("Rango").reset_index().style
        .format(fmt, subset=list(rangos.columns))
        .apply(lambda f: [f"color:{color_fila[f['Rango']]}"] * len(f), axis=1),
        hide_index=True, width="stretch", height=(len(rangos) + 1) * 35 + 3)
    st.caption(f"Cada columna cuenta los predios que tienen ese componente. {nuevo}: el "
               f"componente aparece en {v_liq}.")

    t = resumen_por_comuna(p)
    st.markdown(f"#### Mapa de Cali · por {nombre}")
    valor = st.segmented_control(
        "Valor", ["Variación del avalúo", f"Avalúo mediano {v_base}", f"Avalúo mediano {v_liq}"],
        default="Variación del avalúo", key="sen_map_valor") or "Variación del avalúo"
    g = p.groupby("COMUNA")
    med_b, med_l = g["AVAL_B"].median(), g["AVAL_L"].median()
    sin_total = t.drop("TOTAL")
    tooltip = pd.DataFrame({f"Avalúo {v_base}": sin_total["AVAL_B"].map(_pesos),
                            f"Avalúo {v_liq}": sin_total["AVAL_L"].map(_pesos),
                            "Variación": sin_total["AVAL_VAR"].map(_pct),
                            "Predios": sin_total["PREDIOS"].map(_n)})
    if valor == "Variación del avalúo":
        mapa_comunas.dibujar(sin_total["AVAL_VAR"], zona, escala="rojo_azul", titulo=valor,
                             formato=_pct, tooltip=tooltip)
    else:
        serie = med_b if valor.endswith(str(v_base)) else med_l
        mapa_comunas.dibujar(serie, zona, escala="azul", titulo=valor, formato=_pesos,
                             tooltip=tooltip, tope=float(pd.concat([med_b, med_l]).max()))
    st.caption("Variación: rojo baja, azul sube.")

    st.markdown(f"#### Por {nombre}")
    vista = pd.DataFrame({
        nombre.capitalize(): [i if i == "TOTAL" else _etiqueta(i, zona) for i in t.index],
        "Predios": t["PREDIOS"].to_numpy(),
        **({"Inconsistencia 2023": t["INCONS"].to_numpy()}
           if zona == "RURAL" and "INCONS" in t.columns else {}),
        f"Avalúo {v_base}": t["AVAL_B"].to_numpy(),
        f"Avalúo {v_liq}": t["AVAL_L"].to_numpy(),
        "Diferencia": (t["AVAL_L"] - t["AVAL_B"]).to_numpy(),
        "Var. avalúo": t["AVAL_VAR"].to_numpy(),
        "Var. terreno": t["TERR_VAR"].to_numpy(),
        "Var. construcción": t["CONS_VAR"].to_numpy(),
    })
    vars_ = [c for c in vista.columns if c.startswith("Var.")]
    st.dataframe(
        vista.style
        .format({f"Avalúo {v_base}": _pesos, f"Avalúo {v_liq}": _pesos,
                 "Diferencia": _pesos_dif, "Predios": _n, "Inconsistencia 2023": _n,
                 **{c: _pct for c in vars_}})
        .map(_estilo_var, subset=vars_)
        .map(lambda v: f"color:{_color(v)}" if pd.notna(v) else "", subset=["Diferencia"])
        .apply(lambda f: ["font-weight:700" if f.iloc[0] == "TOTAL" else ""] * len(f), axis=1),
        hide_index=True, width="stretch", height=(len(vista) + 1) * 35 + 3)
    if "Inconsistencia 2023" in vista.columns:
        st.caption("Inconsistencia 2023: predios con alguna construcción que vale menos por m² "
                   "que las del mismo uso 2023 y año con el puntaje inmediatamente inferior "
                   f"(BAJA_A_MAYOR_PUNTAJE = SI). Cuáles son: en el Excel {EXCEL_INCONSISTENCIA}, "
                   "hoja MARCADO, y en la columna INCONSISTENCIA_2023 del Excel de detalle.")
