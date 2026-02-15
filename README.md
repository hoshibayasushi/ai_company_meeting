# AI会社 会議システム（Streamlit + Ollama）

## 使い方
1. 依存を入れる
```bash
pip install -r requirements.txt
```

2. Ollama を起動
```bash
ollama serve
```

3. アプリ起動
```bash
streamlit run app.py
```

## 目標
- ホワイトボードを常時表示（上部固定イメージ）
- AI社員（専務/経営企画/総務/平社員）をUIで編集可能
- Persona/Constitution ON/OFF、Life Log ON/OFF、モデル選択、num_ctx（最大コンテキスト長）選択
- 会議は「議長がまとめ段階でホワイトボード更新」＋「逸脱判定」＋「方向修正」
- 会議終了後、議長が社長へ最終報告

## 保存
- data/agents/instances/: 社員ごとの設定・persona・lifelog
- data/prompts/: プロンプト
- runs/: 会議ログ（whiteboard_history/transcript/agents/run_state など）


## 設計書
- docs/ai_company_meeting_design_v1_7_integrated.md （最新・実装契約）
- docs/ai_company_meeting_design_v1_6_integrated.md （旧版）
