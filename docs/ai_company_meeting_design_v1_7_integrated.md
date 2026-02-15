# AI会社 会議システム 設計書 v1.7.1（統合・詳細版 / v1.6更新）
（Streamlit + Ollama / ラウンド制 / ホワイトボード常時表示 / 逸脱判定 + 最終報告 + 振り返り / Mode-A + Mode-B / LifeLog成長）

> **この設計書は「実装の契約」です。**
>
> - **フォルダ構成・ファイル名・JSONキー・Pydantic属性名**は、この設計書の記載どおりに一致していなければならない。
> - 仕様と実装がズレる変更は **設計書更新が先**。
> - ここに書いた **型／不変条件／関数I/F** を破る変更は禁止。

---

## 0. 更新概要（v1.6 → v1.7.1）

v1.7 は「エラーの温床になっていた揺れ」を**契約として排除**する。

- **保存仕様の揺れを禁止**
  - 旧：`save_run(root, run_id, payload)` の payload が「直下 or run_state内」など揺れて壊れる
  - 新：`save_run(root, run_state=..., meeting_config=..., agents_snapshot=..., app_meta=...)` の **引数で明確化**
- **ホワイトボード init/final を廃止**
  - 正：`runs/<run_id>/whiteboard_history/000.md ...` のみ
  - UI履歴も `whiteboard_history` のみ表示（init/final欄は存在しない）
- **LifeLog 更新を設計書準拠（A案）に固定**
  - 会議終了後に、LifeLog ON の社員が **必ず追記**する
  - 出力形式は **日本語3行＋JSON**（固定）
  - 追記先は `data/agents/instances/<agent_id>/lifelog.md`（固定）
  - 同一 run_id は二重追記しない

---

## 1. ゴール

1. 社長（ユーザー）の指示を起点に、AI社員がラウンド制で議論し、議長（専務）が収束させる。
2. ホワイトボード（共有外部記憶）を常時表示し、議論の逸脱を抑えつつ決定事項を集約する。
3. AI社員の個人化（役職/性格/責務/モデル/アイコン/Persona/LifeLog ON-OFF）をUIで管理できる。
4. run単位で **議事録・ホワイトボード履歴・社員スナップショット・設定スナップショット** を保存し、履歴画面で再閲覧できる。
5. 会議後に LifeLog を更新し、次回以降の会議で長期記憶として参照できる。

---

## 2. 非ゴール（現時点でやらない）

- ベクトルDB/RAG（将来拡張）
- 真の並列マルチLLM実行による高速化（将来拡張）
- LifeLog の高度な圧縮・要約（現時点では “確実に追記される” が最優先）
- アカウント/認証/マルチユーザー対応

---

## 3. 用語定義

- **社長指示**：ユーザー入力。ホワイトボード上で固定（不変）。
- **議長（専務）**：社長の窓口。議論のまとめ役。ホワイトボード更新の唯一の主体。
- **AI社員**：会議参加者。モデル/性格/役割などを持つ。
- **Persona**：社員固有の persona テキスト（ON/OFF）。system prompt に挿入。
- **LifeLog**：社員固有の長期ログ（ON/OFF）。会議後に追記され、次回以降に参照可能。
- **短期ログ（short-term）**：直近 N 件の chat_log。各LLM呼び出しのmessagesに含める。
- **ホワイトボード**：会議の共有外部記憶。決定事項の集約先。Markdownで保持。
- **whiteboard_history**：ホワイトボードのスナップショット列（初期=000を含む）。
- **FSM（phase）**：会議状態機械。Mode-Aが進行する。

---

## 4. 大原則（設計契約）

### 4.1 エンコーディング
- **全ファイルは UTF-8**
- 改行はLF（OS差を吸収するが、保存時はLF推奨）

### 4.2 ファイル名・フォルダ名（重要）
- **ファイル名・フォルダ名は ASCII のみ**
- 日本語の表示名（例：湯川）は **ファイル内容（JSON/MD）にのみ**持たせる
- 文字化けしたファイル名は、運用で **ASCIIにリネーム**して排除する

