# The Telegram assistant harness (`bot/`)

A long-running Claude Code session on a Mac you keep on, connected to Telegram with the official channels plugin. You message the bot from your phone; it works in your repo, behind a red-line guard, and messages you first when something is due.

[English](#setup) · [繁體中文](#繁體中文)

## Setup

1. **(Recommended) a separate macOS user** for the bot, and a GitHub fine-grained token scoped to *one* repo with Contents read/write and *no* Workflows permission. This is the real isolation; the guard is the second layer.
2. **Tools:** `brew install tmux python`, install [Bun](https://bun.sh) (the Telegram plugin needs it) and Claude Code; log in once with `claude`.
3. **Bot token:** create a bot with @BotFather and save the token yourself (the guard forbids the bot from reading this folder):
   ```bash
   mkdir -p ~/.claude/channels/telegram && chmod 700 ~/.claude/channels/telegram
   printf 'TELEGRAM_BOT_TOKEN=%s\n' 'PASTE-TOKEN-HERE' > ~/.claude/channels/telegram/.env
   chmod 600 ~/.claude/channels/telegram/.env
   ```
   Then in a plain `claude` session: `/plugin install telegram@claude-plugins-official`, restart with `claude --channels plugin:telegram@claude-plugins-official`, message the bot, and pair with `/telegram:access pair <code>`.
4. **Your copies** (both are gitignored):
   ```bash
   cp bot/rules.example.txt bot/rules.txt            # edit: language, briefs, where your task list lives
   sed "s#__REPO__#$PWD#g" bot/settings.example.json > bot/settings.json
   ```
   Put your own addresses in `OWNER_EMAILS` inside `bot/settings.json` if you want them allowed in your task list file.
5. **Start:** `bash bot/start.sh`, watch with `tmux attach -t assistant`.
6. **Schedules (launchd):**
   ```bash
   for f in bot/launchd/*.plist.example; do
     out="$HOME/Library/LaunchAgents/$(basename "${f%.example}")"
     sed -e "s#__HOME__#$HOME#g" -e "s#__REPO__#$PWD#g" "$f" > "$out" && launchctl load "$out"
   done
   ```
   `assistant-bot` keeps the session alive, `-remind` runs `remind.py tick` every minute, `-nudge` sends the 08:30 / 21:00 briefs, `-watchdog` checks health every 5 minutes.

Environment knobs (all optional): `AGENT_WORKSPACE` (repo the bot works in), `AGENT_OPS` (logs, state, reminders; default `~/.agent-newsroom/ops`), `BOT_SESSION` (tmux name), `OWNER_EMAILS`, `PII_FILES`.

## Design lessons

These came from a review of the harness while it was running for real: three independent reviewers (security, reliability, agent behavior) read the code and the logs separately, and every fix below answers a failure that actually happened or a bypass that was actually demonstrated.

### 1. Type only into an idle input box (allow-list, not deny-list)
The first `nudge.sh` looked for four "busy" strings and otherwise typed. It did not recognize a browser-permission menu, typed into it and pressed Enter, which is the same as clicking **Allow** for the owner. Now the screen must positively look idle: process alive, no menu, not running, and the bottom four lines are exactly `───` / `❯ input` / `───` / mode line. Anything unrecognized counts as busy; the cost is a late message, never a mis-click. The check runs again right before typing and before Enter.

### 2. Delivery is confirmed by a tag, not assumed
Old logic: keys sent = delivered, mark the reminder sent, never retry. Two reminders vanished that way. Now each nudge ends with a random `[nudge-xxxxxxxxxx]` tag (letters only, so it can never select menu option 1 or 2), and delivery counts only when the tag appears in the bot's transcript within 90 seconds. Reminders and briefs are marked sent only after that; otherwise they retry next minute.

### 3. Ghost text is not typing
Claude Code shows a dim suggested next prompt inside the input box. It looks like someone typed, so nudges waited forever. The idle check strips dim (`ESC[2m`) text before deciding the box is empty. Real half-typed text from the owner is never cleared; only our own leftover, recognizable by its `[nudge-` tag, is.

### 4. One sender at a time: a lock file
Reminders and briefs are separate schedules and can fire in the same minute, typing over each other. `nudge.sh` takes a lock first. Gotcha found on the first real run: zsh `zsystem flock` does not create the file, so the script creates it before locking. `remind.py` also holds a file lock around every read-modify-write and re-reads before marking, so `add` during `tick` is never overwritten.

### 5. A watchdog for "running but useless"
Keep-alive only knows whether tmux exists. `watchdog.sh` (every 5 min) catches the rest: claude missing > 10 min, stuck on a dialog > 30 min, 5 crashes in 10 min (expired login, flags changed by an update), and a nudge typed but never confirmed > 3 min while the screen is not busy, which restarts claude. It writes a heartbeat file every run. Lesson about diagnosis: a process in the `U` state is **not** a hang; claude shows it while healthy, so nothing keys off it.

### 6. The handoff brief is the bot's memory
Every restart is a fresh session that forgot what it promised. `remind.py brief` runs on `SessionStart` and prints four sections (just due / sent but unanswered / upcoming / tasks the bot promised itself) plus the last few Telegram exchanges, so after a restart the bot can pick up "and that one?" without asking you to repeat.

### 7. Smaller lessons
- **Never type untrusted text into the session.** Reminder text may come from mail; typed text has the owner's authority. Nudges only say "#3 is due, run brief"; the bot reads the text as data. Brackets are stripped so a reminder cannot forge a `[scheduler: ...]` message.
- **Fail closed for the bot, open for CI.** On an internal error the guard denies for the bot role, but stays silent for other agents sharing the hook so scheduled jobs never jam.
- **No catastrophic regex.** A `git push` regex took 23 s on 36 `-c` flags; a hook timeout counts as *allow*. git subcommands are now parsed word by word (60 flags < 2 s, tested).
- **Allow-list writes.** Edit/Write may only touch the workspace (minus `bot/`, `.git`, `.github`, `.claude`, `CLAUDE.md`, the agent registry) or temp dirs. Scripts launchd runs live in `bot/`, which the bot cannot edit.
- **Hooks run with `/usr/bin/python3 -I -S`**: no site packages, no `PYTHONPATH` tricks.
- **Look-only must not prompt.** Every read-only tool (browser page reads, mail search, git log) is pre-allowed; if reading prompts, people start approving everything.
- **A past time is not a reminder.** "The evening before" computed after that evening would fire instantly; `add` refuses times more than 5 minutes in the past.
- **Missed briefs are sent late, once.** If the Mac sleeps through 08:30, the brief goes out on wake (until 18:00) and says it is late.

### Known limits
- The guard is string matching; a determined bypass may exist. Use the separate user and scoped token.
- Delivery is confirmed to the bot, not to you.
- If the guard lives in a repo many agents can push to, any of them can change it; pin it (outside the repo, or check its hash in `start.sh`).

---

## 繁體中文

一個常駐在 Mac 上的 Claude Code，用官方 channels 外掛接上 Telegram。你用手機傳訊息給它，它在你的 repo 裡做事、每個動作先過紅線檢查，事情到期時會主動找你。

### 安裝重點

1. 建議開一個獨立的 macOS 帳號，並用只授權單一 repo 的 GitHub 細粒度權杖（Contents 讀寫、不勾 Workflows）。這才是真正的隔離，紅線是第二層。
2. 裝 tmux、Python、Bun、Claude Code。
3. Bot token 自己存進 `~/.claude/channels/telegram/.env`（紅線不准 bot 讀這個資料夾），再用 `/telegram:access pair` 配對。
4. 複製 `bot/rules.example.txt` 成 `bot/rules.txt`、把 `bot/settings.example.json` 的 `__REPO__` 換成 repo 路徑存成 `bot/settings.json`（兩個都不進版控）。
5. `bash bot/start.sh` 啟動；launchd 範例把 `__HOME__`、`__REPO__` 換掉後載入。

### 設計教訓（來自實際運作時的三人獨立審查）

1. **只在空閒的輸入框打字（白名單）**：舊版只認四種「忙碌」字樣，認不出瀏覽器權限選單，把字打進選單再按 Enter，等於替本人按「允許」。現在畫面最底下必須正好是「─── ／ ❯ 輸入框 ／ ─── ／ 模式列」才送，看不懂的畫面一律當忙碌：只會晚送，不會誤按。
2. **用標記確認送達**：舊版打完字就算送到，兩則提醒就這樣不見了。現在每則訊息尾端帶隨機的 `[nudge-…]`（只用英文字母，不會選到選單的 1、2），90 秒內在對話紀錄找到才算送達，否則下一分鐘重送。
3. **灰字不是有人打字**：Claude Code 在輸入框裡顯示的淡色建議句（ghost text）會讓程式以為有人打字而一直等。判斷前先扣掉淡色字；本人打到一半的字絕不清掉，只清帶 `[nudge-` 標記的自己殘留。
4. **鎖檔，同時只准一個送**：提醒與早晚報是兩個排程，可能同一分鐘搶著打字。第一次實跑就踩到：zsh 的 `zsystem flock` 不會自己建檔，所以先建檔再上鎖。提醒檔的讀寫也全包在檔案鎖裡，送完重讀再改。
5. **看門狗抓「在跑但沒用」**：保活只看 tmux 在不在。watchdog 每 5 分鐘看：claude 不見、卡在對話框、10 分鐘當 5 次、打進去沒收到（3 分鐘後重開 claude），每次寫心跳檔。順帶的教訓：ps 的 U 狀態不代表卡住。
6. **接手摘要就是 bot 的記憶**：每次重開都是新 session。`remind.py brief` 在 SessionStart 自動帶入「剛到期／已送未回／還沒到／自己答應的工作」與最近幾則 Telegram 對話，重開後接得上話，不用本人重講。
7. 其他：不把外來文字打進畫面（提醒內文可能來自信件）；bot 身分下紅線出錯一律擋、其他代理出錯不擋；正規式不能回溯卡死（hook 逾時會被當放行）；寫入用白名單；hook 用 `/usr/bin/python3 -I -S`；唯讀動作不跳詢問；已過的時間不設提醒；錯過的早報晚送一次並註明晚到。

### 已知限制

紅線是字串比對，可能有繞路；送達只確認到 bot，沒確認到本人；紅線檔若放在多個代理都能推的 repo，任何一個都能改它，要另外鎖住或在 start.sh 比對雜湊。
