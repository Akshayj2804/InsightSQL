# etl/transform.py
"""
Transform step: cleans raw data, derives new fields, and splits it into
dimension-ready and fact-ready DataFrames. Surrogate keys are NOT
generated here — load.py handles that via DB upserts, since Postgres
owns the identity columns. This file only prepares clean natural-key data.
"""
# etl/transform.py
import pandas as pd
import logging

logger = logging.getLogger(__name__)

COLUMN_RENAME_MAP = {
    "Distributor": "distributor_name",
    "Customer Name": "customer_name",
    "City": "city",
    "Country": "country",
    "Latitude": "latitude",
    "Longitude": "longitude",
    "Channel": "channel",
    "Sub-channel": "sub_channel",
    "Product Name": "product_name",
    "Product Class": "product_class",
    "Quantity": "quantity",
    "Price": "price",
    "Sales": "sales_amount",
    "Month": "month",
    "Year": "year",
    "Name of Sales Rep": "rep_name",
    "Manager": "manager",
    "Sales Team": "sales_team",
}

MONTH_NAME_TO_NUM = {
    "January": 1, "February": 2, "March": 3, "April": 4,
    "May": 5, "June": 6, "July": 7, "August": 8,
    "September": 9, "October": 10, "November": 11, "December": 12,
}


def transform(df: pd.DataFrame) -> dict:
    """
    Takes the raw extracted DataFrame and returns a dict of clean
    DataFrames ready for loading:
      {
        "product_dim": ..., "location_dim": ..., "channel_dim": ...,
        "rep_dim": ..., "distributor_dim": ..., "customer_dim": ...,
        "date_dim": ..., "fact": ...
      }
    """
    df = df.rename(columns=COLUMN_RENAME_MAP).copy()

    df = _clean_basic(df)
    df = _derive_quarter(df)

    dims = {
        "product_dim": _extract_product_dim(df),
        "location_dim": _extract_location_dim(df),
        "channel_dim": _extract_channel_dim(df),
        "rep_dim": _extract_rep_dim(df),
        "distributor_dim": _extract_distributor_dim(df),
        "customer_dim": _extract_customer_dim(df),
        "date_dim": _extract_date_dim(df),
    }
    dims["fact"] = df  # cleaned, still has natural keys — load.py joins to surrogate keys

    logger.info(f"Transform complete. Fact rows: {len(df):,}")
    for name, d in dims.items():
        if name != "fact":
            logger.info(f"{name}: {len(d):,} unique rows")

    return dims


def _clean_basic(df: pd.DataFrame) -> pd.DataFrame:
    # Strip whitespace on all string/object columns
    str_cols = df.select_dtypes(include="object").columns
    for col in str_cols:
        df[col] = df[col].str.strip()

    # Drop rows with nulls in columns that are hard requirements
    # (a sale with no product/location/rep is unusable, not a "return")
    required_cols = [
        "distributor_name", "customer_name", "city", "country",
        "channel", "product_name", "quantity", "price",
        "sales_amount", "month", "year", "rep_name",
    ]
    before = len(df)
    df = df.dropna(subset=required_cols)
    dropped = before - len(df)
    if dropped:
        logger.warning(f"Dropped {dropped} rows with nulls in required columns")

    # Type coercion
    df["quantity"] = df["quantity"].astype(int)
    df["price"] = df["price"].astype(float)
    df["sales_amount"] = df["sales_amount"].astype(float)
    # df["month"] = df["month"].astype(int)

    MONTH_NAME_TO_NUM = {
    "January": 1, "February": 2, "March": 3, "April": 4,
    "May": 5, "June": 6, "July": 7, "August": 8,
    "September": 9, "October": 10, "November": 11, "December": 12,
}

def _clean_basic(df: pd.DataFrame) -> pd.DataFrame:
    ...
    # Month arrives as a name (e.g. "January"), not a number — map it
    df["month"] = df["month"].map(MONTH_NAME_TO_NUM)
    unmapped = df["month"].isna().sum()
    if unmapped:
        logger.warning(f"{unmapped} rows had an unrecognized month value — dropping")
        df = df.dropna(subset=["month"])
    df["month"] = df["month"].astype(int)
    ...

    df["year"] = df["year"].astype(int)

    # NOTE: negative quantity is NOT filtered here — it's a legitimate
    # return, not bad data. transaction_type is derived at the DB level
    # via the generated column in ddl.sql.
    return df


def _derive_quarter(df: pd.DataFrame) -> pd.DataFrame:
    df["quarter"] = ((df["month"] - 1) // 3) + 1
    return df


def _extract_product_dim(df: pd.DataFrame) -> pd.DataFrame:
    return df[["product_name", "product_class"]].drop_duplicates().reset_index(drop=True)


def _extract_location_dim(df: pd.DataFrame) -> pd.DataFrame:
    loc = df[["city", "country", "latitude", "longitude"]].drop_duplicates(
        subset=["city", "country"]
    ).reset_index(drop=True)
    return loc


def _extract_channel_dim(df: pd.DataFrame) -> pd.DataFrame:
    return df[["channel", "sub_channel"]].drop_duplicates().reset_index(drop=True)


def _extract_rep_dim(df: pd.DataFrame) -> pd.DataFrame:
    return df[["rep_name", "manager", "sales_team"]].drop_duplicates().reset_index(drop=True)


def _extract_distributor_dim(df: pd.DataFrame) -> pd.DataFrame:
    return df[["distributor_name"]].drop_duplicates().reset_index(drop=True)


def _extract_customer_dim(df: pd.DataFrame) -> pd.DataFrame:
    return df[["customer_name"]].drop_duplicates().reset_index(drop=True)


def _extract_date_dim(df: pd.DataFrame) -> pd.DataFrame:
    return df[["month", "year", "quarter"]].drop_duplicates().reset_index(drop=True)


if __name__ == "__main__":
    import logging
    from extract import extract_csv

    logging.basicConfig(level=logging.INFO)
    raw = extract_csv("data/pharma_sales.csv")
    result = transform(raw)
    print(result["fact"].head())