### 4.3 保存場所の単一化
- run成果物は **必ず `<project_root>/runs/`** 配下に保存
- 新規書き込みは runs/ のみに限定（旧仕様との互換性は不要）

### 4.4 データモデル整合
- UI／永続化／コア処理が参照するキーは **Pydanticモデルの属性名と一致**していなければならない
- 参照名の揺れ（例：`display_name` vs `name`）は禁止

### 4.5 再現性（Mode-A優先）
- 進行の正本は Mode-A（orchestrator）であり、Mode-B（UI）は表示・操作に徹する
- run保存は “結果の再現” を目的に、設定・エージェント・ログをスナップショットとして残す

---

## 5. 全体アーキテクチャ（Mode-A / Mode-B）

### 5.1 Mode-A（会議進行の正本）
- `orchestrator.run_step(state, configs, ...) -> new_state`
- FSMに従い、1ステップずつ確定的に state を更新する
- 更新対象：`chat_log`, `whiteboard`, `whiteboard_history`, `round_idx`, `phase`, `member_index`, `meeting_finished` など

### 5.2 Mode-B（UI）
- Streamlitで state を表示し、ボタン操作で `run_step()` を呼ぶ
- Auto-advance（一定間隔でrun_stepを回す）も提供するが、最終的な state は Mode-A が決める
- UIは「履歴（runs/）の閲覧」を提供する

---

## 6. リポジトリのフォルダ構成（トップレベル契約）

```
<project_root>/
  app.py
  README.md
  requirements.txt

  app/
    __init__.py
    models.py                 # Pydanticモデル（契約の中心）
    core/
      __init__.py
      orchestrator.py         # FSM進行（Mode-A）
      prompt_builder.py       # system/user messages 組立
      whiteboard.py           # whiteboard生成・ロック
      ollama_client.py        # Ollama I/F
      lifelog.py              # LifeLog更新（A案準拠で必ず追記）
      utils.py
    storage/
      __init__.py
      files.py                # 読み書き（runs/ と data/）
    ui/
      __init__.py
      pages.py                # Streamlit UI（会議/設定/履歴）

  data/
    prompts/
      system_common.md
      chair_init.md
      chair_summary.md
      chair_final_report.md
      chair_retrospective.md
      lifelog_update.md       # LifeLog更新プロンプト（唯一の正）
    agents/
      instances/
        agent_001/
          agent.json          # AgentConfig
          persona.md          # persona（任意）
          lifelog.md          # 長期記憶（追記式）
        agent_002/
          ...
        agent_003/
          ...
        agent_004/
          ...

  runs/
    run_YYYYMMDD_HHMMSS/
      meta.json
      president_instruction.txt
      meeting_config.json
      run_state.json
      agents/
        agent_001.json
        agent_002.json
        agent_003.json
        agent_004.json
      transcript.jsonl
      whiteboard_history/
        000.md
        001.md
        002.md
        ...
      chair_end_reason.txt
      errors.jsonl
```

> **重要：v1.7では `（廃止）` と `（廃止）` は新規作成しない。**  
> 初期は `whiteboard_history/000.md`、最終は `whiteboard_history/<last>.md` が相当。

---

## 7. ID規約（ASCII固定）

### 7.1 run_id
- 形式：`run_YYYYMMDD_HHMMSS`
- 例：`run_20260215_103012`

### 7.2 agent_id
- 形式：`agent_001`（ゼロ埋め3桁）
- 例：`agent_001`

---

## 8. データモデル（Pydantic契約）

> **この属性名が唯一の真実。**  
> UI表示・保存JSONキー・コード参照名は、必ず一致させる。

### 8.1 AgentConfig（社員設定）
- `agent_id: str`
- `name: str`（表示名）
- `title: str`（役職）
- `personality: str`
- `responsibilities: str`
- `role: Literal["chair","member"]`
- `avatar_icon: str`
- `model: str`
- `persona_enabled: bool`
- `lifelog_enabled: bool`

