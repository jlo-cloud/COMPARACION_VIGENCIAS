"""
App de SENSIBILIDAD: la liquidacion completa 2027 por comuna, para revisarla.

Dos vistas:
  1. Resumen por comuna: cuanto vale (2026) y cuanto va a quedar (2027) la
     construccion, el terreno y el avaluo, con su variacion, y el mapa de Cali
     con el valor mediano por comuna (por predio o por construccion).
  2. Detalle y revision: las filas del Excel DETALLE_LIQUIDADOS, con ID_PREDIO
     y numero predial, para filtrar por comuna y variacion, chulear lo revisado
     y dejar la observacion. Al clicar una comuna en el mapa o en la tabla del
     resumen se abre aqui, filtrada.

Los filtros de la barra lateral (zona, base, especiales, cambio de ZHF, cambio
fisico, cambio de reconocimiento y, en lo rural, inconsistencia 2023) valen
para las dos vistas.

Aqui van los resultados de las tablas Y de los modelos, aunque el predio no
tenga con que compararse en 2026. Mientras el modelo de PH integral no llene su
valor, esas construcciones salen como "pendiente de modelo": se cuentan aparte
y no entran en los totales, para no bajar 2027 a cero.

SOLO PARA EL EQUIPO LOCAL. Se abre con:

    python -m streamlit run src/app_revision.py --server.address localhost

Las marcas se guardan en output/revision/REVISION_CONSTRUCCIONES.csv y el
detalle armado en output/revision/DETALLE_REVISION.parquet; output/ no va a
GitHub.
"""
import os
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ / "src") not in sys.path:
    sys.path.insert(0, str(RAIZ / "src"))
import mapa_comunas  # noqa: E402

CARPETA = RAIZ / "output" / "revision"
RUTA_MARCAS = CARPETA / "REVISION_CONSTRUCCIONES.csv"
RUTA_CACHE = CARPETA / "DETALLE_REVISION.parquet"
RUTA_LIQ = RAIZ / "output" / "versiones" / "V2" / "LIQUIDACION_TABLAS.parquet"
RUTA_DET = RAIZ / "output" / "versiones" / "V2" / "COMPARACION_VIGENCIA_DETALLE.parquet"

V_BASE, V_LIQ = 2026, 2027
EDITABLES = ["REVISADO", "OBSERVACION"]
VISTAS = ["🗺️ Resumen por comuna", "🔎 Detalle y revisión", "🌱 Suelo (ZHG)"]


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def _sello() -> str:
    """Cambia cuando cambia la liquidacion o la comparacion: rearma el cache."""
    return f"{RUTA_DET.stat().st_mtime:.0f}_{RUTA_LIQ.stat().st_mtime:.0f}"


