from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

import streamlit as st

from app.models import AgentConfig, AgentRuntime, MeetingConfig, PromptPack, RunState, ChatTurn
from app.core.ollama_client import OllamaClient
from app.core.orchestrator import run_step
from app.core.lifelog import update_lifelog_for_agent
from app.core.utils import now_iso, normalize_markdown_text
from app.storage.files import (
    ensure_default_prompts,
    ensure_default_agents,
    load_prompts,
    load_agents,
    load_agent_texts,
    save_agent,
    save_run,
    list_runs,
    load_run,
    build_persona_from_config,
    load_lifelog,
    append_lifelog_entry,
    append_run_error,
)

# Project root (app/.. -> project root)
ROOT = Path(__file__).resolve().parents[2]


# -------------------------
# UI label helpers
# -------------------------

def _agent_label(cfg: AgentConfig) -> str:
    """Format a human-friendly label for an agent (used in UI)."""

    name = (cfg.name or cfg.agent_id).strip()
    title = (cfg.title or "").strip()
    if title:
        return f"{name}（{title}）"
    return name


def _agent_avatar(cfg: AgentConfig) -> str | None:
    """Return a Streamlit chat avatar for an agent.

    We use Material Icons style (e.g. ':material/smart_toy:') when present.
    """

    icon = (cfg.avatar_icon or "").strip()
    return icon or None


# -------------------------
# Session state helpers
# -------------------------

def _rerun() -> None:
    if hasattr(st, "rerun"):
        st.rerun()
    else:
        st.experimental_rerun()


def _init_session_state() -> None:
    if "meeting_cfg" not in st.session_state:
        st.session_state.meeting_cfg = MeetingConfig().model_dump()
    if "run_state" not in st.session_state:
        st.session_state.run_state = RunState().model_dump()
    if "agents_cfg" not in st.session_state:
        st.session_state.agents_cfg = []
    if "last_error" not in st.session_state:
        st.session_state.last_error = ""
    if "_saved_runs" not in st.session_state:
        st.session_state._saved_runs = set()  # run_id set
    if "clear_chat_ui" not in st.session_state:
        st.session_state.clear_chat_ui = False
    if "ui_epoch" not in st.session_state:
        st.session_state.ui_epoch = 0


def _load_or_init_files() -> Tuple[PromptPack, List[AgentConfig]]:
    ensure_default_prompts(ROOT)
    ensure_default_agents(ROOT)
    prompts = load_prompts(ROOT)
    agents = load_agents(ROOT)
    return prompts, agents


def _agent_runtimes(agents: List[AgentConfig]) -> List[AgentRuntime]:
    runtimes: List[AgentRuntime] = []
    for a in agents:
        persona, lifelog = load_agent_texts(ROOT, a.agent_id)
        if not persona.strip():
            persona = build_persona_from_config(a)
        runtimes.append(AgentRuntime(config=a, persona_text=persona, lifelog_text=lifelog))
    return runtimes


def _ensure_single_chair(agents: List[AgentConfig]) -> List[AgentConfig]:
    chairs = [a for a in agents if a.role == "chair"]
    if not chairs and agents:
        agents[0].role = "chair"
    if len(chairs) > 1:
        keep = chairs[0].agent_id
        for a in agents:
            if a.role == "chair" and a.agent_id != keep:
                a.role = "member"
    return agents


def _new_run_id() -> str:
    return "run_" + datetime.now().strftime("%Y%m%d_%H%M%S")


# -------------------------
# UI entry
# -------------------------

def render_app() -> None:
    _init_session_state()
    prompts, agents_from_files = _load_or_init_files()

    # Keep an editable copy in session state
    if not st.session_state.agents_cfg:
        st.session_state.agents_cfg = [a.model_dump() for a in agents_from_files]

    tabs = st.tabs(["会議", "設定", "履歴"])
    with tabs[0]:
        render_meeting_tab(prompts)
    with tabs[1]:
        render_settings_tab()
    with tabs[2]:
        render_history_tab()


# -------------------------
# Meeting tab
# -------------------------

