"""Gera os relatorios diarios: PDF + corpo do e-mail (diretoria com briefing da IA; compradores sem IA).

Uso:
    python gerar_relatorio.py                    # diretoria, data de referencia = ontem
    python gerar_relatorio.py --data 26/11/2026
    python gerar_relatorio.py --sem-ia           # diretoria sem briefing
    python gerar_relatorio.py --reusar-ia        # diretoria reaproveitando o texto da IA ja salvo (sem custo)
    python gerar_relatorio.py --ver-sinais       # mostra os sinais enviados a IA e nao chama a API
    python gerar_relatorio.py --modelo departamento # um PDF + e-mail por departamento (data/input/departamentos.json)
    python gerar_relatorio.py --modelo unidade   # acompanhamento comercial por unidade (NPrinting): 1 PDF por loja + consolidado
    python gerar_relatorio.py --modelo todos     # diretoria + compradores + unidades
Todo envio gerado e listado em data/output/manifesto.json (usado pelo n8n).
EMAIL_TESTE=voce@empresa.com desvia todos os envios para esse(s) endereco(s) (primeiro envio).
"""
import argparse
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from app.unidades import bandeiras_por_unidade

from app import (briefing, compradores, config, email_html, extract, metrics, nprinting, relatorio_comprador,
                 render, sinais, unidades)


def _argumentos():
    ap = argparse.ArgumentParser(description="Relatórios diários de gestão")
    ap.add_argument("--data", help="Data de referência (dia anterior), DD/MM/AAAA. Padrão: ontem.")
    ap.add_argument("--modelo", choices=["diretoria", "departamento", "comprador", "unidade", "todos"], default="diretoria",
                    help="Qual relatório gerar. Padrão: diretoria.")
    ap.add_argument("--departamento", "--comprador", dest="comprador",
                    help="Só este departamento (nome ou código). Padrão: todos do cadastro.")
    ap.add_argument("--cadastro", help="Cadastro de envio por departamento (padrão: data/input/departamentos.json).")
    ap.add_argument("--sem-ia", action="store_true", help="Não gera o briefing de IA (diretoria)")
    ap.add_argument("--reusar-ia", action="store_true",
                    help="Reaproveita o texto da IA já salvo (briefing_AAAAMMDD.json) sem chamar a API: custo zero")
    ap.add_argument("--ver-sinais", action="store_true",
                    help="Imprime os sinais da diretoria e encerra, sem chamar a API")
    return ap.parse_args()


def _rel_bandeiras(df, data_ref) -> dict:
    """Resultado por bandeira (Rede Top, Preceiro) para as paginas 1 extras do relatorio da diretoria."""
    por_unidade = bandeiras_por_unidade(config.INPUT_DIR / "dim_unidade.parquet")
    novas = metrics.identificar_lojas_novas(df, data_ref.year)
    saida = {}
    for _, (chave, _, _) in enumerate(render.BANDEIRAS_RESUMO):
        unidades_b = [u for u, b in por_unidade.items() if b == chave]
        if unidades_b:
            saida[chave] = metrics.calcular_relatorio(
                df[df[metrics.COL_UNIDADE].isin(unidades_b)], data_ref, None, lojas_novas=novas
            )
    return saida


