from os import environ
from dotenv import load_dotenv

load_dotenv()

#Bot token @Botfather
BOT_TOKEN = environ.get('BOT_TOKEN', '')

#Your API ID from my.telegram.org
APP_ID = int(environ.get("APP_ID", "28"))

#Your API Hash from my.telegram.org
API_HASH = environ.get("API_HASH", "9")

#Your db channel Id
CHANNEL_ID = int(environ.get("CHANNEL_ID", "-100"))
LOG_CHANNEL = int(environ.get("LOG_CHANNEL", "-100"))
PREMUIM_LOGS = int(environ.get("PREMUIM_LOGS", "-100"))
PAYMENT_PROOF = int(environ.get("PAYMENT_PROOF", "-100"))
PAYMENT_PROOF_LINK = environ.get("PAYMENT_PROOF_LINK", "https://t.me/Premium_Proofs_Logs")

#OWNER ID
OWNER_ID = int(environ.get("OWNER_ID", "8405164115"))
OWNER_LINK = environ.get("OWNER_LINK", "")
#Port
PORT = environ.get("PORT", "8080")
SECRET_KEY = environ.get('SECRET_KEY',"assjsh").encode('utf-8')

#Database
DB_URL = environ.get("DB_URL", "mongodb+srv")
DB_NAME = environ.get("DB_NAME", "tes")


TG_BOT_WORKERS = int(environ.get("TG_BOT_WORKERS", "500"))
Tutorial = environ.get("Tutorial", "https://t.me/+2ITANi8WV204M2M1")

BYPASS_URL = environ.get("BYPASS_URL", "")
ADMIN_KEY = environ.get("ADMIN_KEY", "")

# Auto delete tiin seconds.
AUTO_DELETE_TIME = int(environ.get("AUTO_DELETE_TIME", "0"))


#Set true if you want Disable your Channel Posts Share button
DISABLE_CHANNEL_BUTTON = environ.get("DISABLE_CHANNEL_BUTTON", None) == 'True'

BOT_STATS_TEXT = "<b>BOT UPTIME</b>\n{uptime}"
USER_REPLY_TEXT = "❌Don't send me messages directly I'm only File Share bot!"


LOG_FILE_NAME = "filesharingbot.txt"
