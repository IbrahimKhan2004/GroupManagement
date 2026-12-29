"""Self-learning word filter (naive Bayes). Stores hashed words and counts, never message text."""
import hashlib
import math

from rules import normalize

TOTAL = "__total__"
MIN_SPAM, MIN_HAM = 30, 100  # stays silent until it has seen this many examples


class Learner:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def tokens(text: str) -> list[str]:
        words = set(normalize(text).split())
        return sorted(hashlib.sha256(w.encode()).hexdigest()[:16] for w in words)[:80]

    async def learn(self, text: str, kind: str) -> list[str]:
        """kind is "spam" or "ham". Returns the tokens so a mistake can be undone."""
        tokens = self.tokens(text)
        if tokens:
            await self.db.train(tokens, kind, 1)
        return tokens

    async def undo_spam(self, tokens: list[str]):
        if tokens:
            await self.db.train(tokens, "spam", -1)
            await self.db.train(tokens, "ham", 1)

    async def looks_spam(self, text: str) -> bool:
        tokens = self.tokens(text)
        if len(tokens) < 4:  # too short to judge
            return False
        counts = await self.db.word_counts(tokens + [TOTAL])
        total = counts.get(TOTAL, {})
        spam, ham = total.get("spam", 0), total.get("ham", 0)
        if spam < MIN_SPAM or ham < MIN_HAM:
            return False
        odds = 0.0
        for token in tokens:
            seen = counts.get(token)
            if seen:  # unknown words say nothing either way
                odds += math.log((seen.get("spam", 0) + 1) / (spam + 2))
                odds -= math.log((seen.get("ham", 0) + 1) / (ham + 2))
        return odds > math.log(19)  # about 95% sure
