from asyncio import Event, wait_for, sleep as asleep, TimeoutError as AsyncTimeoutError
from threading import Lock
from time import monotonic

from pyrogram import filters
from pyrogram.types import Message, CallbackQuery
from pyrogram.errors import FloodWait

try:
  from logger import get_logger
  logger = get_logger(__name__)

except Exception:
  import logging
  logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
  )
  logger = logging.getLogger(__name__)
  logger.setLevel(logging.INFO)


listen_dict: dict[int, tuple] = {}
msg_store: dict[int, Message | list[Message]] = {}
channel_cache: dict[int, tuple] = {}
TIME_LIMIT_ = 1 * 60 * 60
_LOCK_ = Lock()


def set_cache(key, value, time_limit: int = TIME_LIMIT_):
    with _LOCK_:
        channel_cache[key] = (value, monotonic() + time_limit)


def remove_cache(key):
    with _LOCK_:
        channel_cache.pop(key, None)


def get_cache(key):
    with _LOCK_:
        data = channel_cache.get(key)

        if not data:
            return None

        value, expires = data

        if monotonic() >= expires:
            channel_cache.pop(key, None)
            return None

        return value

def startswith_in_cache(key: str) -> bool:
    if not key:
        return False

    return any(str(i).startswith(key) for i in list(channel_cache.keys()))

def remove_old_cache():
    try:
            with _LOCK_:
                now = monotonic()
                expired = [k for k, (_, exp) in channel_cache.items() if now >= exp]
                for k in expired:
                    channel_cache.pop(k, None)
    except Exception as er:
            logger.exception(er)




async def get_chat_info(client, channel_id):
    key = f"C:{channel_id}"
    if key not in channel_cache:
        try:
            chat_info = await client.get_chat(channel_id)
            set_cache(key, chat_info)
            return chat_info
        except Exception as er:
            logger.exception(er)
            return

    return get_cache(key)


async def get_channel_member_count(client, channel_id: int) -> str :
    key = f"M:{channel_id}"
    if key in channel_cache:
        c = get_cache(key)
        return c if c else "Private"

    try:
        count = await client.get_chat_members_count(channel_id)
        count_str = str(count)
        set_cache(key, count_str,  4*60)
        return count_str
    except Exception as e:
        logger.exception(f"Error getting member count for channel {channel_id}: {e}")
        return "Private"

class DoubleListen(Exception):
    def __init__(self, *args: object) -> None:
        super().__init__(*args)

async def ask(
    client,
    user_id: int,
    filters_: filters.Filter | None = None,
    timeout: int = 80,
    delete_msg: bool = False,
    batch: bool = False,
    **kwargs
) -> Message | list[Message]:
    if user_id in listen_dict:
        raise DoubleListen()

    sts = None
    try:
        if isinstance(client, Message):
            sts = await client.reply(**kwargs)
        elif isinstance(client, CallbackQuery):
            sts = await client.message.reply(**kwargs)
        else:
            sts = await client.send_message(chat_id=user_id, **kwargs)

        return await listen(user_id, filters_, timeout, batch=batch)
    finally:
        if delete_msg and sts:
            await sts.delete()


async def safe_reply(msg: Message, text: str):
    for _ in range(3):
        try:
            return await msg.reply_text(text)
        except FloodWait as er:
            await asleep(er.value)
            continue
        except Exception as er:
            print(er)
            break


async def listen(
    user_id: int,
    filters_: filters.Filter | None = None,
    timeout: int = 80,
    batch: bool = False,
) -> Message | list[Message]:
    if user_id in listen_dict:
        raise DoubleListen()

    event = Event()
    listen_dict[user_id] = (event, filters_, batch)
    if batch:
        msg_store[user_id] = []

    try:
        await wait_for(event.wait(), timeout=timeout)
    except AsyncTimeoutError:
        if not batch:
            raise
    finally:
        listen_dict.pop(user_id, None)

    if batch:
        return msg_store.pop(user_id, [])

    return msg_store.pop(user_id, None)


async def _check_listen_message(event, message: Message):
    try:
        # /cancel should only trigger on actual typed text, not a default fallback
        if message.text == "/cancel":
            event.set()
            return

        # Build a meaningful preview covering forwards, captions, media, etc.
        if message.forward_from_chat:
            title = getattr(message.forward_from_chat, "title", None) or message.forward_from_chat.id
            preview = f"Forwarded from: {title}"

        elif message.forward_from:
            preview = f"Forwarded from: {message.forward_from.first_name or message.forward_from.id}"

        elif message.text:
            preview = message.text

        elif message.caption:
            preview = message.caption

        elif message.media:
            preview = f"[{message.media.value}]"  # e.g. photo, document, video
        else:
            preview = "Your Message"


        await safe_reply(message, f'<b>Received: {preview}</b>')
    except Exception as er:
        logger.exception(er)

async def listen_msg_handler(client, message: Message):
    user_id = message.from_user.id
    if user_id not in listen_dict:
        return message.continue_propagation()

    listener = listen_dict.get(user_id)
    if not listener:
        return message.continue_propagation()


    try:
        event, filter_, batch = listener
        if filter_ and not await filter_(client, message):
            return message.continue_propagation()
    except Exception:
        logger.exception("Got Issue")
        return message.continue_propagation()

    if batch:
        await _check_listen_message(event, message)
        msg_store.setdefault(user_id, []).append(message)
        return


    msg_store[user_id] = message
    event.set()

async def is_to_msg_listen_(flt, client, update):
    try:
        if not await filters.private(client, update):
            return False

        user = update.from_user
        if not user:
            return False

        lz = listen_dict.get(user.id)
        if not lz:
            return False

        try:
            _, filter_, _ = lz
            if filter_ and not await filter_(client, update):
                return False
        except Exception:
            logger.exception("Got Issue")
            return False

        return True

    except Exception:
        logger.exception("is_to_listen_ failed")
        return False  # fail closed


is_listen_msg_check = filters.create(is_to_msg_listen_)

async def stop_callback(_, callback: CallbackQuery):
    user_id = callback.from_user.id
    listener = listen_dict.get(user_id)
    if not listener:
        await callback.message.delete()
        return await callback.answer('Already Remove from Cache, Try Again')

    event, _, _ = listener
    event.set()
    try:
        await callback.answer('Stopped')
    except Exception:
        pass
