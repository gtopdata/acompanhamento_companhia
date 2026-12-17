"""Gera os relatorios diarios: PDF + corpo do e-mail (diretoria com briefing da IA; compradores sem IA).

Uso:
    python gerar_relatorio.py                    # diretoria, data de referencia = ontem
    python gerar_relatorio.py --data 26/11/2026
    python gerar_relatorio.py --sem-ia           # diretoria sem briefing
    python gerar_relatorio.py --reusar-ia        # diretoria reaproveitando o texto da IA ja salvo (sem custo)
    python gerar_relatorio.py --ver-sinais       # mostra os sinais enviados a IA e nao chama a API
    python gerar_relatorio.py --modelo departamento # um PDF + e-mail por departamento (data/input/departamentos.json)
    python gerar_relatorio.py --modelo loja      # 1 PDF por loja, para quem recebe so a propria loja (dim_email_relatorio)
    python gerar_relatorio.py --modelo loja --unidade 007   # so a loja 007
    python gerar_relatorio.py --modelo unidade   # acompanhamento comercial por unidade (NPrinting): 1 PDF por loja + consolidado
    python gerar_relatorio.py --modelo todos     # rotina diaria: diretoria + departamentos + lojas
Diretoria e lojas levam em anexo tambem o acompanhamento comercial por unidade (1 pagina por loja); --sem-nprinting desliga.
Destinatarios: tabela dim_email_relatorio.parquet (pasta das dimensoes). Sem ela, usa EMAILS_DIRETORIA e departamentos.json.
Todo envio gerado e listado em data/output/manifesto.json (usado pelo n8n).
EMAIL_TESTE=voce@empresa.com desvia todos os envios para esse(s) endereco(s) (primeiro envio).
"""
import argparse
import hashlib
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from app.unidades import bandeiras_por_unidade

from app import (briefing, compradores, config, destinatarios, email_html, extract, metrics, nprinting,
                 relatorio_comprador, relatorio_loja, render, sinais, unidades)


def _argumentos():
    ap = argparse.ArgumentParser(description="Relatórios diários de gestão")
    ap.add_argument("--data", help="Data de referência (dia anterior), DD/MM/AAAA. Padrão: ontem.")
    ap.add_argument("--modelo", choices=["diretoria", "departamento", "comprador", "loja", "unidade", "todos"], default="diretoria",
                    help="Qual relatório gerar. Padrão: diretoria.")
    ap.add_argument("--departamento", "--comprador", dest="comprador",
                    help="Só este departamento (nome ou código). Padrão: todos do cadastro.")
    ap.add_argument("--sem-nprinting", action="store_true",
                    help="Não gera nem anexa o acompanhamento comercial por unidade (mais rápido para testes)")
    ap.add_argument("--unidade", dest="loja", help="Só esta unidade (código, ex.: 007) no modelo loja.")
    ap.add_argument("--cadastro", help="Cadastro de envio por departamento (padrão: data/input/departamentos.json).")
    ap.add_argument("--sem-ia", action="store_true", help="Não gera o briefing de IA (diretoria)")
    ap.add_argument("--reusar-ia", action="store_true",
                    help="Reaproveita o texto da IA já salvo (briefing_AAAAMMDD.json) sem chamar a API: custo zero")
    ap.add_argument("--ver-sinais", action="store_true",
                    help="Imprime os sinais da diretoria e encerra, sem chamar a API")
    return ap.parse_args()


def _rel_bandeiras(df, data_ref) -> dict:
    """Resultado por bandeira (Rede Top, Preceiro) para as paginas 1 extras do relatorio da diretoria."""
    por_unidade = bandeiras_por_unidade(config.DIM_DIR / "dim_unidade.parquet")
    novas = metrics.identificar_lojas_novas(df, data_ref.year)
    saida = {}
    for _, (chave, _, _) in enumerate(render.BANDEIRAS_RESUMO):
        unidades_b = [u for u, b in por_unidade.items() if b == chave]
        if unidades_b:
            saida[chave] = metrics.calcular_relatorio(
                df[df[metrics.COL_UNIDADE].isin(unidades_b)], data_ref, None, lojas_novas=novas
            )
    return saida


