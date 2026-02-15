from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List, Tuple, Optional

from app.models import AgentConfig, PromptPack, MeetingConfig, RunState, WhiteboardSnapshot


APP_VERSION = "1.7.1"
SCHEMA_VERSION = "1.7.1"
JST = timezone(timedelta(hours=9))


def _now_iso_jst() -> str:
    return datetime.now(JST).isoformat(timespec="seconds")


def create_run_id(now: datetime | None = None) -> str:
    """Create a run_id in the canonical format: run_YYYYMMDD_HHMMSS (JST)."""
    dt = now if now is not None else datetime.now(JST)
    # Ensure timezone-aware JST
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=JST)
    else:
        dt = dt.astimezone(JST)
    return "run_" + dt.strftime("%Y%m%d_%H%M%S")


# =============================================================================
# Prompts
# =============================================================================

def ensure_default_prompts(root: Path) -> None:
    pdir = root / "data" / "prompts"
    pdir.mkdir(parents=True, exist_ok=True)

    def write_if_missing(name: str, content: str) -> None:
        f = pdir / name
        if not f.exists():
            f.write_text(content, encoding="utf-8")

    write_if_missing(
        "system_common.md",
        """あなたはAI会社の社員である。
会議の主役はAI社員であり、社長指示を満たすために議論を進める。

共通ルール：
- 出力は日本語。
- 必要以上に冗長にしない。
- ホワイトボードを参照し、会議の目的から逸脱しないようにする。
- あなたが議長ではない場合、ホワイトボードを書き換えない（更新案も出さない）。

議長専務の追加ルール：
- 社員発言が社長指示・議案に対して逸脱していないか判定する（関連/一部逸脱/逸脱）。
- 逸脱内容は「決定事項」に入れない。
- 逸脱があれば「論点メモ」に注意を書く、または「次アクション」で方向修正を指示する。
- ラウンド末にホワイトボードを更新する。ただし「社長指示」セクションは絶対に変更しない。
""")

    write_if_missing(
        "chair_init.md",
        """あなたは専務（議長）である。
社長指示を読み、会議を開始するために議案（3〜7個）へ分解し、初期ホワイトボードを作成せよ。

出力は必ず以下のJSONのみ：
{
  "chair_opening": "（会議開始の短い一言）",
  "agenda": ["議案1", "議案2", "..."],
  "whiteboard_markdown": "（ホワイトボード全文。社長指示をそのまま転記し、必須セクションを含める）"
}
""")

    write_if_missing(
        "chair_summary.md",
        """あなたは専務（議長）である。
以下の情報をもとに、(1)社員発言の逸脱チェック、(2)議長まとめ、(3)ホワイトボード更新、(4)続行/終了の判断 を行え。

要件：
- 各社員発言を「関連/一部逸脱/逸脱」で判定し、逸脱があれば方向修正を明示する。
- 逸脱内容は「決定事項」に入れない。必要なら「論点メモ」や「次アクション」に反映する。
- ホワイトボード更新では「社長指示」セクションを絶対に変更しない（そのままコピペで残す）。
- 終了判断は、終了するなら "end"、続行なら "continue" とする（max_rounds判定は外部で行う）。

出力は必ず以下のJSONのみ：
{
  "relevance_checks": [
    {"agent_name":"...", "label":"関連|一部逸脱|逸脱", "note":"短い理由/方向修正（必要なら）"}
  ],
  "chair_summary": "（議長まとめ：結論/論点/方向修正を含め短く）",
  "whiteboard_markdown": "（更新後ホワイトボード全文）",
  "decision": "continue|end",
  "end_reason": "（decision=endのときのみ。1行）"
}
""")

    write_if_missing(
        "chair_final_report.md",
        """あなたは専務（議長）である。会議終了後、社長へ最終報告を行う。
ホワイトボードの決定事項と次アクションを要約し、社長指示に対して満足しそうかをあなた自身の言葉で評価せよ。

出力は必ず以下のJSONのみ：
{
  "report": "（社長への報告本文：結論/次アクション/未決・リスク/満足度評価を含める）"
}
""")

    write_if_missing(
        "chair_retrospective.md",
        """あなたは専務（議長）である。会議の最後に「振り返り（反省）」を1ターンで述べる。

制約:
- 日本語
- 箇条書き
- 3セクション（良かった点 / 改善点 / 次回の進め方）
- それぞれ2〜4項目

入力:
{transcript_summary}
{whiteboard_final}

出力は必ず以下のJSONのみ：
{
  "retrospective": "（箇条書きmarkdown。3セクション）"
}
""")

    # v1.7.1 contract: 3 Japanese lines + JSON.
    write_if_missing(
        "lifelog_update.md",
        """あなたはAI会社の社員である。今回の会議を踏まえ、あなた自身のLifeLog（長期記憶）を更新せよ。

必須出力フォーマット（固定）：日本語3行＋JSON

1行目：学び: ...
2行目：TODO: ...
3行目：懸念: ...
続けて JSON（推奨：コードブロック）

JSONフォーマット：
{
  "run_id": "run_YYYYMMDD_HHMMSS",
  "learn": ["..."],
  "todo": ["..."],
  "risk": ["..."],
  "tags": ["..."]
}

注意:
- 日本語で書く
- 3行は短く（各1行あたり最大80文字程度）
- learn/todo/risk は0〜3件の配列（無い場合は [] ）
- tags は任意（無い場合は [] ）
""")


