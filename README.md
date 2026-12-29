# Group Manager Bot

Telegram anti-spam bot (aiogram 3, MongoDB, optional Groq and TMDB).

## Setup
1. Create a bot with @BotFather.
2. Create a free MongoDB Atlas cluster and copy its connection string. Allow your host's IP under Network Access.
3. Add the bot to the group as admin with **Delete messages** and **Ban users**.
4. Set the variables from `env.example` in your host's environment. The bot does not read a `.env` file.
5. `pip install -r requirements.txt`, then `python bot.py`.
6. Each owner sends `/start` to the bot in private. This shows your ID and allows alerts.

`OWNER_IDS` and `CHAT_IDS` are comma separated. Group IDs look like `-100...`.
The bot does nothing in groups that are not in `CHAT_IDS`.

On Render: create a Web Service with the Docker runtime (it uses the `Dockerfile`) and set the health check path to `/health`.
Free web services sleep when idle, so point a cron job at `https://<your-service>.onrender.com/health` every 10 minutes. Run only one instance.

## Log channel
Optional. Create a **private** channel, add the bot as admin with **Post messages**, and set
`LOG_CHANNEL` to its ID (`-100...`). Bans and held messages are posted there with the original
forwarded as proof. If the group blocks forwarding, only the text is posted.

## Log-only mode
The bot acts automatically from the start. To only get reports, send `/set dry_run true`.
Send `/set dry_run false` to resume.

## Commands
| Command | Who | Effect |
|---|---|---|
| `/settings` | admin | show all switches |
| `/set name value` | owner | change a switch (saved in MongoDB) |
| `/spam` (reply) | group admin | ban the sender and remember the text |
| `/movie` (reply) | group admin | redirect and remember the text |
| `/allow` (reply) | group admin | never act on this exact text again |
| `/log` (private) | owner | get `log.txt` (cleared on redeploy) |
| `/unban user_id` | admin | unban or unmute |

## Switches
| Name | Default | Meaning |
|---|---|---|
| dry_run | false | report only |
| delete_forwards | true | delete forwarded messages |
| movie_filter | true | send movie askers to the Request Group |
| unban_reply | true | answer unban requests and alert owners |
| use_cas | true | ban users listed by CAS |
| use_ai | true | ask Groq about doubtful messages |
| use_tmdb | true | match short messages against movie titles |
| use_learning | true | learn from bans, normal chat and corrections |
| ban_score | 70 | rule score that bans directly |
| doubt_score | 40 | rule score that needs a second opinion |
| ai_confidence | 80 | AI confidence needed to act |
| new_member_messages | 3 | clean messages before a user is trusted |
| notice_seconds | 120 | lifetime of bot notices |

If a message is doubtful and Groq is unavailable, it is deleted, the user is muted and owners decide.

## Learning
Bans (except CAS ones) teach spam words; clean messages from trusted members teach normal words.
Unban and `/allow` correct mistakes. It starts judging after 30 spam and 100 normal examples,
and on its own it only asks for a second opinion (Groq, or owner review). `/settings` shows progress.
The database keeps hashed words and counts.

## Privacy and security
- Secrets come only from environment variables. Never commit them.
- MongoDB stores no message text, only a hash, plus user IDs and banned users' names.
- Bans expire from the database after 90 days, member records after 180 days (the Telegram ban stays).
- Groq receives the message text only. TMDB receives short messages. CAS receives the user ID.
- Owner alerts contain up to 500 characters of the message.
- The log channel keeps names, IDs, usernames and messages until you delete them.
- Admins are never checked. Buttons verify that the presser is an admin of that group.
- Tell your group members that messages are checked automatically.

## Files
`bot.py` start, `config.py` settings, `moderator.py` decisions, `admin.py` commands,
`rules.py` text rules, `learner.py` self-learning, `services.py` CAS/Groq/TMDB, `db.py` MongoDB, `test_bot.py` tests.