def render_meeting_tab(prompts: PromptPack) -> None:
    rs = RunState.model_validate(st.session_state.run_state)
    cfg = MeetingConfig.model_validate(st.session_state.meeting_cfg)
    agents_cfg = [AgentConfig.model_validate(a) for a in st.session_state.agents_cfg]
    agent_by_id = {a.agent_id: a for a in agents_cfg}

    phase_label = {
        "idle": "待機",
        "init": "初期化（議案分解・ボード作成）",
        "round_open": "ラウンド開始（議長）",
        "members": "社員発言",
        "chair_summary": "議長まとめ（逸脱判定・ボード更新）",
        "final_report": "議長の最終報告",
        "retrospective": "振り返り（反省）",
        "done": "終了",
    }.get(rs.phase, rs.phase)

    # Compact status line
    st.markdown(
        f"**run_id:** `{rs.run_id or '-'} `　　**round:** {max(rs.round_idx, 0)}　　**phase:** {phase_label}"
    )

    # Sidebar: whiteboard (always visible) ---------------
    with st.sidebar:
        st.markdown("### ホワイトボード")
        rs_sidebar = RunState.model_validate(st.session_state.run_state)
        if rs_sidebar.whiteboard.strip():
            st.markdown(rs_sidebar.whiteboard)
        else:
            st.caption("（まだホワイトボードがありません）")
        # コピー用途はテキストエリアで提供（Markdownのみ表示）
    topA, topB = st.columns([3, 1])
    with topA:
        president_instruction = st.text_area(
            "社長指示（会議で解きたい指示）",
            value=rs.president_instruction or "",
            disabled=rs.meeting_running,
            placeholder="例：目的：Qiita記事『DGXでAI会社を作った』の導入を作る。読者に刺さる構成案を出して。",
        )
    with topB:
        st.toggle("自動進行", key="_auto_advance_ui", value=cfg.auto_advance)
        cfg.auto_advance = bool(st.session_state._auto_advance_ui)
        st.session_state.meeting_cfg = cfg.model_dump()

    if not rs.meeting_running:
        rs.president_instruction = president_instruction
        st.session_state.run_state = rs.model_dump()

    c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.6, 2.0])
    with c1:
        if st.button("会議開始", disabled=rs.meeting_running, use_container_width=True):
            if not president_instruction.strip():
                st.session_state.last_error = "社長指示が空です。入力してください。"
                _rerun()
            new_rs = RunState(
                run_id=_new_run_id(),
                president_instruction=president_instruction.strip(),
                meeting_running=True,
                meeting_finished=False,
                phase="init",
                round_idx=0,
                member_index=0,
                whiteboard="",
                whiteboard_history=[],
                chat_log=[],
                chair_end_reason="",
            )
            st.session_state.run_state = new_rs.model_dump()
            st.session_state.last_error = ""
            st.session_state.clear_chat_ui = True
            st.session_state.ui_epoch += 1
            _rerun()

    with c2:
        if st.button("会議リセット", use_container_width=True):
            st.session_state.run_state = RunState().model_dump()
            st.session_state.last_error = ""
            st.session_state.clear_chat_ui = True
            st.session_state.ui_epoch += 1
            _rerun()

    with c3:
        rs = RunState.model_validate(st.session_state.run_state)
        step_disabled = (not rs.meeting_running) or rs.meeting_finished or (rs.phase == "done")
        if st.button("次へ（1ステップ）", disabled=step_disabled, use_container_width=True):
            _run_one_step(prompts)
            _rerun()

    with c4:
        if rs.meeting_running and not rs.meeting_finished and rs.phase != "done":
            st.caption("『次へ』で1ステップ進みます（逐次表示）。自動進行ONで、1リラン毎に1ステップ進みます。")
        elif rs.phase == "done":
            st.success("会議は終了しました。履歴タブで run を確認できます。")

    # Main area: discussion log (no fixed height; page scroll)
    rs = RunState.model_validate(st.session_state.run_state)

    # Streamlitの差分描画では、前回より表示要素が減ると「古い要素が薄く残る」ことがあります。
    # そのため、チャット表示領域は「永続プレースホルダ」を使って明示的にクリアします。
    if 'chat_slot' not in st.session_state:
        st.session_state.chat_slot = st.empty()

    chat_slot = st.session_state.chat_slot
    if st.session_state.get('clear_chat_ui'):
        chat_slot.empty()
        st.session_state.clear_chat_ui = False

    with chat_slot.container(border=True):
        if not rs.chat_log:
            st.info('まだ会議ログはありません。左の「会議開始」→「次へ」で進行します。')
        else:
            for i, t in enumerate(rs.chat_log):
                avatar = t.avatar_icon or ':material/smart_toy:'
                if t.speaker_id == 'user':
                    avatar = ':material/person:'

                # Streamlit の chat_message は `name` が必須。
                # UIに表示するラベルとは分離し、安定したIDを渡す。
                msg_name = (t.speaker_id or f"speaker_{i}").strip() or f"speaker_{i}"

                # UIに表示する発言者名（個人・役職）
                if t.speaker_title and t.speaker_name:
                    label = f"{t.speaker_name}（{t.speaker_title}）"
                else:
                    label = (t.speaker_name or t.speaker_title or t.speaker_id or 'speaker')

                body = (t.content or '')
                # JSON由来で\n が混ざるケースと、HTML改行が混ざるケースを正規化
                body = body.replace('\\n', '\n').replace('<br>', '\n').replace('<br/>', '\n').replace('<br />', '\n')

                with st.chat_message(name=msg_name, avatar=avatar):
                    # `name` はUIに出ないため、明示的にヘッダを描画する
                    st.markdown(f"**{label}**")
                    st.markdown(body)

    # Auto-advance: one step per rerun (optional)
    rs = RunState.model_validate(st.session_state.run_state)
    cfg = MeetingConfig.model_validate(st.session_state.meeting_cfg)
    if cfg.auto_advance and rs.meeting_running and (not rs.meeting_finished) and (rs.phase != "done"):
        # Guard: stop auto-advance if an error occurs or state does not change.
        before = (rs.phase, rs.round_idx, rs.member_index, len(rs.chat_log))
        _run_one_step(prompts)
        rs_after = RunState.model_validate(st.session_state.run_state)
        after = (rs_after.phase, rs_after.round_idx, rs_after.member_index, len(rs_after.chat_log))
        if st.session_state.last_error:
            # Do not rerun immediately; let the error render on screen.
            cfg.auto_advance = False
            st.session_state.meeting_cfg = cfg.model_dump()
        elif after == before:
            cfg.auto_advance = False
            st.session_state.meeting_cfg = cfg.model_dump()
            st.session_state.last_error = (
                "自動進行を停止しました（状態が変化しません）。"
                " 手動で『次へ（1ステップ）』を押して進行できるか、設定（モデル/URL/timeout）を確認してください。"
            )
        else:
            _rerun()

    if st.session_state.last_error:
        st.error(st.session_state.last_error)


