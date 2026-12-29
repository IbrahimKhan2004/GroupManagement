"""Free, instant text checks. Pure functions, no network."""
import hashlib
import re
import unicodedata

INVITE = re.compile(r"(t|telegram)\.me/(\+|m/|joinchat/)", re.I)
MONEY = re.compile(r"\d[\d ,.]*\s?[₽$€₹]|[₽$€₹]\s?\d|\b(earn|income)\b.{0,30}\b(day|daily)\b", re.I)
PRODUCT = re.compile(r"\b(netflix|ntflx|nflx|prime|hotstar|spotify|accounts?|acc)\b", re.I)
SELLING = re.compile(r"\b(avlb|avl|available|for sale|selling)\b", re.I)
PROOF = re.compile(r"\b(with proof|escrow|dm me|want ?\?)", re.I)

MOVIE_WORD = re.compile(r"\b(movies?|films?|web ?series|series|episodes?)\b|मूवी|फिल्म", re.I)
ASK_WORD = re.compile(
    r"\b(bhej\w*|bhejo|chahiye|chaiye|send|upload|download|link|provide|request|do na|dedo|de do|milegi|milega)\b"
    r"|भेज|चाहिए", re.I)
RELEASE = re.compile(
    r"\b(480p|720p|1080p|2160p|web-?dl|hdrip|bluray|hindi dubbed|dual audio|s\d{2}(e\d{2})?|season \d+)\b", re.I)
UNBAN = re.compile(r"\bun ?ban\b|अनबैन", re.I)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def fingerprint(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()


def mixed_script(text: str) -> bool:
    """True when one word mixes alphabets, e.g. Greek and Cyrillic look-alikes."""
    for word in text.split():
        scripts = set()
        for ch in word:
            if ch == "∂":
                scripts.add("GREEK")
            elif ch.isalpha():
                first = unicodedata.name(ch, "").split(" ")[0]
                if first in ("LATIN", "CYRILLIC", "GREEK"):
                    scripts.add(first)
        if len(scripts) > 1:
            return True
    return False


def spam_score(text: str, name: str = "", new_member: bool = False) -> tuple[int, list[str]]:
    hits = []
    if mixed_script(text):
        hits.append((50, "disguised letters"))
    if MONEY.search(text):
        hits.append((30, "money offer"))
    if INVITE.search(text):
        hits.append((30, "private invite link"))
    if PRODUCT.search(text) and SELLING.search(text):
        hits.append((40, "selling accounts"))
    if PROOF.search(text):
        hits.append((30, "sales pitch"))
    if mixed_script(name) or INVITE.search(name) or MONEY.search(name):
        hits.append((20, "spammy display name"))
    # being new is only a booster: it never makes a clean message suspicious
    if hits and new_member:
        hits.append((20, "new member"))
    return sum(s for s, _ in hits), [r for _, r in hits]


def movie_request(text: str) -> bool:
    """Steps 1 and 2: clear request, or a release-style name."""
    return bool(RELEASE.search(text) or (MOVIE_WORD.search(text) and ASK_WORD.search(text)))


def maybe_request(text: str) -> bool:
    """Has a request word but no movie word: worth asking the AI."""
    return len(text) <= 120 and bool(ASK_WORD.search(text))
