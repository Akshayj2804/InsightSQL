# app/ai/sql_generator.py
"""
Makes the actual LLM call to generate SQL from a question + schema context.
Uses Groq (OpenAI-compatible API) instead of OpenAI directly — free tier,
fast inference, minimal code change since Groq speaks the OpenAI SDK format.
"""

import os
import re
import logging
from openai import OpenAI
from dotenv import load_dotenv
from app.ai.prompt import build_prompt, build_retry_prompt

load_dotenv()

logger = logging.getLogger(__name__)

client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"),
    base_url="https://api.groq.com/openai/v1",
)
MODEL_NAME = os.getenv("SQL_GEN_MODEL", "llama-3.3-70b-versatile")

NO_QUERY_SENTINEL = "NO_QUERY_POSSIBLE"


def generate_sql(question: str, schema_context: str) -> str:
    prompt = build_prompt(question, schema_context)
    raw_output = _call_llm(prompt)
    return _clean_sql(raw_output)


def regenerate_sql(question: str, schema_context: str, failed_sql: str, error_message: str) -> str:
    prompt = build_retry_prompt(question, schema_context, failed_sql, error_message)
    raw_output = _call_llm(prompt)
    return _clean_sql(raw_output)


def _call_llm(prompt: str) -> str:
    logger.info("Calling LLM for SQL generation")
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=400,
    )
    return response.choices[0].message.content.strip()


def _clean_sql(raw: str) -> str:
    text = raw.strip()

    if text == NO_QUERY_SENTINEL:
        return NO_QUERY_SENTINEL

    fence_match = re.match(r"^```(?:sql)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    text = text.rstrip(";").strip()

    return text


if __name__ == "__main__":
    import logging
    from app.ai.schema_loader import build_schema_context
    from app.database.connection import get_readonly_engine

    logging.basicConfig(level=logging.INFO)
    engine = get_readonly_engine()
    schema = build_schema_context(engine)

    sql = generate_sql("What are the top 5 products by total sales?", schema)
    print(sql)