@st.cache_data(show_spinner="Cargando la liquidación con identificadores…")
def _detalle(sello: str) -> pd.DataFrame:
    """El detalle de exportar_detalle.armar_detalle(), guardado en disco la primera
    vez (tarda 1 a 2 minutos) y leido de ahi en adelante (segundos). Se le
    agregan las marcas de los filtros: especial, cambio de ZHF, cambio fisico y
    pendiente de modelo."""
    marca = CARPETA / "DETALLE_REVISION.sello"
    if RUTA_CACHE.exists() and marca.exists() and marca.read_text() == sello:
        d = pd.read_parquet(RUTA_CACHE)
    else:
        from comparacion_vigencia import COLUMNAS_EXCEL_DETALLE
        from exportar_detalle import armar_detalle
        d = armar_detalle()
        d = d[[c for c in COLUMNAS_EXCEL_DETALLE if c in d.columns]
              + [c for c in d.columns if c not in COLUMNAS_EXCEL_DETALLE]]
        for c in d.columns:                       # parquet no acepta columnas mezcladas
            if d[c].dtype == object:
                d[c] = d[c].astype(str).replace({"nan": "", "None": ""})
        CARPETA.mkdir(parents=True, exist_ok=True)
        d.to_parquet(RUTA_CACHE, index=False)
        marca.write_text(sello)
    for c in ("ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "CONSTRUCCION_ID", "COMUNA"):
        if c in d.columns:
            d[c] = d[c].astype(str)
    d["COMUNA"] = d["COMUNA"].str.zfill(2)

    # Los cambios solo estan en la liquidacion, no en el detalle: el fisico de
    # Cartografia (predio completo) y el de Reconocimiento (uso, puntaje, area).
    import pyarrow.parquet as pq
    hay = set(pq.read_schema(RUTA_LIQ).names)
    cols = ["CONSTRUCCION_ID"] + [c for c in ("CAMBIO_FISICO", "CAMBIO_RECONOCIMIENTO")
                                  if c in hay]
    liq = pd.read_parquet(RUTA_LIQ, columns=cols)

    def _ids(col):
        if col not in liq.columns:
            return set()
        return set(liq.loc[pd.to_numeric(liq[col], errors="coerce").eq(1),
                           "CONSTRUCCION_ID"].astype(str))
    fis, rec = _ids("CAMBIO_FISICO"), _ids("CAMBIO_RECONOCIMIENTO")
    en_cero = pd.to_numeric(d["EN_CERO"], errors="coerce").eq(1)
    d["F_ESPECIAL"] = pd.to_numeric(d["PREDIO_ESPECIAL"], errors="coerce").eq(1)
    tip = d["CAMBIO_TIPOLOGIA_ZHF"] if "CAMBIO_TIPOLOGIA_ZHF" in d.columns else d["CAMBIO_TIPOLOGIA"]
    d["F_CAMBIO_ZHF"] = tip.astype(str).eq("1")
    d["F_CAMBIO_FISICO"] = d["CONSTRUCCION_ID"].isin(fis)
    d["F_CAMBIO_RECONOCIMIENTO"] = d["CONSTRUCCION_ID"].isin(rec)
    d["F_PENDIENTE_MODELO"] = en_cero & d["TABLA_ORIGEN"].astype(str).eq("MODELO")
    d["F_EN_CERO"] = en_cero
    # Solo rural: inconsistencia 2023 (la marca la pone
    # exportar_detalle.marcar_inconsistencia_2023). Un cache viejo no la trae.
    d["F_INCONSISTENCIA_2023"] = (
        pd.to_numeric(d["INCONSISTENCIA_2023"], errors="coerce").eq(1)
        if "INCONSISTENCIA_2023" in d.columns else False)
    return d


def _leer_marcas() -> pd.DataFrame:
    if RUTA_MARCAS.exists():
        m = pd.read_csv(RUTA_MARCAS, dtype=str, keep_default_na=False)
        m["REVISADO"] = m["REVISADO"].isin(["1", "True", "true"])
        if "REVISADO_POR" not in m.columns:          # marcas de antes del registro
            m["REVISADO_POR"] = ""
        return m
    return pd.DataFrame({"CONSTRUCCION_ID": pd.Series(dtype=str), "REVISADO": pd.Series(dtype=bool),
                         "OBSERVACION": pd.Series(dtype=str), "FECHA_REVISION": pd.Series(dtype=str),
                         "REVISADO_POR": pd.Series(dtype=str)})


# Varios revisores a la vez (enlace publico): un solo proceso atiende todas las
# sesiones, asi que este candado hace que dos "Guardar" no se pisen.
_CANDADO = __import__("threading").Lock()


def revisor() -> str:
    """El correo con que entro el revisor. Lo pone el tunel (ngrok, despues de
    iniciar sesion) en la cabecera X-Revisor-Email; abierta en el propio
    equipo no hay cabecera."""
    try:
        correo = st.context.headers.get("X-Revisor-Email", "")
    except Exception:
        correo = ""
    return correo.strip().lower() or "equipo local"


def _guardar_marcas(m: pd.DataFrame) -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    m = m[m["REVISADO"].astype(bool) | m["OBSERVACION"].astype(str).str.strip().ne("")]
    tmp = RUTA_MARCAS.with_suffix(".tmp")
    m.assign(REVISADO=m["REVISADO"].astype(int)).to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, RUTA_MARCAS)          # no deja el archivo a medias


# ---------------------------------------------------------------------------
# Formato
# ---------------------------------------------------------------------------
def _n(x) -> str:
    return "" if pd.isna(x) else f"{int(x):,}".replace(",", ".")


def _pesos(v) -> str:
    return "" if pd.isna(v) else "$ " + f"{v:,.0f}".replace(",", ".")


def _pct(v, signo: bool = True) -> str:
    if pd.isna(v):
        return ""
    t = f"{v:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"+{t} %" if signo and v > 0 else f"{t} %"


def _var(nuevo, viejo):
    return np.where(viejo > 0, (nuevo / np.where(viejo > 0, viejo, 1) - 1) * 100, np.nan)


def _etiqueta(cod: str, zona: str) -> str:
    if zona == "URBANO":
        return cod
    return f"{cod} · {mapa_comunas.nombres().get(cod, '')}".rstrip(" ·")


def _ir_al_detalle(cod: str) -> None:
    """Se aplica en la siguiente corrida, antes de crear los widgets. Se borra
    el clic del mapa y de la tabla: si no, al volver al resumen saltaria otra vez."""
    st.session_state["_ir_a"] = cod
    for k in ("mapa_resumen", "tabla_resumen"):
        st.session_state.pop(k, None)
    st.rerun()


# ---------------------------------------------------------------------------
# Vista 1: resumen (cuanto vale, cuanto va a valer y que varia mas)
# ---------------------------------------------------------------------------
AZUL_TXT, ROJO_TXT, GRIS_TXT = "#1565C0", "#C62828", "#5f6368"
COMPONENTES = [("TERR", "Terreno"), ("CONS", "Construcción"), ("ANEX", "Anexos"),
               ("AVAL", "Avalúo")]
