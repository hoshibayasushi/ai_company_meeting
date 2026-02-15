from __future__ import annotations
import json
from pathlib import Path
from typing import List, Dict



def apply_prompt_template(template: str, **kwargs) -> str:
    """Apply a prompt template safely.

    We intentionally avoid Python's `str.format()` because user templates often contain JSON
    examples like:
        { "retrospective": "..." }
    which would raise KeyError unless braces are escaped.

    Supported placeholders:
      - {transcript_summary}
      - {whiteboard_final}
      - {whiteboard}
      - {president_instruction}

    Any other braces are left as-is.
    """
    out = template or ""
    for k, v in kwargs.items():
        out = out.replace("{" + k + "}", str(v))
    return out
from app.models import MeetingConfig, PromptPack, RunState, ChatTurn, WhiteboardSnapshot, AgentRuntime
from app.core.ollama_client import OllamaClient
from app.core.prompt_builder import build_system_prompt, build_messages
from app.core.utils import now_iso, safe_json_extract, clamp_int, ensure_sections, normalize_markdown_text
from app.core.whiteboard import lock_president_section, build_init_whiteboard, normalize_whiteboard

def _short_term_messages(chat_log: List[ChatTurn], keep: int) -> List[Dict[str,str]]:
    keep = clamp_int(keep, 0, 200)
    turns = chat_log[-keep:] if keep > 0 else []
    msgs: List[Dict[str,str]] = []
    for t in turns:
        msgs.append({"role": "assistant", "content": f"[{t.speaker_title} {t.speaker_name}]\n{t.content}"})
    return msgs

def step_init_meeting(root: Path, client: OllamaClient, prompts: PromptPack, cfg: MeetingConfig, agents: List[AgentRuntime], state: RunState) -> RunState:
    chair = next(a for a in agents if a.config.role == "chair")

    init_wb = ensure_sections(f"""## 社長指示
{state.president_instruction.strip()}

## 議案
- 

## 論点メモ
- 

## 決定事項
- 

## 未決/リスク
- 

## 次アクション
- 
""")
    system = build_system_prompt(prompts.system_common, chair, init_wb)
    user_input = prompts.chair_init.strip() + "\n\n社長指示:\n" + state.president_instruction.strip()
    messages = build_messages(system, [], user_input)
    out = client.chat(model=chair.config.model, messages=messages, num_ctx=cfg.num_ctx, timeout_sec=cfg.timeout_sec)

    data = safe_json_extract(out) or {}
    chair_opening = normalize_markdown_text(
        (data.get("chair_opening") or "").strip() or "会議を開始します。社長指示を議案に分解しました。"
    )
    agenda = data.get("agenda", [])
    wb = normalize_markdown_text((data.get("whiteboard_markdown") or "").strip())
    if not wb:
        wb = build_init_whiteboard(state.president_instruction, agenda if isinstance(agenda, list) else [])
    wb = normalize_whiteboard(wb)
    wb = lock_president_section(init_wb, wb)
    wb = normalize_whiteboard(wb)

    state.whiteboard = wb
    state.round_idx = 0
    state.phase = "round_open"

    state.chat_log.append(ChatTurn(
        turn_id=f"t_{len(state.chat_log)+1:04d}",
        speaker_id=chair.config.agent_id,
        speaker_name=chair.config.name,
        speaker_title=chair.config.title,
        avatar_icon=chair.config.avatar_icon,
        content=chair_opening,
        created_at=now_iso(),
    ))
    state.whiteboard_history.append(WhiteboardSnapshot(round_idx=0, content=wb, created_at=now_iso()))
    return state

def step_round_open(root: Path, client: OllamaClient, prompts: PromptPack, cfg: MeetingConfig, agents: List[AgentRuntime], state: RunState) -> RunState:
    state.round_idx += 1
    state.member_index = 0
    chair = next(a for a in agents if a.config.role == "chair")

    system = build_system_prompt(prompts.system_common, chair, state.whiteboard)
    short_term = _short_term_messages(state.chat_log, cfg.short_term_turns)
    user_input = f"""あなたは議長。ラウンド{state.round_idx}を開始する。
ホワイトボードを参照し、今ラウンドで詰めたい点を1〜2点、短く示せ。"""
    messages = build_messages(system, short_term, user_input)
    out = client.chat(model=chair.config.model, messages=messages, num_ctx=cfg.num_ctx, timeout_sec=cfg.timeout_sec)

    state.chat_log.append(ChatTurn(
        turn_id=f"t_{len(state.chat_log)+1:04d}",
        speaker_id=chair.config.agent_id,
        speaker_name=chair.config.name,
        speaker_title=chair.config.title,
        avatar_icon=chair.config.avatar_icon,
        content=normalize_markdown_text(out),
        created_at=now_iso(),
    ))
    state.phase = "members"
    return state