def gerar_diretoria(df, df_dpto, data_ref, args, dest=None) -> dict | None:
    rel = metrics.calcular_relatorio(df, data_ref, df_dpto)

    pasta_hist = config.OUTPUT_DIR / "historico"
    arq_briefings = config.OUTPUT_DIR / "briefing_historico.json"
    snaps = sinais.carregar_snapshots(pasta_hist, data_ref)
    anteriores = sinais.carregar_briefings_anteriores(arq_briefings, data_ref)
    df_dia = nprinting.carregar_dia(config.FATO_DIR / "fato_gestao_diaria_dia.parquet")
    bandeira_de = bandeiras_por_unidade(config.DIM_DIR / "dim_unidade.parquet")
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
    if dest is not None:  # tabela dim_email_relatorio: VENDA sem codigo de unidade = rede toda
        para = dest.rede_toda
    else:
        para = [e.strip() for e in os.environ.get("EMAILS_DIRETORIA", "").split(",") if e.strip()]
    return {
        "modelo": "diretoria",
        "para": para,
        "assunto": f"Gestão de resultados - {data_ref:%d/%m/%Y}",
        "corpo_html": str(config.OUTPUT_DIR / "email.html"),
        "anexos": [str(pdf)],
        "imagem_whatsapp": str(img),
    }


# Departamentos que nao recebem relatorio proprio (Servicos, Tabacaria, Insumos, Almoxarifado)
DEPARTAMENTOS_SEM_RELATORIO = {"114", "115", "198", "199"}


def _lista_departamentos(df_dpto, args, dest) -> list:
    """Departamentos a gerar. Com a tabela de destinatarios: COMPRADOR com codigo recebe o seu departamento e
    COMPRADOR sem codigo ("F") recebe todos. Sem a tabela: cadastro departamentos.json."""
    if dest is not None and not args.cadastro:
        ativos = {str(x) for x in df_dpto[compradores.COL_DEPTO].dropna().unique()}
        ids = set(dest.por_departamento) | (set(compradores.NOMES_DEPTO) if dest.todos_departamentos else set())
        ids -= DEPARTAMENTOS_SEM_RELATORIO
        sem_dados = sorted(i for i in ids if i not in ativos)
        if sem_dados:
            print(f"Departamentos sem dados na base (ignorados): {', '.join(sem_dados)}")
        return [compradores.Comprador(i, dest.emails_do_departamento(i)) for i in sorted(ids) if i in ativos]
    arq = Path(args.cadastro) if args.cadastro else config.INPUT_DIR / "departamentos.json"
    if not arq.exists() and not args.cadastro:
        arq = config.INPUT_DIR / "compradores.json"  # formato antigo
    return compradores.carregar_compradores(arq)