# Rangos de variacion por predio (en %), de la mayor baja a la mayor subida.
CORTES = [-np.inf, -50, -20, -5, -0.05, 0.05, 5, 10, 20, 50, 100, np.inf]
RANGOS = ["Baja más de 50 %", "Baja 20 a 50 %", "Baja 5 a 20 %", "Baja hasta 5 %",
          "Sin cambio", "Sube hasta 5 %", "Sube 5 a 10 %", "Sube 10 a 20 %",
          "Sube 20 a 50 %", "Sube 50 a 100 %", "Sube más de 100 %"]
NUEVO = f"Sin valor en {V_BASE}"
CSS = """<style>
.tarjeta{border:1px solid #e0e3e7;border-radius:10px;padding:10px 14px;height:100%}
.t-tit{font-size:.82rem;color:#5f6368;margin-bottom:2px}
.t-val{font-size:1.25rem;font-weight:700;line-height:1.3;white-space:nowrap}
.t-sub{font-size:.85rem;margin-top:2px}
</style>"""


def _color(v) -> str:
    if pd.isna(v) or abs(v) < 0.05:
        return GRIS_TXT
    return AZUL_TXT if v > 0 else ROJO_TXT


def _tarjeta(col, titulo: str, valor: str, sub: str = "", color: str = "#202124",
             color_sub: str = GRIS_TXT) -> None:
    col.markdown(f'<div class="tarjeta"><div class="t-tit">{titulo}</div>'
                 f'<div class="t-val" style="color:{color}">{valor}</div>'
                 f'<div class="t-sub" style="color:{color_sub}">{sub}</div></div>',
                 unsafe_allow_html=True)


def _corto(v) -> str:
    """$ 56.034.130.240.822 -> "≈ 56,0 billones" (para leerlo de un vistazo)."""
    if pd.isna(v):
        return ""
    for div, txt in ((1e12, "billones"), (1e9, "mil millones"), (1e6, "millones")):
        if abs(v) >= div:
            return "≈ " + f"{v / div:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".") + f" {txt}"
    return ""


def _pesos_dif(v) -> str:
    return "" if pd.isna(v) else ("+" if v > 0 else "") + _pesos(v).replace("$ -", "-$ ")


def por_predio(d: pd.DataFrame, b: str) -> pd.DataFrame:
    """Una fila por predio con terreno, construccion (convencionales) y anexos
    (T10) de las dos vigencias; el avaluo es la suma de los tres. CERO: tiene
    alguna construccion en $ 0 en la liquidacion (pendiente de modelo u otra):
    no se compara, para no mostrar bajas que no son."""
    an = d["TABLA_ORIGEN"].astype(str).eq("T10_ANEXOS").to_numpy()
    vb = pd.to_numeric(d[f"VALORCONS_{b}_VIGENCIA"], errors="coerce").fillna(0).to_numpy()
    vl = pd.to_numeric(d[f"VALORCONS_{b}_LIQ"], errors="coerce").fillna(0).to_numpy()
    x = pd.DataFrame({"ID_PREDIO": d["ID_PREDIO"].to_numpy(), "COMUNA": d["COMUNA"].to_numpy(),
                      "TERR_B": pd.to_numeric(d[f"VTER_{b}_BASE"], errors="coerce").fillna(0).to_numpy(),
                      "TERR_L": pd.to_numeric(d[f"VTER_{b}_LIQ"], errors="coerce").fillna(0).to_numpy(),
                      "CONS_B": np.where(an, 0, vb), "CONS_L": np.where(an, 0, vl),
                      "ANEX_B": np.where(an, vb, 0), "ANEX_L": np.where(an, vl, 0),
                      "CERO": d["F_EN_CERO"].to_numpy(),
                      # Inconsistencia 2023: alguna construccion del predio la tiene
                      "INCONS": d["F_INCONSISTENCIA_2023"].to_numpy()})
    g = x.groupby("ID_PREDIO", sort=False)
    p = pd.concat([g[["COMUNA", "TERR_B", "TERR_L"]].first(),
                   g[["CONS_B", "CONS_L", "ANEX_B", "ANEX_L"]].sum(), g["CERO"].any(),
                   g["INCONS"].any()], axis=1)
    p["AVAL_B"] = p["TERR_B"] + p["CONS_B"] + p["ANEX_B"]
    p["AVAL_L"] = p["TERR_L"] + p["CONS_L"] + p["ANEX_L"]
    return p


def _rango(b: pd.Series, l: pd.Series) -> pd.Series:
    """El rango de variacion de cada predio; vacio si no tiene el componente."""
    var = pd.Series(_var(l.to_numpy(), b.to_numpy()), index=b.index)
    r = pd.cut(var, CORTES, labels=RANGOS).astype(object)
    r = r.where(b > 0, np.where(l > 0, NUEVO, None))
    return r


