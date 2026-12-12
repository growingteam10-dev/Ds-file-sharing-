from pyrogram import Client, filters
import sys
import re
from datetime import datetime
import os, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

def _keep_alive():
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bot is alive")
        def log_message(self, *a):
            pass
    HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 10000))), H).serve_forever()

threading.Thread(target=_keep_alive, daemon=True).start()

from config import (
    API_HASH, APP_ID, BOT_TOKEN,
    TG_BOT_WORKERS, CHANNEL_ID, LOG_CHANNEL,
    OWNER_ID
)
from logger import get_logger
from helper.listenLib import ask, listen, listen_msg_handler, stop_callback, is_listen_msg_check
from helper.premium_emojis import tg_emoji
from pyrogram.handlers import MessageHandler, CallbackQueryHandler
from pyrogram.types import BotCommand, Message
from pyrogram.enums import MessageEntityType


logger = get_logger(__name__)


_SMALL_CAPS_TABLE = str.maketrans(
    "abcdefghijklmnopqrstuvwxyz",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)

_PATTERN = re.compile(r"\{[^}]*\}|<[^>]*>|[^{}<>]+")

def tr_small_caps(text: str) -> str:
    if not text:
        return ""

    return _PATTERN.sub(
        lambda m: (
            m.group()
            if m.group()[0] in "{<"
            else m.group().lower().translate(_SMALL_CAPS_TABLE)
        ),
        str(text),
    )

commands = {
    "start":         "ᴠᴇʀɪꜰʏ ᴛʜᴇ ʙᴏᴛ ɪꜱ ᴀᴄᴛɪᴠᴇ ᴀɴᴅ ʀᴇꜱᴘᴏɴᴅɪɴɢ ᴛᴏ ɪɴᴘᴜᴛ",
    "info":          "ʀᴇᴛʀɪᴇᴠᴇ ʏᴏᴜʀ ᴘᴇʀꜱᴏɴᴀʟ ᴀᴄᴄᴏᴜɴᴛ ᴅᴇᴛᴀɪʟꜱ ᴀɴᴅ ꜱᴛᴀᴛᴜꜱ",
    "get_credits":   "ᴄʜᴇᴄᴋ ʏᴏᴜʀ ᴄᴜʀʀᴇɴᴛ ʙᴀʟᴀɴᴄᴇ ᴏʀ ᴀᴄǫᴜɪʀᴇ ᴍᴏʀᴇ ᴜꜱᴇʀ ᴛᴏᴋᴇɴꜱ",
    "premium":       tr_small_caps("To Buy Premium or to check it price"),
    "logs":          "ᴇxᴛʀᴀᴄᴛ ᴀɴᴅ ᴠɪᴇᴡ ᴛʜᴇ ʙᴏᴛ ꜱʏꜱᴛᴇᴍ ᴀᴄᴛɪᴠɪᴛʏ ʀᴇᴄᴏʀᴅꜱ",
    "req":           "ɢᴇᴛ ꜱᴘᴇᴄɪꜰɪᴄ ʀᴇQᴜᴇꜱᴛ ʟɪɴᴋ ❲/req -100xxxx❳",
    "users":         "ᴅɪꜱᴘʟᴀʏ ᴀ ᴄᴏᴍᴘʀᴇʜᴇɴꜱɪᴠᴇ ʟɪꜱᴛ ᴏꜰ ᴀʟʟ ʀᴇɢɪꜱᴛᴇᴅ ᴜꜱᴇʀꜱ",
    "broadcast":     "ꜱᴇɴᴅ ᴀ ᴍᴀꜱꜱ ɴᴏᴛɪꜰɪᴄᴀᴛɪᴏɴ ᴛᴏ ᴀʟʟ ʙᴏᴛ ᴘᴀʀᴛɪᴄɪᴘᴀɴᴛꜱ",
    "ban":           "ᴘʀᴏʜɪʙɪᴛ ᴀ ꜱᴘᴇᴄɪꜰɪᴄ ᴜꜱᴇʀ ꜰʀᴏᴍ ᴜꜱɪɴɢ ʙᴏᴛ ꜱᴇʀᴠɪᴄᴇꜱ",
    "unban":         "ʀᴇꜱᴛᴏʀᴇ ꜱᴇʀᴠɪᴄᴇ ᴀᴄᴄᴇꜱꜱ ᴛᴏ ᴀ ᴘʀᴇᴠɪᴏᴜꜱʟʏ ʀᴇꜱᴛʀɪᴄᴛᴇᴅ ᴜꜱᴇʀ",
    "addadmin":      "ɢʀᴀɴᴛ ᴀᴅᴍɪɴɪꜱᴛʀᴀᴛɪᴠᴇ ᴘʀɪᴠɪʟᴇɢᴇꜱ ᴛᴏ ᴀ ɴᴇᴡ ᴍᴇᴍʙᴇʀ",
    "rmadmin":       tr_small_caps("To Remove Admins from DB"),
    "add_credits":   "ᴍᴀɴᴜᴀʟʟʏ ɪɴᴊᴇᴄᴛ ᴀᴅᴅɪᴛɪᴏɴᴀʟ ᴄʀᴇᴅɪᴛꜱ ᴛᴏ ᴀ ᴜꜱᴇʀ ᴀᴄᴄᴏᴜɴᴛ",
    "settings":      "ꜰᴇᴛᴄʜ ᴀɴᴅ ᴍᴏᴅɪꜰʏ ᴛʜᴇ ɢʟᴏʙᴀʟ ʙᴏᴛ ᴄᴏɴꜰɪɢᴜʀᴀᴛɪᴏɴ",
    "login":         "ᴘʀᴏᴄᴇꜱꜱ ᴀᴜᴛʜᴇɴᴛɪᴄᴀᴛɪᴏɴ ᴛᴏ ɢᴇɴᴇʀᴀᴛᴇ ᴀ ᴜꜱᴇʀ ꜱᴇꜱꜱɪᴏɴ ꜱᴛʀɪɴɢ",
    "generatelink":  "ᴄʀᴇᴀᴛᴇ ᴀ ɴᴇᴡ ᴜɴɪǫᴜᴇ ᴜʀʟ ꜰᴏʀ ᴅᴀᴛᴀ ᴅɪꜱᴛʀɪʙᴜᴛɪᴏɴ",
    "genlink":       "ᴀ ǫᴜɪᴄᴋ-ᴀᴄᴄᴇꜱꜱ ᴍᴇᴛʜᴏᴅ ᴛᴏ ᴏʙᴛᴀɪɴ ᴀ ꜱᴘᴇᴄɪꜰɪᴄ ʟɪɴᴋ",
    "batch":         "ᴘʀᴏᴄᴇꜱꜱ ᴀɴᴅ ɢᴇɴᴇʀᴀᴛᴇ ᴍᴜʟᴛɪᴘʟᴇ ʟɪɴᴋꜱ ɪɴ ᴀ ꜱɪɴɢʟᴇ ᴀᴄᴛɪᴏɴ",
    "addpremium":    "ᴜᴘɢʀᴀᴅᴇ ᴀ ᴜꜱᴇʀ ᴛᴏ ᴘʀᴇᴍɪᴜᴍ ꜱᴛᴀᴛᴜꜱ ɪᴍᴍᴇᴅɪᴀᴛᴇʟʏ",
    "rm_premium":   "ʀᴇᴍᴏᴠᴇ ᴇʟɪᴛᴇ ᴀᴄᴄᴇꜱꜱ ꜰʀᴏᴍ ꜱᴘᴇᴄɪꜰɪᴇᴅ ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀ",
    "premium_users": "ꜰᴇᴛᴄʜ ᴀ ʟɪꜱᴛ ᴏꜰ ᴀʟʟ ᴜꜱᴇʀꜱ ᴡɪᴛʜ ᴀᴄᴛɪᴠᴇ ᴘʀᴇᴍɪᴜᴍ ᴘʟᴀɴꜱ",
    "update":        tr_small_caps("To Update Code from Github"),
    "style":         tr_small_caps("To Change Text into Stylish Font Text")
}



