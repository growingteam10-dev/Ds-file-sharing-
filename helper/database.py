from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import UpdateOne
from config import DB_URL, DB_NAME
import time
from asyncio import Lock
from logger import get_logger

logger = get_logger(__name__)
database_data_setting = {
    "auto_delete": False,
    "auto_delete_time": 0,
    "custom_caption": None,
    "protect_content": False,
    "disable_channel_button": False,
    "free_credits": 0,
    "rotaing_credits": 0,
    "shortner_credit": 0,
    "shortner_mode": "",
    "sh_time_limit": 0,
    "multi_shornter": 0,
}

_ID = {"_id": 1}


def new_user(_id, credits: int = 0):
    return {
        "_id": _id,
        "credits": credits,
        "is_ban": False,
        "verfiy_status": {"is_verify": False, "expire": 0},
        "premuim_status": {
            "is_premuim": False,
            "expire": 0,
            "buy_date": None,
            "expire_date": None
        },
    }


class AsyncDB:
    __slots__ = (
        "user_data", "bsettings", "fsettings", "token", "channels",
        "_settings", "_settings_ready", "_settings_lock"
    )

    def __init__(self):
        db = AsyncIOMotorClient(DB_URL)[DB_NAME]
        self.user_data = db["user"]
        self.bsettings = db["settings"]
        self.fsettings = db["channels"]  # Channel Settings
        self.token = db["tokens"]        # Token System

        self._settings = {}              # in-memory settings cache
        self._settings_ready = False
        self._settings_lock = Lock()

    async def ensure_indexes(self):
        """Call once at startup (e.g. after bot starts)."""
        await self.token.create_index([("user_id", 1), ("refer_link", 1)])
        await self.token.create_index("user_id")
        await self.user_data.create_index("premuim_status.is_premuim", sparse=True)

    """ Payment System """
    async def update_pay(self, pay_name: str, pay_url: str):
        await self.bsettings.update_one(
            {"_id": "Payment"},
            {"$set": {"pays": {pay_name: pay_url}}},
            upsert=True,
        )

    async def update_pay_batch(self, pays: list[list]):
        await self.bsettings.bulk_write(
            [
                UpdateOne(
                    {"_id": "Payment"},
                    {"$set": {"pays": { str(pay[0]).strip() : str(pay[1]).strip()}}},
                    upsert=True
                )
                for pay in pays
                if len(pay) == 2

            ],
            ordered=False,
        )

    async def remove_pay(self, pay_name: str):
        await self.bsettings.update_one(
            {"_id": "Payment"},
            {"$unset": {f"pays.{pay_name}": ""}},
        )
    async def remove_all_pay(self):
        await self.bsettings.update_one(
            {"_id": "Payment"},
            {"$set": {"pays": {}}},
            upsert=True,
        )

    async def get_pay(self) -> dict | None:
        r = await self.bsettings.find_one({"_id": "Payment"})
        if not r:
            return None

        logger.info(r)
        return r.get('pays')


    async def get_pay_url(self, pay_name: str):
        doc = await self.bsettings.find_one(
            {"_id": "Payment"},
            {f"pays.{pay_name}": 1},
        )
        return doc.get("pays", {}).get(pay_name, {}).get("Url") if doc else None


    """ Users """
    async def present_user(self, user_id: int) -> bool:
        return await self.user_data.find_one({"_id": user_id}, _ID) is not None

    async def add_user(self, user_id: int):
        if await self.present_user(user_id):
            return
        try:
            credits = int(await self.get_settings("free_credits"))
        except Exception:
            credits = 0

        await self.user_data.update_one(
            {"_id": user_id},
            {"$setOnInsert": new_user(user_id, credits)},
            upsert=True,
        )

    async def full_userbase(self):
        return [d["_id"] async for d in self.user_data.find({}, _ID)]

    async def del_user(self, user_id: int):
        await self.user_data.delete_one({"_id": user_id})

    """ Credits System """
    async def add_credits(self, user_id: int, credits: int):
        await self.user_data.update_one(
            {"_id": user_id}, {"$inc": {"credits": credits}}, upsert=True
        )

    async def get_credits(self, user_id: int) -> int:
        u = await self.user_data.find_one({"_id": user_id}, {"credits": 1})
        return u.get("credits", 0) if u else 0

    """ User Ban System """
    async def update_ban_user(self, user_id: int, ban_status: bool):
        await self.user_data.update_one(
            {"_id": user_id}, {"$set": {"is_ban": ban_status}}, upsert=True
        )

    async def get_ban_status(self, user_id: int) -> bool:
        u = await self.user_data.find_one({"_id": user_id}, {"is_ban": 1})
        return bool(u.get("is_ban", False)) if u else False

    """ Premuim System """
    async def get_premuims(self):
        return [
            d["_id"]
            async for d in self.user_data.find(
                {"premuim_status.is_premuim": True}, _ID
            )
        ]

    async def update_premuim(
        self, user_id: int, expire: float,
        buy_date: str, expire_date: str,
        is_premuim: bool = True
    ):
        await self.user_data.update_one(
            {"_id": user_id},
            {"$set": {
                "premuim_status.is_premuim": is_premuim,
                "premuim_status.expire": expire,
                "premuim_status.buy_date": buy_date,
                "premuim_status.expire_date": expire_date,
            }},
            upsert=True,
        )

    async def rm_premuim(self, user_id: int):
        await self.user_data.update_one(
            {"_id": user_id},
            {"$set": {
                "premuim_status.is_premuim": False,
                "premuim_status.expire": 0,
                "premuim_status.buy_date": None,
                "premuim_status.expire_date": None,
            }},
            upsert=True,
        )

    async def get_premuim(self, user_id: int):
        u = await self.user_data.find_one({"_id": user_id}, {"premuim_status": 1})
        return u.get("premuim_status", {}) if u else {}

    async def is_premuim(self, user_id: int) -> bool:
        u = await self.user_data.find_one({"_id": user_id}, {"premuim_status": 1})
        if u is None:
            await self.add_user(user_id)
            return False

        return bool(u.get("premuim_status", {}).get("is_premuim", False))

    """ Verify System """
    async def get_verfiy(self, user_id: int):
        u = await self.user_data.find_one({"_id": user_id}, {"verfiy_status": 1})
        if u is None:
            await self.add_user(user_id)
            return {}
        return u.get("verfiy_status", {})

    async def update_verfiy(self, user_id: int, expire: float, is_verify: bool = True):
        # upsert already creates the user; no separate present/add round trips
        await self.user_data.update_one(
            {"_id": user_id},
            {"$set": {
                "verfiy_status.is_verify": is_verify,
                "verfiy_status.expire": expire,
            }},
            upsert=True,
        )

    async def is_verify(self, user_id: int) -> bool:
        return bool((await self.get_verfiy(user_id)).get("is_verify", False))

    """ Admins """
    async def add_admin(self, admins: int):
        await self.bsettings.update_one(
            {"_id": "admins"}, {"$addToSet": {"admins": admins}}, upsert=True
        )

    async def delete_admin(self, admins: int):
        await self.bsettings.update_one({"_id": "admins"}, {"$pull": {"admins": admins}})

    async def get_admins(self):
        d = await self.bsettings.find_one({"_id": "admins"}, {"admins": 1})
        return d.get("admins", []) if d else []

    """ Channels Settings """
    async def add_fsb(self, fsb: int, request_mode: bool = False, time_limit: int = 0):
        await self.update_fsb(fsb, request_mode, time_limit)

    async def update_fsb(self, _id: int, request_mode: bool = False, time_limit: int = 0):
        setData = {
            "request_mode": request_mode,
            "time_limit": time_limit,
            "users": [],
            "approve": False
        }
        await self.fsettings.update_one(
            {"_id": _id},
            {"$set": setData},
            upsert=True
        )

    async def delete_fsb(self, fsb: int):
        await self.fsettings.delete_one({"_id": fsb})

    async def get_fsb(self, fsb: int):
        return await self.fsettings.find_one({"_id": fsb})

    async def get_all_fsb(self):
        return [d["_id"] async for d in self.fsettings.find({}, _ID)]

    async def update_fsb_request(
       self, _id: int,
       request_mode: bool = False,
    ):
        await self.fsettings.update_one(
            {"_id": _id},
            {"$set": {"request_mode": request_mode}},
            upsert=True,
        )

    async def update_fsb_time(self, _id: int, time_limit: int):
        await self.fsettings.update_one(
            {"_id": _id},
            {"$set": { "time_limit": time_limit}},
            upsert=True,
        )

    async def get_fsb_rq(self, _id: int) -> bool:
       r = await self.fsettings.find_one({"_id": _id})
       return bool(r.get('request_mode')) if r else False

    async def add_user_in_ch(self, _id: int, user_id: int) -> None:
        await self.fsettings.update_one(
            {"_id": _id}, {"$addToSet": {"users": user_id}}, upsert=True
        )

    async def del_user_in_ch(self, _id: int, user_id: int) -> None:
        await self.fsettings.update_one({"_id": _id}, {"$pull": {"users": user_id}})

    async def get_users_in_ch(self, _id: int) -> list:
        r = await self.fsettings.find_one({"_id": _id}, {"users": 1})
        return r.get("users", []) if r else []

    async def is_user_in_db(self, _id: int, user_id: int) -> bool:
        return await self.fsettings.find_one(
            {"_id": _id, "users": user_id}, _ID
        ) is not None

    async def update_fsb_approve(self, _id: int, approve: bool):
        await self.fsettings.update_one(
            {"_id": _id},
            {"$set": {"approve": approve}},
            upsert=True
        )

    async def get_fsb_approve(self, _id: int) -> bool:
        r = await self.fsettings.find_one({"_id": _id})
        return bool(r.get('approve')) if r else False

    """ Shortners """
    async def get_shornters(self):
        d = await self.bsettings.find_one({"_id": "shornters"}, {"shornters": 1})
        return d.get("shornters", []) if d else []

    async def update_shornters(self, shornter: str):
        await self.bsettings.update_one(
            {"_id": "shornters"}, {"$addToSet": {"shornters": shornter}}, upsert=True
        )

    async def delete_shornter(self, shornter: str):
        await self.bsettings.update_one(
            {"_id": "shornters"}, {"$pull": {"shornters": shornter}}
        )

    """ Settings (cached in memory) """
    async def initizle_settings(self):
        async with self._settings_lock:
            await self.bsettings.bulk_write(
                [
                    UpdateOne({"_id": k}, {"$setOnInsert": {"value": v}}, upsert=True)
                    for k, v in database_data_setting.items()
                ],
                ordered=False,
            )
            self._settings = {
                d["_id"]: d.get("value")
                async for d in self.bsettings.find(
                    {"_id": {"$in": list(database_data_setting)}}
                )
            }
            self._settings_ready = True

    async def get_settings(self, db_key: str):
        if not self._settings_ready:
            await self.initizle_settings()
        if db_key in self._settings:
            return self._settings[db_key]
        d = await self.bsettings.find_one({"_id": db_key})
        val = d.get("value") if d else None
        if d:
            self._settings[db_key] = val
        return val

    async def update_settings(self, db_key, db_value):
        await self.bsettings.update_one(
            {"_id": db_key}, {"$set": {"value": db_value}}, upsert=True
        )
        self._settings[db_key] = db_value

    async def delete_settings(self, db_key: str):
        await self.bsettings.delete_one({"_id": db_key})
        self._settings.pop(db_key, None)

    """ Token System """
    async def get_token(self, token: str):
        return await self.token.find_one({"_id": token})

    get_token_data = get_token  # same query, kept for compatibility

    async def add_token(
        self, token: str, user_id: int, shornter_link: str,
        refer_link: str, time_use: int = 0,
    ):
        await self.token.insert_one({
            "_id": token,
            "user_id": user_id,
            "time_use": time_use,
            "shornter_link": shornter_link,
            "refer_link": refer_link,
            "created_at": time.time(),
        })

    async def update_token(
        self, user_id: int, time_use: int, token: str, shornter_link: str
    ):
        await self.token.update_one(
            {"_id": token},
            {"$set": {
                "time_use": time_use,
                "shornter_link": shornter_link,
                "created_at": time.time(),
            }},
            upsert=True,
        )

    async def change_token(
        self, old_token: str, new_token: str, shornter_link: str, time_use: int
    ):
        # Atomic fetch+delete in one round trip
        old = await self.token.find_one_and_delete({"_id": old_token})
        if not old:
            return

        old.update(_id=new_token, shornter_link=shornter_link, time_use=time_use)
        await self.token.insert_one(old)

    async def find_token(self, user_id: int, refer_link: str):
        return await self.token.find_one({"user_id": user_id, "refer_link": refer_link})

    async def token_change_created_at(self, token: str):
        await self.token.update_one(
            {"_id": token}, {"$set": {"created_at": time.time()}}, upsert=True
        )

    async def delete_token(self, token: str):
        await self.token.delete_one({"_id": token})

    async def delete_user_token(self, user_id: int):
        await self.token.delete_many({"user_id": user_id})


shanks_db = AsyncDB()