def _run_one_step(prompts: PromptPack) -> None:
    rs = RunState.model_validate(st.session_state.run_state)
    cfg = MeetingConfig.model_validate(st.session_state.meeting_cfg)

    agents_cfg = [AgentConfig.model_validate(a) for a in st.session_state.agents_cfg]

    agents_cfg = _ensure_single_chair(agents_cfg)

    # Validate model settings early
    missing = [a for a in agents_cfg if not a.model]
    if missing:
        msg = "モデル未設定の社員がいます：" + ", ".join([f"{a.title}（{a.name}）" for a in missing])
        st.session_state.last_error = msg
        return

    client = OllamaClient(cfg.ollama_base_url)
    runtimes = _agent_runtimes(agents_cfg)

    try:
        updated = run_step(ROOT, client, prompts, cfg, runtimes, rs)
        st.session_state.run_state = updated.model_dump()
        st.session_state.last_error = ""

        # Persist (save_run + lifelog update) once per run when finished
        if updated.phase == "done" and updated.run_id and (updated.run_id not in st.session_state._saved_runs):
            with st.status("保存と振り返りを実行中…", expanded=True) as status:
                def _progress(msg: str):
                    status.write(msg)

                _persist_run_and_lifelogs(prompts, cfg, runtimes, updated, progress_cb=_progress)
                status.update(state="complete")
            st.session_state._saved_runs.add(updated.run_id)
    except Exception as e:
        st.session_state.last_error = f"エラー: {type(e).__name__}: {e}"


