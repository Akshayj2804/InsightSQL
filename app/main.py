# app/main.py
"""
FastAPI application entry point.
Run with: uvicorn app.main:app --reload
"""

import logging
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.api.routes import router

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="InsightSQL",
    description="Natural language to SQL analytics over pharma sales data",
    version="1.0.0",
)

app.include_router(router, prefix="/api/v1")

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def serve_frontend():
    return FileResponse(STATIC_DIR / "index.html")