class FileSharingBot(Client):
    def __init__(self):
        self.pre_emjoi = False
        super().__init__(
            name="Bot",
            api_hash=API_HASH,
            api_id=APP_ID,
            plugins={
                "root": "plugins"
            },
            workers=TG_BOT_WORKERS,
            bot_token=BOT_TOKEN,
            in_memory=True
        )

    async def test_db_channel(self) -> None:
        try:
            db_channel = await self.get_chat(CHANNEL_ID)
            self.db_channel = db_channel
            test = await self.send_message(chat_id = CHANNEL_ID, text = "Test Message")
            await test.delete()

            try:
                await self.send_message(
                    LOG_CHANNEL,
                    f"<b>Bot Started!</b>\n\n<b>Bot:</b> @{self.username}"
                )
            except Exception:
                pass

        except Exception as e:
            logger.warning(e)
            logger.warning(( #noqa
                "Make Sure bot is Admin in DB Channel,"
                f"and Double check the CHANNEL_ID Value, Current Value {CHANNEL_ID}"
            ))
            sys.exit()

        return

    async def has_custom_emoji(self, message: Message) -> bool:
        stored = await self.get_messages(message.chat.id, message.id)
        entities = stored.entities or []

        return any(e.type == MessageEntityType.CUSTOM_EMOJI for e in entities)

    async def test_emoji(self, msg: Message | None = None, em_id: int | str | None = None) -> None:
        try:
            _txt = (
                tg_emoji("post_settings", '💋') +
                "<b> ➲ ʜᴇʏ ʙᴀʙʏ! ɪ ᴀᴍ ʀᴇ-sᴛᴀʀᴛᴇᴅ ᴀɢᴀɪɴ </b>" +
                tg_emoji("post_settings", '💋')
            )

            if msg:
                message = await msg.reply(_txt)
            else:
                message = await self.send_message(OWNER_ID, _txt)

            self.pre_emjoi = await self.has_custom_emoji(message)
            logger.warning(f"[Bot] Can Send Premium Emjoi: {self.pre_emjoi}")
        except Exception as er:
            logger.exception(er)


    async def start(self, *args, **kwargs):
        await super().start(*args, **kwargs)

        self.usr_bot_me = await self.get_me()
        self.uptime = datetime.now()
        self.username = self.usr_bot_me.username

        await self.test_db_channel()
        await self.test_emoji()
        self.add_handler(MessageHandler(listen_msg_handler,  is_listen_msg_check))
        self.add_handler(CallbackQueryHandler(stop_callback, filters.regex('stop')))
        await self.set_bot_commands([BotCommand(cmd, desc) for cmd, desc in commands.items()])


        logger.info(f"@{self.username} Bot Running..!")


    async def listen(self, *args, filters, **kwargs):
       return await listen(*args, filters_=filters, **kwargs)


    async def ask(self, *args, filters, **kwargs):
        return await ask(self, *args, filters_=filters, **kwargs)

    async def stop(self, *args, **kwargs):


        try:
            await self.send_message(
                LOG_CHANNEL,
                f"<b>Bot Stopped!</b>\n\n<b>Bot:</b> @{self.username}"
            )
        except Exception:
            pass

        logger.info("Bot stopped.")
        await super().stop(*args, **kwargs)


Bot = FileSharingBot()
