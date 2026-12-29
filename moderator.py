"""Decides what happens to each message, and does it."""
import asyncio
import logging
import time
from datetime import timedelta
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Message

import rules
from learner import Learner

log = logging.getLogger(__name__)


def full_text(m: Message) -> str:
    """Text or caption, plus hidden links and button links."""
    parts = [m.text or m.caption or ""]
    parts += [e.url for e in (m.entities or m.caption_entities or []) if e.url]
    if m.reply_markup:
        parts += [b.url for row in m.reply_markup.inline_keyboard for b in row if b.url]
    return " ".join(p for p in parts if p)


def buttons(*pairs) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in pairs]])


class Moderator:
    def __init__(self, bot: Bot, config, db, services):
        self.bot, self.config, self.db, self.services = bot, config, db, services
        self.learner = Learner(db)
        self._admins: dict[int, tuple[float, set[int]]] = {}

    async def is_admin(self, chat_id: int, user_id: int) -> bool:
        if user_id in self.config.owner_ids:
            return True
        at, ids = self._admins.get(chat_id, (float("-inf"), set()))
        if time.monotonic() - at > 300:
            ids = {a.user.id for a in await self.bot.get_chat_administrators(chat_id)}
            self._admins[chat_id] = (time.monotonic(), ids)
        return user_id in ids

    async def handle(self, m: Message, edited: bool = False):
        chat = m.chat.id
        if chat not in self.config.chat_ids or m.is_automatic_forward:
            return
        sender = m.sender_chat or m.from_user
        if not sender or sender.id == chat:  # anonymous admin
            return
        if not m.sender_chat and (m.from_user.is_bot or await self.is_admin(chat, sender.id)):
            return

        text = full_text(m)
        fp = rules.fingerprint(text) if rules.normalize(text) else None
        kind = await self.db.kind_of(fp) if fp else None
        if kind == "allow":
            return
        if self.config.use_cas and not m.sender_chat and await self.services.cas_banned(sender.id):
            return await self.ban(m, "listed by CAS as a spammer", None)
        if kind == "spam":
            return await self.ban(m, "known spam", fp)

        name = m.sender_chat.title if m.sender_chat else m.from_user.full_name
        new = await self.db.clean_count(chat, sender.id) < self.config.new_member_messages
        score, why = rules.spam_score(text, name or "", new)
        if self.config.use_learning and await self.learner.looks_spam(text):
            score, why = score + 40, why + ["learned pattern"]
        if score >= self.config.ban_score:
            return await self.ban(m, ", ".join(why), fp)
        if m.forward_origin and self.config.delete_forwards:
            return await self.remove(m, "forwarded message")
        if self.config.unban_reply and rules.UNBAN.search(text) and not m.sender_chat:
            return await self.unban_request(m, text)

        if score >= self.config.doubt_score:
            verdict = await self.ask_ai(text)
            if verdict and verdict["label"] == "spam" and verdict["confidence"] >= self.config.ai_confidence:
                return await self.ban(m, verdict["reason"] or "spam", fp)
            if not verdict or verdict["label"] == "spam" or verdict["confidence"] < self.config.ai_confidence:
                return await self.review(m, ", ".join(why))

        if self.config.abuse_filter and self.services.abusive(text):
            return await self.warn(m)

        if self.config.movie_filter and text:
            if kind == "movie" or rules.movie_request(text):
                return await self.redirect(m, delete=True)
            if not m.reply_to_message and self.config.use_tmdb and await self.services.is_title(text):
                return await self.redirect(m, delete=False)
            if rules.maybe_request(text):
                verdict = await self.ask_ai(text)
                if verdict and verdict["label"] == "movie_request" and verdict["confidence"] >= self.config.ai_confidence:
                    return await self.redirect(m, delete=False)

        if not edited:
            await self.db.add_clean(chat, sender.id)
            if self.config.use_learning and not score and not new:
                await self.learner.learn(text, "ham")

    async def ask_ai(self, text):
        return await self.services.classify(text) if self.config.use_ai else None

    # actions

    async def report(self, text: str, markup=None):
        for owner in self.config.owner_ids:
            try:
                await self.bot.send_message(owner, text, reply_markup=markup)
            except TelegramAPIError as e:
                log.warning("Cannot message owner (did they press Start?): %s", e)

    async def dry(self, m: Message, action: str) -> bool:
        if not self.config.dry_run:
            return False
        await self.report(f"[log only] would {escape(action)}\n\n{escape(full_text(m)[:500])}")
        return True

    async def channel_log(self, text: str, m: Message | None = None):
        """Post to the log channel, with the original message forwarded as proof."""
        if not self.config.log_channel:
            return
        try:
            await self.bot.send_message(self.config.log_channel, text)
            if m:  # must run before the message is deleted
                await self.bot.forward_message(self.config.log_channel, m.chat.id, m.message_id)
        except TelegramAPIError as e:  # logging must never stop a ban
            log.warning("Log channel failed: %s", e)

    async def proof(self, action: str, m: Message, reason: str):
        sender = m.sender_chat or m.from_user
        name = m.sender_chat.title if m.sender_chat else m.from_user.full_name
        username = f"@{sender.username}" if sender.username else "none"
        await self.channel_log(
            f"<b>{action}</b>\nName: {escape(name)}\nID: <code>{sender.id}</code>\n"
            f"Username: {escape(username)}\nGroup: {escape(m.chat.title or str(m.chat.id))}\n"
            f"Reason: {escape(reason)}\nMessage: {escape(full_text(m)[:1000]) or '(no text)'}", m)

    async def temp(self, chat_id: int, text: str, reply_to: int | None = None):
        sent = await self.bot.send_message(
            chat_id, text, reply_to_message_id=reply_to, allow_sending_without_reply=True)
        await self.db.schedule_delete(chat_id, sent.message_id, self.config.notice_seconds)

    async def remove(self, m: Message, reason: str):
        if not await self.dry(m, f"delete: {reason}"):
            log.info("delete chat=%s message=%s reason=%s", m.chat.id, m.message_id, reason)
            await m.delete()

    async def warn(self, m: Message):
        """Abusive language: delete and warn, mute if repeated, never ban."""
        if await self.dry(m, "delete: abusive language"):
            return
        await self.proof("DELETED", m, "abusive language")
        await m.delete()
        name = m.sender_chat.title if m.sender_chat else m.from_user.full_name
        if m.sender_chat:  # channels cannot be muted
            return await self.temp(m.chat.id, f"{escape(name)}, please don't use abusive language.")
        count = await self.db.add_warn(m.chat.id, m.from_user.id)
        limit, minutes = self.config.abuse_warnings, self.config.mute_minutes
        if count <= limit:
            return await self.temp(
                m.chat.id, f"{escape(name)}, please don't use abusive language. Warning {count}/{limit}.")
        await self.bot.restrict_chat_member(
            m.chat.id, m.from_user.id, ChatPermissions(can_send_messages=False),
            until_date=timedelta(minutes=minutes))
        await self.db.reset_warns(m.chat.id, m.from_user.id)
        await self.temp(m.chat.id, f"🔇 {escape(name)} is muted for {minutes} minutes for abusive language.")

    async def ban(self, m: Message, reason: str, fp: str | None):
        if await self.dry(m, f"ban: {reason}"):
            return
        chat = m.chat.id
        sender = m.sender_chat or m.from_user
        name = m.sender_chat.title if m.sender_chat else m.from_user.full_name
        await self.proof("BANNED", m, reason)
        await m.delete()
        log.info("ban chat=%s user=%s reason=%s", chat, sender.id, reason)
        if m.sender_chat:
            await self.bot.ban_chat_sender_chat(chat, sender.id)
        else:
            await self.bot.ban_chat_member(chat, sender.id)
        # not from CAS or from its own guesses, so mistakes do not feed themselves
        teach = self.config.use_learning and fp and "learned" not in reason
        tokens = await self.learner.learn(full_text(m), "spam") if teach else []
        await self.db.add_ban(chat, sender.id, name, reason, fp, tokens)
        if fp:
            await self.db.learn(fp, "spam")
        await self.temp(chat, f"🚫 <b>{escape(name)}</b> was banned\nReason: {escape(reason)}")
        await self.report(f"Banned {escape(name)} (<code>{sender.id}</code>)\n{escape(reason)}",
                          buttons(("Unban", f"unban:{chat}:{sender.id}")))

    async def review(self, m: Message, reason: str):
        """Unsure: delete, mute and let a human decide."""
        if await self.dry(m, f"hold for review: {reason}"):
            return
        chat = m.chat.id
        log.info("review chat=%s message=%s reason=%s", chat, m.message_id, reason)
        text = escape(full_text(m)[:500])
        await self.proof("HELD FOR REVIEW", m, reason)
        await m.delete()
        if m.sender_chat:  # channels cannot be muted
            return await self.report(f"Deleted a doubtful channel post ({escape(reason)})\n\n{text}")
        user = m.from_user
        await self.bot.restrict_chat_member(chat, user.id, ChatPermissions(can_send_messages=False))
        await self.report(
            f"Check {escape(user.full_name)} (<code>{user.id}</code>)\n{escape(reason)}\n\n{text}",
            buttons(("Ban", f"ban:{chat}:{user.id}"), ("Release", f"unban:{chat}:{user.id}")))

    async def redirect(self, m: Message, delete: bool):
        if await self.dry(m, "send Request Group link" + (" and delete" if delete else "")):
            return
        name = m.sender_chat.title if m.sender_chat else m.from_user.full_name
        await self.temp(
            m.chat.id,
            f"{escape(name)}, movies aren't requested here. Please use the Request Group: "
            f"{escape(self.config.request_group)}",
            reply_to=None if delete else m.message_id)
        if delete:
            await m.delete()

    async def unban_request(self, m: Message, text: str):
        if await self.dry(m, "reply to unban request"):
            return
        user = m.from_user
        await self.temp(m.chat.id, "Your request has reached the admin. Please wait.", reply_to=m.message_id)
        if await self.db.first_appeal(user.id):
            await self.report(f"Unban request (Request Group) from {escape(user.full_name)} "
                              f"(<code>{user.id}</code>)\n\n{escape(text[:500])}")

    async def forgive(self, chat_id: int, user_id: int):
        """An unban means the bot was wrong: unlearn it."""
        record = await self.db.pop_ban(chat_id, user_id)
        if record:
            if record.get("fp"):
                await self.db.learn(record["fp"], "allow")
            await self.learner.undo_spam(record.get("tokens"))

    async def cleanup_loop(self):
        while True:
            try:
                for n in await self.db.due_notices():
                    try:
                        await self.bot.delete_message(n["chat"], n["msg"])
                    except TelegramAPIError:
                        pass  # already gone
                    await self.db.drop_notice(n["_id"])
            except Exception:
                log.exception("cleanup failed")
            await asyncio.sleep(10)