def _persist_run_and_lifelogs(prompts: PromptPack, cfg: MeetingConfig, runtimes, rs: RunState, progress_cb=None) -> None:
    """Persist run record and update each agent lifelog.

    This runs after the meeting ends.

    Why careful handling?
    - Lifelog generation calls an LLM. Some models may stall and make Streamlit look "stuck".
    - Therefore, we do **best-effort** lifelog updates with per-agent isolation and timeouts (inside update_lifelog_for_agent).
    - The run record is always saved first.

    progress_cb: optional callback that receives status text (used with st.status)
    """

    def _p(msg: str):
        if progress_cb:
            progress_cb(msg)
        else:
            st.write(msg)

    # Idempotency
    if rs.run_id and (rs.run_id in st.session_state._saved_runs):
        _p("(skip) 既に保存済みです")
        return

    # 1) Save run record (critical)
    _p("会議ログを保存します…")
    try:
        run_id = save_run(
            ROOT,
            run_state=rs,
            meeting_config=cfg,
            agents_snapshot=[rt.config for rt in (runtimes.values() if hasattr(runtimes, "values") else list(runtimes or []))],
            app_meta={},
        )
    except Exception as e:
        st.session_state.last_error = f"保存に失敗しました: {type(e).__name__}: {e}"
        raise
    run_dir = ROOT / "runs" / run_id
    _p("会議ログ保存 完了")


    # 2) Update lifelogs (best-effort)
    client = OllamaClient(cfg.ollama_base_url)
    # NOTE: `runtimes` is an implementation detail of orchestrator.
    # - Older versions used a dict[str, AgentRuntime]
    # - Current orchestrator returns a list[AgentRuntime]
    # Be tolerant to both shapes to avoid runtime errors.
    rt_iter = runtimes.values() if hasattr(runtimes, "values") else list(runtimes or [])
    for a in rt_iter:
        agent_cfg = a.config
        if not agent_cfg.lifelog_enabled:
            _p(f"Life Log更新: {agent_cfg.title}（{agent_cfg.name}） (skip: disabled)")
            continue

        _p(f"Life Log更新: {agent_cfg.title}（{agent_cfg.name}）")
        try:
            existing = load_lifelog(ROOT, agent_cfg.agent_id)
            rid = (rs.run_id or "").strip()
            if rid and (f"| {rid}" in existing or f"\"run_id\": \"{rid}\"" in existing):
                _p(f"Life Log更新: {agent_cfg.title}（{agent_cfg.name}） (skip: already logged)")
                continue

            entry = update_lifelog_for_agent(
                agent=a,
                run_state=rs,
                lifelog_prompt_template=prompts.lifelog_update,
                client=client,
                num_ctx=cfg.num_ctx,
                timeout_sec=min(int(cfg.timeout_sec), 300),
            )
            append_lifelog_entry(root=ROOT, agent_id=agent_cfg.agent_id, entry_markdown=entry)
            _p(f"Life Log更新 完了: {agent_cfg.title}（{agent_cfg.name}）")
        except Exception as e:
            msg = f"Life Log更新 失敗: {agent_cfg.title}（{agent_cfg.name}）: {type(e).__name__}: {e}"
            _p("⚠️ " + msg)
            try:
                append_run_error(
                    run_dir,
                    level="error",
                    component="lifelog",
                    message=msg,
                    data={"agent_id": agent_cfg.agent_id},
                )
            except Exception:
                pass

    if rs.run_id:
        st.session_state._saved_runs.add(rs.run_id)


