# app/ai/schema_loader.py
"""
Builds a compact, LLM-friendly description of the database schema to
inject into the prompt. Deliberately NOT a full DDL dump — that wastes
tokens and buries the LLM in irrelevant detail (indexes, constraints
syntax). Instead: table name, column names + types, a one-line semantic
note, and a couple of real sample values per column so the LLM knows
what the data actually looks like (e.g., channel values, product classes).
"""

import logging
from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# Static schema description — hand-written, not introspected from the DB.
# Introspecting (via information_schema) is tempting but gives you raw
# column names with no semantic context. Hand-writing it lets you add
# the "meaning" notes an LLM actually needs.
SCHEMA_DESCRIPTION = {
    "sales_fact": {
        "description": "Fact table — one row per sales transaction. Negative quantity = a return.",
        "columns": {
            "sales_fact_id": "bigint, primary key",
            "product_key": "int, FK -> product_dim.product_key",
            "location_key": "int, FK -> location_dim.location_key",
            "channel_key": "int, FK -> channel_dim.channel_key",
            "rep_key": "int, FK -> rep_dim.rep_key",
            "distributor_key": "int, FK -> distributor_dim.distributor_key",
            "customer_key": "int, FK -> customer_dim.customer_key",
            "date_key": "int, FK -> date_dim.date_key",
            "quantity": "int, signed — negative means a return",
            "price": "numeric, unit price, always >= 0",
            "sales_amount": "numeric, quantity * price — can be negative for returns",
            "transaction_type": "text, either 'sale' or 'return', derived from quantity",
        },
    },
    "product_dim": {
        "description": "Product reference data.",
        "columns": {
            "product_key": "int, primary key",
            "product_name": "text",
            "product_class": "text, e.g. therapeutic category",
        },
    },
    "location_dim": {
        "description": "City/country reference data.",
        "columns": {
            "location_key": "int, primary key",
            "city": "text",
            "country": "text",
            "latitude": "numeric",
            "longitude": "numeric",
        },
    },
    "channel_dim": {
        "description": "Sales channel reference data.",
        "columns": {
            "channel_key": "int, primary key",
            "channel": "text, e.g. Hospital, Pharmacy",
            "sub_channel": "text, more specific channel type",
        },
    },
    "rep_dim": {
        "description": "Sales rep reference data.",
        "columns": {
            "rep_key": "int, primary key",
            "rep_name": "text",
            "manager": "text",
            "sales_team": "text",
        },
    },
    "distributor_dim": {
        "description": "Distributor reference data.",
        "columns": {
            "distributor_key": "int, primary key",
            "distributor_name": "text",
        },
    },
    "customer_dim": {
        "description": "Customer reference data. One distributor can serve many customers.",
        "columns": {
            "customer_key": "int, primary key",
            "customer_name": "text",
        },
    },
    "date_dim": {
        "description": "Calendar reference data.",
        "columns": {
            "date_key": "int, primary key",
            "month": "int, 1-12",
            "year": "int",
            "quarter": "int, 1-4, derived from month",
        },
    },
}

# Columns worth showing sample values for — helps the LLM produce exact
# string matches instead of guessing casing/spelling in WHERE clauses.
SAMPLE_VALUE_COLUMNS = {
    "product_dim": ["product_class"],
    "channel_dim": ["channel", "sub_channel"],
    "location_dim": ["country"],
}


def build_schema_context(engine: Engine, include_samples: bool = True) -> str:
    """
    Returns a compact text block describing the schema, suitable for
    direct injection into an LLM prompt.
    """
    lines = ["DATABASE SCHEMA:\n"]

    for table, meta in SCHEMA_DESCRIPTION.items():
        lines.append(f"Table: {table}")
        lines.append(f"  Description: {meta['description']}")
        lines.append("  Columns:")
        for col, note in meta["columns"].items():
            lines.append(f"    - {col}: {note}")
        lines.append("")

    if include_samples:
        lines.append("SAMPLE VALUES (for exact string matching in WHERE clauses):")
        with engine.connect() as conn:
            for table, cols in SAMPLE_VALUE_COLUMNS.items():
                for col in cols:
                    values = _get_distinct_samples(conn, table, col)
                    lines.append(f"  {table}.{col}: {values}")

    return "\n".join(lines)


def _get_distinct_samples(conn, table: str, column: str, limit: int = 10) -> list:
    try:
        result = conn.execute(
            text(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL LIMIT {limit}")
        )
        return [row[0] for row in result]
    except Exception as e:
        logger.warning(f"Could not fetch samples for {table}.{column}: {e}")
        return []


if __name__ == "__main__":
    import logging
    from app.database.connection import get_readonly_engine

    logging.basicConfig(level=logging.INFO)
    engine = get_readonly_engine()
    print(build_schema_context(engine))