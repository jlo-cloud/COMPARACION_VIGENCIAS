"""
Mapa de Cali por comuna (urbano) o corregimiento (rural), para las apps.

Lo usan la hoja Graficos de app_vigencias.py y la hoja Revision de
app_revision.py. Los poligonos salen de output/LIMITES_COMUNAS_CORREGIMIENTOS
.geojson (shapefile de division politica de MODELOS/MAPA, en WGS84 y
simplificado a 15 m), con COD, NOMBRE, ZONA y un punto interior LON/LAT para el
rotulo.

Se dibuja con pydeck y no con Altair: st.altair_chart pasa los datos a Arrow y
ahi se pierden las geometrias del GeoJSON (el mapa sale vacio). pydeck recibe
el GeoJSON tal cual y viene incluido con streamlit.
"""
import copy
import json
from pathlib import Path

import pandas as pd
import streamlit as st

RUTA_LIMITES = (Path(__file__).resolve().parent.parent / "output"
                / "LIMITES_COMUNAS_CORREGIMIENTOS.geojson")

BLANCO, AZUL, NARANJA = (247, 247, 247), (33, 102, 172), (230, 97, 1)
GRIS = [208, 213, 221, 160]
AZUL_CLARO, AZUL_OSCURO = (222, 235, 247), (8, 48, 107)
ROJO = (198, 40, 40)


@st.cache_data
def _limites(marca: float) -> dict:
    return json.loads(RUTA_LIMITES.read_text(encoding="utf-8"))


def _mezcla(c1, c2, t):
    return [round(a + (b - a) * t) for a, b in zip(c1, c2)]


def hay_limites() -> bool:
    return RUTA_LIMITES.exists()


