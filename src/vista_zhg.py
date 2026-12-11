"""
Hoja "Suelo (ZHG)" de las dos apps: la asignacion de ZHG nueva frente a la
ultima actualizacion de cada comuna (2024 o 2025) y los cambios del valor de
proteccion.

La arma src/reporte_terreno_zhg.py:
  output/versiones/<V>/ZHG_ZONAS.parquet       agrupado, SIN identificadores
                                               (lo lee app_vigencias, publica)
  output/versiones/<V>/ZHG_CENTROIDES.parquet  un punto por zona con 5 o mas
                                               predios, para el mapa
  output/results/PRELIQUIDACION_ZHG/ZHG_PREDIOS.parquet
                                               un predio por fila, CON
                                               identificadores (solo local:
                                               app_revision)

La app publica recibe solo el agrupado; la de revision recibe los predios y
agrupa aqui mismo con la misma funcion, asi las dos dan las mismas cifras.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

RAIZ = Path(__file__).resolve().parent.parent
NOMBRE_ZONAS = "ZHG_ZONAS.parquet"
NOMBRE_CENTROS = "ZHG_CENTROIDES.parquet"
RUTA_PREDIOS = RAIZ / "output" / "results" / "PRELIQUIDACION_ZHG" / "ZHG_PREDIOS.parquet"
MINIMO_PUNTO = 5      # predios minimos para pintar una zona en el mapa

GRANO = ["GRUPO_ACT", "COMUNA", "ZHG", "PH", "CAMBIO_PROTECCION", "PROTECCION_2024",
         "PROTECCION_2025", "PROTECCION_2027", "RANGO_VARIACION", "REVISAR"]
CASOS = ["Sin proteccion", "No tenia y ahora si", "Tenia proteccion (2024/2025) y ahora no",
         "Protegido antes y ahora"]
ETQ_RANGOS = ["baja > 20 %", "baja 5-20 %", "estable ±5 %", "sube 5-20 %",
              "sube 20-50 %", "sube 50-100 %", "sube > 100 %"]


# ---------------------------------------------------------------- agrupar
def marcar_revisar(d: pd.DataFrame) -> pd.Series:
    """Por zona (comuna + ZHG nueva): variacion ponderada > 20 % o valores
    anteriores que van de uno a mas del doble."""
    ok = d["VM2_ANTERIOR"].gt(0) & d["VM2_SUELO_POND_2027"].notna() & d["AREA_TERRENO"].gt(0)
    x = d[ok].assign(_VA=d["VM2_ANTERIOR"] * d["AREA_TERRENO"])
    g = x.groupby(["COMUNA", "ZHG"])
    var = g["TERRENO_COM_2027"].sum() / g["_VA"].sum() - 1
    disp = g["VM2_ANTERIOR"].max() > 2 * g["VM2_ANTERIOR"].min()
    motivo = pd.Series(np.where(var.abs() > 0.2, "variacion > 20 %",
                                np.where(disp, "valores anteriores dispersos", "")), index=var.index)
    llave = pd.MultiIndex.from_frame(d[["COMUNA", "ZHG"]])
    return pd.Series(motivo.reindex(llave).fillna("").to_numpy(), index=d.index)


def agregar(d: pd.DataFrame) -> pd.DataFrame:
    """De un predio por fila al agrupado sin identificadores. Las sumas
    permiten volver a ponderar por area con cualquier filtro."""
    d = d.copy()
    comp = d["VM2_ANTERIOR"].gt(0) & d["VM2_SUELO_POND_2027"].notna() & d["AREA_TERRENO"].gt(0)
    d["AREA_COMP"] = d["AREA_TERRENO"].where(comp, 0.0)
    d["VALOR_ANT_COMP"] = (d["VM2_ANTERIOR"] * d["AREA_TERRENO"]).where(comp, 0.0)
    d["VALOR_2027_COMP"] = d["TERRENO_COM_2027"].where(comp, 0.0)
    d["BAJAN_20"] = d["VAR_VM2_SUELO"].lt(-0.2).astype(int)
    d["SUBEN_50"] = d["VAR_VM2_SUELO"].gt(0.5).astype(int)
    g = d.groupby(GRANO, dropna=False, observed=True)
    z = pd.DataFrame({
        "PREDIOS": g.size(),
        "AREA_TERRENO": g["AREA_TERRENO"].sum(),
        "AREA_COMP": g["AREA_COMP"].sum(),
        "VALOR_ANT_COMP": g["VALOR_ANT_COMP"].sum(),
        "VALOR_2027_COMP": g["VALOR_2027_COMP"].sum(),
        "VALOR_2027": g["TERRENO_COM_2027"].sum(),
        "AREA_PROTECCION_2027": g["AREA_PROTECCION_2027"].sum(),
        "VM2_ANT_MIN": g["VM2_ANTERIOR"].min(), "VM2_ANT_MAX": g["VM2_ANTERIOR"].max(),
        "VM2_2027_MIN": g["VM2_SUELO_POND_2027"].min(),
        "VM2_2027_MAX": g["VM2_SUELO_POND_2027"].max(),
        "BAJAN_20": g["BAJAN_20"].sum(), "SUBEN_50": g["SUBEN_50"].sum(),
    }).reset_index()
    return z


def centroides(d: pd.DataFrame) -> pd.DataFrame:
    """Un punto por zona: el promedio de sus predios, redondeado, solo en
    zonas con MINIMO_PUNTO predios o mas (no deja ubicar un predio)."""
    x = d[d["LATITUDE"].notna() & d["LONGITUDE"].notna()]
    g = x.groupby(["COMUNA", "ZHG"])
    c = pd.DataFrame({"LAT": g["LATITUDE"].mean().round(4), "LON": g["LONGITUDE"].mean().round(4),
                      "N": g.size()}).reset_index()
    return c[c["N"] >= MINIMO_PUNTO].drop(columns="N")


# ---------------------------------------------------------------- formato
def _pesos(v):
    return "" if pd.isna(v) else "$ " + f"{v:,.0f}".replace(",", ".")


def _pct(v):
    return "" if pd.isna(v) else f"{v:+.1%}".replace(".", ",")


def _n(v):
    return f"{int(v):,}".replace(",", ".")


def resumir(z: pd.DataFrame, por: list) -> pd.DataFrame:
    g = z.groupby(por, dropna=False, observed=True)
    r = g[["PREDIOS", "AREA_TERRENO", "AREA_COMP", "VALOR_ANT_COMP", "VALOR_2027_COMP",
           "VALOR_2027", "AREA_PROTECCION_2027", "BAJAN_20", "SUBEN_50"]].sum()
    r["VM2_ANT_MIN"] = g["VM2_ANT_MIN"].min()
    r["VM2_ANT_MAX"] = g["VM2_ANT_MAX"].max()
    r["VM2_ANTERIOR"] = r["VALOR_ANT_COMP"] / r["AREA_COMP"].where(r["AREA_COMP"] > 0)
    r["VM2_2027"] = r["VALOR_2027_COMP"] / r["AREA_COMP"].where(r["AREA_COMP"] > 0)
    r["VARIACION"] = r["VM2_2027"] / r["VM2_ANTERIOR"] - 1
    r["%_AREA_PROTECCION"] = r["AREA_PROTECCION_2027"] / r["AREA_TERRENO"].where(r["AREA_TERRENO"] > 0)
    return r.reset_index()


# ---------------------------------------------------------------- la hoja
def mostrar(zonas: pd.DataFrame | None, centros: pd.DataFrame | None,
            predios: pd.DataFrame | None = None, clave: str = "zhg") -> None:
    """zonas: el agrupado. predios: si viene (revision), se agrupa aqui y se
    muestra ademas la tabla de predios."""
    if predios is not None and zonas is None:
        zonas = agregar(predios)
        if "FECHA_ASIGNACION" in predios.columns and not predios.empty:
            zonas["FECHA_ASIGNACION"] = predios["FECHA_ASIGNACION"].iloc[0]
    if zonas is None or zonas.empty:
        st.info("Todavía no hay comparación de ZHG publicada. Se genera con "
                "`python src/reporte_terreno_zhg.py`.")
        return
    fecha = str(zonas["FECHA_ASIGNACION"].iloc[0]) if "FECHA_ASIGNACION" in zonas else ""
    st.warning(f"**Asignación preliminar de ZHG{(' del ' + fecha) if fecha else ''}**, sujeta "
               "a los cambios del comité de zonas. Se compara con la ZHG de la última "
               "actualización de cada comuna (2024 o 2025), ponderando por el área de terreno.")

    # --- Filtros
    c1, c2, c3 = st.columns([2, 2, 3])
    comunas = sorted(zonas["COMUNA"].dropna().unique())
    sel_com = c1.multiselect("Comuna", comunas, key=f"{clave}_com",
                             placeholder="Todas las actualizadas")
    base = zonas[zonas["COMUNA"].isin(sel_com)] if sel_com else zonas
    sel_zhg = c2.multiselect("Zona (ZHG nueva)", sorted(base["ZHG"].dropna().unique()),
                             key=f"{clave}_zhg", placeholder="Todas")
    sel_caso = c3.multiselect("Cambio de protección", CASOS, key=f"{clave}_caso",
                              placeholder="Todos")
    c4, c5, c6 = st.columns([3, 2, 2])
    sel_rango = c4.multiselect("Variación del m² del predio", ETQ_RANGOS, key=f"{clave}_rango",
                               placeholder="Todas")
    sel_ph = c5.segmented_control("Predios", ["Todos", "NPH", "PH"], default="Todos",
                                  key=f"{clave}_ph") or "Todos"
    solo_rev = c6.checkbox("Solo zonas a revisar", key=f"{clave}_rev",
                           help="Variación ponderada de la zona mayor a 20 %, o zona que "
                                "agrupa predios con valores anteriores muy distintos "
                                "(de uno a más del doble).")

    def aplicar(x):
        if sel_com:
            x = x[x["COMUNA"].isin(sel_com)]
        if sel_zhg:
            x = x[x["ZHG"].isin(sel_zhg)]
        if sel_caso:
            x = x[x["CAMBIO_PROTECCION"].isin(sel_caso)]
        if sel_rango:
            x = x[x["RANGO_VARIACION"].isin(sel_rango)]
        if sel_ph != "Todos":
            x = x[x["PH"].eq(sel_ph)]
        if solo_rev:
            x = x[x["REVISAR"].ne("")]
        return x

    z = aplicar(zonas)
    if z.empty:
        st.info("Ninguna zona cumple los filtros.")
        return
    tot = resumir(z.assign(_T=1), ["_T"]).iloc[0]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Predios", _n(tot["PREDIOS"]), f"{_n(tot['AREA_TERRENO'])} m² de terreno",
              delta_color="off")
    k2.metric("m² anterior (ponderado)", _pesos(tot["VM2_ANTERIOR"]))
    k3.metric("m² ZHG nueva (ponderado)", _pesos(tot["VM2_2027"]),
              f"{_pct(tot['VARIACION'])}", delta_color="off")
    cambian = z[z["CAMBIO_PROTECCION"].isin(CASOS[1:3])]["PREDIOS"].sum()
    k4.metric("Cambian de protección", _n(cambian),
              f"{_n(tot['BAJAN_20'])} bajan > 20 % · {_n(tot['SUBEN_50'])} suben > 50 %",
              delta_color="off")

    # --- Mapa por zona
    por_zona = resumir(z, ["GRUPO_ACT", "COMUNA", "ZHG"])
    prot = (z[z["CAMBIO_PROTECCION"].isin(CASOS[1:3])].groupby(["COMUNA", "ZHG"])["PREDIOS"].sum()
            .rename("CAMBIAN_PROTECCION"))
    por_zona = por_zona.merge(prot, left_on=["COMUNA", "ZHG"], right_index=True, how="left")
    por_zona["CAMBIAN_PROTECCION"] = por_zona["CAMBIAN_PROTECCION"].fillna(0).astype(int)
    rev = zonas.groupby(["COMUNA", "ZHG"])["REVISAR"].first()
    por_zona["REVISAR"] = pd.MultiIndex.from_frame(por_zona[["COMUNA", "ZHG"]]).map(rev.to_dict())
    st.markdown("**Mapa por zona** · un punto por ZHG nueva y comuna, en el centro de sus predios")
    color_por = st.segmented_control(
        "Color", ["Variación del m²", "Cambio de protección"], default="Variación del m²",
        key=f"{clave}_color") or "Variación del m²"
    _mapa(por_zona, centros, color_por, clave)

    # --- Tabla por zona
    st.markdown("**Zonas**")
    tabla = por_zona[["GRUPO_ACT", "COMUNA", "ZHG", "PREDIOS", "AREA_TERRENO", "VM2_ANT_MIN",
                      "VM2_ANT_MAX", "VM2_ANTERIOR", "VM2_2027", "VARIACION", "BAJAN_20",
                      "SUBEN_50", "CAMBIAN_PROTECCION", "%_AREA_PROTECCION", "REVISAR"]]
    st.dataframe(
        tabla.sort_values(["COMUNA", "ZHG"]), hide_index=True, width="stretch",
        column_config={
            "GRUPO_ACT": "Actualización", "ZHG": "ZHG nueva",
            "PREDIOS": st.column_config.NumberColumn("Predios", format="localized"),
            "AREA_TERRENO": st.column_config.NumberColumn("Área terreno m²", format="localized"),
            "VM2_ANT_MIN": st.column_config.NumberColumn("m² anterior mín.", format="dollar"),
            "VM2_ANT_MAX": st.column_config.NumberColumn("m² anterior máx.", format="dollar"),
            "VM2_ANTERIOR": st.column_config.NumberColumn("m² anterior (pond.)", format="dollar"),
            "VM2_2027": st.column_config.NumberColumn("m² nuevo (pond.)", format="dollar"),
            "VARIACION": st.column_config.NumberColumn("Variación", format="percent"),
            "BAJAN_20": st.column_config.NumberColumn("Bajan > 20 %", format="localized"),
            "SUBEN_50": st.column_config.NumberColumn("Suben > 50 %", format="localized"),
            "CAMBIAN_PROTECCION": st.column_config.NumberColumn("Cambian protección"),
            "%_AREA_PROTECCION": st.column_config.NumberColumn("% área protección nueva",
                                                               format="percent"),
            "REVISAR": "Revisar",
        })
    st.download_button("Descargar zonas (CSV)", tabla.to_csv(index=False, sep=";", decimal=",")
                       .encode("utf-8-sig"), file_name="zonas_zhg.csv", key=f"{clave}_dl_z")

    # --- Proteccion
    st.markdown("**Valor de protección: 2024 · 2025 · ZHG nueva**")
    a, b = st.columns(2)
    casos = resumir(z, ["CAMBIO_PROTECCION"])
    a.dataframe(casos[["CAMBIO_PROTECCION", "PREDIOS", "AREA_TERRENO", "VM2_ANTERIOR", "VM2_2027",
                       "VARIACION"]], hide_index=True, width="stretch",
                column_config={"CAMBIO_PROTECCION": "Caso",
                               "PREDIOS": st.column_config.NumberColumn("Predios", format="localized"),
                               "AREA_TERRENO": st.column_config.NumberColumn("Área m²", format="localized"),
                               "VM2_ANTERIOR": st.column_config.NumberColumn("m² anterior", format="dollar"),
                               "VM2_2027": st.column_config.NumberColumn("m² nuevo", format="dollar"),
                               "VARIACION": st.column_config.NumberColumn("Variación", format="percent")})
    anios = (z.groupby(["PROTECCION_2024", "PROTECCION_2025", "PROTECCION_2027"])["PREDIOS"].sum()
             .reset_index())
    b.dataframe(anios, hide_index=True, width="stretch",
                column_config={"PROTECCION_2024": "2024", "PROTECCION_2025": "2025",
                               "PROTECCION_2027": "Nueva",
                               "PREDIOS": st.column_config.NumberColumn("Predios", format="localized")})
    st.caption("Valor de protección: $ 246.000 (2024), $ 255.000 (2025) y la ZHG 215 "
               "($ 260.000) en la asignación nueva. 'No tenía y ahora sí' incluye predios a los "
               "que la zona de protección les toca solo una parte del terreno (ver % de área).")

    # --- Predios (solo revision, con identificadores)
    if predios is not None:
        p = aplicar(predios)
        st.markdown(f"**Predios** · {_n(len(p))}")
        cols = ["ID_PREDIO", "NUMERO_PREDIAL_NACIONAL", "COMUNA", "ZHG", "ZHG_2027", "PH",
                "DIREPRED", "CMINPRED", "AREA_TERRENO", "ZHG_2024", "ZHG_2025", "VM2_ANTERIOR",
                "VM2_SUELO_POND_2027", "VAR_VM2_SUELO", "CAMBIO_PROTECCION",
                "%_AREA_PROTECCION_2027", "MARCA_SUELO_PROTEGIDO_2026", "REVISAR"]
        cols = [c for c in cols if c in p.columns]
        st.dataframe(p[cols].head(5000), hide_index=True, width="stretch",
                     column_config={
                         "VM2_ANTERIOR": st.column_config.NumberColumn("m² anterior", format="dollar"),
                         "VM2_SUELO_POND_2027": st.column_config.NumberColumn("m² nuevo", format="dollar"),
                         "VAR_VM2_SUELO": st.column_config.NumberColumn("Variación", format="percent"),
                         "%_AREA_PROTECCION_2027": st.column_config.NumberColumn(
                             "% área protección", format="percent")})
        if len(p) > 5000:
            st.caption("Se muestran los primeros 5.000; la descarga trae todos.")
        st.download_button("Descargar predios (CSV)",
                           p[cols].to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                           file_name="predios_zhg.csv", key=f"{clave}_dl_p")


def _mapa(por_zona: pd.DataFrame, centros: pd.DataFrame | None, color_por: str, clave: str):
    import pydeck as pdk
    import mapa_comunas

    if centros is None or centros.empty:
        st.caption("Sin puntos para el mapa.")
        return
    m = por_zona.merge(centros, on=["COMUNA", "ZHG"], how="inner")
    if m.empty:
        st.caption("Las zonas filtradas no tienen punto en el mapa (menos de "
                   f"{MINIMO_PUNTO} predios).")
        return
    if color_por == "Variación del m²":
        tope = max(float(m["VARIACION"].abs().quantile(0.95) or 0.2), 0.05)

        def col(r):
            v = r["VARIACION"]
            if pd.isna(v):
                return [160, 160, 160, 180]
            t = max(-1.0, min(1.0, v / tope))
            fin = mapa_comunas.NARANJA if t > 0 else mapa_comunas.AZUL
            return mapa_comunas._mezcla((235, 235, 235), fin, abs(t) ** .5) + [220]
        leyenda = (f"Azul baja · naranja sube (tope ±{tope:.0%})")
    else:
        def col(r):
            if r["CAMBIAN_PROTECCION"] > 0:
                return [214, 39, 40, 220]
            return [44, 160, 44, 200] if r["%_AREA_PROTECCION"] > 0 else [150, 150, 150, 170]
        leyenda = "Rojo: zona con predios que cambian de protección · verde: zona con protección sin cambios · gris: sin protección"
    m["COLOR"] = m.apply(col, axis=1)
    m["RADIO"] = np.sqrt(m["AREA_TERRENO"].clip(lower=1)) * 0.6 + 40
    m["T_PRED"] = m["PREDIOS"].map(_n)
    m["T_ANT"] = m["VM2_ANTERIOR"].map(_pesos)
    m["T_NUEVO"] = m["VM2_2027"].map(_pesos)
    m["T_VAR"] = m["VARIACION"].map(_pct)
    m["T_PROT"] = m["CAMBIAN_PROTECCION"].map(_n)
    m["T_REV"] = m["REVISAR"].fillna("")

    capas = []
    if mapa_comunas.hay_limites():
        geo = mapa_comunas._limites(mapa_comunas.RUTA_LIMITES.stat().st_mtime)
        feats = [f for f in geo["features"] if f["properties"]["ZONA"] == "URBANO"]
        capas.append(pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats},
                               stroked=True, filled=True, get_fill_color=[240, 242, 246, 120],
                               get_line_color=[120, 130, 145], line_width_min_pixels=1))
    capas.append(pdk.Layer("ScatterplotLayer", m, get_position=["LON", "LAT"],
                           get_fill_color="COLOR", get_radius="RADIO", pickable=True,
                           stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=1))
    deck = pdk.Deck(layers=capas,
                    initial_view_state=pdk.ViewState(longitude=float(m["LON"].mean()),
                                                     latitude=float(m["LAT"].mean()), zoom=11.3),
                    tooltip={"html": "<b>Comuna {COMUNA} · ZHG {ZHG}</b><br/>Predios: {T_PRED}"
                                     "<br/>m² anterior: {T_ANT}<br/>m² nuevo: {T_NUEVO}"
                                     "<br/>Variación: {T_VAR}<br/>Cambian protección: {T_PROT}"
                                     "<br/>{T_REV}", "style": {"fontSize": "12px"}})
    st.pydeck_chart(deck, height=560, key=f"{clave}_mapa")
    st.caption(leyenda + f". El tamaño del punto va con el área de terreno. Solo zonas con "
                         f"{MINIMO_PUNTO} o más predios.")
