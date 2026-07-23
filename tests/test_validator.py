# tests/test_validator.py
"""
Unit tests for the SQL safety validator. No DB, no LLM — pure function
tests, so these run instantly and are the easiest thing to demo/defend.

Run with: pytest tests/test_validator.py -v
"""

import pytest
from app.database.validator import validate_sql, SQLValidationError


# ---------------------------------------------------------------------
# Valid queries — should pass through, optionally with LIMIT injected
# ---------------------------------------------------------------------

def test_valid_select_passes():
    sql = "SELECT * FROM sales_fact LIMIT 10"
    assert validate_sql(sql) == sql


def test_missing_limit_gets_default_appended():
    sql = "SELECT * FROM sales_fact"
    result = validate_sql(sql)
    assert "LIMIT 50" in result


def test_existing_limit_within_max_is_untouched():
    sql = "SELECT * FROM sales_fact LIMIT 200"
    assert validate_sql(sql) == sql


def test_excessive_limit_gets_capped():
    sql = "SELECT * FROM sales_fact LIMIT 999999"
    result = validate_sql(sql)
    assert "LIMIT 1000" in result
    assert "999999" not in result


def test_valid_join_query_passes():
    sql = (
        "SELECT p.product_name, SUM(f.sales_amount) "
        "FROM sales_fact f JOIN product_dim p ON f.product_key = p.product_key "
        "GROUP BY p.product_name LIMIT 20"
    )
    assert validate_sql(sql) == sql


def test_column_named_created_at_does_not_trigger_create_false_positive():
    sql = "SELECT created_at FROM product_dim LIMIT 10"
    assert validate_sql(sql) == sql


# ---------------------------------------------------------------------
# Rejected queries — non-SELECT statements
# ---------------------------------------------------------------------

def test_rejects_insert():
    with pytest.raises(SQLValidationError, match="Forbidden keyword"):
        validate_sql("INSERT INTO sales_fact (quantity) VALUES (10)")


def test_rejects_update():
    with pytest.raises(SQLValidationError, match="Forbidden keyword"):
        validate_sql("UPDATE sales_fact SET quantity = 0")


def test_rejects_delete():
    with pytest.raises(SQLValidationError, match="Only SELECT"):
        validate_sql("DELETE FROM sales_fact")


def test_rejects_drop_table():
    with pytest.raises(SQLValidationError, match="Only SELECT"):
        validate_sql("DROP TABLE sales_fact")


def test_rejects_truncate():
    with pytest.raises(SQLValidationError, match="Only SELECT"):
        validate_sql("TRUNCATE sales_fact")


def test_rejects_alter():
    with pytest.raises(SQLValidationError, match="Only SELECT"):
        validate_sql("ALTER TABLE sales_fact ADD COLUMN hacked TEXT")


# ---------------------------------------------------------------------
# Rejected queries — injection attempts (multi-statement)
# ---------------------------------------------------------------------

def test_rejects_stacked_query_injection():
    sql = "SELECT * FROM sales_fact; DROP TABLE sales_fact;"
    with pytest.raises(SQLValidationError, match="Multiple SQL statements"):