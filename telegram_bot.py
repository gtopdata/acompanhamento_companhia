"""Bot do Telegram: mesmas perguntas e respostas do portal, direto no celular.

Executar:  .venv\\Scripts\\python.exe telegram_bot.py   (ou abrir_telegram.bat)

.env:
  TELEGRAM_BOT_TOKEN=<token do @BotFather>
  TELEGRAM_IDS_AUTORIZADOS=111111111,222222222   (IDs numericos; use /meuid no bot para descobrir o seu)

Seguranca: quem nao estiver na lista recebe apenas o proprio ID (para pedir liberacao) e nenhum dado.
O bot usa conexao de saida (long polling): nao precisa abrir porta nem ter IP publico.
"""
import dataclasses
import json
import os
import re
import sys
import time
from pathlib import Path

import anthropic
import requests
from dotenv import load_dotenv

try:  # redes corporativas com inspecao SSL: usa os certificados do Windows
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

load_dotenv()

from app import config  # noqa: E402
from app.agente import agente, dados as base  # noqa: E402

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
AUTORIZADOS = {
    x.strip() for x in os.environ.get("TELEGRAM_IDS_AUTORIZADOS", "").split(",") if x.strip()
}
API = f"https://api.telegram.org/bot{TOKEN}"

FORMATO = (
    "Voce esta respondendo pelo Telegram: use texto simples e curto, sem tabelas e sem Markdown "
    "(nada de **, #, | ou crases). Para listas use linhas iniciadas por '- '."
)

AJUDA = (
    "Sou o assistente de resultados do Grupo GTOP. Pergunte, por exemplo:\n"
    "- Quanto a Rede Top vendeu ontem?\n"
    "- Quais as 5 unidades mais abaixo da meta no mês?\n"
    "- Como está a margem da loja 022?\n\n"
    "Comandos: /relatorio (PDF do dia) · /nova (limpa a conversa) · /meuid · /ajuda\n"
    "Os números vêm da base oficial de gestão (dia anterior, mês e ano). Respostas geradas por IA."
)

_historico: dict[str, list[dict]] = {}
_cache = {"assinatura": None, "ref": None, "dados": None}


def _api(metodo: str, **params):
    r = requests.post(f"{API}/{metodo}", json=params, timeout=70)
    r.raise_for_status()
    return r.json()["result"]


def _enviar(chat_id, texto: str) -> None:
    texto = limpar(texto)
    for i in range(0, len(texto), 3900):  # limite do Telegram: 4096
        _api("sendMessage", chat_id=chat_id, text=texto[i:i + 3900])


def pdf_diretoria():
    """(caminho, data_referencia) do PDF da diretoria do ultimo manifesto gerado, ou (None, None)."""
    arq = config.OUTPUT_DIR / "manifesto.json"
    if not arq.exists():
        return None, None
    m = json.loads(arq.read_text(encoding="utf-8"))
    for e in m.get("envios", []):
        if e.get("modelo") == "diretoria" and e.get("anexos"):
            p = Path(e["anexos"][0])
            return (p if p.exists() else None), m.get("data_referencia")
    return None, None


def enviar_pdf(chat_id, caminho: Path, legenda: str = "") -> None:
    with open(caminho, "rb") as fh:
        r = requests.post(
            f"{API}/sendDocument", data={"chat_id": chat_id, "caption": legenda},
            files={"document": (caminho.name, fh, "application/pdf")}, timeout=120,
        )
    r.raise_for_status()


def limpar(texto: str) -> str:
    """Remove marcas de Markdown que o Telegram mostraria literalmente."""
    texto = re.sub(r"\*\*(.+?)\*\*", r"\1", texto)
    texto = re.sub(r"^#{1,6}\s*", "", texto, flags=re.M)
    return texto.replace("`", "").strip()


