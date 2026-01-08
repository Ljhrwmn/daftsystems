import json
from typing import Any, Dict, Optional

import requests

_AI_CONFIG_PATH = "Database/Server/ai.json"

_DEFAULT_AI_CONFIG: Dict[str, Any] = {
    "enabled": False,
    "endpoint": "",
    "api_key": "",
    "model": "",
    "timeout": 15,
    "max_tokens": 512,
    "headers": {},
}


def _read_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def load_ai_config() -> Dict[str, Any]:
    data = _read_json(_AI_CONFIG_PATH, {})
    if not isinstance(data, dict):
        data = {}
    merged = dict(_DEFAULT_AI_CONFIG)
    merged.update(data)
    return merged


def _extract_text(payload: Any) -> str:
    if isinstance(payload, str):
        return payload
    if not isinstance(payload, dict):
        return ""
    for key in ("response", "text", "reply", "content", "answer", "message"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
            text = first.get("text")
            if isinstance(text, str) and text.strip():
                return text.strip()
    return ""


def call_ai(prompt: str, *, system_label: str = "Tickets") -> Optional[str]:
    cfg = load_ai_config()
    if not cfg.get("enabled") or not cfg.get("endpoint"):
        return None
    headers = {}
    headers.update(cfg.get("headers") or {})
    api_key = str(cfg.get("api_key") or "").strip()
    if api_key and "authorization" not in {k.lower() for k in headers}:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "prompt": prompt,
        "system": system_label,
        "model": cfg.get("model") or None,
        "max_tokens": cfg.get("max_tokens"),
    }
    try:
        response = requests.post(
            str(cfg.get("endpoint")),
            json=payload,
            headers=headers,
            timeout=float(cfg.get("timeout") or 15),
        )
    except Exception:
        return None
    try:
        data = response.json()
    except Exception:
        return None
    text = _extract_text(data)
    return text or None
