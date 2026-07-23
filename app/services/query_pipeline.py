# app/services/query_pipeline.py
"""
Orchestrates the full NL2SQL flow:
  question -> schema context -> generate SQL -> validate -> execute
  -> (on failure, retry up to MAX_RETRIES with error fed back to LLM)
  -> generate natural-language response

This is a thin coordinator — no business logic lives here beyond the
sequencing and retry loop. Each step's actual logic stays in its own file.
"""

import logging
from dataclasses import dataclass, field
from typing import Optional

from app.ai.schema_loader import build_schema_context
from app.ai.sql_generator import generate_sql, regenerate_sql, NO_QUERY_SENTINEL
from app.database.validator import validate_sql, SQLValidationError
from app.database.execute_sql import execute_query, SQLExecutionError
from app.ai.response_generator import generate_response
from app.database.connection import get_readonly_engine

logger = logging.getLogger(__name__)

MAX_RETRIES = 2  # total attempts = 1 initial + MAX_RETRIES retries


@dataclass
class QueryResult:
    question: str
    sql: Optional[str] = None
    answer: Optional[str] = None
    row_count: int = 0
    attempts: int = 0
    success: bool = False
    error: Optional[str] = None


def run_query_pipeline(question: str) -> QueryResult:
    """
    Main entry point. Returns a QueryResult regardless of outcome —
    never raises, so the API layer always gets a structured response.
    """
    result = QueryResult(question=question)
    engine = get_readonly_engine()
    schema_context = build_schema_context(engine)

    current_sql = None
    last_error = None

    for attempt in range(1, MAX_RETRIES + 2):  # 1 initial + MAX_RETRIES retries
        result.attempts = attempt
        logger.info(f"Attempt {attempt} for question: {question!r}")

        try:
            if attempt == 1:
                current_sql = generate_sql(question, schema_context)
            else:
                current_sql = regenerate_sql(question, schema_context, current_sql, last_error)

            if current_sql == NO_QUERY_SENTINEL:
                result.answer = (
                    "I'm not able to answer that with the available data. "
                    "Could you rephrase the question or be more specific?"
                )
                result.success = False
                return result

            validated_sql = validate_sql(current_sql)
            result.sql = validated_sql

            result_df = execute_query(engine, validated_sql)
            result.row_count = len(result_df)

            answer = generate_response(question, validated_sql, result_df)
            result.answer = answer
            result.success = True
            return result

        except SQLValidationError as e:
            last_error = f"SQL validation failed: {e}"
            logger.warning(f"Attempt {attempt} validation failed: {e}")

        except SQLExecutionError as e:
            last_error = f"SQL execution failed: {e}"
            logger.warning(f"Attempt {attempt} execution failed: {e}")

        except Exception as e:
            # Catch-all so an unexpected error (LLM API blip, etc.) doesn't
            # crash the pipeline — treat as a failed attempt and retry.
            last_error = f"Unexpected error: {e}"
            logger.error(f"Attempt {attempt} unexpected error: {e}")

    # All attempts exhausted
    result.success = False
    result.error = last_error
    result.answer = (
        "I couldn't generate a working query for that question after a few attempts. "
        "Try rephrasing it, or ask something more specific about products, sales, "
        "distributors, or returns."
    )
    logger.error(f"Pipeline failed after {result.attempts} attempts. Last error: {last_error}")
    return result


if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)

    test_questions = [
        "What are the top 5 products by total sales?",
        "How many units were returned in 2023?",
        "What is the weather like today?",  # should hit NO_QUERY_POSSIBLE
    ]

    for q in test_questions:
        print("=" * 60)
        res = run_query_pipeline(q)
        print(f"Question: {res.question}")
        print(f"Success: {res.success}")
        print(f"SQL: {res.sql}")
        print(f"Answer: {res.answer}")
        print(f"Attempts: {res.attempts}")