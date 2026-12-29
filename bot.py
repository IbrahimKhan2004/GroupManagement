"""Entry point: python bot.py"""
import asyncio
import logging
from logging.handlers import RotatingFileHandler

from aiohttp import web
from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.types import Message

from admin import AdminPanel
from config import LOG_FILE, Config
from db import Database
from moderator import Moderator
from services import Services


class GroupManagerBot:
    def __init__(self):
        self.config = Config()
        self.bot = Bot(self.config.bot_token, default=DefaultBotProperties(parse_mode="HTML"))
        self.db = Database(self.config.mongo_uri)
        self.services = Services(self.config)
        self.moderator = Moderator(self.bot, self.config, self.db, self.services)
        self.dp = Dispatcher(config=self.config, db=self.db, moderator=self.moderator)

        messages = Router()
        messages.message.register(self.on_message)
        messages.edited_message.register(self.on_edit)
        self.dp.include_routers(AdminPanel().router, messages)  # order matters: admin first

    async def on_message(self, message: Message):
        await self.moderator.handle(message)

    async def on_edit(self, message: Message):
        await self.moderator.handle(message, edited=True)

    async def health_server(self):
        """Hosts like Render expect an open port."""
        app = web.Application()
        app.router.add_get("/{_:(health)?}", lambda _: web.Response(text="ok"))
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", self.config.port).start()
        return runner

    async def run(self):
        await self.db.setup()
        for key, value in (await self.db.load_settings()).items():
            if key in self.config.values:
                self.config.values[key] = value
        await self.services.start()
        runner = await self.health_server()
        cleanup = asyncio.create_task(self.moderator.cleanup_loop())
        try:
            await self.dp.start_polling(self.bot, allowed_updates=self.dp.resolve_used_update_types())
        finally:
            cleanup.cancel()
            await runner.cleanup()
            await self.services.close()
            await self.db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(), RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=1)])
    asyncio.run(GroupManagerBot().run())
