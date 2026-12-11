"""
Ventana inicial de app_vigencias: elegir a que vista se entra.

  - Comparacion de vigencias: la app de siempre (las hojas de app_vigencias).
  - Sensibilidad: la liquidacion 2027 por comuna (src/vista_sensibilidad.py).

La eleccion va en la URL (?vista=comparacion o ?vista=sensibilidad), asi un
enlace abre directo la vista y recargar la pagina no devuelve al inicio. El
boton "Volver al inicio" de la barra lateral quita el parametro.

Va DESPUES de exigir_acceso: la ventana no se le muestra a quien no entro.
"""
import streamlit as st

PARAMETRO = "vista"
COMPARACION, SENSIBILIDAD = "comparacion", "sensibilidad"
VISTAS = {
    COMPARACION: {
        "icono": "📊",
        "titulo": "Comparación de vigencias",
        "texto": ("Valor por m² y avalúo {v_base} frente a {v_liq} por tabla, uso, "
                  "comuna y zona: tablas, gráficos, detalle, anexos, reglas y suelo (ZHG)."),
        "boton": "Entrar a la comparación",
    },
    SENSIBILIDAD: {
        "icono": "🗺️",
        "titulo": "Sensibilidad {v_liq}",
        "texto": ("Cuánto vale ({v_base}) y cuánto va a valer ({v_liq}) cada comuna: "
                  "avalúo total, qué varía más (terreno o construcción), rangos de "
                  "variación por predio y mapa de Cali."),
        "boton": "Entrar a la sensibilidad",
    },
}

CSS = """<style>
.inicio-hero{background:linear-gradient(120deg,#1e3a8a 0%,#2563eb 55%,#0ea5e9 100%);
  color:#fff;padding:18px 22px;border-radius:12px;margin:6px 0 18px}
.inicio-hero h1{margin:0;font-size:22px;font-weight:700;color:#fff}
.inicio-hero p{margin:4px 0 0;opacity:.9;font-size:14px}
.inicio-icono{font-size:30px;line-height:1}
.inicio-titulo{font-size:19px;font-weight:700;color:#0F1F33;margin:6px 0 4px}
.inicio-texto{font-size:14px;color:#475467;min-height:66px}
</style>"""


def vista_elegida() -> str | None:
    """La vista de la URL, o None si no hay o no es una de las conocidas."""
    v = st.query_params.get(PARAMETRO)
    return v if v in VISTAS else None


def ir_a(vista: str | None) -> None:
    if vista is None:
        st.query_params.pop(PARAMETRO, None)
    else:
        st.query_params[PARAMETRO] = vista
    st.rerun()


def ventana_inicial(v_base, v_liq) -> None:
    """Las dos tarjetas; al hacer clic en una se entra a esa vista."""
    st.set_page_config(page_title=f"Liquidación catastral {v_liq}", page_icon="🏙️",
                       layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f'<div class="inicio-hero"><h1>Liquidación catastral {v_liq}</h1>'
                f'<p>Elija qué quiere ver.</p></div>', unsafe_allow_html=True)
    columnas = st.columns(len(VISTAS), gap="large")
    for col, (clave, v) in zip(columnas, VISTAS.items()):
        with col.container(border=True):
            st.markdown(
                f'<div class="inicio-icono">{v["icono"]}</div>'
                f'<div class="inicio-titulo">{v["titulo"].format(v_base=v_base, v_liq=v_liq)}</div>'
                f'<div class="inicio-texto">{v["texto"].format(v_base=v_base, v_liq=v_liq)}</div>',
                unsafe_allow_html=True)
            if st.button(v["boton"], key=f"inicio_{clave}", type="primary", width="stretch"):
                ir_a(clave)


def boton_inicio() -> None:
    """Arriba en la barra lateral de cualquier vista."""
    if st.sidebar.button("← Volver al inicio", key="inicio_volver"):
        ir_a(None)
