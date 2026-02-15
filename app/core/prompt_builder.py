from __future__ import annotations
from typing import List, Dict
from app.models import AgentRuntime

def build_system_prompt(common: str, agent: AgentRuntime, whiteboard: str) -> str:
    parts: list[str] = [common.strip()]
    if agent.config.persona_enabled and agent.persona_text.strip():
        parts.append("### あなたのPersona/Constitution（不揮発）\n" + agent.persona_text.strip())
    if agent.config.lifelog_enabled and agent.lifelog_text.strip():
        parts.append("### あなたのLife Log（長期記録・非公開）\n" + agent.lifelog_text.strip())
    parts.append("### ホワイトボード（共有外部記憶・最新）\n" + whiteboard.strip())
    return "\n\n".join(parts).strip()

def build_messages(system_prompt: str, short_term: List[Dict[str,str]], user_input: str) -> List[Dict[str,str]]:
    msgs: List[Dict[str,str]] = [{"role": "system", "content": system_prompt}]
    msgs.extend(short_term)
    msgs.append({"role": "user", "content": user_input})
    return msgs
