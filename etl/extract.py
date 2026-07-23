# etl/extract.py
"""
Extraction step: reads the raw pharma sales CSV and returns a validated
pandas DataFrame. No transformation or business logic here — extract
stays dumb on purpose, so transform.py is the only place logic lives.
"""

import pandas as pd
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

EXPECTED_COLUMNS = [
    "Distributor", "Customer Name", "City", "Country", "Latitude", "Longitude",
    "Channel", "Sub-channel", "Product Name", "Product Class", "Quantity",
    "Price", "Sales", "Month", "Year", "Name of Sales Rep", "Manager", "Sales Team"
]


def extract_csv(file_path: str) -> pd.DataFrame:
    """
    Reads the raw CSV into a DataFrame and performs structural validation
    only (columns present, non-empty). No cleaning/transformation here.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV not found at: {file_path}")

    logger.info(f"Reading CSV from {file_path}")
    df = pd.read_csv(path)

    _validate_columns(df)
    _validate_not_empty(df)

    logger.info(f"Extracted {len(df):,} rows, {len(df.columns)} columns")
    return df


def _validate_columns(df: pd.DataFrame) -> None:
    missing = set(EXPECTED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"CSV is missing expected columns: {missing}")

    extra = set(df.columns) - set(EXPECTED_COLUMNS)
    if extra:
        logger.warning(f"CSV has unexpected extra columns (will be ignored): {extra}")


def _validate_not_empty(df: pd.DataFrame) -> None:
    if df.empty:
        raise ValueError("CSV loaded but contains 0 rows")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    data = extract_csv("data/pharma_sales.csv")
    print(data.head())
    print(data.shape)
    print(data.dtypes)