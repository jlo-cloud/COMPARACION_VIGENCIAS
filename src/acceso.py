"""Acceso a la app solo para una lista de correos (inicio de sesion con Google).

Es el mismo esquema de Cali Monitor: la persona entra con su cuenta de Google
y la app la deja pasar solo si su correo esta en la lista. Aqui no hay
backend propio: el inicio de sesion lo hace Streamlit (st.login, OIDC) y la
lista vive en los secretos del despliegue, NUNCA en el repositorio, que es
publico.

Secretos que necesita (.streamlit/secrets.toml en local, o Settings > Secrets
en Streamlit Community Cloud):

    [auth]
    redirect_uri = "https://<la-app>.streamlit.app/oauth2callback"
    cookie_secret = "<cadena aleatoria larga>"

    [auth.google]
    client_id = "<...>.apps.googleusercontent.com"
    client_secret = "<...>"
    server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

    [acceso]
    correos = ["persona1@cali.gov.co", "persona2@gmail.com"]

Falla cerrada: si falta cualquiera de esas piezas, la app no muestra nada.
Para dar o quitar acceso se edita la lista en los secretos; no hay que tocar
el codigo ni volver a desplegar.
"""

import streamlit as st

PROVEEDOR = "google"


def normalizar(correo) -> str:
    return str(correo or "").strip().lower()


def correos_permitidos(secretos) -> set:
    """La lista de [acceso] correos, sin espacios ni mayusculas."""
    try:
        lista = secretos["acceso"]["correos"]
    except Exception:
        return set()
    if isinstance(lista, str):          # tambien "a@x.co, b@y.co"
        lista = lista.replace(";", ",").split(",")
    return {normalizar(c) for c in lista if normalizar(c)}


def autorizado(usuario, permitidos: set) -> bool:
    """Pasa solo un correo verificado por Google que este en la lista."""
    correo = normalizar(usuario.get("email"))
    verificado = usuario.get("email_verified", False) is True
    return bool(correo) and verificado and correo in permitidos


def _auth_configurada(secretos) -> bool:
    try:
        auth = secretos["auth"]
        google = auth[PROVEEDOR]
        return all(auth.get(k) for k in ("redirect_uri", "cookie_secret")) and \
            all(google.get(k) for k in ("client_id", "client_secret",
                                         "server_metadata_url"))
    except Exception:
        return False


def exigir_acceso(titulo: str = "") -> str:
    """Detiene la app (st.stop) a quien no este autorizado.

    Va justo despues de st.set_page_config y antes de leer cualquier dato.
    Devuelve el correo de quien entro.
    """
    if not _auth_configurada(st.secrets):
        st.error("El acceso no está configurado. Faltan los secretos [auth] "
                 "de la app; avísale a quien la administra.")
        st.stop()
    permitidos = correos_permitidos(st.secrets)
    if not permitidos:
        st.error("El acceso no está configurado: la lista de correos "
                 "autorizados está vacía.")
        st.stop()

    # .get y no el atributo: si Streamlit no lo informa, cuenta como sin sesion.
    if st.user.get("is_logged_in", False) is not True:
        if titulo:
            st.subheader(titulo)
        st.info("Esta app es de acceso restringido. Inicia sesión con la "
                "cuenta de Google de tu correo autorizado.")
        st.button("Iniciar sesión con Google", type="primary",
                  on_click=st.login, args=(PROVEEDOR,))
        st.stop()

    correo = normalizar(st.user.get("email"))
    if not autorizado(st.user, permitidos):
        st.error(f"La cuenta {correo or '(sin correo)'} no tiene acceso a "
                 "esta app. Si debería tenerlo, pide que la agreguen a la "
                 "lista.")
        st.button("Cerrar sesión", on_click=st.logout)
        st.stop()

    with st.sidebar:
        st.caption(f"Sesión: {correo}")
        st.button("Cerrar sesión", on_click=st.logout, key="_acceso_salir")
    return correo