**例：agent.json**
```json
{
  "agent_id": "agent_001",
  "name": "湯川",
  "title": "専務（議長）",
  "personality": "丁寧、焦りが滲むが必ず形にする。",
  "responsibilities": "社長指示の分解、議論の収束、報告。",
  "role": "chair",
  "avatar_icon": "🧑‍💼",
  "model": "llama3.1:8b",
  "persona_enabled": true,
  "lifelog_enabled": true
}
```

### 8.2 MeetingConfig（会議設定）
- `ollama_base_url: str`
- `max_rounds: int`
- `chair_can_end_early: bool`
- `short_term_turns: int`
- `num_ctx: int`
- `auto_advance: bool`

**例：meeting_config.json**
```json
{
  "ollama_base_url": "http://127.0.0.1:11434",
  "max_rounds": 6,
  "chair_can_end_early": true,
  "short_term_turns": 12,
  "num_ctx": 8192,
  "auto_advance": false
}
```

### 8.3 ChatTurn（発言ログ）
- `turn_id: str`
- `speaker_id: str`
- `speaker_name: str`
- `speaker_title: str`
- `content: str`
- `created_at: str`（ISO8601推奨）
- `avatar_icon: Optional[str]`

### 8.4 WhiteboardSnapshot
- `round_idx: int`
- `content: str`
- `created_at: str`

### 8.5 RunState（進行状態）
- `run_id: Optional[str]`
- `president_instruction: str`
- `meeting_running: bool`
- `meeting_finished: bool`
- `round_idx: int`
- `phase: str`
- `member_index: int`
- `whiteboard: str`
- `whiteboard_init: str`（保持してもよいが、v1.7の保存/表示の正本ではない）
- `whiteboard_history: list[WhiteboardSnapshot]`
- `chat_log: list[ChatTurn]`
- `chair_end_reason: str`（推奨：空文字でも保持）

---

## 9. FSM（phase）契約

`idle | init | round_open | members | chair_summary | final_report | retrospective | done`

- `idle`：未開始
- `init`：run開始、議長が初期whiteboardを確定（history/000）
- `round_open`：round開始準備
- `members`：メンバーが順に発言（member_indexで進行）
- `chair_summary`：議長まとめ（逸脱判定＋方向修正＋whiteboard更新）
- `final_report`：議長が社長向け最終報告
- `retrospective`：議長の振り返り（会議運営の反省）
- `done`：終了（永続化＋LifeLog更新）

---

## 10. 会議プロトコル（進行仕様）

### 10.1 役割
- **議長（chair）**：進行、分解、逸脱判定、ホワイトボード更新、終了判断、最終報告、振り返り
- **メンバー**：担当領域の意見・提案。ホワイトボードを直接更新しない

### 10.2 会議開始（init）
1. run_id 発行（`run_YYYYMMDD_HHMMSS`）
2. state 初期化（chat_log/whiteboard_historyなど）
3. 議長が社長指示を 3〜7 議案に分解
4. 初期whiteboardを確定し `whiteboard_history` に追加（`round_idx=0` として扱う）
5. `phase=round_open` へ

### 10.3 1ラウンド（round_idx >= 1）
1. `round_open`：ラウンド開始の短い宣言（議長 or システム）
2. `members`：社員が順番に発言（member_indexを進める）
3. `chair_summary`（必須）：議長が以下を出力
   - 逸脱判定（OK/NG/MIX）
   - 方向修正（次ラウンドで何を深掘るか）
   - ホワイトボード更新（決定事項・次アクション）
   - 続行/終了判断（early end 可）

### 10.4 終了処理
1. `final_report`：議長→社長の最終報告（chat_logに1ターン）
2. `retrospective`：議長の振り返り（chat_logに1ターン）
3. `done`：永続化 → LifeLog更新 → meeting_finished=True

---

## 11. ホワイトボード仕様（Markdown）

