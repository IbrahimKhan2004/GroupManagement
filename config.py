"""All configuration. Secrets come from env only; behaviour can be changed live with /set."""
import os
import tempfile

LOG_FILE = os.path.join(tempfile.gettempdir(), "log.txt")  # writable even in Docker


def _bool(v: str) -> bool:
    return v.strip().lower() in ("1", "true", "yes", "on")


def _ids(name: str) -> set[int]:
    return {int(x) for x in os.getenv(name, "").replace(" ", "").split(",") if x}


# key: (type, default). These can be changed at runtime by an owner.
BEHAVIOUR = {
    "dry_run": (_bool, "false"),          # true = only report to owners, touch nothing
    "delete_forwards": (_bool, "true"),
    "movie_filter": (_bool, "true"),
    "unban_reply": (_bool, "true"),
    "use_cas": (_bool, "true"),
    "use_ai": (_bool, "true"),
    "use_tmdb": (_bool, "true"),
    "use_learning": (_bool, "true"),
    "abuse_filter": (_bool, "true"),
    "abuse_warnings": (int, "2"),        # warnings before a mute
    "mute_minutes": (int, "10"),
    "ban_score": (int, "70"),
    "doubt_score": (int, "40"),
    "ai_confidence": (int, "80"),        # percent needed for the AI to ban on its own
    "new_member_messages": (int, "3"),
    "notice_seconds": (int, "120"),
}


class Config:
    def __init__(self):
        self.bot_token = os.environ["BOT_TOKEN"]
        self.mongo_uri = os.environ["MONGO_URI"]
        self.owner_ids = _ids("OWNER_IDS")   # get alerts, may use /set
        self.chat_ids = _ids("CHAT_IDS")     # the bot acts only in these groups
        self.log_channel = int(os.getenv("LOG_CHANNEL") or 0)  # private channel for ban proof
        self.groq_key = os.getenv("GROQ_API_KEY", "")
        self.groq_models = os.getenv(
            "GROQ_MODELS", "openai/gpt-oss-20b,openai/gpt-oss-120b,qwen/qwen3.8-27b").split(",")
        self.tmdb_token = os.getenv("TMDB_TOKEN", "")
        self.request_group = os.getenv("REQUEST_GROUP", "@movies_series_requests_groups")
        base = "https://raw.githubusercontent.com/LDNOOBW/List-of-Dirty-Naughty-Obscene-and-Otherwise-Bad-Words/master/"
        self.abuse_lists = os.getenv("ABUSE_LISTS", f"{base}en,{base}hi").split(",")
        # everyday words that the public lists wrongly include
        self.ignore_words = os.getenv("IGNORE_WORDS", "maal,pataka,patakha,kutta,suar,gucchi,hawas,saala").split(",")
        self.port = int(os.getenv("PORT", "8080"))
        self.values = {k: cast(os.getenv(k.upper(), d)) for k, (cast, d) in BEHAVIOUR.items()}

    def __getattr__(self, name):
        values = self.__dict__.get("values", {})
        if name in values:
            return values[name]
        raise AttributeError(name)

    def set(self, key: str, raw: str):
        if key not in BEHAVIOUR:
            raise KeyError(key)
        cast = BEHAVIOUR[key][0]
        if cast is _bool and raw.lower() not in ("true", "false", "on", "off", "1", "0", "yes", "no"):
            raise ValueError(raw)
        self.values[key] = cast(raw)
        return self.values[key]