def _estilo_var(v):
    return f"color:{_color(v)};font-weight:600" if pd.notna(v) else ""


def resumen_por_comuna(p: pd.DataFrame) -> pd.DataFrame:
    extra = {"INCONS": ("INCONS", "sum")} if "INCONS" in p.columns else {}
    t = p.groupby("COMUNA").agg(PREDIOS=("AVAL_B", "size"),
                                **{f"{k}_{s}": (f"{k}_{s}", "sum")
                                   for k, _ in COMPONENTES for s in "BL"}, **extra)
    t.loc["TOTAL"] = t.sum(numeric_only=True)
    for k, _ in COMPONENTES:
        t[f"{k}_VAR"] = _var(t[f"{k}_L"].to_numpy(), t[f"{k}_B"].to_numpy())
    return t


def vista_resumen(d: pd.DataFrame, zona: str, b: str) -> None:
    nombre = "comuna" if zona == "URBANO" else "corregimiento"
    st.markdown(CSS, unsafe_allow_html=True)
    todos = por_predio(d, b)
    p = todos[~todos["CERO"] & todos["AVAL_B"].gt(0)]
    fuera = todos[todos["CERO"]]
    tot = {k: (p[f"{k}_B"].sum(), p[f"{k}_L"].sum()) for k, _ in COMPONENTES}
    ab, al = tot["AVAL"]
    var = (al / ab - 1) * 100 if ab else np.nan

    # --- Lo primero: cuanto vale, cuanto va a valer y cuanto varia ---------
    base_txt = "catastral" if b == "CAT" else "comercial"
    st.markdown(f"#### Avalúo total {V_BASE} y {V_LIQ} ({base_txt})")
    c1, c2, c3, c4 = st.columns([3, 3, 3, 2])
    _tarjeta(c1, f"Cuánto vale ({V_BASE})", _pesos(ab), _corto(ab))
    _tarjeta(c2, f"Cuánto va a valer ({V_LIQ})", _pesos(al), _corto(al))
    _tarjeta(c3, "Variación", _pct(var), f"{_pesos_dif(al - ab)} ({_corto(al - ab)})",
             color=_color(var), color_sub=_color(var))
    _tarjeta(c4, "Predios comparados", _n(len(p)),
             f"{_n(len(fuera))} fuera: construcción en $ 0")
    st.caption(f"Solo predios con avalúo en {V_BASE} y todas sus construcciones con valor en "
               f"{V_LIQ}. Los que tienen alguna construcción en $ 0 (pendientes de modelo u "
               "otras) no se comparan. Rojo: baja · azul: sube.")

    # --- Que varia mas ------------------------------------------------------
    st.markdown("#### Qué varía más: terreno, construcción o anexos")
    dif_total = al - ab
    comp = pd.DataFrame([{
        "Componente": n, f"{V_BASE}": tot[k][0], f"{V_LIQ}": tot[k][1],
        "Diferencia": tot[k][1] - tot[k][0],
        "Variación %": (tot[k][1] / tot[k][0] - 1) * 100 if tot[k][0] else np.nan,
        "Peso en la variación %": ((tot[k][1] - tot[k][0]) / dif_total * 100
                                   if dif_total and k != "AVAL" else np.nan),
    } for k, n in COMPONENTES])
    st.dataframe(
        comp.style.format({f"{V_BASE}": _pesos, f"{V_LIQ}": _pesos, "Diferencia": _pesos_dif,
                           "Variación %": _pct, "Peso en la variación %": lambda v: _pct(v, False)})
            .map(_estilo_var, subset=["Variación %"])
            .map(lambda v: f"color:{_color(v)}" if pd.notna(v) else "", subset=["Diferencia"])
            .apply(lambda f: ["font-weight:700" if f["Componente"] == "Avalúo" else ""] * len(f),
                   axis=1),
        hide_index=True, width="stretch")
    mayor = comp[comp["Componente"] != "Avalúo"].assign(
        _a=lambda x: x["Diferencia"].abs()).sort_values("_a", ascending=False).iloc[0]
    st.caption(f"Lo que más mueve el avalúo es **{mayor['Componente'].lower()}** "
               f"({_pesos_dif(mayor['Diferencia'])}, {_pct(mayor['Variación %'])}). "
               "Peso en la variación: qué parte de la diferencia total aporta cada componente.")

    # --- Rangos ---------------------------------------------------------------
    st.markdown("#### Rangos de variación por predio")
    como = st.segmented_control("Mostrar", ["Predios", "% de predios"], default="Predios",
                                key="rangos_como") or "Predios"
    rangos = pd.DataFrame({n: _rango(p[f"{k}_B"], p[f"{k}_L"]).value_counts()
                           for k, n in COMPONENTES}).reindex(RANGOS + [NUEVO]).fillna(0)
    rangos = rangos[["Avalúo", "Terreno", "Construcción", "Anexos"]]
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
    st.caption("Cada columna cuenta los predios que tienen ese componente (los anexos, solo "
               f"los predios con anexos). {NUEVO}: el componente aparece en {V_LIQ}.")

    # --- Mapa ---
    t = resumen_por_comuna(p)
    st.markdown(f"#### Mapa de Cali · por {nombre}")
    valor = st.segmented_control(
        "Valor", ["Variación del avalúo", f"Avalúo mediano {V_BASE}", f"Avalúo mediano {V_LIQ}"],
        default="Variación del avalúo", key="map_valor") or "Variación del avalúo"
    g = p.groupby("COMUNA")
    med_b, med_l = g["AVAL_B"].median(), g["AVAL_L"].median()
    tooltip = pd.DataFrame({f"Avalúo {V_BASE}": t["AVAL_B"].drop("TOTAL").map(_pesos),
                            f"Avalúo {V_LIQ}": t["AVAL_L"].drop("TOTAL").map(_pesos),
                            "Variación": t["AVAL_VAR"].drop("TOTAL").map(_pct),
                            "Predios": t["PREDIOS"].drop("TOTAL").map(_n)})
    if valor == "Variación del avalúo":
        cod = mapa_comunas.dibujar(t["AVAL_VAR"].drop("TOTAL"), zona, escala="rojo_azul",
                                   titulo=valor, formato=_pct, tooltip=tooltip,
                                   clave="mapa_resumen")
    else:
        serie = med_b if valor.endswith(str(V_BASE)) else med_l
        cod = mapa_comunas.dibujar(serie, zona, escala="azul", titulo=valor, formato=_pesos,
                                   tooltip=tooltip, tope=float(pd.concat([med_b, med_l]).max()),
                                   clave="mapa_resumen")
    st.caption(f"Clic en una {nombre} para abrir su detalle. Variación: rojo baja, azul sube.")
    if cod:
        _ir_al_detalle(cod)

    # --- Tabla por comuna ---
    st.markdown(f"#### Por {nombre}")
    vista = pd.DataFrame({
        nombre.capitalize(): [i if i == "TOTAL" else _etiqueta(i, zona) for i in t.index],
        "Predios": t["PREDIOS"].to_numpy(),
        **({"Inconsistencia 2023": t["INCONS"].to_numpy()}
           if zona == "RURAL" and "INCONSISTENCIA_2023" in d.columns else {}),
        f"Avalúo {V_BASE}": t["AVAL_B"].to_numpy(),
        f"Avalúo {V_LIQ}": t["AVAL_L"].to_numpy(),
        "Diferencia": (t["AVAL_L"] - t["AVAL_B"]).to_numpy(),
        "Var. avalúo": t["AVAL_VAR"].to_numpy(),
        "Var. terreno": t["TERR_VAR"].to_numpy(),
        "Var. construcción": t["CONS_VAR"].to_numpy(),
        "Var. anexos": t["ANEX_VAR"].to_numpy(),
    })
    vars_ = [c for c in vista.columns if c.startswith("Var.")]
    estilo = (vista.style
              .format({f"Avalúo {V_BASE}": _pesos, f"Avalúo {V_LIQ}": _pesos,
                       "Diferencia": _pesos_dif, "Predios": _n, "Inconsistencia 2023": _n,
                       **{c: _pct for c in vars_}})
              .map(_estilo_var, subset=vars_)
              .map(lambda v: f"color:{_color(v)}" if pd.notna(v) else "", subset=["Diferencia"])
              .apply(lambda f: ["font-weight:700" if f.iloc[0] == "TOTAL" else ""] * len(f),
                     axis=1))
    st.caption("Seleccione una fila para abrir su detalle."
               + (" Inconsistencia 2023: predios con alguna construcción con "
                  "INCONSISTENCIA_2023 = 1 (BAJA_A_MAYOR_PUNTAJE = SI del Excel "
                  "MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL)."
                  if "Inconsistencia 2023" in vista.columns else ""))
    sel = st.dataframe(estilo, hide_index=True, width="stretch", on_select="rerun",
                       selection_mode="single-row", key="tabla_resumen",
                       height=(len(vista) + 1) * 35 + 3)
    filas = sel.selection.rows if sel else []
    if filas and t.index[filas[0]] != "TOTAL":
        _ir_al_detalle(t.index[filas[0]])