### 11.1 セクション（必須）
- `## 社長指示（固定）`
- `## 議案（更新可）`
- `## 論点メモ`
- `## 決定事項`
- `## 未決・リスク`
- `## 次アクション（担当/期限）`

### 11.2 更新規約（不変）
- 社長指示セクションは **不変**（lock）
- 更新は **chair_summary のみ**が行う
- 逸脱内容は「決定事項」に入れない
- 「次アクション」は可能なら担当（役職名でも可）と期限（未定なら“未定”）を付ける

---

## 12. Promptファイル契約（data/prompts）

すべて UTF-8、ASCIIファイル名固定。

### 12.1 system_common.md（共通ルール）
- 出力を過度に長文化しない
- 指示にない創作や脱線は禁止
- ホワイトボードを尊重し、矛盾を避ける

### 12.2 chair_init.md（議長：初期分解）
- 入力：社長指示
- 出力：初期whiteboard（議案を含む）

### 12.3 chair_summary.md（議長：まとめ）
- 入力：直近ラウンドの発言、現在whiteboard
- 出力：まとめテキスト＋更新済みwhiteboard（またはwhiteboard差分を適用する指示）

### 12.4 chair_final_report.md（議長：最終報告）
- 入力：最終whiteboard、要点ログ
- 出力：社長向けの短い報告（決定事項、次アクション、保留）

### 12.5 chair_retrospective.md（議長：振り返り）
- 入力：会議全体の流れ
- 出力：改善点・次回の運用改善（短く）

### 12.6 lifelog_update.md（A案の核：LifeLog更新）
**出力形式（固定）：日本語3行＋JSON**

1行目：`学び: ...`  
2行目：`TODO: ...`  
3行目：`懸念: ...`  
続けて JSON（推奨：コードブロック）

```json
{
  "run_id": "run_YYYYMMDD_HHMMSS",
  "learn": ["..."],
  "todo": ["..."],
  "risk": ["..."],
  "tags": ["..."]
}
```

---

## 13. LifeLog仕様（A案：設計書準拠）

### 13.1 保存場所（固定）
`<project_root>/data/agents/instances/<agent_id>/lifelog.md`

### 13.2 追記タイミング（固定）
- runが `done` に遷移し、**run保存が完了した後**
- LifeLog ON の社員について **必ず追記**する

### 13.3 LifeLog更新に渡す情報（最低限）
- 社長指示（president_instruction）
- 当該runの transcript（可能なら全、最低でも当該社員の発言＋議長まとめ）
- 最終whiteboard（whiteboard_historyの最後 or RunState.whiteboard）
- run_id / 実行日時

### 13.4 lifelog.md への追記フォーマット（固定）

```
## 2026-02-15 10:30 | run_20260215_103012

学び: ...
TODO: ...
懸念: ...

```json
{ ... }
```
```

- 末尾追記のみ（既存内容は削除しない）
- 追記の前後に改行を入れる
- 同一run_idが既に存在する場合は **二重追記しない**

---

## 14. run保存仕様（runs/）

### 14.1 meta.json（必須）
例：
```json
{
  "schema_version": "1.7",
  "run_id": "run_20260215_103012",
  "created_at": "2026-02-15T10:30:12+09:00",
  "app_version": "1.7.0",
  "notes": ""
}
```

### 14.2 meeting_config.json（必須）
- `MeetingConfig.model_dump()` をそのまま保存

### 14.3 run_state.json（必須）
- `RunState.model_dump()` を保存（state復元のため）

### 14.4 agents/*.json（必須）
- run開始時点の `AgentConfig` スナップショット

### 14.5 transcript.jsonl（必須）
- 1行 = ChatTurn JSON（`ChatTurn.model_dump()`）
- UI再表示はこのファイルを優先して行う

### 14.6 whiteboard_history/*.md（必須）
- `000.md`：初期whiteboard（chair init後）
- `001.md`以降：更新のたびに追加
- ファイル名は 3桁ゼロ埋め（`000.md`, `001.md`, ...）

### 14.7 errors.jsonl（推奨）
- 1行 = JSON（例外種別、メッセージ、どの処理で起きたか）
- LifeLog追記失敗は必ずここに残す