def step_member_speak(root: Path, client: OllamaClient, prompts: PromptPack, cfg: MeetingConfig, agents: List[AgentRuntime], state: RunState) -> RunState:
    members = [a for a in agents if a.config.role != "chair"]
    if state.member_index >= len(members):
        state.phase = "chair_summary"
        return state

    agent = members[state.member_index]
    system = build_system_prompt(prompts.system_common, agent, state.whiteboard)
    short_term = _short_term_messages(state.chat_log, cfg.short_term_turns)
    user_input = f"""あなたは{agent.config.title}（{agent.config.name}）。
ホワイトボードと議長の直近の指示を踏まえて、役割に沿って発言せよ。
- 社長指示と議案に沿うこと
- 必要以上に長くしない
"""
    messages = build_messages(system, short_term, user_input)
    out = client.chat(model=agent.config.model, messages=messages, num_ctx=cfg.num_ctx, timeout_sec=cfg.timeout_sec)

    state.chat_log.append(ChatTurn(
        turn_id=f"t_{len(state.chat_log)+1:04d}",
        speaker_id=agent.config.agent_id,
        speaker_name=agent.config.name,
        speaker_title=agent.config.title,
        avatar_icon=agent.config.avatar_icon,
        content=normalize_markdown_text(out),
        created_at=now_iso(),
    ))
    state.member_index += 1
    return state

def step_chair_summary(root: Path, client: OllamaClient, prompts: PromptPack, cfg: MeetingConfig, agents: List[AgentRuntime], state: RunState) -> RunState:
    chair = next(a for a in agents if a.config.role == "chair")

    short_term = _short_term_messages(state.chat_log, cfg.short_term_turns)
    transcript = "\n\n".join([m["content"] for m in short_term]) if short_term else ""

    system = build_system_prompt(prompts.system_common, chair, state.whiteboard)
    user_input = prompts.chair_summary.strip() + f"""\n\n【ラウンド番号】{state.round_idx}
【直近ログ（抜粋）】
{transcript}
"""
    messages = build_messages(system, [], user_input)
    out = client.chat(model=chair.config.model, messages=messages, num_ctx=cfg.num_ctx, timeout_sec=cfg.timeout_sec)

    data = safe_json_extract(out) or {}
    chair_summary = normalize_markdown_text(data.get("chair_summary") or out)
    new_wb = normalize_markdown_text((data.get("whiteboard_markdown") or "").strip())
    decision = (data.get("decision") or "continue").strip()
    end_reason = (data.get("end_reason") or "").strip()

    if not new_wb:
        new_wb = state.whiteboard
    # IMPORTANT: rebuild into a canonical whiteboard layout so that
    # accidental headings like '# 社長指示' never create duplicates.
    # Then lock the president section and normalize again.
    new_wb = normalize_whiteboard(new_wb)
    new_wb = lock_president_section(state.whiteboard, new_wb)
    new_wb = normalize_whiteboard(new_wb)
    state.whiteboard = new_wb
    state.whiteboard_history.append(WhiteboardSnapshot(round_idx=state.round_idx, content=new_wb, created_at=now_iso()))

    state.chat_log.append(ChatTurn(
        turn_id=f"t_{len(state.chat_log)+1:04d}",
        speaker_id=chair.config.agent_id,
        speaker_name=chair.config.name,
        speaker_title=chair.config.title,
        avatar_icon=chair.config.avatar_icon,
        content=chair_summary,
        created_at=now_iso(),
    ))

    if decision == "end" and cfg.chair_can_end_early:
        state.chair_end_reason = end_reason or "議長判断で終了します。"
        state.phase = "final_report"
    else:
        state.chair_end_reason = ""
        state.phase = "round_open"
    return state

