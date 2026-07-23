# app/ai/prompt.py
"""
Builds the full prompt sent to the LLM for SQL generation. Combines:
  1. System instructions (hard rules — SELECT only, LIMIT required, etc.)
  2. Schema context (from schema_loader.py)
  3. Few-shot examples (question -> SQL pairs)
  4. The user's actual question

Kept as pure string-building — no LLM call happens in this file.
That lives in sql_generator.py.
"""

SYSTEM_INSTRUCTIONS = """You are a PostgreSQL expert that converts natural-language questions
into a single SQL query, using ONLY the schema provided below.

STRICT RULES — violating any of these makes the query unusable:
1. Generate ONLY a single SELECT statement. Never write INSERT, UPDATE, DELETE, DROP, ALTER, or any DDL/DML.
2. Never chain multiple statements with a semicolon.
3. Always include a LIMIT clause. Default to LIMIT 50 unless the question implies a specific count.
4. Use only the tables and columns listed in the schema below. Never invent column or table names.
5. Use explicit JOINs with table aliases, not implicit comma joins.
6. When filtering on categorical text columns (channel, product_class, country, etc.), match the
   exact casing shown in the SAMPLE VALUES section.
7. Return ONLY the raw SQL query. No explanations, no markdown code fences, no comments.
8. If the question cannot be answered with the given schema, return exactly: NO_QUERY_POSSIBLE
"""

FEW_SHOT_EXAMPLES = [
    {
        "question": "What are the top 5 products by total sales?",
        "sql": (
            "SELECT p.product_name, SUM(f.sales_amount) AS total_sales "
            "FROM sales_fact f JOIN product_dim p ON f.product_key = p.product_key "
            "GROUP BY p.product_name ORDER BY total_sales DESC LIMIT 5"
        ),
    },
    {
        "question": "How many units were returned in 2023?",
        "sql": (
            "SELECT SUM(ABS(f.quantity)) AS total_units_returned "
            "FROM sales_fact f JOIN date_dim d ON f.date_key = d.date_key "
            "WHERE f.transaction_type = 'return' AND d.year = 2023 LIMIT 50"
        ),
    },
    {
        "question": "Which distributor had the highest sales in the Hospital channel?",
        "sql": (
            "SELECT dist.distributor_name, SUM(f.sales_amount) AS total_sales "
            "FROM sales_fact f "
            "JOIN distributor_dim dist ON f.distributor_key = dist.distributor_key "
            "JOIN channel_dim c ON f.channel_key = c.channel_key "
            "WHERE c.channel = 'Hospital' "
            "GROUP BY dist.distributor_name ORDER BY total_sales DESC LIMIT 1"
        ),
    },
    {
        "question": "What is the return rate by product class in 2023?",
        "sql": (
            "SELECT p.product_class, "
            "SUM(CASE WHEN f.transaction_type = 'return' THEN ABS(f.quantity) ELSE 0 END)::float "
            "/ NULLIF(SUM(ABS(f.quantity)), 0) AS return_rate "
            "FROM sales_fact f "
            "JOIN product_dim p ON f.product_key = p.product_key "
            "JOIN date_dim d ON f.date_key = d.date_key "
            "WHERE d.year = 2023 "
            "GROUP BY p.product_class ORDER BY return_rate DESC LIMIT 50"
        ),
    },
]


def build_prompt(question: str, schema_context: str) -> str:
    """Assembles the full prompt string sent to the LLM."""
    examples_block = "\n\n".join(
        f"Question: {ex['question']}\nSQL: {ex['sql']}" for ex in FEW_SHOT_EXAMPLES
    )

    return f"""{SYSTEM_INSTRUCTIONS}

{schema_context}

EXAMPLES:
{examples_block}

Now generate SQL for this question.

Question: {question}
SQL:"""


def build_retry_prompt(question: str, schema_context: str, failed_sql: str, error_message: str) -> str:
    """
    Used by the retry loop (query_pipeline.py) when the first generated
    SQL fails validation or execution. Feeds the error back to the LLM
    so it can self-correct instead of blindly regenerating.
    """
    return f"""{SYSTEM_INSTRUCTIONS}

{schema_context}

The previous attempt to answer this question produced SQL that failed.

Question: {question}

Previous SQL:
{failed_sql}

Error:
{error_message}

Fix the SQL and return ONLY the corrected raw SQL query.
SQL:"""