def render_settings_tab() -> None:

    cfg = MeetingConfig.model_validate(st.session_state.meeting_cfg)

    st.markdown("### 会議設定")
    col1, col2, col3 = st.columns(3)
    with col1:
        cfg.ollama_base_url = st.text_input("Ollama Base URL", value=cfg.ollama_base_url)
        cfg.max_rounds = st.number_input("最大ラウンド", min_value=1, max_value=50, value=int(cfg.max_rounds))
    with col2:
        cfg.short_term_turns = st.number_input("短期ログ保持（turns）", min_value=0, max_value=200, value=int(cfg.short_term_turns))
        cfg.chair_can_end_early = st.checkbox("議長が早期終了できる", value=bool(cfg.chair_can_end_early))
    with col3:
        cfg.num_ctx = st.selectbox(
            "num_ctx（最大コンテキスト）",
            options=[8192, 16384, 32768, 65536, 131072],
            index=[8192, 16384, 32768, 65536, 131072].index(int(cfg.num_ctx)) if int(cfg.num_ctx) in [8192, 16384, 32768, 65536, 131072] else 3,
            format_func=lambda x: f"{x//1024}k",
        )

        cfg.timeout_sec = st.number_input("Ollama API timeout (sec)", min_value=10, max_value=3600, value=int(cfg.timeout_sec))

    st.session_state.meeting_cfg = cfg.model_dump()

    st.divider()
    st.markdown("### AI社員")

    # st.chat_message(avatar=...) で使える Material Icons（プリセット）
    # - カスタム入力は廃止（要望対応）
    # - 文字列として ":material/<name>:" を保存し、st.chat_message(avatar=...) に渡す
    # - UI上の名称は「Material icon名（smart_toy等）」に統一し、役職固定に見えるラベルは使わない
    ICON_PRESET_NAMES = [
        "smart_toy",
        "psychology",
        "admin_panel_settings",
        "engineering",
        "analytics",
        "android",
        "groups",
        "manage_accounts",
        "support_agent",
        "bolt",
        "description",
        "fact_check",
    ]

    # Models list (best-effort)
    client = OllamaClient(cfg.ollama_base_url)
    models = client.list_models()
    if not models:
        st.warning("Ollamaモデル一覧が取得できませんでした（/api/tags）。Base URLやOllamaの起動状態を確認してください。")

    agents_cfg = [AgentConfig.model_validate(a) for a in st.session_state.agents_cfg]

    for idx, a in enumerate(agents_cfg):
        with st.expander(f"{a.title}（{a.name}）  |  id={a.agent_id}", expanded=False):
            c1, c2, c3 = st.columns([1.2, 1.2, 1.2])
            with c1:
                a.name = st.text_input("名前", value=a.name, key=f"name_{a.agent_id}")
                a.title = st.text_input("役職", value=a.title, key=f"title_{a.agent_id}")
                a.role = st.selectbox("ロール", options=["chair", "member"], index=0 if a.role == "chair" else 1, key=f"role_{a.agent_id}")
            with c2:
                a.persona_enabled = st.checkbox("Persona ON", value=a.persona_enabled, key=f"persona_on_{a.agent_id}")
                a.lifelog_enabled = st.checkbox("Life Log ON", value=a.lifelog_enabled, key=f"lifelog_on_{a.agent_id}")
                # Avatar icon (Material Icons preset only)
                # NOTE: Streamlitのselectbox内部にアイコン画像を直接描画するのは難しいため
                #       ドロップダウンは「アイコン名のみ」を表示し、選択後にプレビューを出す。
                current_name = "smart_toy"
                if isinstance(a.avatar_icon, str) and a.avatar_icon.startswith(":material/"):
                    current_name = a.avatar_icon[len(":material/"):-1]  # strip :material/ and trailing :

                _icon_options = list(ICON_PRESET_NAMES)
                if current_name not in _icon_options:
                    _icon_options = [current_name] + _icon_options

                preset_name = st.selectbox(
                    "アイコン（プリセット）",
                    options=_icon_options,
                    index=_icon_options.index(current_name),
                    key=f"avatar_preset_{a.agent_id}",
                )
                a.avatar_icon = f":material/{preset_name}:"
                st.markdown(f"選択中: {a.avatar_icon}")

                if models:
                    # allow blank selection
                    opts = [""] + models
                    cur = a.model or ""
                    sel = st.selectbox("モデル", options=opts, index=opts.index(cur) if cur in opts else 0, key=f"model_{a.agent_id}")
                    a.model = sel
                else:
                    a.model = st.text_input("モデル（手入力）", value=a.model, key=f"model_text_{a.agent_id}")
            with c3:
                a.personality = st.text_area("性格", value=a.personality, height=80, key=f"personality_{a.agent_id}")
                a.responsibilities = st.text_area("役割", value=a.responsibilities, height=80, key=f"resp_{a.agent_id}")

            # Persona / LifeLog texts
            persona_text, lifelog_text = load_agent_texts(ROOT, a.agent_id)
            if not persona_text.strip():
                persona_text = build_persona_from_config(a)

            persona_text = st.text_area("persona.md（編集可）", value=persona_text, height=180, key=f"persona_text_{a.agent_id}")
            lifelog_text = st.text_area("lifelog.md（編集可）", value=lifelog_text, height=180, key=f"lifelog_text_{a.agent_id}")

            if st.button("この社員を保存", key=f"save_agent_{a.agent_id}"):
                # Save immediately
                save_agent(ROOT, a, persona_text, lifelog_text)
                st.success("保存しました")

            # Update working copy in memory
            agents_cfg[idx] = a

    # Enforce single chair in working copy
    agents_cfg = _ensure_single_chair(agents_cfg)
    st.session_state.agents_cfg = [a.model_dump() for a in agents_cfg]


