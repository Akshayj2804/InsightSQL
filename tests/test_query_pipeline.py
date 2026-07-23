# tests/test_query_pipeline.py
"""
Tests for the query pipeline orchestrator. All LLM and DB calls are
mocked — these tests verify the ORCHESTRATION logic (retry sequencing,
ambiguity short-circuit, error handling) without burning Groq quota or
needing a live database connection.

Run with: pytest tests/test_query_pipeline.py -v
"""

import pandas as pd
import pytest
from unittest.mock import patch, MagicMock

from app.services.query_pipeline import run_query_pipeline
from app.database.validator import SQLValidationError
from app.database.execute_sql import SQLExecutionError


FAKE_SCHEMA_CONTEXT = "DATABASE SCHEMA:\nTable: sales_fact..."


def _fake_df():
    return pd.DataFrame({"product_name": ["A", "B"], "total_sales": [100, 200]})


# ---------------------------------------------------------------------
# Happy path — first attempt succeeds
# ---------------------------------------------------------------------

@patch("app.services.query_pipeline.get_readonly_engine")
@patch("app.services.query_pipeline.build_schema_context", return_value=FAKE_SCHEMA_CONTEXT)
@patch("app.services.query_pipeline.generate_sql", return_value="SELECT * FROM sales_fact LIMIT 10")
@patch("app.services.query_pipeline.validate_sql", return_value="SELECT * FROM sales_fact LIMIT 10")
@patch("app.services.query_pipeline.execute_query", return_value=_fake_df())
@patch("app.services.query_pipeline.generate_response", return_value="Here are the results.")
def test_successful_first_attempt(mock_resp, mock_exec, mock_valid, mock_gen, mock_schema, mock_engine):
    result = run_query_pipeline("What are the top products?")

    assert result.success is True
    assert result.attempts == 1
    assert result.answer == "Here are the results."
    assert result.row_count == 2
    assert result.sql == "SELECT * FROM sales_fact LIMIT 10"


# ---------------------------------------------------------------------
# Ambiguity handling — NO_QUERY_POSSIBLE short-circuits, no retry
# ---------------------------------------------------------------------

@patch("app.services.query_pipeline.get_readonly_engine")
@patch("app.services.query_pipeline.build_schema_context", return_value=FAKE_SCHEMA_CONTEXT)
@patch("app.services.query_pipeline.generate_sql", return_value="NO_QUERY_POSSIBLE")
def test_unanswerable_question_short_circuits(mock_gen, mock_schema, mock_engine):
    result = run_query_pipeline("What's the weather today?")

    assert result.success is False
    assert result.attempts == 1  # must not retry on a deliberate "can't answer"
    assert "rephrase" in result.answer.lower() or "specific" in result.answer.lower()
    mock_gen.assert_called_once()  # confirms no retry attempt was made


# ---------------------------------------------------------------------
# Retry loop — validation fails once, succeeds on retry
# ---------------------------------------------------------------------

@patch("app.services.query_pipeline.get_readonly_engine")
@patch("app.services.query_pipeline.build_schema_context", return_value=FAKE_SCHEMA_CONTEXT)
@patch("app.services.query_pipeline.generate_sql", return_value="SELECT * FROM fake_table")
@patch("app.services.query_pipeline.regenerate_sql", return_value="SELECT * FROM sales_fact LIMIT 10")
@patch("app.services.query_pipeline.execute_query", return_value=_fake_df())
@patch("app.services.query_pipeline.generate_response", return_value="Fixed answer.")
def test_retry_after_validation_failure(mock_resp, mock_exec, mock_regen, mock_gen, mock_schema, mock_engine):
    # First validate_sql call raises, second (on the corrected SQL) succeeds
    with patch(
        "app.services.query_pipeline.validate_sql",
        side_effect=[SQLValidationError("Unknown table(s) referenced: ['fake_table']"), "SELECT * FROM sales_fact LIMIT 10"],
    ):
        result = run_query_pipeline("Show me something")

    assert result.success is True
    assert result.attempts == 2
    assert result.answer == "Fixed answer."
    mock_regen.assert_called_once()  # confirms the retry path was used, not a fresh generate_sql


# ---------------------------------------------------------------------
# Retry loop — execution fails once, succeeds on retry
# ---------------------------------------------------------------------

@patch("app.services.query_pipeline.get_readonly_engine")
@patch("app.services.query_pipeline.build_schema_context", return_value=FAKE_SCHEMA_CONTEXT)
@patch("app.services.query_pipeline.generate_sql", return_value="SELECT nonexistent_col FROM sales_fact LIMIT 10")
@patch("app.services.query_pipeline.regenerate_sql", return_value="SELECT quantity FROM sales_fact LIMIT 10")
@patch("app.services.query_pipeline.validate_sql", side_effect=lambda sql: sql)
@patch("app.services.query_pipeline.generate_response", return_value="Corrected answer.")
def test_retry_after_execution_failure(mock_resp, mock_valid, mock_regen, mock_gen, mock_schema, mock_engine):
    with patch(
        "app.services.query_pipeline.execute_query",
        side_effect=[SQLExecutionError("column nonexistent_col does not exist"), _fake_df()],
    ):
        result = run_query_pipeline("Show me something")

    assert result.success is True
    assert result.attempts == 2
    assert result.answer == "Corrected answer."


# ---------------------------------------------------------------------
# All retries exhausted — graceful failure, never raises
# ---------------------------------------------------------------------

@patch("app.services.query_pipeline.get_readonly_engine")
@patch("app.services.query_pipeline.build_schema_context", return_value=FAKE_SCHEMA_CONTEXT)
@patch("app.services.query_pipeline.generate_sql", return_value="SELECT * FROM fake_table")
@patch("app.services.query_pipeline.regenerate_sql", return_value="SELECT * FROM another_fake_table")
@patch(
    "app.services.query_pipeline.validate_sql",
    side_effect=SQLValidationError("Unknown table(s) referenced"),
)
def test_all_retries_exhausted_fails_gracefully(mock_valid, mock_regen, mock_gen, mock_schema, mock_engine):
    result = run_query_pipeline("Show me something impossible")

    assert result.success is False
    assert result.attempts == 3  # 1 initial + 2 retries (MAX_RETRIES = 2)
    assert result.error is not None
    assert "couldn't generate a working query" in result.answer.lower()


# ---------------------------------------------------------------------
# Unexpected error (e.g. LLM API blip) is caught, not raised
# ---------------------------------------------------------------------

@patch("app.services.query_pipeline.get_readonly_engine")
@patch("app.services.query_pipeline.build_schema_context", return_value=FAKE_SCHEMA_CONTEXT)
@patch("app.services.query_pipeline.generate_sql", side_effect=Exception("Rate limit exceeded"))
@patch("app.services.query_pipeline.regenerate_sql", side_effect=Exception("Rate limit exceeded"))
def test_unexpected_exception_does_not_crash_pipeline(mock_regen, mock_gen, mock_schema, mock_engine):
    result = run_query_pipeline("Any question")

    assert result.success is False
    assert result.attempts == 3
    assert "unexpected error" in result.error.lower()