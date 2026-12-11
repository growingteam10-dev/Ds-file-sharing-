from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions
from .database import shanks_db
from aiohttp import ClientSession
import asyncio
import random
from logger import get_logger
import string
import secrets

from .helper_func import simple_encode as encode, retry_on_flood, tr_small_caps, ButtonStyle
from FORMATS import SHORNTER_MSG_FORMAT, SHORNTER_TIME_FORMAT, SHORNTER_CREDIT_FORMAT, PICS, BYPASS_TXT
from config import Tutorial, BYPASS_URL, ADMIN_KEY

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------

def get_shornter_button(shornter_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                tr_small_caps("• Click Here •"),
                url=shornter_link,
                style=ButtonStyle.PRIMARY
            )
        ],
        [
            InlineKeyboardButton(
                tr_small_caps("• Membership •"),
                callback_data="buy_premuim",
                style=ButtonStyle.SUCCESS
            ),
            InlineKeyboardButton(
                tr_small_caps("• Tutorial •"),
                url=Tutorial,
                style=ButtonStyle.SUCCESS
            ),
        ],
        [
            InlineKeyboardButton(
                tr_small_caps(" • Close • "),
                callback_data="close",
                style=ButtonStyle.DANGER
            )
        ],
    ])


# ---------------------------------------------------------------------------
# URL shortening
# ---------------------------------------------------------------------------
async def fetch_shornter_link(url: str) -> str | None:
    """Shorten `url` via a randomly selected shortener, then protect it."""
    shorter_link = url # if it fail
    try:
        shorteners = await shanks_db.get_shornters()
        if not shorteners:
            logger.error("No shortener services available")
            return None


        shortener_template = random.choice(shorteners)
        request_url = shortener_template.format(url)

        async with ClientSession() as session:
            # Step 1 — shorten
            async with session.get(
                request_url, headers={
                    "Content-Type": "application/json",
                    "User-Agent": (
                        "Mozilla/5.0 (Linux; Android 16; Pixel 9)"
                        "AppleWebKit/537.36 (KHTML, like Gecko)"
                        "Chrome/143.0.12.45 Mobile Safari/537.36"
                    )
                }
            ) as response:
                response.raise_for_status()

                rdata = await response.json()
                shorter_link: str | None = rdata.get("shortenedUrl")

                if not shorter_link:
                    logger.error("No shortened URL in response")
                    return None

                shorter_link = str(shorter_link)

            if not (BYPASS_URL and ADMIN_KEY):
                return shorter_link

            # Step 2 — protect
            protect_url = BYPASS_URL + "/api/protect"
            headers = {
                "x-admin-key": ADMIN_KEY,
                "Content-Type": "application/json",
            }
            payload = {"url": shorter_link}

            try:
                async with session.post(protect_url, headers=headers, json=payload) as resp:
                    resp.raise_for_status()
                    pdata = await resp.json()

                    if pdata.get("code"):
                        shorter_link = f"{BYPASS_URL}/view?c={pdata['code']}"
                    else:
                        logger.warning("No protection code in response — using original shortened URL")

            except Exception as er:
                logger.exception(f"Failed to protect URL: {er}")


    except Exception as er:
        logger.exception(f"URL shortening failed: {er}")


    logger.debug(f"Final shortened URL: {shorter_link}")
    return shorter_link if shorter_link else url


# ---------------------------------------------------------------------------
# Token generation
# ---------------------------------------------------------------------------

_TOKEN_CHARSET = string.ascii_letters + string.digits

def generate_random_alphanumeric(length: int = 12) -> str:
    """Generate a cryptographically random alphanumeric token."""
    return ''.join(secrets.choice(_TOKEN_CHARSET) for _ in range(length))


async def generate_new_token() -> str:
    """Generate a unique token not already present in the DB."""
    while True:
        token = generate_random_alphanumeric()
        if not await shanks_db.get_token(token):
            return token


