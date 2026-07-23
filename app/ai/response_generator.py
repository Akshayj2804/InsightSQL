# app/ai/response_generator.py
"""
Second LLM call: takes the question + SQL + result rows, produces a
plain-English answer. Uses Groq (OpenAI-compatible API).
"""

import os
import logging
import pandas as pd
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"),
    base_url="https://api.groq.com/openai/v1",
)
MODEL_NAME = os.getenv("RESPONSE_GEN_MODEL", "llama-3.3-70b-versatile")

MAX_ROWS_IN_PROMPT = 20


def generate_response(question: str, sql: str, result_df: pd.DataFrame) -> str:
    if result_df.empty:
        return "I ran the query, but it returned no results — there may be no data matching that criteria."

    prompt = _build_response_prompt(question, sql, result_df)
    answer = _call_llm(prompt)
    return answer


def _build_response_prompt(question: str, sql: str, result_df: pd.DataFrame) -> str:
    truncated = len(result_df) > MAX_ROWS_IN_PROMPT
    display_df = result_df.head(MAX_ROWS_IN_PROMPT)
    results_text = display_df.to_string(index=False)

    truncation_note = (
        f"\n(Showing first {MAX_ROWS_IN_PROMPT} of {len(result_df)} total rows.)"
        if truncated else ""
    )

    return f"""You are a helpful data analyst. Answer the user's question in plain English,
using ONLY the query results below. Be concise — 2-4 sentences. Include specific
numbers from the results. Do not mention SQL, tables, or databases in your answer.

Question: {question}

SQL that was run:
{sql}

Query results:
{results_text}
{truncation_note}

Answer:"""


def _call_llm(prompt: str) -> str:
    logger.info("Calling LLM for response generation")
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=300,
    )
    return response.choices[0].message.content.strip()


if __name__ == "__main__":
    import logging
    import pandas as pd

    logging.basicConfig(level=logging.INFO)

    fake_df = pd.DataFrame({
        "product_name": ["Topipizole", "Choriotrisin", "Acantaine"],
        "total_sales": [452000.50, 398210.25, 310500.00],
    })

    answer = generate_response(
        question="What are the top 3 products by total sales?",
        sql="SELECT product_name, SUM(sales_amount) AS total_sales FROM ... LIMIT 3",
        result_df=fake_df,
    )
    print(answer)