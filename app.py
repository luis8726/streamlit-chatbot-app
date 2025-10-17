from __future__ import annotations
import logging
import os
import streamlit as st
from dotenv import load_dotenv

# Cargar .env antes de cualquier import que pueda leer credenciales
load_dotenv()

from model_serving_utils import query_endpoint, is_endpoint_supported  # admite responses y chat

# -------------------------------------------------------------------
# (Opcional) Mostrar el usuario autenticado en el workspace (si hay HOST+TOKEN)
# -------------------------------------------------------------------
try:
    from databricks.sdk import WorkspaceClient, Config
    HOST  = os.getenv("DATABRICKS_HOST")
    TOKEN = os.getenv("DATABRICKS_TOKEN")
    if HOST and TOKEN:
        w = WorkspaceClient(config=Config(host=HOST, token=TOKEN))
        me = w.current_user.me()
        print("Databricks user:", me.user_name)
except Exception as e:
    # En local puede fallar; no es crítico para la app
    print("Aviso: no se pudo resolver current_user (no crítico):", e)

# -------------------------------------------------------------------
# Logging
# -------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# -------------------------------------------------------------------
# Endpoint desde el entorno  (SIN assert; error amigable en UI)
# Consejo: en tu .env usa SERVING_ENDPOINT=ka-71e45602-endpoint
# -------------------------------------------------------------------
SERVING_ENDPOINT = os.getenv("SERVING_ENDPOINT") or os.getenv("DATABRICKS_ENDPOINT_NAME")
if not SERVING_ENDPOINT:
    st.error(
        "No se encontró el nombre del endpoint.\n\n"
        "Definí la variable de entorno `SERVING_ENDPOINT` (o `DATABRICKS_ENDPOINT_NAME`) "
        "en tu archivo `.env`.\n\n"
        "Ejemplo en .env:\n"
        "SERVING_ENDPOINT=ka-71e45602-endpoint"
    )
    st.stop()

# -------------------------------------------------------------------
# Chequeo de tipo de endpoint soportado (chat y responses)
# -------------------------------------------------------------------
endpoint_supported = True
try:
    endpoint_supported = is_endpoint_supported(SERVING_ENDPOINT)
except Exception as e:
    # Si falla la detección no bloqueamos la UI; solo mostramos aviso
    logger.warning(f"No se pudo verificar compatibilidad del endpoint: {e}")
    endpoint_supported = True

# -------------------------------------------------------------------
# Info de usuario (fallback en local)
# -------------------------------------------------------------------
def get_user_info():
    try:
        headers = st.context.headers  # válido en Databricks Apps
        return dict(
            user_name=headers.get("X-Forwarded-Preferred-Username"),
            user_email=headers.get("X-Forwarded-Email"),
            user_id=headers.get("X-Forwarded-User"),
        )
    except Exception:
        # En local no existen estos headers
        return dict(user_name="local_user", user_email=None, user_id=None)

user_info = get_user_info()

# -------------------------------------------------------------------
# Streamlit UI
# -------------------------------------------------------------------
if "visibility" not in st.session_state:
    st.session_state.visibility = "visible"
    st.session_state.disabled = False

logo = "logo.png"  # coloca la imagen junto al script
st.image(logo, width=100)
st.title("Asistente Legal TCA")

# info rápida de entorno
#with st.expander("Detalles de conexión"):
    #st.write({
       # "Workspace": os.getenv("DATABRICKS_HOST"),
       # "Endpoint": SERVING_ENDPOINT,
        #"Usuario": user_info.get("user_name")
    #})

if not endpoint_supported:
    st.error("⚠️ Unsupported Endpoint Type")
    st.markdown(
        f"El endpoint `{SERVING_ENDPOINT}` no es compatible con la plantilla básica."
        "\n\nEsta versión admite endpoints **chat** y **responses**; confirmá que tu `model_serving_utils.py` sea el actualizado."
    )
else:
    # Historial de chat
    if "messages" not in st.session_state:
        st.session_state.messages = []

    # Render historial
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # Input del usuario
    if prompt := st.chat_input("Escribe tu mensaje"):
        # 1) Agrego mensaje del usuario
        st.session_state.messages.append({"role": "user", "content": prompt})

        # 2) Muestro el mensaje del usuario
        with st.chat_message("user"):
            st.markdown(prompt)

        # 3) Llamo al endpoint y muestro respuesta
        with st.chat_message("assistant"):
            try:
                assistant = query_endpoint(
                    endpoint_name=SERVING_ENDPOINT,
                    # Pasamos TODO el historial (sirve igual para responses y chat)
                    messages=st.session_state.messages,
                    max_tokens=400,
                    temperature=0.2,
                )  # dict {"role":"assistant","content":"..."}
                assistant_text = assistant["content"]
            except Exception as e:
                assistant_text = f"Error consultando el endpoint:\n\n```\n{e}\n```"

            st.markdown(assistant_text)

        # 4) Agrego respuesta al historial
        st.session_state.messages.append({"role": "assistant", "content": assistant_text})