def gerar_diretoria(df, df_dpto, data_ref, args) -> dict | None:
    rel = metrics.calcular_relatorio(df, data_ref, df_dpto)

    pasta_hist = config.OUTPUT_DIR / "historico"
    arq_briefings = config.OUTPUT_DIR / "briefing_historico.json"
    snaps = sinais.carregar_snapshots(pasta_hist, data_ref)
    anteriores = sinais.carregar_briefings_anteriores(arq_briefings, data_ref)
    df_dia = nprinting.carregar_dia(config.INPUT_DIR / "fato_gestao_diaria_dia.parquet")
    bandeira_de = bandeiras_por_unidade(config.INPUT_DIR / "dim_unidade.parquet")
    s = sinais.coletar_sinais(rel, df_dpto, data_ref, snaps, anteriores, bandeira_de, df_dia)

    if args.ver_sinais:
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return None

    html = render.renderizar_html(rel, data_ref, rel_bandeiras=_rel_bandeiras(df, data_ref))
    (config.OUTPUT_DIR / "relatorio.html").write_text(html, encoding="utf-8")
    pdf = render.gerar_pdf(html, config.OUTPUT_DIR / f"gestao_{data_ref:%Y%m%d}.pdf")
    print(f"PDF gerado: {pdf}")

    reaproveitado = False
    if args.reusar_ia and not args.sem_ia:
        arq_ia = config.OUTPUT_DIR / f"briefing_{data_ref:%Y%m%d}.json"
        if arq_ia.exists():
            resultado, reaproveitado = json.loads(arq_ia.read_text(encoding="utf-8")), True
            print(f"Texto da IA reaproveitado de {arq_ia.name} (nenhuma chamada à API).")
        else:
            print(f"Não há {arq_ia.name} para reaproveitar; o e-mail sai sem o texto da IA.")
            resultado = None
    else:
        resultado = None if args.sem_ia else briefing.gerar_briefing(s)
    if resultado and not reaproveitado:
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
    destinatarios = [e.strip() for e in os.environ.get("EMAILS_DIRETORIA", "").split(",") if e.strip()]
    return {
        "modelo": "diretoria",
        "para": destinatarios,
        "assunto": f"Gestão de resultados - {data_ref:%d/%m/%Y}",
        "corpo_html": str(config.OUTPUT_DIR / "email.html"),
        "anexos": [str(pdf)],
        "imagem_whatsapp": str(img),
    }


def gerar_compradores(df, df_dpto, data_ref, args) -> list[dict]:
    """Um PDF + corpo de e-mail por comprador (sem IA). Retorna os itens do manifesto."""
    if df_dpto is None:
        raise SystemExit("A base fato_gestao_diaria_loja_dpto.parquet é necessária para o relatório do comprador.")
    arq = Path(args.cadastro) if args.cadastro else config.INPUT_DIR / "departamentos.json"
    if not arq.exists() and not args.cadastro:
        arq = config.INPUT_DIR / "compradores.json"  # formato antigo
    lista = compradores.carregar_compradores(arq)
    if args.comprador:
        filtro = args.comprador.lower()
        lista = [c for c in lista if filtro in c.nome.lower() or filtro == c.slug or filtro == c.depto_id]
    if not lista:
        raise SystemExit("Nenhum departamento encontrado no cadastro.")
    itens = []
    for c in lista:
        pasta = config.OUTPUT_DIR / "departamentos" / c.slug
        rel = relatorio_comprador.calcular(df, df_dpto, data_ref, c)
        html = relatorio_comprador.gerar_html(rel, data_ref, c)
        pdf = render.gerar_pdf(html, pasta / f"gestao_{c.slug}_{data_ref:%Y%m%d}.pdf")
        corpo = pasta / "email.html"
        corpo.write_text(relatorio_comprador.gerar_email(rel, data_ref, c), encoding="utf-8")
        print(f"[{c.nome}] PDF: {pdf}")
        itens.append({
            "modelo": "departamento",
            "departamento": c.nome,
            "para": c.emails,
            "assunto": f"Acompanhamento do departamento {c.nome} - {data_ref:%d/%m/%Y}",
            "corpo_html": str(corpo),
            "anexos": [str(pdf)],
        })
    return itens


