"""MongoDB storage. Message text is never stored, only its hash."""
from datetime import datetime, timedelta, timezone

from pymongo import AsyncMongoClient, ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError

DAY = 86400


def now():
    return datetime.now(timezone.utc)


class Database:
    def __init__(self, uri: str):
        self.client = AsyncMongoClient(uri, tz_aware=True)
        self.db = self.client["group_manager"]

    async def setup(self):
        await self.db.bans.create_index("at", expireAfterSeconds=90 * DAY)
        await self.db.members.create_index("seen", expireAfterSeconds=180 * DAY)
        await self.db.appeals.create_index("at", expireAfterSeconds=DAY)
        await self.db.notices.create_index("due")
        await self.db.warns.create_index("at", expireAfterSeconds=DAY)

    async def close(self):
        await self.client.close()

    # settings
    async def load_settings(self) -> dict:
        return (await self.db.settings.find_one({"_id": "global"})) or {}

    async def save_setting(self, key, value):
        await self.db.settings.update_one({"_id": "global"}, {"$set": {key: value}}, upsert=True)

    # learned hashes: kind is "spam", "movie" or "allow"
    async def learn(self, fp: str, kind: str):
        await self.db.hashes.update_one({"_id": fp}, {"$set": {"kind": kind}}, upsert=True)

    async def kind_of(self, fp: str) -> str | None:
        doc = await self.db.hashes.find_one({"_id": fp})
        return doc["kind"] if doc else None

    # learned word counts
    async def train(self, tokens, kind, step):
        await self.db.words.bulk_write(
            [UpdateOne({"_id": t}, {"$inc": {kind: step}}, upsert=True) for t in [*tokens, "__total__"]])

    async def word_counts(self, tokens) -> dict:
        return {d["_id"]: d async for d in self.db.words.find({"_id": {"$in": tokens}})}

    # abuse warnings, forgotten a day after the last one
    async def add_warn(self, chat_id, user_id) -> int:
        doc = await self.db.warns.find_one_and_update(
            {"_id": f"{chat_id}:{user_id}"}, {"$inc": {"count": 1}, "$set": {"at": now()}},
            upsert=True, return_document=ReturnDocument.AFTER)
        return doc["count"]

    async def reset_warns(self, chat_id, user_id):
        await self.db.warns.delete_one({"_id": f"{chat_id}:{user_id}"})

    # members
    async def clean_count(self, chat_id, user_id) -> int:
        doc = await self.db.members.find_one({"_id": f"{chat_id}:{user_id}"})
        return doc["clean"] if doc else 0

    async def add_clean(self, chat_id, user_id):
        await self.db.members.update_one(
            {"_id": f"{chat_id}:{user_id}"}, {"$inc": {"clean": 1}, "$set": {"seen": now()}}, upsert=True)

    # bans
    async def add_ban(self, chat_id, user_id, name, reason, fp, tokens=()):
        await self.db.bans.update_one(
            {"_id": f"{chat_id}:{user_id}"},
            {"$set": {"name": name, "reason": reason, "fp": fp, "tokens": list(tokens), "at": now()}}, upsert=True)

    async def pop_ban(self, chat_id, user_id) -> dict | None:
        return await self.db.bans.find_one_and_delete({"_id": f"{chat_id}:{user_id}"})

    # unban requests: one per user per day
    async def first_appeal(self, user_id) -> bool:
        try:
            await self.db.appeals.insert_one({"_id": user_id, "at": now()})
            return True
        except DuplicateKeyError:
            return False

    # self-deleting messages, kept in DB so a restart does not leave them behind
    async def schedule_delete(self, chat_id, message_id, seconds):
        await self.db.notices.insert_one(
            {"chat": chat_id, "msg": message_id, "due": now() + timedelta(seconds=seconds)})

    async def due_notices(self) -> list[dict]:
        return await self.db.notices.find({"due": {"$lte": now()}}).to_list(100)

    async def drop_notice(self, _id):
        await self.db.notices.delete_one({"_id": _id})
