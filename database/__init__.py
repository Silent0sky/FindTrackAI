"""Database package - re-exports the helper API."""
from database.db import (close_db, execute, get_db, get_setting, init_db,
                         query, seed_admin, set_setting)

__all__ = ["query", "execute", "get_db", "close_db", "init_db", "seed_admin",
           "get_setting", "set_setting"]