---

## 15. 永続化API（app/storage/files.py 公開契約）

### 15.1 読み書き（data/）
- `load_prompts(root) -> PromptPack`
- `ensure_default_prompts(root) -> None`
- `load_agents(root) -> list[AgentConfig]`
- `load_agent(root, agent_id) -> AgentConfig`
- `load_persona(root, agent_id) -> str`
- `load_lifelog(root, agent_id) -> str`
- `save_agent_instance(root, agent: AgentConfig, persona_text: str, lifelog_text: str) -> None`
- `append_lifelog(root, agent_id: str, entry_text: str) -> None`

### 15.2 run保存（runs/）
- `create_run_id(now=None) -> str`
- `save_run(root, run_state: RunState, meeting_config: MeetingConfig, agents_snapshot: list[AgentConfig], app_meta: dict | None = None) -> str`
  - 戻り値：`run_id`
- `list_runs(root) -> list[str]`
- `read_run(root, run_id) -> RunReadResult`
  - RunReadResult には最低限：meta, meeting_config, agents, transcript, whiteboard_history, run_state を含める

> **禁止事項**：payload dict による曖昧な保存I/F（v1.6系のバグ温床）

---

## 16. LifeLog更新API（app/core/lifelog.py 公開契約）

- `update_lifelog_for_agent(agent: AgentRuntime, run_state: RunState, lifelog_prompt_template: str, client: OllamaClient, num_ctx: int) -> str`
  - 成功：`None`
  - 失敗：短いエラー文字列（UIに表示できる）

**参照名の契約**
- AgentConfig：`agent.name`, `agent.title`, `agent.model` を使用（display_name等は禁止）
- ChatTurn：`turn.content` を使用（text等は禁止）
- num_ctx：`meeting_config.num_ctx`

---

## 17. UI仕様（app/ui/pages.py）

### 17.1 タブ
- `会議` / `設定` / `履歴`

### 17.2 会議タブ
- 社長指示入力：会議開始後は編集不可
- 進行表示：run_id / phase / round_idx / member_index
- 表示：
  - 右：chat_log（逐次）
  - 左：whiteboard（Markdownで常時）
- 操作：
  - 次へ（1ステップ）
  - 自動進行（auto_advance）
  - リセット（state初期化）
  - 緊急停止（stop_requested）

### 17.3 設定タブ
- MeetingConfig編集（max_rounds等）
- AI社員編集（名前/役職/性格/責務/モデル/アイコン、Persona/LifeLog ON-OFF）

### 17.4 履歴タブ（重要）
- run選択 → 以下を表示：
  - president_instruction
  - transcript
  - whiteboard_history（一覧）
  - agents snapshot / meeting_config
- **whiteboard_init / whiteboard_final は表示しない（v1.7では不要）**

---

## 18. 例外・失敗時の方針（契約）

- run保存は最優先（会議結果消失が最悪）
- LifeLog更新はベストエフォートだが、
  - 失敗しても **errors.jsonl** に残す
  - UIに「どのagentが失敗したか」を表示
- 例外を握りつぶす場合でも、握りつぶす前にログ化（errors.jsonl）

---

## 19. 受入条件（(1)〜(3)に対応）

### 19.1 LifeLog追記
- 会議完了（done）後、LifeLog ON の各社員の `lifelog.md` に
  - `## ... | <run_id>` の見出しが追記される
  - `学び/TODO/懸念` が3行で入る
  - JSONが付与される
- 失敗した場合は errors.jsonl に残り、UIに誰が失敗かが出る

### 19.2 whiteboard_history統一
- `runs/<run_id>/whiteboard_history/000.md` 以降に内容が入る
- UI履歴は whiteboard_history のみを表示し、init/final欄は存在しない

### 19.3 save_runの揺れ排除
- 保存I/F が payload dict に依存しない
- `meeting_config.json` / `run_state.json` / `transcript.jsonl` / `agents/*.json` が揃う

---
