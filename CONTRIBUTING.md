# Contributing

Thanks for helping. Keep it small and working.

- Run `python3 -m unittest` before a pull request. Tests must stay offline and stdlib-only.
- Behavior belongs in config when it can (topics, feeds, voice, agent names); code is the algorithm.
- New agent? Add it to `config/agents.yaml` **and** a card with a matching `<a id="..."></a>` anchor in `AGENTS.md`.
- Guard changes: add the bypass you fixed to `MUST_DENY` and any everyday action it could block to `MUST_ALLOW` in `tests/test_guard.py`.
- Never commit personal data: no email addresses, chat ids, tokens or home-directory paths (`tests/test_bot.py` checks).

## 繁體中文

送 PR 前跑 `python3 -m unittest`（測試要能離線、只用標準庫）。能用設定解決的就放設定。新增 agent 要同時改 `config/agents.yaml` 與 `AGENTS.md` 的錨點。改紅線要把修掉的繞路寫進 `MUST_DENY`、可能誤擋的日常動作寫進 `MUST_ALLOW`。不要提交任何個資（信箱、聊天 id、權杖、家目錄路徑）。