def dibujar(valores: pd.Series, zona: str, *, escala: str = "divergente",
            titulo: str = "", formato=str, tooltip: pd.DataFrame | None = None,
            tope: float | None = None, color_final: tuple = NARANJA,
            altura: int = 620, clave: str | None = None) -> str | None:
    """
    valores: un numero por codigo de comuna ("01".."22", "51".."65").
    escala: "divergente" (azul baja, blanco 0, naranja sube; con raiz cuadrada
        para que las variaciones chicas no queden blancas), "rojo_azul" (igual,
        con rojo si baja y azul si sube) o "secuencial"
        (de blanco a color_final, de 0 a tope) o "azul" (una sola escala de
        azul claro a azul oscuro, del menor al mayor valor; sirve tambien para
        variaciones con negativos).
    tooltip: columnas de texto por codigo; se muestran al pasar el mouse.
    Las comunas sin valor salen en gris.
    clave: si viene, el mapa se puede clicar y devuelve el codigo de la comuna
        clicada (o None).
    """
    import pydeck as pdk

    if not hay_limites():
        st.info("No está el archivo de límites de comunas: no se puede dibujar el mapa.")
        return None
    valores = pd.to_numeric(valores, errors="coerce")
    valores.index = valores.index.astype(str).str.zfill(2)
    validos = valores.dropna()

    if escala in ("divergente", "rojo_azul"):
        # rojo_azul: rojo si baja, azul si sube (variaciones de la liquidacion).
        baja, sube = (ROJO, AZUL) if escala == "rojo_azul" else (AZUL, NARANJA)
        tope = tope or max(float(validos.abs().max()) if not validos.empty else 1, 1)
        extremos = (-tope, 0, tope)
        grad = (baja, BLANCO, sube)

        def color(v):
            t = max(-1.0, min(1.0, v / tope))
            return _mezcla(BLANCO, sube if t > 0 else baja, abs(t) ** .5)
    elif escala == "azul":
        bajo = float(validos.min()) if not validos.empty else 0.0
        alto = tope if tope is not None else (float(validos.max()) if not validos.empty else 1.0)
        rango = (alto - bajo) or 1.0
        extremos = (bajo, (bajo + alto) / 2, alto)
        grad = (AZUL_CLARO, _mezcla(AZUL_CLARO, AZUL_OSCURO, .5), AZUL_OSCURO)

        def color(v):
            return _mezcla(AZUL_CLARO, AZUL_OSCURO, max(0.0, min(1.0, (v - bajo) / rango)))
    else:
        tope = tope or max(float(validos.max()) if not validos.empty else 1, 1)
        extremos = (0, tope / 2, tope)
        grad = (BLANCO, _mezcla(BLANCO, color_final, .5), color_final)

        def color(v):
            return _mezcla(BLANCO, color_final, max(0.0, min(1.0, v / tope)))

    geo = copy.deepcopy(_limites(RUTA_LIMITES.stat().st_mtime))
    feats = [f for f in geo["features"] if f["properties"]["ZONA"] == zona]
    columnas_tt = list(tooltip.columns) if tooltip is not None else []
    for f in feats:
        p = f["properties"]
        cod = p["COD"]
        v = validos.get(cod)
        # En la escala azul la comuna sin datos va sin relleno: un gris se
        # confundiria con el azul mas claro.
        sin_dato = [0, 0, 0, 0] if escala == "azul" else GRIS
        p["COLOR"] = color(float(v)) + [215] if v is not None else sin_dato
        p["VALOR_TXT"] = formato(v) if v is not None else "sin datos"
        p["ROTULO"] = cod if zona == "URBANO" else p["NOMBRE"]
        # Claves TT0, TT1...: el rotulo del tooltip lleva tildes y espacios.
        for i, c in enumerate(columnas_tt):
            p[f"TT{i}"] = (str(tooltip.at[cod, c]) if cod in tooltip.index
                           and pd.notna(tooltip.at[cod, c]) else "")

    rotulos = [{"LON": f["properties"]["LON"], "LAT": f["properties"]["LAT"],
                "ROTULO": f["properties"]["ROTULO"]} for f in feats]
    capas = [
        pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats},
                  id="comunas", pickable=True, stroked=True, filled=True,
                  get_fill_color="properties.COLOR",
                  get_line_color=[120, 130, 145] if escala == "azul" else [255, 255, 255],
                  line_width_min_pixels=1),
        pdk.Layer("TextLayer", rotulos, get_position=["LON", "LAT"],
                  get_text="ROTULO", get_size=13 if zona == "URBANO" else 11,
                  get_color=[29, 41, 57], font_weight=700,
                  # Borde blanco: el rotulo se lee tambien sobre el azul oscuro.
                  font_settings={"sdf": True}, outline_width=4,
                  outline_color=[255, 255, 255, 230],
                  get_text_anchor="'middle'", get_alignment_baseline="'center'"),
    ]
    lon = sum(r["LON"] for r in rotulos) / max(len(rotulos), 1)
    lat = sum(r["LAT"] for r in rotulos) / max(len(rotulos), 1)
    html = f"<b>{{NOMBRE}}</b><br/>{titulo}: {{VALOR_TXT}}" + "".join(
        f"<br/>{c}: {{TT{i}}}" for i, c in enumerate(columnas_tt))
    deck = pdk.Deck(
        layers=capas,
        initial_view_state=pdk.ViewState(longitude=lon, latitude=lat,
                                         zoom=11.3 if zona == "URBANO" else 9.8),
        tooltip={"html": html, "style": {"fontSize": "12px"}})
    if clave:
        evento = st.pydeck_chart(deck, height=altura, on_select="rerun",
                                 selection_mode="single-object", key=clave)
    else:
        st.pydeck_chart(deck, height=altura)
        evento = None

    # La leyenda: una barra con el degradado y sus tres valores.
    css = ", ".join(f"rgb{tuple(c)}" for c in grad)
    st.markdown(
        f"<div style='font-size:0.85rem;max-width:420px'>{titulo}"
        f"<div style='height:12px;border-radius:3px;margin:4px 0;"
        f"background:linear-gradient(to right, {css})'></div>"
        f"<div style='display:flex;justify-content:space-between'>"
        + "".join(f"<span>{formato(v)}</span>" for v in extremos)
        + "</div></div>", unsafe_allow_html=True)

    if evento is None:
        return None
    try:
        objetos = evento.selection["objects"].get("comunas") or []
        return objetos[0]["properties"]["COD"] if objetos else None
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def nombres() -> dict:
    """Codigo -> nombre ("01" -> "Comuna 1", "51" -> "Navarro")."""
    if not hay_limites():
        return {}
    return {f["properties"]["COD"]: f["properties"]["NOMBRE"]
            for f in _limites(RUTA_LIMITES.stat().st_mtime)["features"]}
