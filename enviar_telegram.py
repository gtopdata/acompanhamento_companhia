"""Envia o PDF da diretoria (do ultimo manifesto) para o Telegram dos IDs autorizados.

Uso:  .venv\Scripts\python.exe enviar_telegram.py          (mostra o que faria)
      .venv\Scripts\python.exe enviar_telegram.py --enviar (pede SIM e envia)
"""
import sys

import telegram_bot as t


def main() -> None:
    pdf, ref = t.pdf_diretoria()
    if pdf is None:
        sys.exit("Nenhum PDF da diretoria encontrado. Gere antes: gerar_relatorio.py --modelo diretoria")
    if not t.TOKEN or not t.AUTORIZADOS:
        sys.exit("Defina TELEGRAM_BOT_TOKEN e TELEGRAM_IDS_AUTORIZADOS no .env.")
    d = "/".join(reversed(ref.split("-")))
    print(f"Arquivo: {pdf.name} (referência {d})\nDestinatários (IDs): {', '.join(sorted(t.AUTORIZADOS))}")
    if "--enviar" not in sys.argv:
        sys.exit("Simulação. Use --enviar para enviar de verdade.")
    if input("Digite SIM para enviar: ").strip().upper() != "SIM":
        sys.exit("Cancelado.")
    for uid in sorted(t.AUTORIZADOS):
        try:
            t.enviar_pdf(uid, pdf, f"Gestão de resultados - {d}")
            print(f"  enviado: {uid}")
        except Exception as e:  # noqa: BLE001
            print(f"  FALHOU {uid}: {type(e).__name__} (a pessoa precisa ter iniciado conversa com o bot)")


if __name__ == "__main__":
    main()
