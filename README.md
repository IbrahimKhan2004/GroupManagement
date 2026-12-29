# Group Manager Bot

An automatic moderation bot for Telegram groups. It removes spam and scam ads, handles abusive
language, redirects movie requests to the right group and reports every ban to you with proof.

Built with Python, aiogram 3 and MongoDB. Groq (AI) and TMDB (movie titles) are optional.

**Contents:** [What it does](#what-it-does) · [How it decides](#how-it-decides) ·
[Who can do what](#who-can-do-what) · [Commands](#commands) · [Setup](#setup) ·
[Configuration](#configuration) · [Learning](#learning) · [Privacy](#privacy-and-security) ·
[Troubleshooting](#troubleshooting)

---

## What it does

| Situation | What the bot does |
|---|---|
| Spam or scam advertisement | Deletes it, bans the sender, posts a notice with the reason |
| Account already listed by CAS (Combot Anti-Spam) | Bans it on its first message |
| Doubtful message that the AI cannot settle | Deletes it, mutes the sender, asks the owners to decide |
| Forwarded message | Deletes it |
| Abusive language | Deletes it and warns. After 2 warnings, mutes for 10 minutes |
| Movie or series request | Points the user to the Request Group |
| "Unban me please" | Replies that the request reached the admin, and alerts the owners |
| Message from a group admin or owner | Ignored completely |

The bot works on its own from the moment it starts. Its notices in the group delete
themselves after 2 minutes.

## How it decides

Each new or edited message goes through these checks in order. The first one that matches wins.

1. Admin, owner or a text approved with `/allow`: ignored.
2. Sender listed by CAS: banned.
3. Text already known as spam: banned.
4. Rule score plus learned pattern reaches `ban_score` (70): banned.
5. Forwarded: deleted.
6. Unban request: answered and passed to the owners.
7. Score reaches `doubt_score` (40): the AI decides. It bans, clears the message or sends it for review.
8. Abusive word: warning, then mute.
9. Movie or series request: redirected.

### Rule scores

| Signal | Score |
|---|---|
| Mixed alphabets inside one word (disguised text) | 50 |
| Selling accounts | 40 |
| Learned spam pattern | 40 |
| Money offer | 30 |
| Private invite link | 30 |
| Sales phrases such as "with proof" | 30 |
| Suspicious display name | 20 |
| New member (only added to another signal) | 20 |

## Who can do what

| | Member | Group admin | Owner |
|---|---|---|---|
| Messages are checked | Yes | No | No |
| `/ban`, `/spam`, `/movie`, `/allow`, `/unban` in the group | No | Yes | Yes |
| `/settings` in the group | No | Yes | Yes |
| `/set` | No | No | Yes |
| `/log` and private commands | No | No | Yes |
| Receives alerts in private | No | No | Yes |

**Owners** are the user IDs in `OWNER_IDS`. You can list several. Each one must press
**Start** on the bot, otherwise alerts cannot reach them.

## Commands

### BotFather list

Send `/setcommands` to [@BotFather](https://t.me/BotFather), choose your bot and paste:

```
start - Start the bot and get your user ID
settings - Show switches and learning progress
set - Change a switch (owner only)
ban - Ban a user (reply or user ID)
spam - Ban and teach the spam filter (reply)
unban - Unban or unmute a user by ID
movie - Send a user to the Request Group (reply)
allow - Mark a message as safe (reply)
log - Get the log file (owner, private chat)
```

### Usage

| Command | Where | Example | Effect |
|---|---|---|---|
| `/start` | Private | `/start` | Shows your user ID |
| `/settings` | Group or private | `/settings` | Shows all switches and how much the bot has learned |
| `/set` | Group or private | `/set movie_filter false` | Changes a switch and saves it |
| `/ban` | Group | reply `/ban abusive behaviour`, or `/ban 123456789 reason` | Bans without teaching the spam filter |
| `/spam` | Group | reply `/spam` | Bans and remembers the message as spam |
| `/unban` | Group or private | `/unban 123456789` | Unbans or unmutes. In private it applies to all your groups |
| `/movie` | Group | reply `/movie` | Redirects the user and remembers the text |
| `/allow` | Group | reply `/allow` | Never acts on this exact text again |
| `/log` | Private | `/log` | Sends `log.txt` |

Alerts also carry buttons: **Unban**, or **Ban** and **Release** for messages held for review.
An unbanned user has to join the group again.

## Setup

### 1. What you need

| Item | Where to get it | Required |
|---|---|---|
| Bot token | [@BotFather](https://t.me/BotFather) | Yes |
| MongoDB connection string | MongoDB Atlas, free cluster | Yes |
| Your user ID | Send `/start` to the running bot | Yes |
| Group ID (`-100...`) | A Telegram ID bot | Yes |
| Groq API key | console.groq.com | No |
| TMDB read access token | themoviedb.org, API settings | No |

In Atlas, allow your host under **Network Access**. Render's free plan has no fixed address,
which usually means allowing `0.0.0.0/0`, so use a long, unique database password.

### 2. Telegram

1. Create the bot with BotFather.
2. Add it to your group as admin with **Delete messages** and **Ban users**.
3. Optional log channel: create a **private** channel and add the bot as admin with **Post messages**.

### 3. Deploy on Render

1. Put the files in a Git repository. Do not commit any secrets.
2. Create a **Web Service** with the **Docker** runtime. It uses the included `Dockerfile`.
3. Add the variables below under **Environment**.
4. Set the health check path to `/health`.
5. Free services sleep when idle, so set a cron job on your service URL every 10 minutes.
6. Run **one instance only**. Two copies of the same bot conflict.

### Run locally

```bash
pip install -r requirements.txt
export BOT_TOKEN=... MONGO_URI=... OWNER_IDS=... CHAT_IDS=...
python bot.py
python test_bot.py   # offline tests
```

The bot reads environment variables. It does not load a `.env` file by itself.

## Configuration

### Environment variables

| Variable | Required | Description |
|---|---|---|
| `BOT_TOKEN` | Yes | Token from BotFather |
| `MONGO_URI` | Yes | MongoDB connection string |
| `OWNER_IDS` | Yes | Owner user IDs, comma separated |
| `CHAT_IDS` | Yes | Groups to moderate, comma separated. Other groups are ignored |
| `LOG_CHANNEL` | No | Private channel for ban reports and proof |
| `GROQ_API_KEY` | No | Turns on AI checks |
| `GROQ_MODELS` | No | Models to try in order |
| `TMDB_TOKEN` | No | Turns on movie title matching |
| `REQUEST_GROUP` | No | Where movie askers are sent |
| `ABUSE_LISTS` | No | URLs of word lists, comma separated |
| `IGNORE_WORDS` | No | Words the abuse filter lets through |
| `PORT` | No | Web server port, set by Render |

### Switches

Change any of these with `/set name value`. A value saved this way overrides the environment.
Switches apply to all your groups.

| Name | Default | Meaning |
|---|---|---|
| `dry_run` | false | Only report, take no action |
| `delete_forwards` | true | Delete forwarded messages |
| `movie_filter` | true | Redirect movie requests |
| `unban_reply` | true | Answer unban requests |
| `use_cas` | true | Check senders against CAS |
| `use_ai` | true | Ask Groq about doubtful messages |
| `use_tmdb` | true | Match movie and series titles |
| `use_learning` | true | Learn from bans and corrections |
| `abuse_filter` | true | Handle abusive language |
| `abuse_warnings` | 2 | Warnings before a mute |
| `mute_minutes` | 10 | Mute length |
| `ban_score` | 70 | Score that bans directly |
| `doubt_score` | 40 | Score that needs a second opinion |
| `ai_confidence` | 80 | Confidence the AI needs to act |
| `new_member_messages` | 3 | Clean messages before a member is trusted |
| `notice_seconds` | 120 | Lifetime of bot notices |

**Cautious mode:** `/set ban_score 1000` and `/set use_ai false`. Rules and learning then hold
messages for your decision instead of banning. CAS, known spam, `/ban` and `/spam` still ban.

## Learning

The bot counts which words appear in spam and which in normal chat.

- Bans teach spam words, except bans from CAS, `/ban`, or those based on the learned pattern.
- Clean messages from trusted members teach normal words.
- **Unban** and `/allow` correct mistakes.

It starts judging after 30 spam and 100 normal examples. A learned match alone never bans.

**Abusive words** come from the
[LDNOOBW lists](https://github.com/LDNOOBW/List-of-Dirty-Naughty-Obscene-and-Otherwise-Bad-Words)
(English and romanised Hinglish, CC BY 4.0), downloaded at each start. Matching uses whole words.

## Privacy and security

- Secrets come only from environment variables.
- The database holds no message text, only fingerprints, hashed words and counts, plus user IDs
  and banned users' names. Hashing is not anonymisation: common words can be guessed.
- Ban records are kept for 90 days, member records for 180 days, warnings and unban requests for 1 day.
- The **log channel** and owner alerts do contain names, IDs and message text. Keep them private.
- Groq receives message text only. TMDB receives short messages. CAS receives the user ID.
- Tell your members that messages are checked automatically.

## Troubleshooting

| Problem | Check |
|---|---|
| Bot does nothing | Is the group ID in `CHAT_IDS`? Is the bot an admin? Are you testing from a normal (non-admin) account? |
| No private alerts | Each owner must press **Start** |
| Nothing in the log channel | Is the bot a channel admin and `LOG_CHANNEL` correct? |
| Stops after a while | Set the cron job; check Render logs |
| Innocent word treated as abuse | Add it to `IGNORE_WORDS` and redeploy |
| AI not responding | Groq's free quota is limited; check the key and `/log` |

## Limitations

- No filter is perfect. Wrong bans and missed spam can happen, so review the reports.
- Text inside images is not read.

## Project files

| File | Role |
|---|---|
| `bot.py` | Startup and health server |
| `config.py` | Settings |
| `moderator.py` | Decisions and actions |
| `admin.py` | Commands and buttons |
| `rules.py` | Text rules |
| `learner.py` | Self-learning filter |
| `services.py` | CAS, Groq, TMDB and word lists |
| `db.py` | MongoDB storage |
| `test_bot.py` | Offline tests |
| `Dockerfile`, `requirements.txt`, `env.example` | Deployment |
