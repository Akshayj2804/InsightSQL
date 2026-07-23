# app/database/connection.py
"""
Database connection management. Two separate engines are used deliberately:
- `write_engine`: used only by the ETL (load.py), has full DML rights.
- `readonly_engine`: used by the AI/query pipeline, connects as a DB role
  with SELECT-only privileges. This is a real defense-in-depth layer —
  even if the SQL validator (validator.py) had a bug and let something
  destructive through, the DB role itself would reject it.
"""

import os
import logging
from functools import lru_cache
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_write_engine() -> Engine:
    """Full-privilege engine — used only by ETL scripts, never by the API."""
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise EnvironmentError("DATABASE_URL not set in environment")
    return create_engine(db_url, pool_pre_ping=True)


@lru_cache(maxsize=1)
def get_readonly_engine() -> Engine:
    """
    Read-only engine — used by app/database/execute_sql.py to run
    LLM-generated queries. Connects as the readonly_user role created
    in schema/create_readonly_role.sql.
    """
    db_url = os.getenv("READONLY_DATABASE_URL")
    if not db_url:
        raise EnvironmentError("READONLY_DATABASE_URL not set in environment")
    return create_engine(db_url, pool_pre_ping=True)


def check_connection(engine: Engine) -> bool:
    """Quick health check — used at API startup."""
    try:
        with engine.connect() as conn:
            conn.execute("SELECT 1")
        return True
    except Exception as e:
        logger.error(f"Database connection failed: {e}")
        return False