from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.core.utils import safe_json_extract
from app.models import AgentRuntime, RunState

JST = timezone(timedelta(hours=9))


def _now_jst_minute() -> str:
    return datetime.now(JST).strftime("%Y-%m-%d %H:%M")


def _as_list(x: Any) -> list[str]:
    """Coerce a value into a list[str]."""
    if x is None:
        return []
    if isinstance(x, list):
        out: list[str] = []
        for v in x:
            s = str(v).strip()
            if s:
                out.append(s)
        return out
    s = str(x).strip()
    return [s] if s else []


def _extract_line(prefix: str, text: str) -> str:
    """Extract a single line like '学び: ...' from free-form text."""
    if not text:
        return ""
    m = re.search(rf"^{re.escape(prefix)}\s*(.*)$", text, flags=re.MULTILINE)
    if not m:
        return ""
    return (m.group(1) or "").strip()


def _parse_lifelog_update(text: str, run_id: str) -> dict[str, Any]:
    """Parse the LLM output for lifelog update.

    v1.7.1 contract:
    - 3 lines: 学び / TODO / 懸念
    - followed by JSON with keys: run_id, learn, todo, risk, tags

    We are tolerant to minor deviations.
    """
    obj = safe_json_extract(text) or {}

    # Normalize JSON keys (tolerate older keys)
    rid = str(obj.get("run_id") or obj.get("runId") or "").strip() or run_id

    learn = obj.get("learn")
    todo = obj.get("todo")
    risk = obj.get("risk")
    tags = obj.get("tags")

    # Backward-tolerant fallbacks
    if learn is None and obj.get("learned") is not None:
        learn = [obj.get("learned")]
    if todo is None and obj.get("next_time") is not None:
        todo = [obj.get("next_time")]
    if risk is None and obj.get("rule") is not None:
        risk = [obj.get("rule")]

    out = {
        "run_id": rid,
        "learn": _as_list(learn),
        "todo": _as_list(todo),
        "risk": _as_list(risk),
        "tags": _as_list(tags),
    }

    # If JSON is missing content, try to recover from the 3 lines.
    if not out["learn"]:
        v = _extract_line("学び:", text)
        if v:
            out["learn"] = [v]
    if not out["todo"]:
        v = _extract_line("TODO:", text)
        if v:
            out["todo"] = [v]
    if not out["risk"]:
        v = _extract_line("懸念:", text)
        if v:
            out["risk"] = [v]

    return out


def _build_entry_markdown(parsed: dict[str, Any]) -> str:
    rid = str(parsed.get("run_id") or "").strip()
    now = _now_jst_minute()

    # First three lines are always present (even if empty)
    learn_line = parsed.get("learn", [])
    todo_line = parsed.get("todo", [])
    risk_line = parsed.get("risk", [])

    learn_one = (learn_line[0] if isinstance(learn_line, list) and learn_line else "").strip()
    todo_one = (todo_line[0] if isinstance(todo_line, list) and todo_line else "").strip()
    risk_one = (risk_line[0] if isinstance(risk_line, list) and risk_line else "").strip()

    header = f"## {now} | {rid}".strip()

    # Keep the JSON as the canonical machine-readable payload.
    payload = {
        "run_id": rid,
        "learn": parsed.get("learn", []) or [],
        "todo": parsed.get("todo", []) or [],
        "risk": parsed.get("risk", []) or [],
        "tags": parsed.get("tags", []) or [],
    }

    return "\n".join(
        [
            header,
            f"学び: {learn_one}",
            f"TODO: {todo_one}",
            f"懸念: {risk_one}",
            "",
            "```json",
            json.dumps(payload, ensure_ascii=False, indent=2),
            "```",
        ]
    ).strip() + "\n"


def update_lifelog_for_agent(
    *,
    agent: AgentRuntime,
    run_state: RunState,
    lifelog_prompt_template: str,
    client,
    num_ctx: int,
    timeout_sec: int = 180,
) -> str:
    """Generate a LifeLog entry markdown for one agent.

    This function does not write to disk.
    """
    run_id = (run_state.run_id or "").strip()
    if not run_id:
        raise ValueError("run_state.run_id is required")

    # Build a compact transcript summary (use last N turns)
    last_turns = (run_state.chat_log or [])[-12:]
    lines: list[str] = []
    for t in last_turns:
        who = f"{t.speaker_title} {t.speaker_name}".strip()
        body = (t.content or "").strip().replace("\n", " ")
        if len(body) > 220:
            body = body[:220] + "…"
        lines.append(f"- {who}: {body}")
    transcript_summary = "\n".join(lines)

    tpl = (lifelog_prompt_template or "").strip()
    if tpl:
        prompt = tpl
    else:
        prompt = (
            "あなたはAI会社の社員である。今回の会議を踏まえ、あなた自身のLifeLog（長期記憶）を更新せよ。\n\n"
            "必須出力フォーマット（固定）：日本語3行＋JSON\n\n"
            "1行目：学び: ...\n"
            "2行目：TODO: ...\n"
            "3行目：懸念: ...\n"
            "続けて JSON（推奨：コードブロック）\n\n"
            "JSONフォーマット：\n"
            "{\n"
            f"  \"run_id\": \"{run_id}\",\n"
            "  \"learn\": [\"...\"],\n"
            "  \"todo\": [\"...\"],\n"
            "  \"risk\": [\"...\"],\n"
            "  \"tags\": [\"...\"]\n"
            "}\n"
        )

    # Provide context input (the prompt template may choose to use it or ignore it)
    # NOTE: This is passed as a single user message.
    user_input = (
        f"{prompt}\n\n"
        f"[run_id]\n{run_id}\n\n"
        f"[agent]\n{agent.config.title} {agent.config.name}\n\n"
        f"[transcript_summary]\n{transcript_summary}\n\n"
        f"[whiteboard_final]\n{(run_state.whiteboard or '').strip()}\n"
    )

    messages = [
        {"role": "system", "content": "あなたは誠実な業務用アシスタントである。"},
        {"role": "user", "content": user_input},
    ]
    out = client.chat(model=agent.config.model, messages=messages, num_ctx=num_ctx, timeout_sec=timeout_sec)

    parsed = _parse_lifelog_update(out, run_id)
    return _build_entry_markdown(parsed)