# ---------------------------------------------------------------------------
# Message senders
# ---------------------------------------------------------------------------

async def send_shornter_msg(message, shornter_link: str, bypass_: bool = False):
    shornter_mode, shornter_credit, time_limit = await asyncio.gather(
        shanks_db.get_settings("shortner_mode"),
        shanks_db.get_settings("shortner_credit"),
        shanks_db.get_settings("sh_time_limit"),
    )

    if bypass_:
        shornter_msg = BYPASS_TXT

    elif "credit" in str(shornter_mode):
        shornter_msg = SHORNTER_CREDIT_FORMAT

    elif "per_link" in str(shornter_mode):
        shornter_msg = SHORNTER_MSG_FORMAT

    else:
        shornter_msg = SHORNTER_TIME_FORMAT

    shornter_msg = tr_small_caps(shornter_msg).format(
        first=message.from_user.first_name,
        last=message.from_user.last_name,
        username=(
            None if not message.from_user.username
            else '@' + message.from_user.username
        ),
        mention=message.from_user.mention,
        id=message.from_user.id,
        time_limit=str(time_limit),
        credit=str(shornter_credit),
    )


    rand_pic = random.choice(PICS) if PICS else None
    if rand_pic:
        try:
            await retry_on_flood(message.reply)(
                link_preview_options=LinkPreviewOptions(
                    url=rand_pic, show_above_text=True
                ),
                text=shornter_msg,
                reply_markup=get_shornter_button(shornter_link),
                protect_content=True,
            )
        except Exception:
            await retry_on_flood(message.reply_text)(
                text=shornter_msg,
                reply_markup=get_shornter_button(shornter_link),
                protect_content=True,
            )
        return

    await retry_on_flood(message.reply_text)(
        text=shornter_msg,
        reply_markup=get_shornter_button(shornter_link),
        protect_content=True,
    )




# ---------------------------------------------------------------------------
# Token lifecycle
# ---------------------------------------------------------------------------

async def send_user_old_token(
    client,
    message,
    token_data: dict,
    bypass_: bool = False,
):
    old_token = token_data.get("_id", "")

    try:
        time_token_use = int(token_data.get("time_use", 1))
    except (TypeError, ValueError):
        time_token_use = 1

    if not bypass_:
        time_token_use += 1

    new_token = await generate_new_token()
    encode_string = await encode(f"tk:{new_token}")
    raw_link = f"https://t.me/{client.username}?start={encode_string}"

    shornter_link = await fetch_shornter_link(raw_link)
    if not shornter_link:
        return


    await shanks_db.change_token(
        old_token=old_token,
        new_token=new_token,
        time_use=time_token_use,
        shornter_link=shornter_link,
    )
    await shanks_db.delete_token(old_token)

    await send_shornter_msg(message, shornter_link, bypass_)
    return


async def new_token_system(
    message,
    decode_string: str,
    username: str,
):
    decode_string = decode_string.replace("s-", "do-")
    refer_link = await encode(decode_string)

    token_in_db = await shanks_db.find_token(message.from_user.id, refer_link)

    shornter_link: str | None = None

    if token_in_db:
        new_token = token_in_db.get("_id", "")
        shornter_link = token_in_db.get("shornter_link") or None

        if shornter_link:
            await shanks_db.token_change_created_at(new_token)
        else:
            logger.warning(f"Token {new_token} has no shortener link — regenerating")
            token_in_db = None

    if not token_in_db:
        new_token = await generate_new_token()
        encode_string = await encode(f"tk:{new_token}")
        raw_link = f"https://t.me/{username}?start={encode_string}"

        shornter_link = await fetch_shornter_link(raw_link)

        if not shornter_link:
            return

        await shanks_db.add_token(
            new_token,
            message.from_user.id,
            refer_link=refer_link,
            time_use=1,
            shornter_link=shornter_link,
        )

    if not shornter_link:
        return

    await send_shornter_msg(message, shornter_link)
    return