def _dados():
    """Bases em memoria; recarrega quando os arquivos mudam ou a data de referencia vira."""
    ref = base.data_referencia_padrao()
    assinatura = tuple(
        (config.INPUT_DIR / n).stat().st_mtime if (config.INPUT_DIR / n).exists() else 0
        for n in (base.ARQ_LOJA, base.ARQ_DPTO, base.ARQ_DIM)
    )
    if _cache["dados"] is None or _cache["assinatura"] != assinatura or _cache["ref"] != ref:
        _cache.update(dados=base.carregar(ref), assinatura=assinatura, ref=ref)
    return dataclasses.replace(_cache["dados"], restricao=base.Restricao())  # perfil Diretoria


def _tratar(msg: dict) -> None:
    chat_id = msg["chat"]["id"]
    uid = str(msg.get("from", {}).get("id", chat_id))
    texto = (msg.get("text") or "").strip()
    if not texto:
        return
    comando = texto.split()[0].split("@")[0].lower() if texto.startswith("/") else ""

    if comando == "/meuid":
        _enviar(chat_id, f"Seu ID do Telegram é {uid}.")
        return
    if uid not in AUTORIZADOS:
        _enviar(chat_id, f"Acesso não autorizado. Peça a liberação informando seu ID: {uid}.")
        print(f"[bloqueado] id={uid}")
        return
    if comando in ("/start", "/ajuda", "/help"):
        _enviar(chat_id, AJUDA)
        return
    if comando in ("/relatorio", "/pdf"):
        pdf, ref = pdf_diretoria()
        if pdf is None:
            _enviar(chat_id, "Ainda não há relatório gerado.")
            return
        _api("sendChatAction", chat_id=chat_id, action="upload_document")
        d = "/".join(reversed(ref.split("-"))) if ref else ""
        enviar_pdf(chat_id, pdf, f"Gestão de resultados - {d}")
        print(f"[pdf] id={uid} {pdf.name}")
        return
    if comando == "/nova":
        _historico.pop(uid, None)
        _enviar(chat_id, "Conversa reiniciada.")
        return

    _api("sendChatAction", chat_id=chat_id, action="typing")
    try:
        resp = agente.responder(
            texto, _dados(), _historico.get(uid, []), instrucao_extra=FORMATO,
        )
    except anthropic.APIError as e:
        print(f"[erro anthropic] {type(e).__name__}")
        _enviar(chat_id, "Não consegui consultar o assistente agora. Tente novamente em instantes.")
        return
    except Exception as e:  # noqa: BLE001 - o bot nao pode cair por causa de uma pergunta
        print(f"[erro] {type(e).__name__}: {e}")
        _enviar(chat_id, "Ocorreu um erro ao consultar a base. Tente novamente.")
        return
    h = _historico.setdefault(uid, [])
    h += [{"role": "user", "content": texto}, {"role": "assistant", "content": resp.texto}]
    del h[:-8]
    _enviar(chat_id, resp.texto)
    print(f"[ok] id={uid} tokens={resp.tokens_entrada}/{resp.tokens_saida}")


def main() -> None:
    if not TOKEN:
        sys.exit("Defina TELEGRAM_BOT_TOKEN no .env.")
    if not AUTORIZADOS:
        print("Aviso: TELEGRAM_IDS_AUTORIZADOS vazio; ninguem sera atendido. Use /meuid no bot para pegar os IDs.")
    nome = _api("getMe").get("username")
    print(f"Bot @{nome} em execucao. Autorizados: {len(AUTORIZADOS)}. Feche esta janela para encerrar.")
    offset = None
    while True:
        try:
            params = {"timeout": 50, "allowed_updates": ["message"]}
            if offset:
                params["offset"] = offset
            for u in _api("getUpdates", **params):
                offset = u["update_id"] + 1
                if "message" in u:
                    _tratar(u["message"])
        except requests.RequestException as e:
            print(f"[rede] {type(e).__name__}; nova tentativa em 5 s")
            time.sleep(5)


if __name__ == "__main__":
    main()
