# AI会社 会議システム（Streamlit + Ollama）

複数のAI社員（専務/経営企画/総務/平社員）がラウンド制で会議し、
議長（専務）がホワイトボードで論点整理・要約しながら結論をまとめるStreamlitアプリです。
会議ログ（transcript/whiteboard履歴）と、各社員のLifeLog（学びの記録）をローカルに保存できます。

---

## 前提（必須）
- Python 3.10+ 推奨
- Ollama がインストールされ、ローカルで起動できること
  - `ollama -v` が通る
  - `ollama serve` で起動できる

> NOTE: モデルをまだ入れていない場合は `ollama pull <model>` が必要です。
例: `ollama pull llama3.1:8b`

---

## セットアップ
1) 依存を入れる
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
- docs/ai_company_meeting_design_v1_6_integrated.md （旧版）
```

2) Ollama を起動（別ターミナル推奨）
```bash
ollama serve
```

3) アプリ起動
```bash
streamlit run app.py
```

4) 初回必須：設定でモデルを割り当てて保存
- 「設定」タブを開く
- AI社員（agent_001〜004）それぞれに LLMモデル を設定
- 「保存」を押す
- 「会議」タブに戻って会議を開始

## できること（Features）
- ラウンド制の会議進行（手動ステップ / 自動進行）
- 議長が「まとめ段階」でホワイトボードを更新し、論点を収束
- Persona / Constitution / LifeLog のON/OFF（設定で切替）
- モデル選択、num_ctx（最大コンテキスト長）などの調整
- 会議終了後、議長が社長へ最終報告
- 履歴画面で過去runの transcript / whiteboard_history を閲覧

## データ保存先（Data layout）
- data/agents/instances/ : 社員ごとの設定・persona・lifelog（ローカル運用）
- data/prompts/ : プロンプト
- runs/ : 会議ログ（whiteboard_history / transcript / agents / run_state など）

## トラブルシューティング
- AIが発話しない：設定タブで全社員にモデルが設定されているか確認し、「保存」後に再実行してください
- Ollamaに繋がらない：ollama serve が起動しているか確認。別ホストの場合は OLLAMA_BASE_URL を設定してください
- 自動進行が速すぎる/止まる：自動進行をOFFにして「次へ（1ステップ）」で進めると原因が見えやすいです
