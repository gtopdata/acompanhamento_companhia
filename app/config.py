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

# Tabelas fato e dimensao podem estar em pastas diferentes (producao: FATO_DIR=.../gestao_diaria,
# DIM_DIR=.../dimensao_publica). Sem as variaveis, tudo vem de INPUT_DIR (uso local).
# INPUT_DIR continua guardando a configuracao do projeto (logos, departamentos.json, gerentes.json).
FATO_DIR = Path(os.environ.get("FATO_DIR") or INPUT_DIR)
DIM_DIR = Path(os.environ.get("DIM_DIR") or INPUT_DIR)

OUTPUT_DIR = PROJECT_ROOT / "data" / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
