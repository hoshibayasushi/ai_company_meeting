# AI会社 会議システム 設計書 v1.6（統合・詳細版 / v1.5補完）
（Streamlit + Ollama / 逐次表示 / ホワイトボード常時表示 / 逸脱判定 + 最終報告 + 振り返り / Mode-A + Mode-B）

> **この設計書は「実装の契約」です。**
> - **データモデルの属性名**と**UIが参照する属性名**が一致しない変更は禁止。
> - ここに書いた「型」「関数シグネチャ」「不変条件」を破る変更は、設計書更新が先。

---

## 0. ゴール

1. **AI社員が主役の会議**を、社長（ユーザー）が指示→AI社員が議論→議長が収束、という形で運用できる。
2. **ホワイトボード（共有外部記憶）を常時表示**し、会議の収束点として機能させる。
3. **AI社員の個人化**（役職/性格/モデル/アイコン/Persona/LifeLog ON-OFF）をUIで管理できる。
4. run単位で **ログ + ホワイトボード（init/history/final）を確実に保存**し、履歴から再閲覧できる。
5. 議長まとめで **逸脱判定 → 方向修正 → ホワイトボード更新** を必ず実施し、終了後に **最終報告** と **振り返り（反省）** を出す。

---

## 1. 用語定義（抜け防止：v1.5より復元）

- **社長指示**：ユーザー入力。ホワイトボード上で不変（固定）。
- **議案（アジェンダ）**：議長（専務）が社長指示を分解した論点集合。更新可。
- **ホワイトボード**：会議の共有外部記憶（外部メモリ）。決定事項の集約先。
- **AI社員**：会議参加エージェント。名前/役職/性格/役割/モデル/アイコン等を設定可能。
- **Persona**：社員固有の persona 文（ON/OFF）。system prompt に挿入。
- **Life Log**：社員固有の長期ログ（ON/OFF）。呼び出し時に system に含める（private）。会議後に日本語3行で追記。
- **短期ログ（short-term）**：直近N件の会話ログ。モデル入力に含める。
- **num_ctx**：Ollamaに渡す最大コンテキスト長。
- **フェーズ（phase）**：会議状態（FSM）。

---

## 2. 方式：Mode-A と Mode-B

- **Mode-A（必須 / deterministic）**
  - 会議進行の「正本」。逐次1ステップで状態遷移し、結果は RunState に確定的に反映。
  - デフォルトで temperature=0 を使い、ランダム性を持ち込まない（検証容易・再現性優先）。

- **Mode-B（補助 / UI進捗）**
  - Mode-A の状態を Streamlit UI で見せるための「表示・操作レイヤ」。
  - 逐次表示、進捗（phase/round/member）表示、履歴閲覧を提供する。

---

## 3. UI設計（Streamlit）

### 3.1 タブ
- `st.tabs(["会議", "設定", "履歴"])`

### 3.2 会議タブ（主画面）
- 上部：`run_id / round / phase`
- 社長指示入力：会議開始後は disabled
- 操作：次へ（1ステップ）、自動進行、リセット、緊急停止
- 議論ログ：`st.chat_message` で逐次追加（過去を作り直さない）
- ホワイトボード：サイドバーに常時表示（Markdownのみ/編集不可）

### 3.3 設定タブ
- 会議設定：max_rounds, short_term_turns, num_ctx, 自動進行...
- AI社員設定：名前/役職/アイコン/モデル/Persona ON-OFF / LifeLog ON-OFF

### 3.4 履歴タブ
- run選択 → 社長指示 / ホワイトボード init&final / ホワイトボード履歴 / 議事録 / 社員別スナップショット

---

## 4. 会議プロトコル（確定）

### 4.1 役割
- **議長（専務）**：進行、論点整理、逸脱判定、ホワイトボード更新、終了判断、最終報告、振り返り
- **他社員**：役割に応じた発言のみ。ホワイトボード更新はしない。

### 4.2 会議開始（init）
1. run_id 発行（run_YYYYMMDD_HHMMSS）
2. state初期化（chat_log / whiteboard_history などを空）
3. 議長が社長指示を 3〜7 議案に分解
4. whiteboard_init 作成（社長指示 + 初期議案）
5. ループ開始

### 4.3 1ラウンド
1. 議長：ラウンド開始（短い）
2. 社員：順番に発言
3. 議長まとめ（必須）：
   - 逸脱判定（OK/NG/MIX）
   - 方向修正（次ラウンドへ）
   - **ホワイトボード更新（OK中心）**
   - 続行/終了

### 4.4 終了後処理
1. whiteboard_final 確定
2. 議長→社長への最終報告（chatログに残す）
3. **振り返り（反省）**（chatログに1ターン追加）
4. run保存
5. LifeLog更新（ON社員のみ、日本語3行）

---

## 5. ホワイトボード仕様

### 5.1 セクション（Markdown、必須保持）
- 社長指示（固定・不変）
- 議案（更新可）
- 論点メモ
- 決定事項（社長指示と議案に整合する内容のみ）
- 未決/リスク
- 次アクション（担当/期限）

### 5.2 更新規約（不変）
- 社長指示セクションは不変（lock関数）
- 更新は chair_summary のみ
- 逸脱内容は決定事項に入れない

---

## 6. AI社員の個人化

- Persona（ON/OFF）：system に挿入
- Life Log（ON/OFF）：system に挿入（private）。会議後に追記。
- Life Log更新（日本語3行）：
  - 今回の学び：…
  - 次回こうする：…
  - 自分ルール（あれば）：…

---

## 7. LLM呼び出し（Ollama）

- messages方式（統一）
  - system：共通 + (Persona) + (LifeLog) + Whiteboard
  - messages：short-term + 今回の発言指示
- 出力正規化：`<br>` などは `\n` に変換

---

## 8. 状態管理（Pydantic）— 重要契約

### 8.1 ChatTurn
- `turn_id: str`
- `speaker_id: str`（user は "user"）
- `speaker_name: str`
- `speaker_title: str`
- `content: str`
- `created_at: str`

### 8.2 RunState
- `run_id: str`
- `phase: str`
- `round_idx: int`
- `member_index: int`
- `president_instruction: str`
- `whiteboard: str`
- `whiteboard_history: list[WhiteboardSnapshot]`
- `chat_log: list[ChatTurn]`
- `chair_end_reason: str | None`
- `stop_requested: bool`

---

## 9. FSM（phase）

`idle | init | round_open | members | chair_summary | final_report | retrospective | done`

---

## 10. 永続化（ファイル設計）— v1.5契約を厳守

### 10.1 runs/

```
runs/
  run_YYYYMMDD_HHMMSS/
    run_config.json
    president_instruction.txt
    whiteboard_init.md
    whiteboard_final.md
    whiteboard_history/turn_001.md ...
    transcript.jsonl
    chair_end_reason.txt
    agents/agent_<id>.json
```

### 10.2 data/

```
data/
  prompts/
    system_common.md
    chair_init.md
    chair_summary.md
    chair_final_report.md
    chair_retrospective.md
    lifelog_update.md
  agents.json
```

---

## 11. 実装モジュール（公開関数＝契約）

- orchestrator：`run_step(...) -> RunState`
- whiteboard：`build_init_whiteboard`, `lock_president_section`
- prompt_builder：`build_system_prompt`, `build_messages`
- ollama_client：`list_models`, `chat`
- storage：`load_prompts`, `load_agents`, `save_run`, `list_runs`, `load_run`
