# MINAR — Advanced Telegram Auto Forwarder & File Store Bot

Production-ready Telegram bot built with **Python 3.11+**, **Pyrogram (Kurigram fork)**, **TgCrypto**, **MongoDB Atlas (PyMongo Async)**, **FFmpeg / FFprobe**, and **Docker** for seamless single-click **Render Blueprint** deployment.

> **Zero redeploy configuration:** Only **5 environment variables** are required. Every channel ID, image, post template, force-subscribe gate, auto-delete duration, and encoding preset is stored in MongoDB Atlas and controlled live from the Telegram Admin Panel (`/admin`).

---

## Features

- **Automatic Anime Channel Detection**: Parses filenames & captions (brackets, hyphens, unicode stylized fonts, release tags, season/episode/quality/audio) and matches against saved anime names & aliases in MongoDB. Ambiguous or unknown releases safely enter the **unmapped queue** and notify the owner.
- **Sequential Persistent Queue**: MongoDB-backed job queue (`QUEUED` → `DOWNLOADING` → `ENCODING` → `UPLOADING` → `STORING` → `FORWARDING` → `COMPLETED` / `FAILED` / `CANCELLED`) with atomic claiming, duplicate prevention, bounded retries, pause/resume/cancel, and restart recovery.
- **Real-Time Processing Progress**: Single live-edited HTML message directly in the mapped anime channel with a 12-segment Unicode progress bar, real FFmpeg progress parsing, real upload/download metrics, and live `psutil` RAM/CPU/disk load. No separate processing channel is required.
- **FFmpeg Smart Encoding**: FFprobe inspection, aspect-ratio-preserving downscaling (no upscaling by default), audio/subtitle preservation, configurable preset/CRF/qualities, and direct-forward shortcut when the source already matches.
- **Main Channel Post & Auto Quality Buttons**: Publishes photo banner posts and dynamically attaches `𝟰𝟴𝟬𝗽`, `𝟳𝟮𝟬𝗽`, `𝟭𝟬𝟴𝟬𝗽`, `𝟮𝟭𝟲𝟬𝗽` deep-link buttons as each quality finishes storing—without duplicates or overwriting existing buttons.
- **Secure File Store & Season Batches**: Short cryptographically random tokens (`https://t.me/BOT?start=TOKEN`), single files, full-season batches, replace/revoke/delete/search, and private storage channel management.
- **Force Subscription Gate**: Multiple configurable channels with live membership verification and automatic delivery upon tapping `♻ JOINED CLICK HERE`.
- **Auto-Delete & Files Cleared Recovery**: Persistent UTC-scheduled deletions (survives restarts!) with default 10-minute warning and `↻ GET FILES AGAIN` re-fetch card.
- **Full RBAC Admin Panel**: Owner-controlled admins with granular permissions (`MANAGE_CHANNELS`, `PROCESS_FILES`, `MANAGE_QUEUE`, `MANAGE_FILE_STORE`, `MANAGE_POSTS`, `MANAGE_IMAGES`, `MANAGE_FORCE_SUB`, `VIEW_STATISTICS`).
- **Automatic Temp Cleanup**: Isolated per-job temp directory under `/tmp/minar_work`, removed on completion/failure, plus stale directory cleanup on startup.
- **Credential Safety**: Log redaction filter masks tokens, API hashes, and MongoDB URIs automatically.

---

## Required Environment Variables (ONLY 5)

| Variable | Description | Example |
|---|---|---|
| `BOT_TOKEN` | Bot token from `@BotFather` | `123456789:ABCdef...` |
| `API_ID` | Numeric API ID from my.telegram.org | `12345678` |
| `API_HASH` | API hash from my.telegram.org | `0123456789abcdef...` |
| `OWNER_ID` | Owner's numeric Telegram user ID | `987654321` |
| `DATABASE_URL` | MongoDB Atlas connection URI | `mongodb+srv://USER:PASS@CLUSTER.mongodb.net/minar` |

No other environment variables (`MAIN_CHANNEL_ID`, `FILE_STORE_CHANNEL_ID`, `PROCESSING_CHANNEL_ID`, or image URLs) are required.

---

## Complete Setup Guide

### 1. Create the Telegram Bot
1. Open `@BotFather` on Telegram and send `/newbot`.
2. Name it **MINAR** and pick a unique username ending in `bot`.
3. Copy the generated `BOT_TOKEN`.

### 2. Obtain `API_ID` and `API_HASH`
1. Visit https://my.telegram.org and sign in with your Telegram account.
2. Go to **API development tools** and create an app.
3. Copy `App api_id` (`API_ID`) and `App api_hash` (`API_HASH`).

### 3. Obtain `OWNER_ID`
1. Message `@userinfobot` (or `@RawDataBot`) on Telegram.
2. Copy your numeric user ID (`OWNER_ID`).

### 4. Create a MongoDB Atlas Database
1. Sign up/log in at https://www.mongodb.com/cloud/atlas and create a free **M0** cluster.
2. Under **Database Access**, create a database user with **Read and write to any database** permissions and a strong password (avoid special URL chars or URL-encode them).

### 5. Obtain `DATABASE_URL`
1. Click **Connect** → **Drivers** → **Python**.
2. Copy the `mongodb+srv://...` URI and append `/minar` before `?` if present:
   ```
   mongodb+srv://USERNAME:PASSWORD@CLUSTER.mongodb.net/minar?retryWrites=true&w=majority
   ```

### 6. Configure MongoDB Network Access Securely
1. Under **Network Access** → **Add IP Address**.
2. For Render Starter workers, either add Render's outbound IP ranges (recommended in production) or temporarily allow `0.0.0.0/0` only with a strong database password and least-privilege DB user.