def step_final_report(root: Path, client: OllamaClient, prompts: PromptPack, cfg: MeetingConfig, agents: List[AgentRuntime], state: RunState) -> RunState:
    chair = next(a for a in agents if a.config.role == "chair")
    system = build_system_prompt(prompts.system_common, chair, state.whiteboard)
    user_input = prompts.chair_final_report.strip() + "\n\n【社長指示】\n" + state.president_instruction.strip()
    messages = build_messages(system, [], user_input)
    out = client.chat(model=chair.config.model, messages=messages, num_ctx=cfg.num_ctx, timeout_sec=cfg.timeout_sec)

    data = safe_json_extract(out) or {}
    report = normalize_markdown_text(data.get("report") or out)

    state.chat_log.append(ChatTurn(
        turn_id=f"t_{len(state.chat_log)+1:04d}",
        speaker_id=chair.config.agent_id,
        speaker_name=chair.config.name,
        speaker_title=chair.config.title,
        avatar_icon=chair.config.avatar_icon,
        content=report,
        created_at=now_iso(),
    ))
    # Keep the meeting open for one more deterministic turn: retrospective.
    state.phase = "retrospective"
    return state


def step_retrospective(root: Path, client: OllamaClient, prompts: PromptPack, cfg: MeetingConfig, agents: List[AgentRuntime], state: RunState) -> RunState:
    """One final chair turn: 振り返り（反省）.

    This is intentionally deterministic (temperature=0 by default).
    """
    chair = next(a for a in agents if a.config.role == "chair")

    # Build a compact transcript summary (avoid stuffing the entire log into the model).
    last_turns = state.chat_log[-12:]
    transcript_summary_lines: list[str] = []
    for t in last_turns:
        who = f"{t.speaker_title} {t.speaker_name}".strip()
        body = (t.content or "").strip().replace("\n", " ")
        if len(body) > 220:
            body = body[:220] + "…"
        transcript_summary_lines.append(f"- {who}: {body}")
    transcript_summary = "\n".join(transcript_summary_lines)

    tpl = (prompts.chair_retrospective or "").strip()
    if tpl:
        user_input = apply_prompt_template(tpl, transcript_summary=transcript_summary, whiteboard_final=state.whiteboard, whiteboard=state.whiteboard, president_instruction=state.president_instruction)
    else:
        user_input = (
            "あなたは専務（議長）である。会議の最後に『振り返り（反省）』を箇条書きで述べる。\n"
            "3セクション（良かった点 / 改善点 / 次回の進め方）を各2〜4項目。\n\n"
            "【直近の会話（要約）】\n" + transcript_summary + "\n\n"
            "【ホワイトボード（final）】\n" + (state.whiteboard or "")
        )

    system = build_system_prompt(prompts.system_common, chair, state.whiteboard)
    messages = build_messages(system, [], user_input)
    out = client.chat(model=chair.config.model, messages=messages, num_ctx=cfg.num_ctx, timeout_sec=cfg.timeout_sec)
    data = safe_json_extract(out) or {}
    retro = normalize_markdown_text(data.get("retrospective") or out)

    state.chat_log.append(ChatTurn(
        turn_id=f"t_{len(state.chat_log)+1:04d}",
        speaker_id=chair.config.agent_id,
        speaker_name=chair.config.name,
        speaker_title=chair.config.title,
        avatar_icon=chair.config.avatar_icon,
        content=retro,
        created_at=now_iso(),
    ))

    state.phase = "done"
    state.meeting_running = False
    state.meeting_finished = True
    return state

def run_step(root: Path, client: OllamaClient, prompts: PromptPack, cfg: MeetingConfig, agents: List[AgentRuntime], state: RunState) -> RunState:
    # max rounds enforcement
    if state.phase == "round_open" and state.round_idx >= cfg.max_rounds:
        state.chair_end_reason = f"最大ラウンド（{cfg.max_rounds}）に到達したため終了します。"
        state.phase = "final_report"

    if state.phase == "init":
        return step_init_meeting(root, client, prompts, cfg, agents, state)
    if state.phase == "round_open":
        return step_round_open(root, client, prompts, cfg, agents, state)
    if state.phase == "members":
        return step_member_speak(root, client, prompts, cfg, agents, state)
    if state.phase == "chair_summary":
        return step_chair_summary(root, client, prompts, cfg, agents, state)
    if state.phase == "final_report":
        return step_final_report(root, client, prompts, cfg, agents, state)
    if state.phase == "retrospective":
        return step_retrospective(root, client, prompts, cfg, agents, state)
    return state
