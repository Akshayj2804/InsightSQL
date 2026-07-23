# app/database/execute_sql.py
"""
Executes validated SQL against the read-only DB role. This file assumes
sql has already passed through validator.py — it does NOT re-validate,
to keep responsibilities separated (validator = safety, this = execution).

Uses get_readonly_engine() from connection.py — if you haven't run
schema/create_readonly_role.sql yet, temporarily set
READONLY_DATABASE_URL in .env to the same value as DATABASE_URL so you
can keep testing; swap in the real read-only role before final submission.
"""

import logging
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

QUERY_TIMEOUT_SECONDS = 10


class SQLExecutionError(Exception):
    """
    Raised when validated SQL fails at the database level (bad column
    reference, type mismatch, timeout, etc.). The message is designed to
    be fed back into the retry loop via build_retry_prompt(), same as
    SQLValidationError.
    """
    pass


def execute_query(engine: Engine, sql: str) -> pd.DataFrame:
    """
    Runs a single validated SELECT query and returns results as a
    DataFrame. Applies a statement timeout so a runaway query (e.g. an
    unindexed cross join the validator didn't catch) can't hang the API.
    """
    try:
        with engine.connect() as conn:
            conn.execute(text(f"SET statement_timeout = {QUERY_TIMEOUT_SECONDS * 1000}"))
            result_df = pd.read_sql(text(sql), conn)
        logger.info(f"Query executed successfully, {len(result_df)} rows returned")
        return result_df

    except SQLAlchemyError as e:
        error_message = str(e.orig) if hasattr(e, "orig") else str(e)
        logger.warning(f"SQL execution failed: {error_message}")
        raise SQLExecutionError(error_message) from e


if __name__ == "__main__":
    import logging
    from app.database.connection import get_readonly_engine

    logging.basicConfig(level=logging.INFO)
    engine = get_readonly_engine()

    test_sql = "SELECT product_name, product_class FROM product_dim LIMIT 5"
    df = execute_query(engine, test_sql)
    print(df)