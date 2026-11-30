'''imports'''
from pathlib import Path
import os

from dotenv import load_dotenv

SCRIPT_DIR = Path(__file__).resolve().parent

PROJECT_ROOT = SCRIPT_DIR.parent

# Carrega ANTHROPIC_API_KEY e demais variaveis do arquivo .env (nao versionado)
load_dotenv(PROJECT_ROOT / ".env")

# Pasta das bases (parquet); pode ser sobrescrita pela variavel de ambiente INPUT_DIR
INPUT_DIR = Path(os.environ.get("INPUT_DIR", PROJECT_ROOT / "data" / "input"))

OUTPUT_DIR = PROJECT_ROOT / "data" / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