# -------------------------
# History tab
# -------------------------

def render_history_tab() -> None:
    runs = list_runs(ROOT)
    if not runs:
        st.info("まだ保存された run がありません。")
        return

    run_id = st.selectbox("run_id", options=runs)
    data = load_run(ROOT, run_id)

    st.markdown("### 社長指示")
    st.text_area(
        "president_instruction",
        value=data.get("president_instruction.txt", ""),
        height=120,
        disabled=True,
        key=f"hist_president_{run_id}",
        label_visibility="collapsed",
    )

    if data.get("chair_end_reason.txt"):
        st.markdown("### 議長終了理由")
        st.info(data["chair_end_reason.txt"].strip())

    st.markdown("### ホワイトボード履歴")
    wb_items = data.get("whiteboard_history", []) or []
    if not wb_items:
        st.info("ホワイトボード履歴はありません。")
    else:
        for name, content in wb_items:
            with st.expander(name):
                st.text_area(
                    "whiteboard_history",
                    value=content,
                    height=240,
                    disabled=True,
                    key=f"hist_wb_{run_id}_{name}",
                    label_visibility="collapsed",
                )

    st.markdown("### 議事録")
    if st.session_state.get("agents_cfg"):
        agents = [AgentConfig.model_validate(a) for a in st.session_state.agents_cfg]
    else:
        agents = load_agents(ROOT)
        st.session_state.agents_cfg = [a.model_dump() for a in agents]
    agent_map = {a.agent_id: a for a in agents}

    transcript = (data.get("transcript.jsonl", "") or "").strip().splitlines()
    if not transcript:
        st.info("議事録はありません。")
    for line in transcript:
        try:
            t = json.loads(line)
        except Exception:
            continue
        speaker_id = t.get("speaker_id", "")
        if speaker_id == "user":
            msg_name = "社長"
            avatar = None
        else:
            cfg_a = agent_map.get(speaker_id)
            msg_name = _agent_label(cfg_a) if cfg_a else (t.get("speaker_name") or speaker_id)
            avatar = _agent_avatar(cfg_a) if cfg_a else None

        with st.chat_message(msg_name, avatar=avatar):
            msg_content = normalize_markdown_text(str(t.get("content") or ""))
            st.markdown(msg_content)

    st.markdown("### エラーログ（errors.jsonl）")
    err_lines = (data.get("errors.jsonl", "") or "").strip().splitlines()
    if not err_lines:
        st.info("エラーログはありません。")
    else:
        for i, line in enumerate(err_lines, start=1):
            with st.expander(f"error #{i}"):
                st.code(line, language="json")

