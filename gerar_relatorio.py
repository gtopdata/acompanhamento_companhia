"""Gera o relatorio diario: PDF + corpo do e-mail (com briefing da IA).

Uso:
    python gerar_relatorio.py                    # data de referencia = ontem
    python gerar_relatorio.py --data 26/11/2026
    python gerar_relatorio.py --sem-ia           # PDF + e-mail sem briefing
    python gerar_relatorio.py --ver-sinais       # mostra os sinais enviados a IA e nao chama a API
"""
import argparse
import json
from datetime import date, datetime, timedelta

from app import briefing, config, email_html, extract, metrics, render, sinais


def main():
    ap = argparse.ArgumentParser(description="Relatório diário de gestão")
    ap.add_argument("--data", help="Data de referência (dia anterior), DD/MM/AAAA. Padrão: ontem.")
    ap.add_argument("--sem-ia", action="store_true", help="Não gera o briefing de IA")
    ap.add_argument("--ver-sinais", action="store_true", help="Imprime os sinais e encerra, sem chamar a API")
    args = ap.parse_args()

    data_ref = (
        datetime.strptime(args.data, "%d/%m/%Y").date() if args.data else date.today() - timedelta(days=1)
    )

    df = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja.parquet")
    arq_dpto = config.INPUT_DIR / "fato_gestao_diaria_loja_dpto.parquet"
    df_dpto = extract.load_data(arq_dpto) if arq_dpto.exists() else None
    rel = metrics.calcular_relatorio(df, data_ref, df_dpto)

    pasta_hist = config.OUTPUT_DIR / "historico"
    arq_briefings = config.OUTPUT_DIR / "briefing_historico.json"
    snaps = sinais.carregar_snapshots(pasta_hist, data_ref)
    anteriores = sinais.carregar_briefings_anteriores(arq_briefings, data_ref)
    s = sinais.coletar_sinais(rel, df_dpto, data_ref, snaps, anteriores)

    if args.ver_sinais:
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return

    html = render.renderizar_html(rel, data_ref)
    (config.OUTPUT_DIR / "relatorio.html").write_text(html, encoding="utf-8")
    pdf = render.gerar_pdf(html, config.OUTPUT_DIR / f"gestao_{data_ref:%Y%m%d}.pdf")
    print(f"PDF gerado: {pdf}")

    resultado = None if args.sem_ia else briefing.gerar_briefing(s)
    if resultado:
        sinais.salvar_briefing(arq_briefings, data_ref, resultado)
        (config.OUTPUT_DIR / f"briefing_{data_ref:%Y%m%d}.json").write_text(
            json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8"
        )

    corpo = email_html.montar_email(rel, data_ref, resultado)
    (config.OUTPUT_DIR / "email.html").write_text(corpo, encoding="utf-8")
    img = render.gerar_imagem(
        email_html.montar_email(rel, data_ref, resultado, logo_uri=render._logo_uri()),
        config.OUTPUT_DIR / f"briefing_{data_ref:%Y%m%d}.png",
    )
    print(f"Imagem para WhatsApp: {img}")
    sinais.salvar_snapshot(pasta_hist, data_ref, rel)
    print(f"E-mail gerado: {config.OUTPUT_DIR / 'email.html'}")


if __name__ == "__main__":
    main()
