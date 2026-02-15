from __future__ import annotations
import requests
from typing import List, Dict, Any, Optional

class OllamaClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def list_models(self) -> List[str]:
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=10)
            r.raise_for_status()
            data = r.json()
            models = [m.get("name","") for m in data.get("models", []) if m.get("name")]
            return sorted(models)
        except Exception:
            return []

    def chat(self, model: str, messages: List[Dict[str, str]], num_ctx: int, num_predict: Optional[int]=None, temperature: Optional[float]=None, timeout_sec: Optional[int]=None) -> str:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": int(num_ctx)},
        }
        if num_predict is not None:
            payload["options"]["num_predict"] = int(num_predict)
        if temperature is not None:
            payload["options"]["temperature"] = float(temperature)

        r = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=int(timeout_sec or 600))
        r.raise_for_status()
        data = r.json()
        msg = data.get("message", {}) or {}
        return msg.get("content", "")
