from __future__ import annotations
from pydantic import BaseModel, Field
from typing import List, Optional, Literal, Dict

Role = Literal["chair", "member"]

class AgentConfig(BaseModel):
    agent_id: str
    name: str
    title: str
    personality: str = ""
    responsibilities: str = ""
    role: Role = "member"

    # Streamlit chat avatar.
    # Examples:
    # - Material icon: ":material/smart_toy:"
    # - Emoji: "🤖"
    avatar_icon: str = ":material/smart_toy:"

    model: str = ""
    persona_enabled: bool = True
    lifelog_enabled: bool = True

class MeetingConfig(BaseModel):
    ollama_base_url: str = "http://127.0.0.1:11434"
    max_rounds: int = 6
    chair_can_end_early: bool = True
    short_term_turns: int = 10
    num_ctx: int = 65536  # 64k default
    # Default ON (user can toggle off in UI)
    auto_advance: bool = True

    # HTTP timeout for Ollama /api/chat (seconds)
    timeout_sec: int = 600

class ChatTurn(BaseModel):
    turn_id: str
    speaker_id: str
    speaker_name: str
    speaker_title: str
    content: str
    created_at: str
    avatar_icon: str | None = None

class WhiteboardSnapshot(BaseModel):
    round_idx: int
    content: str
    created_at: str

class RunState(BaseModel):
    """In-memory meeting state.

    NOTE: This model is also serialized to runs/<run_id>/run_state.json (v1.7.1 contract).
    """

    run_id: Optional[str] = None

    president_instruction: str = ""
    meeting_running: bool = False
    meeting_finished: bool = False

    round_idx: int = 0
    phase: str = "idle"  # idle|init|round_open|members|chair_summary|final_report|retrospective|done
    member_index: int = 0

    # Latest whiteboard content (canonical markdown).
    whiteboard: str = ""
    # Whiteboard snapshots per round (0-based for init).
    whiteboard_history: List[WhiteboardSnapshot] = Field(default_factory=list)

    # Transcript (full).
    chat_log: List[ChatTurn] = Field(default_factory=list)

    # If the chair ended the meeting early, store the reason here (otherwise empty).
    chair_end_reason: str = ""


class PromptPack(BaseModel):
    system_common: str
    chair_init: str
    chair_summary: str
    chair_final_report: str
    lifelog_update: str
    chair_retrospective: str = ""

class AgentRuntime(BaseModel):
    config: AgentConfig
    persona_text: str = ""
    lifelog_text: str = ""
