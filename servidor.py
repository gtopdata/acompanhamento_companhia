"""Servico HTTP que o n8n chama para gerar os relatorios e baixar os arquivos.

Endpoints
    GET  /saude                         -> {"status": "ok"}
    POST /gerar?modelo=todos&data=...   -> roda gerar_relatorio.py e devolve o manifesto de envios
    GET  /arquivo?caminho=...           -> baixa um arquivo gerado (somente dentro de data/output)

Seguranca: defina API_TOKEN no ambiente; o n8n envia o mesmo valor no cabecalho X-API-Token.
Executar:  uvicorn servidor:app --host 0.0.0.0 --port 8000
"""
import json
import os
import subprocess
import sys
import threading
from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse

from app import config

RAIZ = Path(__file__).resolve().parent
TOKEN = os.environ.get("API_TOKEN", "")
MODELOS = {"diretoria", "departamento", "loja", "unidade", "todos"}
TIMEOUT_GERACAO = int(os.environ.get("TIMEOUT_GERACAO", "1500"))  # segundos

app = FastAPI(title="Relatórios GTOP", docs_url=None, redoc_url=None)
_trava = threading.Lock()  # uma geracao por vez


def autenticar(x_api_token: str = Header(default="")) -> None:
    if TOKEN and x_api_token != TOKEN:
        raise HTTPException(status_code=401, detail="Token inválido")


@app.get("/saude")
def saude() -> dict:
    return {"status": "ok"}


@app.post("/gerar", dependencies=[Depends(autenticar)])
def gerar(
    modelo: str = Query("todos"),
    data: str | None = Query(None, description="DD/MM/AAAA; padrão: ontem"),
    sem_ia: bool = Query(False),
    forcar: bool = Query(False, description="gera mesmo com a base desatualizada"),
) -> dict:
    if modelo not in MODELOS:
        raise HTTPException(status_code=400, detail=f"modelo deve ser um de {sorted(MODELOS)}")
    # Protecao: sem --data, o relatorio assume "ontem". Se a base nao foi atualizada hoje, os numeros
    # seriam de outro dia com a data errada no relatorio; melhor falhar do que enviar errado.
    if not data and not forcar and os.environ.get("EXIGIR_BASE_DO_DIA", "1") != "0":
        base = config.FATO_DIR / "fato_gestao_diaria_loja.parquet"
        if not base.exists():
            raise HTTPException(status_code=412, detail=f"Base não encontrada: {base.name}")
        atualizada = datetime.fromtimestamp(base.stat().st_mtime)
        if atualizada.date() != date.today():
            raise HTTPException(
                status_code=412,
                detail=f"Base desatualizada: última atualização em {atualizada:%d/%m/%Y %H:%M}. "
                       "Aguarde o coordenador ou use forcar=true.",
            )
    cmd = [sys.executable, str(RAIZ / "gerar_relatorio.py"), "--modelo", modelo]
    if data:
        cmd += ["--data", data]
    if sem_ia:
        cmd.append("--sem-ia")
    if not _trava.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Já existe uma geração em andamento")
    try:
        (config.OUTPUT_DIR / "manifesto.json").unlink(missing_ok=True)  # nunca devolver manifesto antigo
        proc = subprocess.run(
            cmd, cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=TIMEOUT_GERACAO, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="A geração excedeu o tempo limite")
    finally:
        _trava.release()
    saida = proc.stdout + proc.stderr
    # avisos importantes (ex.: falha da IA) primeiro, para nao se perderem no fim de um log longo
    destaques = [ln for ln in saida.splitlines() if ln.startswith(("Briefing", "Aviso"))]
    log = ("\n".join(destaques) + "\n---\n" if destaques else "") + saida[-3500:]
    arq = config.OUTPUT_DIR / "manifesto.json"
    if proc.returncode != 0 or not arq.exists():
        raise HTTPException(status_code=500, detail={"erro": "falha ao gerar os relatórios", "log": log})
    manifesto = json.loads(arq.read_text(encoding="utf-8"))
    manifesto["log"] = log
    return manifesto


@app.get("/arquivo", dependencies=[Depends(autenticar)])
def arquivo(caminho: str = Query(...)) -> FileResponse:
    destino = Path(caminho).resolve()
    if config.OUTPUT_DIR.resolve() not in destino.parents or not destino.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    return FileResponse(destino, filename=destino.name)