### 7. Deploy Using Render Blueprint
1. Push this repository to GitHub (or use your forked repo).
2. In Render Dashboard, click **New** → **Blueprint**.
3. Select the `MINAR-Auto-Forwarder` repository. Render automatically detects `render.yaml` (`type: worker`, `runtime: docker`).

### 8. Add the Five Environment Variables
When prompted by Render Blueprint (or under **Environment**), enter:
- `BOT_TOKEN`
- `API_ID`
- `API_HASH`
- `OWNER_ID`
- `DATABASE_URL`

Then click **Apply** / **Deploy**. The Dockerfile installs FFmpeg, FFprobe, and all dependencies and starts `python -m bot.main` automatically as a non-root user.

### 9. Add the Bot as Channel Admin
Add your bot as **Administrator** in:
- Your **Main Channel** (Post Messages + Edit Messages)
- Your **Private File Store Channel** (Post Messages)
- Each **Anime Destination Channel** (Post Messages + Edit Messages + Delete Messages for progress cleanup)
- Each **Force Subscribe Channel** (Invite/Member check access)

### 10. Open the Admin Panel
Start the bot on Telegram (`/start`) and send `/admin`.

### 11. Set the Main Channel
Admin Panel → **Main Channel** → **Set / Change**, then forward any message from your Main Channel or send its `-100...` ID (or run `/set_main`).

### 12. Set the File-Store Channel
Admin Panel → **File Store** → **Set Storage Channel**, then forward a message from your private storage channel or send its `-100...` ID.

### 13. Add Anime Channel Mappings
Admin Panel → **Anime Channels** → **Add Anime Channel** (or run `/setchannel Anime Name | -100xxxx | alias1, alias2`).

### 14. Configure Welcome, Help, About, and Force-Sub Images
Admin Panel → **Images** → pick `Start Image`, `Help Image`, `About Image`, `Force Sub Image`, or `Main Post Image` → send a photo directly (stored as Telegram `file_id` in MongoDB) or an `https://` URL.

### 15. Configure Force Subscription
Admin Panel → **Force Subscribe** → **Add Channel** (or run `/force`).

### 16. Send the First Video
Send or forward any anime video/document directly to the bot in private chat. MINAR parses the filename/caption, detects the mapped channel, shows live progress in that channel, stores the file, forwards it, and cleans temp storage automatically.

### 17. Publish a Main Post & Watch Quality Buttons Auto-Update
Send a photo banner with caption containing the anime title, season, and episode to the bot and tap **Publish to Main Channel**. Whenever a matching quality finishes processing, its button (`𝟰𝟴𝟬𝗽`, `𝟳𝟮𝟬𝗽`, `𝟭𝟬𝟴𝟬𝗽`, `𝟮𝟭𝟲𝟬𝗽`) attaches automatically to that post.

---

## Resource Notes (Render Worker)

- **No persistent disk is required**: settings live in MongoDB Atlas and finished videos live in your private Telegram File Store channel.
- **Temporary disk & RAM**: Video encoding runs sequentially (1 job at a time by default) under `/tmp/minar_work`. The Render **Starter** worker (512 MB RAM) handles **direct forwarding** and light **480p/720p** encoding smoothly. For heavy **1080p/2160p** FFmpeg re-encoding, upgrade the Render worker plan (e.g. Standard/Pro) so FFmpeg has enough RAM and CPU headroom.

---

## Bot Commands

### Public Commands
- `/start` — Open MINAR
- `/help` — User guide
- `/about` — Bot information
- `/latest` — Latest available episodes
- `/channels` — Available anime channels

### Admin Commands
- `/admin` — Open admin panel
- `/upload` — Upload instructions
- `/queue` — View processing queue
- `/current` — View current job
- `/pause` / `/resume` — Pause or resume queue
- `/retry <job_id>` — Retry failed job
- `/cancel <job_id>` — Cancel selected job
- `/set_main` / `/get_main` / `/remove_main` — Manage main channel
- `/setchannel` / `/listchannels` / `/delchannel` / `/invite` — Manage anime channels
- `/unmapped` / `/clearunmapped` — Manage unmapped anime queue
- `/genlink` — Generate single file deep link
- `/batch Anime | Season | 1-12 | 720p` — Generate season batch link
- `/files [query]` — Browse/search file store
- `/users` — User statistics
- `/force` — Manage force subscription
- `/images` — Manage image slots
- `/settings` — Bot settings
- `/stats` — System statistics

### Owner Commands
- `/addadmin USER_ID [perm1,perm2]` — Add admin
- `/deladmin USER_ID` — Remove admin
- `/admins` — List admins
- `/backup` — Export non-secret configuration JSON

---

## Running Tests Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

---

## Troubleshooting

- **MongoDB SSL/connection error on startup**: Confirm `DATABASE_URL` starts with `mongodb+srv://`, special password characters are URL-encoded, and Atlas Network Access allows Render's IP.
- **`PEER_ID_INVALID` or permission denied**: Forward at least one message from the channel to the bot or ensure the bot is an **Administrator** with Post/Edit/Delete rights.
- **Jobs stuck in Unmapped Queue**: Add the anime name or alias via **Admin Panel → Anime Channels → Add Anime Channel** (or tap **Map Anime Channel** directly on the notification) so processing resumes immediately.
- **Low disk / OOM during 1080p encoding**: Enable **Direct Forward** in `/settings` (on by default) so matching files skip re-encoding, or use a faster preset (`ultrafast`/`veryfast`) / larger Render worker plan.
- **Only process authorized content**: Ensure you have permission to store and distribute all media processed by MINAR.

---

## License

MIT License — see [LICENSE](LICENSE).
