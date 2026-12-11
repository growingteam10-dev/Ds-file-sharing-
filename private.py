
from pyrogram import filters
from pyrogram.types import  Message
from bot import Bot
from config import OWNER_ID
from helper.database import shanks_db
from helper.helper_func import igrone_error, retry_on_flood
from logger import get_logger
from FORMATS import ERROR_MSG, SUCESS_MSG


user_job_stuff = {}
logger = get_logger(__name__)



async def add_channels_stuff_(client, message: Message):
  try:
    fsb_channels = await shanks_db.get_all_fsb()
    if not isinstance(fsb_channels, list):
      fsb_channels = [fsb_channels]

    if message.forward_from_chat:
      if message.forward_from_chat.id in fsb_channels:
        await retry_on_flood(message.reply_text)(ERROR_MSG)
        return

      await shanks_db.add_fsb(message.forward_from_chat.id)
      await retry_on_flood(message.reply_text)(SUCESS_MSG)
      return

    if message.text.startswith("-100"):
      if int(message.text) in fsb_channels:
        await retry_on_flood(message.reply_text)(ERROR_MSG)
        return

      await shanks_db.add_fsb(int(message.text))
      await retry_on_flood(message.reply_text)(SUCESS_MSG)
      return

    if message.text.startswith("@"):
      username = message.text.replace("@", "")
      channel = await igrone_error(client.get_chat)(username)

      if not channel or channel.id in fsb_channels:
        await retry_on_flood(message.reply_text)(ERROR_MSG)
        return

      await shanks_db.add_fsb(channel.id)
      await retry_on_flood(message.reply_text)(SUCESS_MSG)
      return

    await retry_on_flood(message.reply_text)("__Please forward a channel post or send channel id or username.__")
  except Exception as e:
    logger.exception(e)
    await retry_on_flood(message.reply_text)(f"__Something went wrong.__: `{e}`")


async def add_shortners_stuff_(client, message: Message):
  try:
    shortners = await shanks_db.get_shornters()
    if not isinstance(shortners, list):
      shortners = [shortners]

    if message.text.startswith("https://"):
      if message.text in shortners:
        await retry_on_flood(message.reply_text)(ERROR_MSG)
        return

      await shanks_db.update_shornters(message.text)
      await retry_on_flood(message.reply_text)(SUCESS_MSG)
      return

    if len(message.text.split(" ", 1)) == 2:
      shornter_domain, shornter_api = message.text.split(" ", 1)
      if shornter_domain.startswith("https://"):
        shornter_domain = shornter_domain.replace("https://", "")

      shornter_api_url = f"https://{shornter_domain}/api?api={shornter_api}&url="
      shornter_api_url += "{}"
      if shornter_api_url in shortners:
        await retry_on_flood(message.reply_text)(ERROR_MSG)
        return

      await shanks_db.update_shornters(shornter_api_url)
      await retry_on_flood(message.reply_text)(SUCESS_MSG)
      return

    if message.text == "/cancel":
      del user_job_stuff[message.from_user.id]
      await retry_on_flood(message.reply_text)("__Cancelled.__")
      return

    await retry_on_flood(message.reply_text)("__Please send shortner link.__")
  except Exception as e:
    logger.exception(e)
    await retry_on_flood(message.reply_text)(f"__Something went wrong.__: `{e}`")


CANCEL_CMDS = ("/stop", "/cancel")
BASE_FILTER = filters.private & (filters.text | filters.forwarded)


async def is_to_listen_(flt, client, update):
    try:
        if not await BASE_FILTER(client, update):
            return False

        user = update.from_user
        if not user:
            return False

        state = user_job_stuff.get(user.id)
        if not state or not state.get("mode"):
            return False

        admins = await shanks_db.get_admins()
        if user.id != OWNER_ID and user.id not in admins:
            return False

        text = update.text or ""
        cond =  text.startswith("/") and text.split(maxsplit=1)[0].lower() not in CANCEL_CMDS
        return not cond
    except Exception:
        logger.exception("is_to_listen_ failed")
        return False  # fail closed


is_listen_check = filters.create(is_to_listen_)

@Bot.on_message(BASE_FILTER & is_listen_check)
async def private_(client, message: Message):
  if message.from_user.id not in user_job_stuff:
    return message.continue_propagation()

  mode = user_job_stuff[message.from_user.id].get("mode", None)
  if not mode:
    return message.continue_propagation()

  try:
    if mode.text in ("/stop", "/cancel"):
      del user_job_stuff[message.from_user.id]
      await retry_on_flood(message.reply_text)("__Cancelled.__")
      return
  except Exception:
    pass

  if mode == "add_channels":
    await add_channels_stuff_(client, message)
  elif mode == "add_shortners":
    await add_shortners_stuff_(client, message)
