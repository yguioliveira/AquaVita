"""Configuração local: o ambiente do processo tem precedência sobre o .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent


def carregar_ambiente(arquivo=None):
    load_dotenv(arquivo or RAIZ / ".env", override=False)
    os.environ.setdefault("LANGSMITH_TRACING", "false")
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
