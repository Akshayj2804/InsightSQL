# etl/data_validation.py
"""
Post-load validation: sanity checks after the ETL run completes, so you
have concrete numbers to report (and defend) rather than just "it ran
without errors." Run this after load.py finishes.
"""

import os
import logging
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

load_dotenv()
logger = logging.getLogger(__name__)


def run_validation(db_url: str, source_row_count: int) -> dict:
    engine = create_engine(db_url)
    report = {}

    with engine.connect() as conn:
        report["fact_row_count"] = _scalar(conn, "SELECT COUNT(*) FROM sales_fact")
        report["source_row_count"] = source_row_count
        report["row_count_diff"] = source_row_count - report["fact_row_count"]

        report["null_fk_check"] = _check_null_fks(conn)
        report["orphan_fk_check"] = _check_orphan_fks(conn)
        report["return_row_count"] = _scalar(
            conn, "SELECT COUNT(*) FROM sales_fact WHERE transaction_type = 'return'"
        )
        report["dim_row_counts"] = _dim_row_counts(conn)

    _log_report(report)
    return report


def _scalar(conn, query: str):
    return conn.execute(text(query)).scalar()


def _check_null_fks(conn) -> int:
    fk_cols = [
        "product_key", "location_key", "channel_key",
        "rep_key", "distributor_key", "customer_key", "date_key",
    ]
    conditions = " OR ".join(f"{col} IS NULL" for col in fk_cols)
    return _scalar(conn, f"SELECT COUNT(*) FROM sales_fact WHERE {conditions}")


def _check_orphan_fks(conn) -> dict:
    checks = {
        "product_key": "product_dim",
        "location_key": "location_dim",
        "channel_key": "channel_dim",
        "rep_key": "rep_dim",
        "distributor_key": "distributor_dim",
        "customer_key": "customer_dim",
        "date_key": "date_dim",
    }
    results = {}
    for fk_col, dim_table in checks.items():
        dim_key = fk_col
        query = f"""
            SELECT COUNT(*) FROM sales_fact f
            LEFT JOIN {dim_table} d ON f.{fk_col} = d.{dim_key}
            WHERE d.{dim_key} IS NULL
        """
        results[fk_col] = _scalar(conn, query)
    return results


def _dim_row_counts(conn) -> dict:
    tables = [
        "product_dim", "location_dim", "channel_dim",
        "rep_dim", "distributor_dim", "customer_dim", "date_dim",
    ]
    return {t: _scalar(conn, f"SELECT COUNT(*) FROM {t}") for t in tables}


def _log_report(report: dict) -> None:
    logger.info("=" * 50)
    logger.info("ETL VALIDATION REPORT")
    logger.info("=" * 50)
    logger.info(f"Source rows:        {report['source_row_count']:,}")
    logger.info(f"Loaded fact rows:   {report['fact_row_count']:,}")
    logger.info(f"Rows dropped:       {report['row_count_diff']:,}")
    logger.info(f"Return rows:        {report['return_row_count']:,}")
    logger.info(f"Null FK rows:       {report['null_fk_check']} (expect 0)")
    logger.info(f"Orphan FK rows:     {report['orphan_fk_check']} (expect all 0)")
    logger.info(f"Dim row counts:     {report['dim_row_counts']}")
    logger.info("=" * 50)

    if report["null_fk_check"] > 0:
        logger.error("NULL FKs found in sales_fact — investigate immediately")
    if any(v > 0 for v in report["orphan_fk_check"].values()):
        logger.error("Orphan FKs found — referential integrity broken")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise EnvironmentError("DATABASE_URL not found — check your .env file exists at project root")

    run_validation(db_url=db_url, source_row_count=254082)