# ---------------------------------------------------------------------------
# Vista 2: detalle y revision
# ---------------------------------------------------------------------------
def vista_detalle(base_zona: pd.DataFrame, d: pd.DataFrame, zona: str, b: str) -> None:
    nombre = "comuna" if zona == "URBANO" else "corregimiento"
    marcas = _leer_marcas()
    var_col = f"VARIACION_VALORCONS_{b}_PCT"

    # --- Filtros de la hoja ---
    comunas = sorted(base_zona["COMUNA"].unique())
    f0, f1, f2, f3 = st.columns([2, 2, 2, 2])
    sel_com = f0.multiselect(nombre.capitalize(), comunas, key="det_comunas",
                             format_func=lambda c: _etiqueta(c, zona),
                             placeholder="Todas")
    buscar = f1.text_input("Buscar ID_PREDIO o número predial", key="rev_buscar",
                           help="Parte del número basta; se busca en las dos columnas.")
    sel_tabla = f2.multiselect("Tabla de origen", sorted(d["TABLA_ORIGEN"].astype(str).unique()),
                               key="rev_tabla", placeholder="Todas")
    sel_uso = f3.multiselect("Uso LADM", sorted(d["USO_LADM"].astype(str).unique()), key="rev_uso",
                             placeholder="Todos")

    g1, g2, g3, g4 = st.columns([2, 2, 3, 1])
    estado = g1.radio("Estado", ["Todas", "Pendientes", "Revisadas", "Con observación"],
                      key="rev_estado")
    cual = g2.radio("Filas", ["Todas", "Construcciones con valor", "Anexos y parqueaderos",
                              "Pendientes de modelo", "Otras en $ 0"], key="rev_cual")
    rangos = sorted(d["RANGO_CONS_TOTAL"].astype(str).replace("", np.nan).dropna().unique())
    sel_rango = g3.multiselect("Rango de variación (valor de la construcción)", rangos,
                               key="rev_rango", placeholder="Todos")
    vmin, vmax = g3.columns(2)
    var_min = vmin.number_input("Variación desde (%)", value=None, step=10.0, key="rev_vmin",
                                placeholder="sin límite")
    var_max = vmax.number_input("Variación hasta (%)", value=None, step=10.0, key="rev_vmax",
                                placeholder="sin límite")
    n_max = g4.number_input("Filas en pantalla", 50, 5000, 500, step=50, key="rev_n")

    if sel_com:
        d = d[d["COMUNA"].isin(sel_com)]
    if buscar.strip():
        q = buscar.strip()
        d = d[d["ID_PREDIO"].str.contains(q, regex=False)
              | d["NUMERO_PREDIAL_NACIONAL"].str.contains(q, regex=False)]
    if sel_tabla:
        d = d[d["TABLA_ORIGEN"].astype(str).isin(sel_tabla)]
    if sel_uso:
        d = d[d["USO_LADM"].astype(str).isin(sel_uso)]
    anexo = d["TABLA_ORIGEN"].astype(str).isin(["T10_ANEXOS", "T12_PARQUEADEROS"])
    if cual == "Construcciones con valor":
        d = d[~anexo & ~d["F_EN_CERO"]]
    elif cual == "Anexos y parqueaderos":
        d = d[anexo & ~d["F_EN_CERO"]]
    elif cual == "Pendientes de modelo":
        d = d[d["F_PENDIENTE_MODELO"]]
    elif cual == "Otras en $ 0":
        d = d[d["F_EN_CERO"] & ~d["F_PENDIENTE_MODELO"]]
    if sel_rango:
        d = d[d["RANGO_CONS_TOTAL"].astype(str).isin(sel_rango)]
    var = pd.to_numeric(d[var_col], errors="coerce")
    if var_min is not None:
        d, var = d[var >= var_min], var[var >= var_min]
    if var_max is not None:
        d = d[var <= var_max]

    d = d.merge(marcas, on="CONSTRUCCION_ID", how="left")
    d["REVISADO"] = d["REVISADO"].fillna(False).astype(bool)
    d["OBSERVACION"] = d["OBSERVACION"].fillna("").astype(str)
    d["FECHA_REVISION"] = d["FECHA_REVISION"].fillna("").astype(str)
    d["REVISADO_POR"] = d["REVISADO_POR"].fillna("").astype(str) if "REVISADO_POR" in d else ""
    if estado == "Pendientes":
        d = d[~d["REVISADO"]]
    elif estado == "Revisadas":
        d = d[d["REVISADO"]]
    elif estado == "Con observación":
        d = d[d["OBSERVACION"].str.strip() != ""]

    # --- Avance ---
    hechas = set(marcas.loc[marcas["REVISADO"].astype(bool), "CONSTRUCCION_ID"])
    en_com = base_zona[base_zona["COMUNA"].isin(sel_com)] if sel_com else base_zona
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Filas con estos filtros", _n(len(d)))
    k2.metric("Predios con estos filtros", _n(d["ID_PREDIO"].nunique()))
    k3.metric(f"Revisadas en {'la selección' if sel_com else 'la zona'}",
              f"{_n(en_com['CONSTRUCCION_ID'].isin(hechas).sum())} de {_n(len(en_com))}")
    k4.metric("Con observación (todas)",
              _n((marcas["OBSERVACION"].astype(str).str.strip() != "").sum()))

    if d.empty:
        st.info("Ninguna fila cumple los filtros.")
        return
    orden = pd.to_numeric(d[var_col], errors="coerce").abs().fillna(-1)
    vista = (d.assign(_o=orden).sort_values("_o", ascending=False).drop(columns="_o")
             .head(int(n_max)).reset_index(drop=True))
    # Las marcas del detalle (CAMBIO_TIPOLOGIA_ZHF, CAMBIO_FISICO...) ya vienen
    # como columnas; de las F_ solo se muestran las que no estan en el detalle.
    vista = vista.drop(columns=[c for c in ("CAMBIO_FISICO", "CAMBIO_RECONOCIMIENTO")
                                if c in vista.columns])
    vista = vista.rename(columns={"F_ESPECIAL": "ESPECIAL_PREDIO",
                                  "F_CAMBIO_FISICO": "CAMBIO_FISICO",
                                  "F_CAMBIO_RECONOCIMIENTO": "CAMBIO_RECONOCIMIENTO",
                                  "F_PENDIENTE_MODELO": "PENDIENTE_MODELO"})
    fijas = ["PENDIENTE_MODELO", "ESPECIAL_PREDIO", "CAMBIO_FISICO", "CAMBIO_RECONOCIMIENTO"]
    detalle_cols = [c for c in base_zona.columns
                    if c in vista.columns and not c.startswith("F_") and c not in fijas]
    columnas = (EDITABLES + ["FECHA_REVISION", "REVISADO_POR"] + detalle_cols[:4]
                + fijas + detalle_cols[4:])
    vista = vista[columnas]
    st.caption(f"Se muestran {_n(len(vista))} de {_n(len(d))}, ordenadas por la variación más "
               "grande. Marque, escriba y oprima **Guardar**.")

    bloqueadas = [c for c in vista.columns if c not in EDITABLES]
    firma = hash((zona, b, buscar, tuple(sel_com), tuple(sel_tabla), tuple(sel_uso), estado, cual,
                  tuple(sel_rango), var_min, var_max, n_max, len(d)))
    editado = st.data_editor(
        vista, hide_index=True, width="stretch", height=580, disabled=bloqueadas,
        key=f"rev_editor_{firma}",
        column_config={
            "REVISADO": st.column_config.CheckboxColumn("✔", width="small", pinned=True),
            "OBSERVACION": st.column_config.TextColumn("Observación", width="large", pinned=True),
            "FECHA_REVISION": st.column_config.TextColumn(
                "Fecha revisión", width="small", pinned=True,
                help="Se pone sola al guardar el chulo o la observación."),
            "REVISADO_POR": st.column_config.TextColumn(
                "Revisó", width="small", pinned=True,
                help="El correo con que entró quien guardó la marca."),
            "ID_PREDIO": st.column_config.TextColumn(pinned=True),
        })

    b1, b2 = st.columns([1, 3])
    if b1.button("💾 Guardar", type="primary", key="rev_guardar"):
        antes = vista.set_index("CONSTRUCCION_ID")[EDITABLES]
        ahora_df = editado.set_index("CONSTRUCCION_ID")[EDITABLES]
        cambio = (ahora_df["REVISADO"] != antes["REVISADO"]) | \
                 (ahora_df["OBSERVACION"].fillna("") != antes["OBSERVACION"].fillna(""))
        cambios = ahora_df[cambio].reset_index()
        if cambios.empty:
            b2.info("No hay cambios para guardar.")
        else:
            ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
            nuevos = cambios.assign(FECHA_REVISION=ahora, REVISADO_POR=revisor())
            with _CANDADO:
                # Se relee del disco: otro revisor pudo guardar mientras tanto.
                actuales = _leer_marcas()
                m = actuales[~actuales["CONSTRUCCION_ID"].isin(nuevos["CONSTRUCCION_ID"])]
                _guardar_marcas(pd.concat([m, nuevos], ignore_index=True))
            st.toast(f"Guardadas {_n(len(nuevos))} filas ({ahora}).")
            st.rerun()

    # --- Bajar lo revisado, con todas las columnas del detalle ---
    if not marcas.empty:
        st.divider()
        todo = base_zona.merge(marcas, on="CONSTRUCCION_ID", how="inner")
        todo = todo[EDITABLES + ["FECHA_REVISION", "REVISADO_POR"]
                    + [c for c in base_zona.columns if not c.startswith("F_")]]
        st.download_button("⬇️ Bajar las filas marcadas de la zona, con todas las columnas (CSV)",
                           todo.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"REVISION_DETALLE_{datetime.now():%Y%m%d}.csv",
                           mime="text/csv", key="rev_bajar")


