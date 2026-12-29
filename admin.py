"""Admin commands and buttons."""
from html import escape

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, Message

import rules
from config import BEHAVIOUR, LOG_FILE
from moderator import full_text


class IsAdmin(BaseFilter):
    """Non-admins do not match, so their /commands are still moderated like any message."""

    async def __call__(self, m: Message, moderator, config) -> bool:
        if m.sender_chat:
            return m.sender_chat.id == m.chat.id and m.chat.id in config.chat_ids
        if m.chat.type == "private":
            return m.from_user.id in config.owner_ids
        return m.chat.id in config.chat_ids and await moderator.is_admin(m.chat.id, m.from_user.id)


class AdminPanel:
    def __init__(self):
        self.router = Router()
        r = self.router
        r.message.register(self.start, Command("start"), F.chat.type == "private")
        r.message.register(self.send_log, Command("log"), F.chat.type == "private", IsAdmin())
        r.message.register(self.settings, Command("settings"), IsAdmin())
        r.message.register(self.set_value, Command("set"), IsAdmin())
        r.message.register(self.learn, Command("spam", "movie", "allow"), F.chat.type != "private", IsAdmin())
        r.message.register(self.ban, Command("ban"), F.chat.type != "private", IsAdmin())
        r.message.register(self.unban, Command("unban"), IsAdmin())
        r.callback_query.register(self.button, F.data.regexp(r"^(ban|unban):-?\d+:-?\d+$"))

    async def start(self, m: Message, config):
        extra = "\nYou will get alerts here." if m.from_user.id in config.owner_ids else ""
        await m.answer(f"Group manager bot.\nYour ID: <code>{m.from_user.id}</code>{extra}")

    async def send_log(self, m: Message, config):
        try:
            with open(LOG_FILE, "rb") as f:
                data = f.read().replace(config.bot_token.encode(), b"<token>")
        except FileNotFoundError:
            data = b""
        if not data:
            return await m.answer("The log is empty.")
        await m.answer_document(BufferedInputFile(data, "log.txt"))

    async def settings(self, m: Message, config, db):
        seen = (await db.word_counts(["__total__"])).get("__total__", {})
        await m.answer(f"Learned: {seen.get('spam', 0)} spam, {seen.get('ham', 0)} normal")
        await m.answer("\n".join(f"<code>{k}</code> = {config.values[k]}" for k in BEHAVIOUR))

    async def set_value(self, m: Message, command: CommandObject, config, db):
        if not m.from_user or m.from_user.id not in config.owner_ids:
            return await m.answer("Only the bot owner can change settings.")
        try:
            key, raw = (command.args or "").split()
            value = config.set(key, raw)
        except (ValueError, KeyError):
            return await m.answer("Use: /set name value (see /settings)")
        await db.save_setting(key, value)
        await m.answer(f"{key} = {value}")

    async def learn(self, m: Message, command: CommandObject, moderator, db):
        """Reply to a message: /spam bans its sender, /movie and /allow teach the bot."""
        target = m.reply_to_message
        text = full_text(target) if target else ""
        if not target or (target.sender_chat and target.sender_chat.id == m.chat.id):
            return await m.answer("Reply to a message with this command.")
        fp = rules.fingerprint(text) if rules.normalize(text) else None
        if command.command == "spam":
            if not target.sender_chat and await moderator.is_admin(m.chat.id, target.from_user.id):
                return await m.answer("I can't ban an admin.")
            return await moderator.ban(target, "marked as spam by admin", fp)
        if fp:
            await db.learn(fp, command.command)
        if command.command == "movie":
            return await moderator.redirect(target, delete=True)
        await moderator.learner.learn(text, "ham")
        await m.answer("Allowed.")

    async def ban(self, m: Message, command: CommandObject, moderator, db):
        """Reply with /ban reason, or /ban user_id reason. Does not teach the spam filter."""
        target = m.reply_to_message
        args = (command.args or "").split(maxsplit=1)
        if target and not (target.sender_chat and target.sender_chat.id == m.chat.id):
            user_id = (target.sender_chat or target.from_user).id
            reason = command.args or "banned by admin"
        elif args and args[0].isdigit():
            target, user_id = None, int(args[0])
            reason = args[1] if len(args) > 1 else "banned by admin"
        else:
            return await m.answer("Reply with /ban reason, or use /ban user_id reason")
        if await moderator.is_admin(m.chat.id, user_id):
            return await m.answer("I can't ban an admin.")
        if target:
            return await moderator.ban(target, reason, None)
        await m.bot.ban_chat_member(m.chat.id, user_id)
        await db.add_ban(m.chat.id, user_id, str(user_id), reason, None)
        await moderator.channel_log(f"<b>BANNED</b>\nID: <code>{user_id}</code>\nReason: {escape(reason)}")
        await m.answer("Banned.")

    async def unban(self, m: Message, command: CommandObject, config, moderator):
        try:
            user_id = int(command.args)
        except (TypeError, ValueError):
            return await m.answer("Use: /unban user_id")
        chats = config.chat_ids if m.chat.type == "private" else [m.chat.id]
        for chat in chats:
            await self._release(m, chat, user_id)
            await moderator.forgive(chat, user_id)
        await m.answer("Done.")

    async def _release(self, event, chat: int, user_id: int):
        bot = event.bot
        if user_id < 0:
            await bot.unban_chat_sender_chat(chat, user_id)
        else:
            member = await bot.get_chat_member(chat, user_id)
            if member.status == "kicked":
                await bot.unban_chat_member(chat, user_id, only_if_banned=True)
            elif member.status == "restricted":
                await bot.restrict_chat_member(chat, user_id, (await bot.get_chat(chat)).permissions)

    async def button(self, q: CallbackQuery, config, db, moderator):
        action, chat, user_id = q.data.split(":")
        chat, user_id = int(chat), int(user_id)
        if chat not in config.chat_ids or not await moderator.is_admin(chat, q.from_user.id):
            return await q.answer("Not allowed.", show_alert=True)
        if action == "ban":
            await q.bot.ban_chat_member(chat, user_id)
            await db.add_ban(chat, user_id, str(user_id), "confirmed by admin", None)
            await moderator.channel_log(f"<b>BAN CONFIRMED</b>\nID: <code>{user_id}</code>\nBy: {escape(q.from_user.full_name)}")
        else:
            await self._release(q, chat, user_id)
            await moderator.forgive(chat, user_id)
        await q.answer("Done")
        await q.message.edit_text(f"{escape(q.message.text)}\n\n✅ {action} by {escape(q.from_user.full_name)}")
