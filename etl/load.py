# etl/load.py
"""
Load step: upserts dimension tables, reads back their surrogate keys,
joins those keys onto the fact DataFrame, then bulk-loads sales_fact.

Pattern used: insert dim rows with ON CONFLICT DO NOTHING (natural key
uniqueness handles dedup), then SELECT the full dim table back into a
DataFrame to build a lookup for merging onto the fact table. Simple,
explainable, and fine at 254K rows.
"""

import os
import logging
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

DIM_CONFIG = {
    "product_dim":      {"natural_keys": ["product_name", "product_class"], "key_col": "product_key"},
    "location_dim":     {"natural_keys": ["city", "country"],               "key_col": "location_key"},
    "channel_dim":      {"natural_keys": ["channel", "sub_channel"],        "key_col": "channel_key"},
    "rep_dim":          {"natural_keys": ["rep_name", "manager", "sales_team"], "key_col": "rep_key"},
    "distributor_dim":  {"natural_keys": ["distributor_name"],             "key_col": "distributor_key"},
    "customer_dim":     {"natural_keys": ["customer_name"],                "key_col": "customer_key"},
    "date_dim":         {"natural_keys": ["month", "year"],                "key_col": "date_key"},
}


def get_engine(db_url: str) -> Engine:
    return create_engine(db_url)


def load_dimension(engine: Engine, table_name: str, dim_df: pd.DataFrame) -> pd.DataFrame:
    """
    Upserts a dimension DataFrame into its table, then returns the FULL
    table (with surrogate keys) so the fact table can merge against it.
    """
    natural_keys = DIM_CONFIG[table_name]["natural_keys"]

    # Insert new rows only; existing natural-key combos are skipped
    dim_df.to_sql(
        "_staging_" + table_name,
        engine,
        if_exists="replace",
        index=False,
    )

    conflict_cols = ", ".join(natural_keys)
    insert_cols = ", ".join(dim_df.columns)

    with engine.begin() as conn:
        conn.execute(text(f"""
            INSERT INTO {table_name} ({insert_cols})
            SELECT {insert_cols} FROM _staging_{table_name}
            ON CONFLICT ({conflict_cols}) DO NOTHING
        """))
        conn.execute(text(f"DROP TABLE _staging_{table_name}"))

    # Read back full dim table (with surrogate keys) for merging
    key_col = DIM_CONFIG[table_name]["key_col"]
    full_dim = pd.read_sql(
        text(f"SELECT {key_col}, {', '.join(natural_keys)} FROM {table_name}"),
        engine,
    )
    logger.info(f"Loaded {table_name}: {len(full_dim):,} total rows")
    return full_dim


def load_all_dimensions(engine: Engine, dims: dict) -> dict:
    """Loads every dim table and returns their full (key-included) DataFrames."""
    loaded = {}
    for table_name in DIM_CONFIG:
        loaded[table_name] = load_dimension(engine, table_name, dims[table_name])
    return loaded


def build_fact_table(fact_df: pd.DataFrame, loaded_dims: dict) -> pd.DataFrame:
    """
    Merges surrogate keys from each loaded dim onto the fact DataFrame,
    replacing natural-key columns with foreign-key columns.
    """
    df = fact_df.copy()

    merge_specs = [
        ("product_dim",     ["product_name", "product_class"]),
        ("location_dim",    ["city", "country"]),
        ("channel_dim",     ["channel", "sub_channel"]),
        ("rep_dim",         ["rep_name", "manager", "sales_team"]),
        ("distributor_dim", ["distributor_name"]),
        ("customer_dim",    ["customer_name"]),
        ("date_dim",        ["month", "year"]),
    ]

    for dim_name, natural_keys in merge_specs:
        dim_table = loaded_dims[dim_name]
        df = df.merge(dim_table, on=natural_keys, how="left")
        after_nulls = df[DIM_CONFIG[dim_name]["key_col"]].isna().sum()
        if after_nulls:
            logger.warning(f"{after_nulls} fact rows failed to match {dim_name} — will be dropped")

    # Drop any fact rows that failed a dimension match (shouldn't happen,
    # but guards against a silent join bug producing orphaned FKs)
    fk_cols = [DIM_CONFIG[d]["key_col"] for d, _ in merge_specs]
    before = len(df)
    df = df.dropna(subset=fk_cols)
    if len(df) < before:
        logger.warning(f"Dropped {before - len(df)} fact rows with unresolved dimension keys")

    for col in fk_cols:
        df[col] = df[col].astype(int)

    fact_cols = fk_cols + ["quantity", "price", "sales_amount"]
    return df[fact_cols]


def load_fact_table(engine: Engine, fact_ready_df: pd.DataFrame, chunksize: int = 5000) -> None:
    fact_ready_df.to_sql(
        "sales_fact",
        engine,
        if_exists="append",
        index=False,
        chunksize=chunksize,
        method="multi",
    )
    logger.info(f"Loaded sales_fact: {len(fact_ready_df):,} rows")


def run_load(db_url: str, dims: dict) -> None:
    engine = get_engine(db_url)
    dim_dfs = {k: v for k, v in dims.items() if k != "fact"}

    loaded_dims = load_all_dimensions(engine, dim_dfs)
    fact_ready = build_fact_table(dims["fact"], loaded_dims)
    load_fact_table(engine, fact_ready)


if __name__ == "__main__":
    import logging
    from extract import extract_csv
    from transform import transform

    logging.basicConfig(level=logging.INFO)

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise EnvironmentError("DATABASE_URL not found — check your .env file exists and is loaded correctly")

    raw = extract_csv("data/pharma_sales.csv")
    dims = transform(raw)
    run_load(db_url, dims)