# app.py
from __future__ import annotations
import logging
import os
import streamlit as st
from dotenv import load_dotenv

# Cargar .env antes de cualquier import que pueda leer credenciales
load_dotenv()
# --- Normaliza AUTH: preferimos PAT; si hay PAT y OAuth, limpiamos OAuth ---
TOKEN  = os.getenv("DATABRICKS_TOKEN")
CID    = os.getenv("DATABRICKS_CLIENT_ID")
CSECR  = os.getenv("DATABRICKS_CLIENT_SECRET")

if TOKEN and (CID or CSECR):
    os.environ.pop("DATABRICKS_CLIENT_ID", None)
    os.environ.pop("DATABRICKS_CLIENT_SECRET", None)
    AUTH_MODE = "pat"
elif CID and CSECR:
    os.environ.pop("DATABRICKS_TOKEN", None)
    AUTH_MODE = "oauth"
elif TOKEN:
    AUTH_MODE = "pat"
else:
    AUTH_MODE = "none"


from model_serving_utils import query_endpoint, is_endpoint_supported  # usa la versión que admite responses y chat

# -------------------------------------------------------------------
# OPCIONAL: si querés ver quién sos, usá SDK con el mismo HOST/TOKEN
# (Evita perfiles CLI para no pisar credenciales)
# -------------------------------------------------------------------
try:
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.core import Config
    HOST = os.getenv("DATABRICKS_HOST")
    if AUTH_MODE == "pat":
        w = WorkspaceClient(config=Config(host=HOST, token=os.getenv("DATABRICKS_TOKEN")))
    elif AUTH_MODE == "oauth":
        w = WorkspaceClient(config=Config(host=HOST,
                                          client_id=os.getenv("DATABRICKS_CLIENT_ID"),
                                          client_secret=os.getenv("DATABRICKS_CLIENT_SECRET")))
    else:
        w = None
    if w:
        me = w.current_user.me()
        print("Databricks user:", me.user_name)
except Exception as e:
    print("Aviso: no se pudo resolver current_user (no crítico):", e)

# -------------------------------------------------------------------
# Logging
# -------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# -------------------------------------------------------------------
# Endpoint desde el entorno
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

logo = "logoTCA2.jpg" #cargo foto
#logo1 = "hormiga.jpg"
st.image(logo,width=150)
#st.image(logo1,width=100)
st.title("🐜 Asistente Legal TCA")

if not endpoint_supported:
    st.error("⚠️ Unsupported Endpoint Type")
    st.markdown(
        f"El endpoint `{SERVING_ENDPOINT}` no es compatible con la plantilla básica."
        "\n\nEsta versión admite endpoints **chat** y **responses**; confirmá que tu `model_serving_utils.py` sea el actualizado."
    )
else:
    st.markdown(" "
       # "ℹ️ Ejemplo simple. Para una versión más completa con streaming, ver la "
        #"[documentación de Databricks](https://docs.databricks.com/generative-ai/agent-framework/chat-app)."
    )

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
