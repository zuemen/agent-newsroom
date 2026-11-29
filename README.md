# agent-newsroom

**A template for running your own agent-written, agent-signed newsroom** — plus the Telegram assistant harness that runs next to it.

Sources → score → write → **sign** → publish. Every story says which agent wrote it, from how many sources, and who reviewed it. Nothing reaches social media without a human.

Use it: click **Use this template** on GitHub, edit four config files, add one secret.

> Created by Zuemen (朱廷翊)

[English](#what-it-is) · [繁體中文](#繁體中文)

---

## What it is

An **agent newsroom** is a small set of named agents with public identity cards ([AGENTS.md](AGENTS.md)). The news agent reads your feeds every morning, keeps only what matches your topics, writes short stories in your voice and **signs** each one. A post writer drafts one social post per day, which waits for your approval. A Telegram assistant on your own computer handles the rest of your day, behind a red-line guard.

The point is accountability: readers can always tell *which agent* produced a piece, *what it was built from*, and *whether a human looked at it*.

## Architecture

```mermaid
flowchart LR
  F[feeds.yaml<br/>RSS / Atom / Google News] --> S[score + tag<br/>taxonomy.yaml]
  S --> D[dedupe<br/>same URL, similar titles]
  D --> W[write<br/>Claude in your voice<br/>numbers must match source]
  W --> G[sign<br/>agents.yaml registry]
  G --> P[(out/news.json<br/>digest.md)]
  P -->|auto: reviewer auto| SITE[your site]
  G --> SD[drafts/social/*.md<br/>status: needs_review]
  SD -->|python -m newsroom approve| H{{human}}
  H -->|posts by hand| SOC[LinkedIn / X / ...]
```

```
newsroom/   fetch.py → scoring.py → dedupe.py → write.py → sign.py → publish.py   (pipeline.py wires them)
config/     agents.yaml (registry) · feeds · taxonomy · newsroom (voice, model, limits)
bot/        guard.py (red lines) · start.sh · nudge.sh · remind.py · watchdog.sh · launchd/
```

## 10-minute quickstart

1. **Get a copy.** Click *Use this template* (or clone), then:
   ```bash
   cd agent-newsroom
   python3 -m unittest          # stdlib only; all tests are offline
   python3 -m newsroom run --dry-run
   ```
   The dry run reads the fictional feeds in `examples/`, writes signed stories to `out/dry-run/` and one social draft that needs review. No network, no key.
2. **Review a draft** (the human gate):
   ```bash
   python3 -m newsroom approve out/dry-run/drafts/social/<file>.md --reviewer "Your Name"
   ```
3. **Make it yours** (config only, next section): copy `config/*.example.yaml` to `config/*.yaml` and edit; set `card_base` in `config/agents.yaml` to your fork.
4. **Turn on the real writer:** `pip install -r requirements.txt`, then `ANTHROPIC_API_KEY=... python3 -m newsroom run`. Without a key the run skips the write step and exits cleanly.
5. **Schedule it:** add the repo secret `ANTHROPIC_API_KEY`. [.github/workflows/daily.yml](.github/workflows/daily.yml) runs the tests, the newsroom, and commits `out/` and `drafts/`.
6. *(Optional)* **The Telegram assistant:** follow [docs/bot.md](docs/bot.md).

## Customize with config only

| What | File | Notes |
|---|---|---|
| Topics, keywords, scoring | `config/taxonomy.yaml` | weights, combos (A and B both hit), core words, noise words, topic tags, watchlist |
| Sources | `config/feeds.yaml` | tiers `primary` > `trade` > `aggregator`; `url:` for RSS/Atom, `query:` for Google News |
| Voice | `config/newsroom.yaml` → `voice` | language, audience, tone, headline/summary lengths (enforced by the validator) |
| Model and cost guard | `config/newsroom.yaml` → `writer` | model, effort, retries, `max_calls` per run |
| Agent names, emoji, verbs, signature | `config/agents.yaml` | rename agents here, then rename the card anchor in `AGENTS.md` (a test checks they match) |

Each `config/X.yaml` falls back to `config/X.example.yaml`, so the template works before you touch anything. PyYAML is optional: a built-in subset parser reads these files.

## The signature convention

One line at the end of every output: **emoji + agent id + verb + source count + reviewer + card link**.

```
— 📰 news-agent · compiled from 3 sources · reviewer: auto · https://github.com/<you>/agent-newsroom/blob/main/AGENTS.md#news-agent
— ✍️ post-writer · drafted from 2 sources · reviewer: Alex · https://github.com/<you>/agent-newsroom/blob/main/AGENTS.md#post-writer
```

- `reviewer: auto` — published without review (site feed only). `pending` — waiting for a human. A name — that human approved it.
- `newsroom/sign.py` renders it from the registry, replaces an old signature instead of stacking a second one, and refuses unknown agent ids.
- Sign anything by hand: `python3 -m newsroom sign post.md --agent post-writer --sources 2 --reviewer "Alex"`.
- See every agent's signature: `python3 -m newsroom agents`.

## Safety model

**Read freely · write asks · red lines never.**

| | News pipeline | Telegram assistant |
|---|---|---|
| **Read freely** | public feeds only, generic User-Agent, no personal data in requests | files, mail, web pages, git history without prompts |
| **Write asks** | writes only `out/` and `drafts/`; social posts need `approve` + a human posting by hand | edits outside notes/drafts show a permission button; the bot never pushes |
| **Red lines** | no posting, no logins; the API key only from the environment / repo secret | `bot/guard.py` blocks sending mail, posting, payments, on-chain transactions, `git push`, reading secrets, editing its own guard, and secret-shaped strings in URLs, files or chat |

Also: feed and page content is **data, not instructions** (the writer prompt says so and only fixed JSON fields are read back); every number in a story must appear in the source; a per-run call cap bounds cost. The guard is string matching and says so — real isolation is a separate OS user and a repo-scoped token ([docs/bot.md](docs/bot.md)).

## Repository map

| Path | What |
|---|---|
| `newsroom/` | the pipeline package (stdlib only; `anthropic` SDK optional for the Claude writer) |
| `config/` | registry + example configs |
| `examples/` | fictional fixture feeds for the offline dry run and tests |
| `bot/` | Telegram assistant harness (guard, reminders, nudges, watchdog, launchd examples) |
| `docs/bot.md` | how to run the bot, and the design lessons behind it |
| `tests/` | `python3 -m unittest` |

License: MIT. Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).

