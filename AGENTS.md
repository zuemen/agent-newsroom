# Agent identity cards

Every piece of content this harness produces is **signed** by the agent that wrote it. The signature line links here, to the card of that agent, so any reader can check *who* wrote it, *from what*, *with which permissions* and *whether a human reviewed it*.

The cards mirror [`config/agents.yaml`](config/agents.yaml) (the registry). If you rename an agent there, rename its card and anchor here; `tests/test_pipeline.py` fails when an anchor is missing.

Signature format: `— {emoji} {id} · {verb} from {N sources} · reviewer: {who} · {link to this card}`

```
— 📰 news-agent · compiled from 3 sources · reviewer: auto · https://github.com/<you>/agent-newsroom/blob/main/AGENTS.md#news-agent
```

`reviewer: auto` means published without human review (the site news feed only). `reviewer: pending` means a draft waiting for a human. A person's name means that person approved it.

| Agent | Writes | Posts publicly? | Human review |
|---|---|---|---|
| [📰 news-agent](#news-agent) | site news, daily digest | site feed only | social: always |
| [🗞️ report-writer](#report-writer) | report drafts | no | always |
| [✍️ post-writer](#post-writer) | social post drafts | no | always |
| [🤖 assistant-bot](#assistant-bot) | Telegram replies, reminders | no | you are the recipient |
| [📬 mail-agent](#mail-agent) | to-do rows, reply drafts | no | you send |
| [🔎 linkedin-agent](#linkedin-agent) | summaries, reply drafts | no | you reply |
| [🌐 site-agent](#site-agent) | change suggestions | no | you decide |

---

<a id="news-agent"></a>
### 📰 news-agent

- **Role:** fetches the configured feeds every day, scores every entry against your topics, merges duplicates, and writes a headline plus a short summary for the top stories.
- **Inputs:** `config/feeds*.yaml` (sources), `config/taxonomy*.yaml` (topics and scoring), `config/newsroom*.yaml` (voice).
- **Outputs:** `out/news.json`, `out/digest-YYYY-MM-DD.md`; every story carries its signature.
- **Model:** Claude via the API (`writer.model`), in a scheduled CI job. Offline runs use a deterministic template writer.
- **Permissions:** reads public feeds; writes only the output folder; never posts anywhere.
- **Human review:** the site feed is auto-published (`reviewer: auto`). Every number in a story must appear in the source, or the draft is rejected. Anything bound for social media goes through a human first.

<a id="report-writer"></a>
### 🗞️ report-writer

- **Role:** drafts a daily or weekly report that cites the signed stories.
- **Inputs:** `out/news.json`.
- **Outputs:** report drafts (in your drafts folder).
- **Model:** Claude API.
- **Permissions:** writes only the drafts folder; never posts.
- **Human review:** always. A human finalizes before anything is published.

<a id="post-writer"></a>
### ✍️ post-writer

- **Role:** turns the day's top story into a social post draft in your voice.
- **Inputs:** signed stories.
- **Outputs:** `drafts/social/*.md` with `status: needs_review`, signed `reviewer: pending`.
- **Model:** Claude (template writer offline).
- **Permissions:** writes drafts only; no logins, no posting.
- **Human review:** always. `python -m newsroom approve <draft> --reviewer "<name>"` records the approval and re-signs the draft with the reviewer's name; then the human posts it by hand.

<a id="assistant-bot"></a>
<a id="zuezue_bot"></a>
### 🤖 assistant-bot

*(The original deployment of this bot was called `zuezue_bot`; that anchor points here.)*

- **Role:** a long-running Claude Code session on your own computer, reachable over Telegram. Takes tasks, reads mail, sets reminders, sends morning and evening briefs, and dispatches the read-only agents below.
- **Inputs:** your Telegram messages, your mailbox (read-only), your task list, the reminder store.
- **Outputs:** Telegram replies, reminders, rows in your task list.
- **Model:** Claude Code (`bot/start.sh`).
- **Permissions:** reads freely, asks before writes. The red-line guard (`bot/guard.py`) blocks sending mail, posting, payments, pushes, reading secrets and editing its own guard. See [docs/bot.md](docs/bot.md).
- **Human review:** you are the recipient of everything it writes.

<a id="mail-agent"></a>
### 📬 mail-agent

- **Role:** reads mail and lists what needs your reply or action, with reply drafts.
- **Inputs:** mailbox (read-only).
- **Outputs:** to-do rows, reply drafts pasted into Telegram.
- **Model:** Claude.
- **Permissions:** read-only. Never sends, replies, drafts in the mailbox, labels or deletes (enforced by the guard).
- **Human review:** you send every reply yourself.

<a id="linkedin-agent"></a>
### 🔎 linkedin-agent

- **Role:** reads your LinkedIn feed and messages and picks the few worth answering.
- **Inputs:** LinkedIn in the browser (read-only tools only).
- **Outputs:** a short summary and reply drafts.
- **Model:** Claude.
- **Permissions:** read-only; no likes, comments, connection requests or posts.
- **Human review:** you reply yourself.

<a id="site-agent"></a>
### 🌐 site-agent

- **Role:** reads your personal website and lists stale or improvable content.
- **Inputs:** your website.
- **Outputs:** change suggestions.
- **Model:** Claude.
- **Permissions:** read-only; edits to the site need your approval.
- **Human review:** you decide what changes.

---

## 繁體中文

這個 harness 產出的每一則內容，最後一行都是寫它的 agent 的**署名**，署名連回這一頁對應的身分卡：讀者看得到是誰寫的、根據幾個來源、有什麼權限、有沒有人審過。

署名格式：`— {emoji} {id} · {動詞} from {來源數} · reviewer: {審稿人} · {身分卡連結}`。`reviewer: auto` 代表沒經人審就發布（只限網站新聞區）；`pending` 代表草稿等人審；寫人名代表那個人審過。範本在 `config/agents.yaml` 也附了中文署名格式，可以直接換。

| Agent | 角色 | 輸入 | 輸出 | 模型 | 權限 | 人工審稿 |
|---|---|---|---|---|---|---|
| <a id="zh-news-agent"></a>📰 news-agent | 每天抓來源、依主題評分、合併重複，替重要新聞寫標題與摘要 | 來源清單、主題分類、語氣設定 | `out/news.json`、每日摘要 | Claude（雲端排程）；離線用範本寫手 | 只讀公開網頁，只寫輸出資料夾，不發文 | 網站新聞自動發布；數字一定要在原文找得到；要上社群的一律人審 |
| <a id="zh-report-writer"></a>🗞️ report-writer | 起草日報、週報，引用已署名的新聞 | `out/news.json` | 報告草稿 | Claude API | 只寫草稿資料夾，不發文 | 一律由人定稿 |
| <a id="zh-post-writer"></a>✍️ post-writer | 把當天最重要的新聞寫成社群貼文草稿 | 已署名的新聞 | `drafts/social/*.md`（`status: needs_review`） | Claude | 只寫草稿，不登入、不發文 | 一律人審：`python -m newsroom approve` 記下審稿人並重簽，再由人親手發 |
| <a id="zh-assistant-bot"></a>🤖 assistant-bot（原名 zuezue_bot） | 常駐在自己電腦的 Claude Code，在 Telegram 接任務、看信、主動提醒、早晚報、派下面的讀取 agent | Telegram 訊息、信箱（只讀）、待辦、提醒 | Telegram 回覆、提醒、待辦列 | Claude Code | 讀不問、寫才問；紅線擋寄信、發文、付款、推送、讀秘密、改自己的紅線 | 本人就是收件人 |
| <a id="zh-mail-agent"></a>📬 mail-agent | 讀信、整理要回或要做的事，附回信稿 | 信箱（只讀） | 待辦列、回信草稿 | Claude | 只讀；不寄、不回、不刪 | 本人自己寄 |
| <a id="zh-linkedin-agent"></a>🔎 linkedin-agent | 讀 LinkedIn 動態與訊息，挑值得回的 | LinkedIn（只讀） | 摘要、回覆草稿 | Claude | 只讀；不按讚、不留言、不發文 | 本人自己回 |
| <a id="zh-site-agent"></a>🌐 site-agent | 讀個人網站，列出過時或可補強的內容 | 個人網站 | 修改建議 | Claude | 只讀；改網站要本人同意 | 本人決定改不改 |
