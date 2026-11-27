import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATABASE_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "..", "db", "db.sqlite3"))
LOG_PATH = os.path.join(os.path.dirname(DATABASE_PATH), "financez.log")

CLIENT_URL = os.environ.get("CLIENT_URL", "")
CLIENT_SYNC_TOKEN = os.environ.get("CLIENT_SYNC_TOKEN", "")
