# app/database/validator.py
"""
The safety layer. This is the single most important file in the project
from a security standpoint — every piece of LLM-generated SQL passes
through here before execution, regardless of what the DB role permissions
already restrict (defense in depth: validator + read-only role, not
either/or).

Pure Python, no LLM calls, no DB calls — fully unit-testable in isolation.
"""

import re
import logging

logger = logging.getLogger(__name__)

FORBIDDEN_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE",
    "CREATE", "GRANT", "REVOKE", "EXEC", "EXECUTE", "CALL",
    "MERGE", "COPY", "VACUUM", "REINDEX",
]

ALLOWED_TABLES = {
    "sales_fact", "product_dim", "location_dim", "channel_dim",
    "rep_dim", "distributor_dim", "customer_dim", "date_dim",
}

DEFAULT_LIMIT = 50
MAX_LIMIT = 1000


class SQLValidationError(Exception):
    """Raised when generated SQL fails a safety check."""
    pass


def validate_sql(sql: str) -> str:
    """
    Runs all checks in sequence. Returns a safe, LIMIT-enforced SQL string
    if valid. Raises SQLValidationError with a specific reason if not —
    the error message is designed to be fed back to the LLM in the retry
    loop, so keep messages precise and actionable.
    """
    sql = sql.strip()

    _check_not_empty(sql)
    _check_single_statement(sql)
    _check_starts_with_select(sql)
    _check_no_forbidden_keywords(sql)
    _check_no_unknown_tables(sql)
    sql = _enforce_limit(sql)

    return sql


def _check_not_empty(sql: str) -> None:
    if not sql:
        raise SQLValidationError("Generated SQL is empty.")


def _check_single_statement(sql: str) -> None:
    """Rejects multi-statement injection attempts (e.g. '...; DROP TABLE x')."""
    # Strip a single trailing semicolon before checking for embedded ones
    stripped = sql.rstrip(";").strip()
    if ";" in stripped:
        raise SQLValidationError(
            "Multiple SQL statements detected. Only a single SELECT statement is allowed."
        )


def _check_starts_with_select(sql: str) -> None:
    if not re.match(r"^\s*SELECT\b", sql, re.IGNORECASE):
        raise SQLValidationError("Only SELECT statements are allowed.")


def _check_no_forbidden_keywords(sql: str) -> None:
    """
    Word-boundary matching — avoids false positives like a column named
    'created_at' matching on 'CREATE' as a substring.
    """
    upper_sql = sql.upper()
    for keyword in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{keyword}\b", upper_sql):
            raise SQLValidationError(f"Forbidden keyword detected: {keyword}")


def _check_no_unknown_tables(sql: str) -> None:
    """
    Extracts table names following FROM/JOIN and checks each against the
    known schema. Catches hallucinated table names before they hit the DB.
    """
    referenced = re.findall(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", sql, re.IGNORECASE)
    unknown = [t for t in referenced if t.lower() not in ALLOWED_TABLES]
    if unknown:
        raise SQLValidationError(f"Unknown table(s) referenced: {unknown}")


def _enforce_limit(sql: str) -> str:
    """
    Adds a default LIMIT if missing. Caps an existing LIMIT if it exceeds
    MAX_LIMIT, to prevent an LLM-generated 'LIMIT 999999999' from being
    a de facto full table scan.
    """
    limit_match = re.search(r"\bLIMIT\s+(\d+)\b", sql, re.IGNORECASE)

    if limit_match:
        existing_limit = int(limit_match.group(1))
        if existing_limit > MAX_LIMIT:
            sql = re.sub(
                r"\bLIMIT\s+\d+\b", f"LIMIT {MAX_LIMIT}", sql, flags=re.IGNORECASE
            )
            logger.warning(f"LIMIT {existing_limit} exceeded max, capped to {MAX_LIMIT}")
        return sql

    return f"{sql} LIMIT {DEFAULT_LIMIT}"


if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)

    # Quick manual smoke tests
    tests = [
        "SELECT * FROM sales_fact LIMIT 10",
        "SELECT * FROM sales_fact; DROP TABLE sales_fact;",
        "DELETE FROM sales_fact",
        "SELECT * FROM fake_table",
        "SELECT * FROM sales_fact",  # no LIMIT -> should get default appended
    ]
    for t in tests:
        try:
            print(f"OK: {validate_sql(t)}")
        except SQLValidationError as e:
            print(f"REJECTED: {t} -> {e}")