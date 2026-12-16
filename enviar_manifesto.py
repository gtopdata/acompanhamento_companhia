"""Envia por SMTP os e-mails listados no manifesto.json (alternativa ao n8n, para testar na sua maquina).

Dois jeitos de enviar:
  1) SMTP direto (precisa de usuario e senha de SMTP no .env);
  2) --webhook: entrega cada e-mail a um workflow do n8n, que envia com a credencial SMTP que JA esta
     configurada la (voce nao precisa saber a senha). Workflow: n8n/workflow_receber_envio.json.

Uso:
    python enviar_manifesto.py                      # simulacao: so mostra o que seria enviado
    python enviar_manifesto.py --enviar             # envia por SMTP (pede confirmacao)
    python enviar_manifesto.py --enviar --webhook   # envia pelo n8n (N8N_WEBHOOK_URL no .env)
    python enviar_manifesto.py --modelo diretoria   # so os envios desse tipo (padrao: diretoria)
    python enviar_manifesto.py --modelo todos       # todos os tipos

Configuracao no .env:  SMTP_HOST, SMTP_PORTA (587), SMTP_USUARIO, SMTP_SENHA, SMTP_REMETENTE
                       ou  N8N_WEBHOOK_URL e N8N_WEBHOOK_TOKEN (para --webhook)
Dica: com EMAIL_TESTE preenchido no .env, gerar_relatorio.py ja desvia todos os envios para o seu e-mail.
"""
import argparse
import json
import mimetypes
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

from app import config


def _montar(item: dict, remetente: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = remetente
    msg["To"] = ", ".join(item["para"])
    msg["Subject"] = item["assunto"]
    if item.get("copia_oculta"):
        msg["Bcc"] = ", ".join(item["copia_oculta"])
    msg.set_content("Este e-mail está em HTML. Se não aparecer, abra no cliente de e-mail com suporte a HTML.")
    msg.add_alternative(item["corpo_html_texto"], subtype="html")
    for caminho in item.get("anexos", []):
        arq = Path(caminho)
        tipo, _ = mimetypes.guess_type(arq.name)
        principal, _, sub = (tipo or "application/octet-stream").partition("/")
        msg.add_attachment(arq.read_bytes(), maintype=principal, subtype=sub, filename=arq.name)
    return msg


def _enviar_pelo_n8n(envios: list[dict]) -> None:
    """Entrega cada e-mail ao webhook do n8n (multipart: campos de texto + o PDF em 'anexo')."""
    import httpx2 as httpx

    url = os.environ.get("N8N_WEBHOOK_URL")
    token = os.environ.get("N8N_WEBHOOK_TOKEN", "")
    if not url:
        raise SystemExit("Defina N8N_WEBHOOK_URL no .env (URL de produção do webhook do n8n).")
    for item in envios:
        files = {}
        for k, caminho in enumerate(item.get("anexos", [])[:2]):  # o workflow recebe ate 2 anexos: anexo e anexo_2
            arq = Path(caminho)
            files["anexo" if k == 0 else "anexo_2"] = (
                arq.name, arq.read_bytes(), mimetypes.guess_type(arq.name)[0] or "application/pdf")
        dados = {"para": ",".join(item["para"]), "assunto": item["assunto"],
                 "copia_oculta": ",".join(item.get("copia_oculta", [])),
                 "corpo_html_texto": item["corpo_html_texto"]}
        r = httpx.post(url, data=dados, files=files or None, headers={"X-Token": token}, timeout=120)
        if r.status_code == 404 and "/webhook-test/" in url:
            raise SystemExit(
                "404: a URL é a de TESTE do n8n (/webhook-test/), que só responde uma vez depois de você clicar em "
                "'Listen for test event' no nó Webhook. Use a URL de PRODUÇÃO (/webhook/...) com o workflow ATIVO."
            )
        if r.status_code >= 400:
            raise SystemExit(f"O n8n respondeu {r.status_code}: {r.text[:300]}")
        print(f"Enviado pelo n8n: {item['assunto']}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Envia os e-mails do manifesto por SMTP")
    ap.add_argument("--enviar", action="store_true", help="envia de verdade (sem isto, apenas simula)")
    ap.add_argument("--exigir-teste", action="store_true",
                    help="aborta se algum destinatario nao for do EMAIL_TESTE (garante que so voce recebe)")
    ap.add_argument("--webhook", action="store_true", help="envia pelo webhook do n8n em vez de SMTP")
    ap.add_argument("--modelo", default="diretoria",
                    help="diretoria | departamento | loja | unidade | unidade_consolidado | todos (padrão: diretoria)")
    args = ap.parse_args()

    arq = config.OUTPUT_DIR / "manifesto.json"
    if not arq.exists():
        raise SystemExit("manifesto.json não encontrado. Rode antes: gerar_relatorio.py --modelo ...")
    envios = json.loads(arq.read_text(encoding="utf-8"))["envios"]
    if args.modelo != "todos":
        envios = [e for e in envios if e["modelo"] == args.modelo]
    com_destino = [e for e in envios if e["para"]]
    print(f"{len(envios)} envio(s) no manifesto; {len(com_destino)} com destinatário.")
    for e in com_destino:
        print(f"  - {e['assunto']}  ->  {', '.join(e['para'])}  ({len(e.get('anexos', []))} anexo(s))")
    sem = len(envios) - len(com_destino)
    if sem:
        print(f"  ({sem} sem destinatário: ignorados)")
    if not com_destino:
        return
    if args.exigir_teste:
        teste = {e.strip().lower() for e in os.environ.get("EMAIL_TESTE", "").split(",") if e.strip()}
        fora = {d.lower() for e in com_destino for d in e["para"]} - teste
        if not teste or fora:
            raise SystemExit("Abortado: há destinatários fora do EMAIL_TESTE (ou EMAIL_TESTE vazio). "
                             "Preencha EMAIL_TESTE no .env e rode gerar_relatorio.py de novo.")
    if not args.enviar:
        print("\nSimulação: nada foi enviado. Use --enviar para enviar.")
        return

    if args.webhook:
        if input("\nConfirma o envio acima pelo n8n? Digite SIM: ").strip() != "SIM":
            raise SystemExit("Cancelado.")
        _enviar_pelo_n8n(com_destino)
        return

    host = os.environ.get("SMTP_HOST")
    usuario = os.environ.get("SMTP_USUARIO")
    senha = os.environ.get("SMTP_SENHA")
    remetente = os.environ.get("SMTP_REMETENTE") or usuario
    if not (host and usuario and senha):
        raise SystemExit("Defina SMTP_HOST, SMTP_USUARIO e SMTP_SENHA no .env.")
    if input("\nConfirma o envio acima? Digite SIM: ").strip() != "SIM":
        raise SystemExit("Cancelado.")

    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORTA", "587")), timeout=60) as s:
        s.starttls()
        s.login(usuario, senha)
        for e in com_destino:
            s.send_message(_montar(e, remetente))
            print(f"Enviado: {e['assunto']}")


if __name__ == "__main__":
    main()