def gerar_compradores(df, df_dpto, data_ref, args, dest=None) -> list[dict]:
    """Um PDF + corpo de e-mail por departamento (sem IA). Retorna os itens do manifesto."""
    if df_dpto is None:
        raise SystemExit("A base fato_gestao_diaria_loja_dpto.parquet é necessária para o relatório do comprador.")
    lista = _lista_departamentos(df_dpto, args, dest)
    if args.comprador:
        filtro = args.comprador.lower()
        lista = [c for c in lista if filtro in c.nome.lower() or filtro == c.slug or filtro == c.depto_id]
    if not lista:
        raise SystemExit("Nenhum departamento encontrado para gerar.")
    itens = []
    bandeira_de = bandeiras_por_unidade(config.DIM_DIR / "dim_unidade.parquet")
    for c in lista:
        pasta = config.OUTPUT_DIR / "departamentos" / c.slug
        rel = relatorio_comprador.calcular(df, df_dpto, data_ref, c)
        rel_band = relatorio_comprador.calcular_bandeiras(df, df_dpto, data_ref, c, bandeira_de)
        html = relatorio_comprador.gerar_html(rel, data_ref, c, rel_band)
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
    arq_dim = config.DIM_DIR / "dim_unidade.parquet"
    fontes = nprinting.Fontes(
        df, df_dpto, nprinting.carregar_dia(config.FATO_DIR / "fato_gestao_diaria_dia.parquet"),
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


def _chave_grupo(cods: tuple) -> str:
    """Nome de pasta/arquivo do conjunto de lojas: '007', '007-009-101' ou 'grupo_<hash>' (muitas lojas)."""
    if len(cods) == 1:
        return cods[0]
    return "-".join(cods) if len(cods) <= 4 else "grupo_" + hashlib.md5("-".join(cods).encode()).hexdigest()[:8]


def gerar_lojas(df, df_dpto, data_ref, args, dest) -> list[dict]:
    """Um PDF + e-mail por conjunto de lojas, para quem so recebe a(s) propria(s) loja(s).

    Gerente de 1 loja: relatorio da loja. Gerente de varias: UM relatorio com o somatorio das lojas dele.
    Pessoas com exatamente o mesmo conjunto de lojas dividem o mesmo relatorio (um e-mail, varios destinatarios)."""
    if dest is None or not dest.grupos_de_lojas:
        raise SystemExit("Nenhuma loja com destinatário: a tabela dim_email_relatorio.parquet não foi encontrada "
                         "ou não tem ACOMPANHAMENTO VENDA com código de unidade.")
    novas = metrics.identificar_lojas_novas(df, data_ref.year)
    bandeira_de = bandeiras_por_unidade(config.DIM_DIR / "dim_unidade.parquet")
    grupos = {k: e for k, e in dest.grupos_de_lojas.items() if not args.loja or args.loja.zfill(3) in k}
    if not grupos:
        raise SystemExit(f"Unidade {args.loja} sem destinatário na tabela.")
    itens = []
    for cods, emails in grupos.items():
        chave = _chave_grupo(cods)
        pasta = config.OUTPUT_DIR / "lojas" / chave
        rel = relatorio_loja.calcular(df, df_dpto, data_ref, cods, novas)
        html = relatorio_loja.gerar_html(rel, data_ref, cods, bandeira_de, novas)
        pdf = render.gerar_pdf(html, pasta / f"gestao_{chave}_{data_ref:%Y%m%d}.pdf")
        corpo = pasta / "email.html"
        corpo.write_text(relatorio_loja.gerar_email(rel, data_ref, cods, novas), encoding="utf-8")
        nomes = [f"{c} - {unidades.UNIDADES[c]}" for c in cods]
        print(f"[{' + '.join(nomes)}] PDF: {pdf}")
        itens.append({
            "modelo": "loja",
            "unidade": " + ".join(nomes),
            "unidades": list(cods),
            "para": emails,
            "assunto": (f"Acompanhamento da unidade {nomes[0]} - {data_ref:%d/%m/%Y}" if len(cods) == 1
                        else f"Acompanhamento das suas {len(cods)} unidades - {data_ref:%d/%m/%Y}"),
            "corpo_html": str(corpo),
            "anexos": [str(pdf)],
        })
    return itens


def gerar_nprinting(df, df_dpto, data_ref, dest) -> dict | None:
    """Acompanhamento comercial por unidade (1 pagina por loja), para anexar aos e-mails de venda.

    Rede toda: o consolidado (1 pagina por loja + Total). Uma loja: so a pagina dela. Varias lojas: 1 PDF com
    1 pagina por loja. Retorna {"consolidado": Path, "grupos": {(cods): Path}} ou None se faltar base."""
    import pandas as pd
    import pymupdf

    arq_dia = config.FATO_DIR / "fato_gestao_diaria_dia.parquet"
    if df_dpto is None or not arq_dia.exists():
        print("Aviso: sem fato_gestao_diaria_dia/loja_dpto; o acompanhamento comercial por unidade não será anexado.")
        return None
    dia = nprinting.carregar_dia(arq_dia)
    dia_ant = nprinting._mm_dd_anterior(data_ref)
    if dia is None or not (dia["data"].dt.date == dia_ant).any():
        print(f"Aviso: fato_gestao_diaria_dia não tem o dia {dia_ant:%d/%m/%Y}; "
              "o comparativo diário com o ano anterior sairá vazio.")
    arq_dim = config.DIM_DIR / "dim_unidade.parquet"
    fontes = nprinting.Fontes(df, df_dpto, dia, pd.read_parquet(arq_dim) if arq_dim.exists() else None)
    alvos = list(unidades.UNIDADES.items()) + [(None, "Total")]
    paginas = [nprinting.pagina(nprinting.Visao(fontes, cod, data_ref), nome) for cod, nome in alvos]
    pasta = config.OUTPUT_DIR / "unidades"
    consolidado = render.gerar_pdf(
        nprinting.documento(paginas), pasta / f"acompanhamento_comercial_{data_ref:%Y%m%d}.pdf"
    )
    print(f"Acompanhamento comercial por unidade (consolidado, {len(paginas)} páginas): {consolidado}")

    origem = pymupdf.open(str(consolidado))
    indice = {cod: k for k, (cod, _) in enumerate(alvos) if cod}
    grupos = {}
    for cods in (dest.grupos_de_lojas if dest else {}):
        if len(cods) == 1:
            destino = pasta / f"acompanhamento_comercial_{cods[0]}_{data_ref:%Y%m%d}.pdf"
        else:
            destino = pasta / "grupos" / _chave_grupo(cods) / f"acompanhamento_comercial_{data_ref:%Y%m%d}.pdf"
        destino.parent.mkdir(parents=True, exist_ok=True)
        novo = pymupdf.open()
        for c in cods:
            novo.insert_pdf(origem, from_page=indice[c], to_page=indice[c])
        novo.save(str(destino))
        novo.close()
        grupos[cods] = destino
    origem.close()
    return {"consolidado": consolidado, "grupos": grupos}


def _anexar_nprinting(manifesto: list[dict], nprint: dict | None) -> None:
    """Junta o acompanhamento por unidade ao e-mail da diretoria (consolidado) e aos de loja (paginas da(s) loja(s))."""
    if not nprint:
        return
    for item in manifesto:
        if item["modelo"] == "diretoria":
            item["anexos"].append(str(nprint["consolidado"]))
        elif item["modelo"] == "loja":
            arq = nprint["grupos"].get(tuple(item.get("unidades", [])))
            if arq:
                item["anexos"].append(str(arq))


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
    # Copia oculta (EMAILS_COPIA_OCULTA): recebe um exemplar de cada e-mail, sem aparecer para os destinatarios
    copia = [e.strip().lower() for e in os.environ.get("EMAILS_COPIA_OCULTA", "").split(",") if "@" in e]
    for item in manifesto:
        item["copia_oculta"] = [] if teste else [c for c in copia if c not in {p.lower() for p in item["para"]}]
        arq = item.get("corpo_html")
        item["corpo_html_texto"] = (
            Path(arq).read_text(encoding="utf-8") if arq and Path(arq).exists() else _corpo_padrao(item)
        )
        if teste:
            item["para_original"] = item["para"]
            item["para"] = teste
            item["assunto"] = "[TESTE] " + item["assunto"]
    if os.environ.get("ENVIO_INDIVIDUAL", "1") != "0":
        manifesto = _separar_por_destinatario(manifesto)
    return manifesto


def _separar_por_destinatario(manifesto: list[dict]) -> list[dict]:
    """Um e-mail por destinatario: ninguem ve quem mais recebeu. A copia oculta vai so no primeiro de cada grupo
    (senao ela receberia uma copia por destinatario). ENVIO_INDIVIDUAL=0 volta a um e-mail com todos no Para."""
    saida = []
    for item in manifesto:
        destinos = list(dict.fromkeys(item["para"]))
        if len(destinos) <= 1:
            saida.append(item)
            continue
        for k, email in enumerate(destinos):
            novo = {**item, "para": [email]}
            if k:
                novo["copia_oculta"] = []
            saida.append(novo)
    return saida


def main():
    args = _argumentos()
    data_ref = (
        datetime.strptime(args.data, "%d/%m/%Y").date() if args.data else date.today() - timedelta(days=1)
    )

    df = extract.load_data(config.FATO_DIR / "fato_gestao_diaria_loja.parquet")
    arq_dpto = config.FATO_DIR / "fato_gestao_diaria_loja_dpto.parquet"
    df_dpto = extract.load_data(arq_dpto) if arq_dpto.exists() else None

    dest = destinatarios.carregar()
    if dest is None:
        print(f"Aviso: {destinatarios.ARQUIVO} não encontrado em {config.DIM_DIR}; usando EMAILS_DIRETORIA e departamentos.json.")
    else:
        print(f"Destinatários: {len(dest.rede_toda)} da rede toda, {len(dest.por_unidade)} lojas, "
              f"{len(dest.por_departamento)} departamentos (+{len(dest.todos_departamentos)} com todos).")
        varias = sum(1 for k in dest.grupos_de_lojas if len(k) > 1)
        if varias:
            print(f"Gerentes com mais de uma loja: {varias} conjunto(s) (um e-mail com o somatório das lojas).")
        extras = destinatarios.extras_rede_toda()
        if extras:
            dest.rede_toda = list(dict.fromkeys(dest.rede_toda + extras))
            print(f"Destinatários fixos da rede toda (EMAILS_REDE_TODA_EXTRA): {len(extras)}.")
        for aviso in dest.avisos:
            print(f"Aviso (destinatários): {aviso}")

    manifesto = []
    if args.modelo in ("diretoria", "todos"):
        item = gerar_diretoria(df, df_dpto, data_ref, args, dest)
        if item:
            manifesto.append(item)
    if args.modelo in ("departamento", "comprador", "todos") and not args.ver_sinais:
        manifesto += gerar_compradores(df, df_dpto, data_ref, args, dest)
    if args.modelo in ("loja", "todos") and not args.ver_sinais:
        manifesto += gerar_lojas(df, df_dpto, data_ref, args, dest)
    if args.modelo == "unidade" and not args.ver_sinais:
        manifesto += gerar_unidades(df, df_dpto, data_ref)
    if manifesto and args.modelo in ("diretoria", "loja", "todos") and not args.sem_nprinting and not args.ver_sinais:
        _anexar_nprinting(manifesto, gerar_nprinting(df, df_dpto, data_ref, dest))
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