def load_prompts(root: Path) -> PromptPack:
    pdir = root / "data" / "prompts"
    return PromptPack(
        system_common=(pdir / "system_common.md").read_text(encoding="utf-8"),
        chair_init=(pdir / "chair_init.md").read_text(encoding="utf-8"),
        chair_summary=(pdir / "chair_summary.md").read_text(encoding="utf-8"),
        chair_final_report=(pdir / "chair_final_report.md").read_text(encoding="utf-8"),
        lifelog_update=(pdir / "lifelog_update.md").read_text(encoding="utf-8"),
        chair_retrospective=(pdir / "chair_retrospective.md").read_text(encoding="utf-8") if (pdir / "chair_retrospective.md").exists() else "",
    )


# =============================================================================
# Agents
# =============================================================================

def build_persona_from_config(a: AgentConfig) -> str:
    return f"""名前：{a.name}
役職：{a.title}
性格：{a.personality}
役割：{a.responsibilities}
行動規範：
- 役職と役割に忠実に振る舞う
- 会議の目的に沿って短く具体に話す
"""


def ensure_default_agents(root: Path) -> None:
    inst = root / "data" / "agents" / "instances"
    inst.mkdir(parents=True, exist_ok=True)

    defaults = [
        AgentConfig(agent_id="agent_001", name="湯川", title="専務（議長）", personality="丁寧。論点を3つに畳む癖。焦りが滲むが必ず形にする。", responsibilities="会議の議長。議案分解、論点整理、意思決定、ホワイトボード更新、社長への報告。", role="chair", avatar_icon=":material/smart_toy:", model=""),
        AgentConfig(agent_id="agent_002", name="秋山", title="経営企画部長", personality="丁寧・短く。社長がすぐ判断できる形に整える。", responsibilities="論点整理、選択肢比較、KPI/リスク整理。", role="member", avatar_icon=":material/psychology:", model=""),
        AgentConfig(agent_id="agent_003", name="中野", title="総務部長", personality="現場目線で実務・運用・規程に強い。", responsibilities="運用面・実行計画・体制/ルール/リスクの確認。", role="member", avatar_icon=":material/admin_panel_settings:", model=""),
        AgentConfig(agent_id="agent_004", name="平田", title="平社員", personality="素直。現場の感覚で疑問を突く。", responsibilities="具体例、懸念点、実装/運用の現実性を指摘。", role="member", avatar_icon=":material/lightbulb:", model=""),
    ]

    for a in defaults:
        adir = inst / a.agent_id
        adir.mkdir(parents=True, exist_ok=True)
        j = adir / "agent.json"
        if not j.exists():
            j.write_text(json.dumps(a.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        p = adir / "persona.md"
        if not p.exists():
            p.write_text(build_persona_from_config(a), encoding="utf-8")
        l = adir / "lifelog.md"
        if not l.exists():
            l.write_text("（Life Log：まだ記録はありません）\n", encoding="utf-8")


def load_agents(root: Path) -> List[AgentConfig]:
    inst = root / "data" / "agents" / "instances"
    agents: List[AgentConfig] = []
    for adir in sorted(inst.glob("agent_*")):
        j = adir / "agent.json"
        if not j.exists():
            continue
        agents.append(AgentConfig.model_validate_json(j.read_text(encoding="utf-8")))

    # Normalize chair: exactly one chair.
    chairs = [a for a in agents if a.role == "chair"]
    if not chairs and agents:
        agents[0].role = "chair"
    if len(chairs) > 1:
        first = chairs[0].agent_id
        for a in agents:
            if a.role == "chair" and a.agent_id != first:
                a.role = "member"
    return agents


def load_agent_texts(root: Path, agent_id: str) -> tuple[str, str]:
    inst = root / "data" / "agents" / "instances" / agent_id
    persona = (inst / "persona.md").read_text(encoding="utf-8") if (inst / "persona.md").exists() else ""
    lifelog = (inst / "lifelog.md").read_text(encoding="utf-8") if (inst / "lifelog.md").exists() else ""
    return persona, lifelog


def save_agent(root: Path, agent: AgentConfig, persona_text: str, lifelog_text: str) -> None:
    inst = root / "data" / "agents" / "instances" / agent.agent_id
    inst.mkdir(parents=True, exist_ok=True)
    (inst / "agent.json").write_text(json.dumps(agent.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    (inst / "persona.md").write_text(persona_text or "", encoding="utf-8")
    (inst / "lifelog.md").write_text(lifelog_text or "", encoding="utf-8")


# =============================================================================
# Life Log I/O (stable API)
# =============================================================================

def load_lifelog(root: Path, agent_id: str) -> str:
    inst = root / "data" / "agents" / "instances" / agent_id
    path = inst / "lifelog.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def append_lifelog_entry(*, root: Path, agent_id: str, entry_markdown: str) -> None:
    inst = root / "data" / "agents" / "instances" / agent_id
    inst.mkdir(parents=True, exist_ok=True)
    path = inst / "lifelog.md"
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    text = (before.rstrip() + "\n\n" + (entry_markdown or "").strip() + "\n").lstrip()
    path.write_text(text, encoding="utf-8")


# =============================================================================
# Run storage (v1.7.1 contract)
# =============================================================================

def save_run(
    root: Path,
    *,
    run_state: RunState,
    meeting_config: MeetingConfig,
    agents_snapshot: List[AgentConfig],
    app_meta: Optional[dict] = None,
) -> str:
    """Persist a run to runs/<run_id>/... according to the v1.7.1 contract.

    Returns the `run_id`.
    """
    run_id = (run_state.run_id or "").strip()
    if not run_id:
        raise ValueError("run_state.run_id is required")

    rdir = root / "runs" / run_id
    rdir.mkdir(parents=True, exist_ok=True)

    # meta.json (preserve created_at if already present)
    meta_path = rdir / "meta.json"
    created_at = _now_iso_jst()
    if meta_path.exists():
        try:
            prev = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(prev, dict) and prev.get("created_at"):
                created_at = str(prev.get("created_at"))
        except Exception:
            pass

    meta = {
        "schema_version": SCHEMA_VERSION,
        "app_version": APP_VERSION,
        "run_id": run_id,
        "created_at": created_at,
    }
    if app_meta:
        meta.update(app_meta)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    # meeting_config.json / run_state.json
    (rdir / "meeting_config.json").write_text(
        json.dumps(meeting_config.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (rdir / "run_state.json").write_text(
        json.dumps(run_state.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # president_instruction.txt / chair_end_reason.txt
    (rdir / "president_instruction.txt").write_text(run_state.president_instruction or "", encoding="utf-8")
    (rdir / "chair_end_reason.txt").write_text(run_state.chair_end_reason or "", encoding="utf-8")

    # transcript.jsonl
    t_lines: list[str] = []
    for t in run_state.chat_log or []:
        t_lines.append(json.dumps(t.model_dump(), ensure_ascii=False))
    (rdir / "transcript.jsonl").write_text("\n".join(t_lines) + ("\n" if t_lines else ""), encoding="utf-8")

    # agents snapshot
    adir = rdir / "agents"
    adir.mkdir(exist_ok=True)
    for a in agents_snapshot or []:
        (adir / f"{a.agent_id}.json").write_text(json.dumps(a.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")

    # whiteboard history
    wdir = rdir / "whiteboard_history"
    wdir.mkdir(exist_ok=True)
    history = list(run_state.whiteboard_history or [])
    if not history and (run_state.whiteboard or "").strip():
        # Ensure we always have an init snapshot as 000.md
        history = [WhiteboardSnapshot(round_idx=0, content=run_state.whiteboard, created_at=_now_iso_jst())]
    for snap in history:
        fname = f"{int(snap.round_idx):03d}.md"
        (wdir / fname).write_text(snap.content or "", encoding="utf-8")

    # errors.jsonl (always exists)
    err = rdir / "errors.jsonl"
    if not err.exists():
        err.write_text("", encoding="utf-8")

    return run_id


def append_run_error(
    run_dir: Path,
    *,
    level: str,
    component: str,
    message: str,
    data: Optional[dict] = None,
) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "errors.jsonl"
    event = {
        "ts": _now_iso_jst(),
        "level": level,
        "component": component,
        "message": message,
    }
    if data is not None:
        event["data"] = data
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def list_runs(root: Path) -> List[str]:
    rroot = root / "runs"
    if not rroot.exists():
        return []
    run_ids = [p.name for p in rroot.glob("run_*") if p.is_dir()]
    return sorted(run_ids, reverse=True)


def load_run(root: Path, run_id: str) -> dict:
    """Load a run for UI display (v1.7.1)."""
    rdir = root / "runs" / run_id
    out: dict = {"run_id": run_id}

    def _read_text(name: str) -> str:
        p = rdir / name
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def _read_json(name: str) -> dict:
        p = rdir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    out["meta.json"] = _read_json("meta.json")
    out["meeting_config.json"] = _read_json("meeting_config.json")
    out["run_state.json"] = _read_json("run_state.json")
    out["president_instruction.txt"] = _read_text("president_instruction.txt")
    out["chair_end_reason.txt"] = _read_text("chair_end_reason.txt")
    out["transcript.jsonl"] = _read_text("transcript.jsonl")

    # whiteboard history
    wdir = rdir / "whiteboard_history"
    if wdir.exists():
        items: list[tuple[str, str]] = []
        for p in sorted(wdir.glob("*.md")):
            items.append((p.name, p.read_text(encoding="utf-8")))
        out["whiteboard_history"] = items
    else:
        out["whiteboard_history"] = []

    # errors
    errp = rdir / "errors.jsonl"
    out["errors.jsonl"] = _read_text("errors.jsonl") if errp.exists() else ""

    return out


# =============================================================================
# Contract-facing wrappers (design doc names)
# =============================================================================


def get_run_dir(root: Path, run_id: str) -> Path:
    return root / "runs" / run_id


@dataclass
class RunReadResult:
    run_id: str
    meta: dict
    meeting_config: dict
    run_state: dict


def read_run(root: Path, run_id: str) -> RunReadResult:
    data = load_run(root, run_id)
    return RunReadResult(
        run_id=run_id,
        meta=data.get("meta.json", {}) or {},
        meeting_config=data.get("meeting_config.json", {}) or {},
        run_state=data.get("run_state.json", {}) or {},
    )


def load_agent(root: Path, agent_id: str) -> AgentConfig:
    agents = load_agents(root)
    for a in agents:
        if a.agent_id == agent_id:
            return a
    raise FileNotFoundError(f"agent not found: {agent_id}")


def load_persona(root: Path, agent_id: str) -> str:
    inst = root / "data" / "agents" / "instances" / agent_id
    p = inst / "persona.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def save_agent_instance(root: Path, agent: AgentConfig, persona_text: str, lifelog_text: str) -> None:
    save_agent(root, agent, persona_text, lifelog_text)


def append_lifelog(root: Path, agent_id: str, entry_markdown: str) -> None:
    append_lifelog_entry(root=root, agent_id=agent_id, entry_markdown=entry_markdown)