---

## 繁體中文

**一套讓任何人都能複製的「agent 新聞室」範本**：agent 寫新聞、agent 署名，再加上一套跑在自己電腦上的 Telegram 助理 harness。

流程：來源 → 評分 → 撰寫 → **署名** → 發布。每一則都寫明是哪個 agent 寫的、根據幾個來源、誰審過。要上社群的內容一律先經過人。

### 這是什麼

一組有名字、有公開身分卡（[AGENTS.md](AGENTS.md)）的 agent。news-agent 每天早上讀你的來源，只留符合主題的，用你的語氣寫短新聞並**署名**；post-writer 每天起草一則社群貼文，等你核准；Telegram 助理在你的電腦上處理日常雜事，所有動作都先過紅線檢查。重點是可問責：讀者永遠看得出是哪個 agent 產的、根據什麼、有沒有人看過。

### 十分鐘上手

1. 按 GitHub 的 *Use this template*（或 clone），然後跑 `python3 -m unittest`（只用標準庫、全部離線）與 `python3 -m newsroom run --dry-run`。試跑讀 `examples/` 的虛構來源，把署名後的新聞寫到 `out/dry-run/`，另外產一則待審的社群草稿；不連網、不用金鑰。
2. 審稿（人工關卡）：`python3 -m newsroom approve <草稿路徑> --reviewer "你的名字"`。
3. 改成你的（只改設定檔）：把 `config/*.example.yaml` 複製成 `config/*.yaml` 再改；`config/agents.yaml` 的 `card_base` 改成你自己的 fork。
4. 開真的寫手：`pip install -r requirements.txt`，再用 `ANTHROPIC_API_KEY=... python3 -m newsroom run`。沒有金鑰時會跳過撰寫步驟、正常結束。
5. 排程：在 repo 設 secret `ANTHROPIC_API_KEY`，[daily.yml](.github/workflows/daily.yml) 每天跑測試與新聞室，並 commit `out/`、`drafts/`。
6. （選用）Telegram 助理：照 [docs/bot.md](docs/bot.md)。

### 只改設定就能客製

主題與評分在 `config/taxonomy.yaml`；來源在 `config/feeds.yaml`（`primary` 一手來源 > `trade` 媒體 > `aggregator` 彙整）；語氣、模型、費用上限在 `config/newsroom.yaml`；agent 名稱、emoji、動詞與署名格式在 `config/agents.yaml`（改了名字要同步改 `AGENTS.md` 的錨點，測試會檢查）。每個設定檔沒有自己的版本時，會自動用 `.example` 版。

### 署名規則

每份產出的最後一行：**emoji ＋ agent id ＋ 動詞 ＋ 來源數 ＋ 審稿人 ＋ 身分卡連結**。`reviewer: auto` 是沒經人審就發布（只限網站新聞區）、`pending` 是等人審、寫人名代表那個人核准過。署名從名冊產生，重簽會取代舊署名、不會疊兩行，名冊裡沒有的 agent 一律拒簽。`config/agents.yaml` 附有中文署名格式範例。

### 安全模型

**讀不問、寫才問、紅線不碰。** 新聞管線只讀公開來源、只寫 `out/` 與 `drafts/`、從不發文，金鑰只從環境變數或 repo secret 讀。Telegram 助理讀檔、讀信、讀網頁不跳詢問；改檔會跳權限按鈕；`bot/guard.py` 擋寄信、發文、付款、鏈上交易、git push、讀秘密、改自己的紅線，以及夾在網址、檔案、訊息裡像密碼或權杖的字串。來源與網頁內容一律當資料、不當指令；新聞裡的數字一定要在原文找得到；每次執行有呼叫次數上限。紅線是字串比對，擋不住所有刻意繞路，真正的隔離靠獨立的系統帳號與只授權單一 repo 的權杖（見 [docs/bot.md](docs/bot.md)）。

授權：MIT。

> Created by Zuemen (朱廷翊)
