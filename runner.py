from .database import shanks_db
from time import time as current_time
from logger import get_logger
from bot import Bot, LOG_CHANNEL
from .helper_func import retry_on_flood, igrone_error, tr_small_caps
import asyncio
from datetime import datetime

from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.enums import ButtonStyle as BS



logger = get_logger(__name__)
_SEM = asyncio.Semaphore(20)


# ---------------------------------------------------------------------------
# Notification helper
# ---------------------------------------------------------------------------

@igrone_error
async def send_message_to_user(
    user_id: int, buy_date: str | None = None, expire_date: str | None = None
) -> None:
    text = tr_small_caps(
        "<blockquote><b><i>Your Premium subscription has expired. \n"
    )
    if buy_date:
        text += tr_small_caps(f"➤ Buy Date : {buy_date} \n")

    if expire_date:
        text += tr_small_caps(f"➤ Expire Date : {expire_date} \n")

    text ++ tr_small_caps("Thank you for choosing our premium service</i></b></blockquote>")
    await retry_on_flood(Bot.send_message)(
        user_id,
        text,
        reply_markup=InlineKeyboardMarkup([
            [ InlineKeyboardButton(tr_small_caps("• Buy Premium •"), callback_data="buy_premuim", style=BS.PRIMARY ) ],
            [

                InlineKeyboardButton(tr_small_caps(" 🔒 Close "), callback_data="close", style=BS.DANGER)
            ]
        ])
    )


# ---------------------------------------------------------------------------
# Per-user expiry checks
# ---------------------------------------------------------------------------
async def check_premuim(user_id: int, premuin_stats: dict | None = None) -> None:
    """Expire premium if the stored timestamp has passed."""
    try:
        if premuin_stats is None:
            premuin_stats = await shanks_db.get_premuim(user_id)

        if not premuin_stats:
            return

        expire_date = premuin_stats.get('expire_date')
        if expire_date:
            expire_dt = datetime.strptime(expire_date, "%Y-%m-%d %H:%M:%S")

            if datetime.now() > expire_dt:
                await asyncio.gather(
                    shanks_db.rm_premuim(user_id),
                    send_message_to_user(
                        user_id,
                        premuin_stats.get('buy_date'),
                        expire_date
                    ),
                )

        try:
            expired_at = float(premuin_stats.get("expire", 0))
        except (TypeError, ValueError):
            expired_at = 0.0

        if expired_at == 0.0:
            return

        if expired_at < current_time():
            await asyncio.gather(
                shanks_db.rm_premuim(user_id),
                send_message_to_user(user_id),
            )



    except Exception as e:
        logger.exception(f"check_premuim({user_id}): {e}")
        await retry_on_flood(Bot.send_message)(
            LOG_CHANNEL,
            f"<b>Error at check_premuim :- <code>{e}</code></b>"
        )


async def check_verify(user_id: int, verify_stats: dict | None = None) -> None:
    """Expire verification token if the stored timestamp has passed."""
    try:
        if verify_stats is None:
            verify_stats = await shanks_db.get_verfiy(user_id)

        if not verify_stats:
            return

        try:
            expired_at = float(verify_stats.get("expire", 0))
        except (TypeError, ValueError):
            expired_at = 0.0

        if expired_at == 0:
            return

        if expired_at < current_time():
            await shanks_db.update_verfiy(user_id, 0, False)

    except Exception as e:
        logger.exception(f"check_verify({user_id}): {e}")
        await retry_on_flood(Bot.send_message)(
            LOG_CHANNEL,
            f"<b>Error at check_verify :- <code>{e}</code></b>"
        )



# ---------------------------------------------------------------------------
# Per-user task
# ---------------------------------------------------------------------------
async def process_user(
    user_id: int,
    rotating_credits: int | None,
) -> None:
    """
    Handle one user's expiry checks and rotating-credit top-up.
    All DB calls for a single user run concurrently where possible.
    """
    async with _SEM:
        try:
            premium_stats, verify_stats, user_credits_raw = await asyncio.gather(
                shanks_db.get_premuim(user_id),
                shanks_db.get_verfiy(user_id),
                shanks_db.get_credits(user_id),
            )

            tasks = []

            # Queue expiry checks only when a live record exists
            if premium_stats and premium_stats.get("expire"):
                tasks.append(check_premuim(user_id, premium_stats))

            if verify_stats and verify_stats.get("expire"):
                tasks.append(check_verify(user_id, verify_stats))

            if rotating_credits:
                try:
                    user_credits = int(user_credits_raw) if user_credits_raw is not None else None
                except (TypeError, ValueError):
                    user_credits = None

                if user_credits is not None and user_credits == 0:
                    tasks.append(shanks_db.add_credits(user_id, rotating_credits))

            if tasks:
                await asyncio.gather(*tasks)

        except Exception as e:
            logger.exception(f"process_user({user_id}): {e}")


# ---------------------------------------------------------------------------
# Main runner loop
# ---------------------------------------------------------------------------
async def runner() -> None:
    logger.info("Runner started")
    await shanks_db.ensure_indexes()

    while True:
        try:
            try:
                rotating_credits_raw = await shanks_db.get_settings("rotaing_credits")
                rotating_credits = int(rotating_credits_raw) if rotating_credits_raw else None
            except (TypeError, ValueError):
                rotating_credits = None

            all_users: list[int] = await shanks_db.full_userbase()
            logger.info(f"Runner cycle: processing {len(all_users)} users")


            BATCH = 100
            for i in range(0, len(all_users), BATCH):
                batch = all_users[i:i + BATCH]
                await asyncio.gather(
                    *(process_user(uid, rotating_credits) for uid in batch),
                    return_exceptions=True,
                )

            logger.info("Runner cycle complete")

        except Exception as e:
            logger.exception(f"Runner top-level error: {e}")

        finally:
            await asyncio.sleep(300)
