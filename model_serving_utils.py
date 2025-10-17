from __future__ import annotations
import os, json, requests
from typing import List, Dict, Any
from dotenv import load_dotenv

load_dotenv()

def _normalize_host(h: str) -> str:
    if not h:
        raise RuntimeError("DATABRICKS_HOST vacío. Ej: https://dbc-xxxx.cloud.databricks.com")
    h = h.strip()
    if not (h.startswith("http://") or h.startswith("https://")):
        h = "https://" + h
    return h.rstrip("/")

HOST  = _normalize_host(os.getenv("DATABRICKS_HOST", ""))
TOKEN = os.getenv("DATABRICKS_TOKEN", "")
if not TOKEN:
    raise RuntimeError("Falta DATABRICKS_TOKEN.")

os.environ["DATABRICKS_HOST"]  = HOST
os.environ["DATABRICKS_TOKEN"] = TOKEN
os.environ.pop("DATABRICKS_CONFIG_PROFILE", None)

def _h(): return {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

def _get(url: str) -> Dict[str, Any]:
    r = requests.get(url, headers=_h(), timeout=60)
    try:
        r.raise_for_status()
    except requests.HTTPError as e:
        raise requests.HTTPError(f"{e}\nGET {url}\nResponse: {r.text}") from e
    return r.json()

def _post(url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    r = requests.post(url, headers=_h(), json=payload, timeout=120)
    try:
        r.raise_for_status()
    except requests.HTTPError as e:
        raise requests.HTTPError(f"{e}\nPOST {url}\nPayload: {json.dumps(payload)[:1000]}\nResponse: {r.text}") from e
    return r.json()

def _endpoint_meta(name: str) -> Dict[str, Any]:
    """Obtiene metadatos del endpoint"""
    data = _get(f"{HOST}/api/2.0/serving-endpoints/{name}")
    return data

def is_endpoint_supported(name: str) -> bool:
    """Verifica si el endpoint existe"""
    try:
        _endpoint_meta(name)
        return True
    except Exception:
        return False

def _extract_agent_response(resp: Dict[str, Any]) -> str:
    """Extrae texto de respuesta de Agent API"""
    
    # Formato Agent v1/v2: output array con messages
    output = resp.get("output", [])
    if isinstance(output, list):
        for item in output:
            if isinstance(item, dict):
                # Buscar en content array
                content = item.get("content", [])
                if isinstance(content, list):
                    for c in content:
                        if isinstance(c, dict):
                            # Tipo output_text o text
                            if c.get("type") in ("output_text", "text") and c.get("text"):
                                return c["text"]
                
                # Buscar directamente en el item
                if item.get("type") == "message":
                    text = item.get("text") or item.get("content")
                    if text:
                        return text if isinstance(text, str) else str(text)
    
    # Formato simple: output_text directo
    if "output_text" in resp:
        return resp["output_text"]
    
    # Formato: text directo
    if "text" in resp:
        return resp["text"]
    
    # Formato OpenAI-compatible (fallback)
    try:
        return resp["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        pass
    
    # Si no se encuentra nada, devolver respuesta completa como string
    return json.dumps(resp, indent=2)

def query_endpoint(endpoint_name: str, messages: List[Dict[str, str]], max_tokens: int = 400, temperature: float = 0.2) -> Dict[str,str]:
    """
    Consulta un endpoint de Databricks Agent/Knowledge Assistant.
    
    Args:
        endpoint_name: Nombre del serving endpoint
        messages: Lista de mensajes en formato [{"role": "user", "content": "..."}]
        max_tokens: Máximo de tokens en la respuesta
        temperature: Temperatura para generación
        
    Returns:
        Dict con {"role": "assistant", "content": "respuesta"}
    """
    if not messages:
        raise ValueError("messages no puede estar vacío")
    
    # Convertir messages a formato Agent API
    # El formato esperado es: input = [{"role": "user", "content": "...", "type": "message"}]
    agent_input = []
    for msg in messages:
        agent_msg = {
            "role": msg.get("role", "user"),
            "content": msg.get("content", ""),
            "type": "message"
        }
        agent_input.append(agent_msg)
    
    # Construir payload según formato Agent API
    payload = {
        "input": agent_input,
        "max_output_tokens": max_tokens,
        "temperature": temperature
    }
    
    # URL del endpoint (sin /api/2.0/ para Agent APIs)
    url = f"{HOST}/serving-endpoints/{endpoint_name}/invocations"
    
    try:
        resp = _post(url, payload)
        text = _extract_agent_response(resp)
        
        if text:
            return {"role": "assistant", "content": text}
        else:
            # Si no se extrajo texto, devolver respuesta raw
            return {"role": "assistant", "content": f"Respuesta recibida pero sin texto extraíble:\n{json.dumps(resp, indent=2)[:500]}"}
            
    except requests.HTTPError as e:
        # Si falla, intentar con /api/2.0/ prefix
        try:
            url_with_prefix = f"{HOST}/api/2.0/serving-endpoints/{endpoint_name}/invocations"
            resp = _post(url_with_prefix, payload)
            text = _extract_agent_response(resp)
            
            if text:
                return {"role": "assistant", "content": text}
        except:
            pass
        
        # Si todo falla, re-lanzar el error original
        raise RuntimeError(
            f"No se pudo consultar el endpoint '{endpoint_name}'.\n"
            f"Error: {e}\n\n"
            f"Payload enviado:\n{json.dumps(payload, indent=2)}\n\n"
            f"Verifica en Databricks UI que el endpoint esté en estado 'Ready'."
        )