def gerar_unidades(df, df_dpto, data_ref) -> list[dict]:
    """Relatorio por unidade (replica do NPrinting): consolidado (32 paginas) + um PDF por loja."""
    import pandas as pd
    import pymupdf

    if df_dpto is None:
        raise SystemExit("A base fato_gestao_diaria_loja_dpto.parquet é necessária para o relatório por unidade.")
    arq_dim = config.INPUT_DIR / "dim_unidade.parquet"
    fontes = nprinting.Fontes(
        df, df_dpto, nprinting.carregar_dia(config.INPUT_DIR / "fato_gestao_diaria_dia.parquet"),
        pd.read_parquet(arq_dim) if arq_dim.exists() else None,
    )
    alvos = [(cod, nome) for cod, nome in unidades.UNIDADES.items()] + [(None, "Total")]
    paginas = [nprinting.pagina(nprinting.Visao(fontes, cod, data_ref), nome) for cod, nome in alvos]
    pasta = config.OUTPUT_DIR / "unidades"
    pasta.mkdir(parents=True, exist_ok=True)
    consolidado = render.gerar_pdf(
        nprinting.documento(paginas), pasta / f"acompanhamento_comercial_{data_ref:%Y%m%d}.pdf"
    )
    print(f"Consolidado ({len(paginas)} páginas): {consolidado}")

    gerentes = {}
    arq_ger = config.INPUT_DIR / "gerentes.json"
    if arq_ger.exists():  # {"007": ["gerente@empresa.com"], ...}
        gerentes = json.loads(arq_ger.read_text(encoding="utf-8-sig"))
    origem = pymupdf.open(str(consolidado))
    itens = [{
        "modelo": "unidade_consolidado",
        "para": [e.strip() for e in os.environ.get("EMAIL_PRESIDENTE", "").split(",") if e.strip()],
        "assunto": f"Acompanhamento comercial por unidade (consolidado) - {data_ref:%d/%m/%Y}",
        "corpo_html": None, "anexos": [str(consolidado)],
    }]
    for k, (cod, nome) in enumerate(alvos[:-1]):
        destino = pasta / f"{cod}_{data_ref:%Y%m%d}.pdf"
        um = pymupdf.open()
        um.insert_pdf(origem, from_page=k, to_page=k)
        um.save(str(destino))
        um.close()
        email = gerentes.get(cod, [])
        itens.append({
            "modelo": "unidade", "unidade": f"{cod} - {nome}",
            "para": [email] if isinstance(email, str) else list(email),
            "assunto": f"Acompanhamento comercial - {cod} {nome} - {data_ref:%d/%m/%Y}",
            "corpo_html": None, "anexos": [str(destino)],
        })
    origem.close()
    print(f"{len(alvos) - 1} PDFs por unidade em {pasta}")
    return itens


def _corpo_padrao(item: dict) -> str:
    """Corpo simples para envios sem e-mail proprio (relatorios por unidade e consolidado)."""
    return (
        '<div style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#33415c;line-height:1.6">'
        "<p>Bom dia.</p>"
        f"<p>Segue em anexo: <b>{item['assunto']}</b>.</p>"
        '<p style="color:#5f6f89;font-size:12px">Mensagem automática do Grupo GTOP / Gestão de Resultados.</p></div>'
    )


def _finalizar_manifesto(manifesto: list[dict]) -> list[dict]:
    """Inclui o corpo do e-mail como texto e, se EMAIL_TESTE estiver definido, desvia todos os envios.

    EMAIL_TESTE (um ou mais e-mails separados por virgula) serve para o primeiro envio: nada vai para
    diretoria, gerentes ou compradores; os destinatarios reais ficam em `para_original`.
    """
    teste = [e.strip() for e in os.environ.get("EMAIL_TESTE", "").split(",") if e.strip()]
    for item in manifesto:
        arq = item.get("corpo_html")
        item["corpo_html_texto"] = (
            Path(arq).read_text(encoding="utf-8") if arq and Path(arq).exists() else _corpo_padrao(item)
        )
        if teste:
            item["para_original"] = item["para"]
            item["para"] = teste
            item["assunto"] = "[TESTE] " + item["assunto"]
    return manifesto


def main():
    args = _argumentos()
    data_ref = (
        datetime.strptime(args.data, "%d/%m/%Y").date() if args.data else date.today() - timedelta(days=1)
    )

    df = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja.parquet")
    arq_dpto = config.INPUT_DIR / "fato_gestao_diaria_loja_dpto.parquet"
    df_dpto = extract.load_data(arq_dpto) if arq_dpto.exists() else None

    manifesto = []
    if args.modelo in ("diretoria", "todos"):
        item = gerar_diretoria(df, df_dpto, data_ref, args)
        if item:
            manifesto.append(item)
    if args.modelo in ("departamento", "comprador", "todos") and not args.ver_sinais:
        manifesto += gerar_compradores(df, df_dpto, data_ref, args)
    if args.modelo in ("unidade", "todos") and not args.ver_sinais:
        manifesto += gerar_unidades(df, df_dpto, data_ref)
    if manifesto:
        manifesto = _finalizar_manifesto(manifesto)
        arq = config.OUTPUT_DIR / "manifesto.json"
        arq.write_text(
            json.dumps({"data_referencia": f"{data_ref:%Y-%m-%d}", "envios": manifesto}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        print(f"Manifesto de envios: {arq}")


if __name__ == "__main__":
    main()