# ---------------------------------------------------------------------------
# Arranque
# ---------------------------------------------------------------------------
st.set_page_config(page_title=f"Sensibilidad {V_LIQ}", page_icon="🗺️", layout="wide")

if not RUTA_DET.exists():
    st.error(f"No está {RUTA_DET.relative_to(RAIZ)}: corra primero python src/main.py")
    st.stop()

# Un clic en el mapa o en la tabla deja la comuna aqui; se aplica antes de
# crear los widgets (despues ya no se pueden cambiar en la misma corrida).
if "_ir_a" in st.session_state:
    st.session_state["det_comunas"] = [st.session_state.pop("_ir_a")]
    st.session_state["vista"] = VISTAS[1]

base = _detalle(_sello())

with st.sidebar:
    st.caption(f"Revisando como: **{revisor()}**")
    st.header(f"Sensibilidad {V_LIQ}")
    zona = {"Urbano": "URBANO", "Rural": "RURAL"}[
        st.segmented_control("Zona", ["Urbano", "Rural"], default="Urbano", key="zona") or "Urbano"]
    b = {"Catastral": "CAT", "Comercial": "COM"}[
        st.segmented_control("Base de valor", ["Catastral", "Comercial"], default="Catastral",
                             key="base") or "Catastral"]
    st.divider()
    st.caption("Filtros especiales")
    opciones = ["Todos", "Solo con", "Sin"]
    f_esp = st.radio("Predios especiales", opciones, horizontal=True, key="f_esp")
    f_zhf = st.radio("Cambio tipología ZHF", opciones, horizontal=True, key="f_zhf",
                     help="La tipología de la ZHF cambió frente a la anterior.")
    f_fis = st.radio("Cambio físico (Cartografía)", opciones, horizontal=True, key="f_fis",
                     help="Predios que Cartografía mandó completos (caracteristicas_unidad): "
                          "se borró lo de la base y entró lo del archivo.")
    f_rec = st.radio("Cambio de uso/puntaje (Reconocimiento)", opciones, horizontal=True,
                     key="f_rec",
                     help="Construcciones a las que Reconocimiento les corrigió uso, puntaje, "
                          "área, pisos o año (cruce por ID_PREDIO + área).")
    # La marca solo existe en lo rural; en lo urbano el filtro se ve pero no aplica.
    hay_inc = "INCONSISTENCIA_2023" in base.columns
    f_inc = st.radio("Inconsistencia 2023", opciones, horizontal=True, key="f_inc",
                     disabled=zona != "RURAL" or not hay_inc,
                     help="INCONSISTENCIA_2023 = 1: el valor por m² vigente 2026 de la "
                          "construcción es menor que la mediana de las del mismo uso "
                          "2023 y año con el puntaje inmediatamente inferior "
                          "(BAJA_A_MAYOR_PUNTAJE = SI del Excel "
                          "MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL). Solo hay en lo rural.")
    if zona != "RURAL" or not hay_inc:
        f_inc = "Todos"
        st.caption("Inconsistencia 2023: solo aplica en la zona rural." if hay_inc else
                   "Inconsistencia 2023: falta el Excel MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL "
                   "en input/otros o el detalle es de antes (ver INSUMOS.md).")
    sin = [n for n, c in (("físicos", "F_CAMBIO_FISICO"),
                          ("de reconocimiento", "F_CAMBIO_RECONOCIMIENTO"))
           if not base[c].any()]
    if sin:
        st.caption(f"La liquidación actual no trae cambios {' ni '.join(sin)}.")

