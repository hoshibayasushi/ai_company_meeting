from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Optional

def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")

def safe_json_extract(text: str) -> Optional[dict[str, Any]]:
    """Extract the *first* valid JSON object found in a text blob.

    The LLM sometimes returns JSON wrapped in markdown fences, or with extra prose.
    This function tries hard to find a balanced JSON object without using a greedy
    regex (which frequently captures too much and fails to parse).
    """

    if not text:
        return None

    # 1) Fast path: whole text is JSON
    t = text.strip()
    if t.startswith("{") and t.endswith("}"):
        try:
            obj = json.loads(t)
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass

    # 2) Remove common markdown fences around JSON
    fenced = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, flags=re.IGNORECASE)
    if fenced:
        try:
            obj = json.loads(fenced.group(1))
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass

    # 3) Balanced-brace scan (string-aware)
    s = text
    start = s.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(s)):
            ch = s[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue

            if ch == '"':
                in_str = True
                continue

            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidate = s[start : i + 1]
                    try:
                        obj = json.loads(candidate)
                        return obj if isinstance(obj, dict) else None
                    except Exception:
                        break

        start = s.find("{", start + 1)

    return None


def normalize_markdown_text(text: str) -> str:
    """Light post-processing for UI rendering."""
    if not text:
        return ""
    # LLMs sometimes emit HTML breaks which are visually noisy in markdown.
    # Also handle attributes (e.g. <br clear="all">).
    t = re.sub(r"<br[^>]*>", "\n", text, flags=re.IGNORECASE)
    # Sometimes HTML tags are escaped (e.g. &lt;br&gt; or &lt;br clear="all"&gt;).
    t = re.sub(r"&lt;br[^&]*&gt;", "\n", t, flags=re.IGNORECASE)
    # Occasionally the model returns JSON-escaped newlines ("\\n") inside a string.
    # This happens when a JSON blob is rendered directly as text.
    t = t.replace("\\n", "\n")
    # Normalize Windows newlines.
    t = t.replace("\r\n", "\n")

    # --- Optional: better readability for Japanese "bracket headings" ---
    # Some agents output "【結論】...【次アクション】..." as a single line.
    # Convert those tokens into markdown headings so Streamlit renders
    # structure (the meeting tab uses st.markdown).
    if "【" in t and "】" in t:
        replacements = {
            "【結論】": "\n\n## 結論\n",
            "【次アクション】": "\n\n## 次アクション\n",
            "【未決・リスク】": "\n\n## 未決・リスク\n",
            "【未決/リスク】": "\n\n## 未決・リスク\n",
            "【満足度評価】": "\n\n## 満足度評価\n",
            "【議長最終報告】": "\n\n## 議長最終報告\n",
        }
        for k, v in replacements.items():
            t = t.replace(k, v)

        # If the report contains numbered actions "1. ... 2. ...",
        # ensure each item starts on its own line.
        t = re.sub(r"\s+(\d+)\.(\s*)", r"\n\1. ", t)

    return t

def clamp_int(x: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(x)))

def ensure_sections(whiteboard: str) -> str:
    required = ["## 社長指示", "## 議案", "## 論点メモ", "## 決定事項", "## 未決/リスク", "## 次アクション"]
    wb = whiteboard.strip()
    for h in required:
        if h not in wb:
            wb += f"\n\n{h}\n- "
    return wb + "\n"