base_zona = base[base["ZONA"].astype(str) == zona]
d = base_zona
for col, op in (("F_ESPECIAL", f_esp), ("F_CAMBIO_ZHF", f_zhf), ("F_CAMBIO_FISICO", f_fis),
                ("F_CAMBIO_RECONOCIMIENTO", f_rec), ("F_INCONSISTENCIA_2023", f_inc)):
    if op == "Solo con":
        d = d[d[col]]
    elif op == "Sin":
        d = d[~d[col]]

vista = st.segmented_control("Vista", VISTAS, default=VISTAS[0], key="vista",
                             label_visibility="collapsed") or VISTAS[0]
if vista == VISTAS[2]:
    # No depende de los filtros de la barra: es el suelo, predio por predio.
    import vista_zhg
    if vista_zhg.RUTA_PREDIOS.exists():
        _p = pd.read_parquet(vista_zhg.RUTA_PREDIOS)
        _c = vista_zhg.centroides(_p)
        vista_zhg.mostrar(None, _c, predios=_p, clave="zhg_rev")
    else:
        vista_zhg.mostrar(None, None)
elif d.empty:
    st.info("Ninguna fila cumple los filtros de la barra lateral.")
elif vista == VISTAS[0]:
    vista_resumen(d, zona, b)
else:
    vista_detalle(base_zona, d, zona, b)
