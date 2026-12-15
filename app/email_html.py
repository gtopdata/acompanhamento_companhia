"""Corpo do e-mail diario (HTML com estilos inline, compativel com Outlook/Gmail)."""
from datetime import date
from html import escape

from app import formatters as f
from app.assinatura import bloco_assinatura, etiqueta_topo
from app.metrics import Periodo
from app.sinais import FAIXA_ATING_PLAUSIVEL, avisos_de_dados, distorcoes

NAVY, MUTED, LINE, SOFT = "#08254f", "#5f6f89", "#dde4f0", "#f3f6fb"
POS, NEG, AMBAR_TX = "#1a7a4c", "#b83a47", "#8a5a00"
BG_NEG, BG_AMBAR, BG_POS = "#fbe3e5", "#fff1d6", "#e3f3ea"

TD = "padding:7px 8px;border-bottom:1px solid #e8edf6;font-size:12px;"


# ------------------------------------------------------------ celulas coloridas
def _cell(texto: str, estilo: str = "", align: str = "right") -> str:
    nowrap = "white-space:nowrap;" if align == "right" else ""
    return f'<td style="{TD}text-align:{align};{nowrap}{estilo}">{texto}</td>'


def _ating(a) -> str:
    """Formatacao condicional do atingimento: vermelho < 80%, ambar < 95%, verde >= 100%."""
    if a is None:
        return _cell("-")
    if a < 0.80:
        est = f"background:{BG_NEG};color:{NEG};font-weight:700;"
    elif a < 0.95:
        est = f"background:{BG_AMBAR};color:{AMBAR_TX};font-weight:700;"
    elif a >= 1:
        est = f"background:{BG_POS};color:{POS};font-weight:700;"
    else:
        est = f"color:{NAVY};font-weight:700;"
    return _cell(f.percentual(a), est)


def _sinal(valor, texto: str) -> str:
    if valor is None:
        return _cell("-")
    return _cell(texto, f"color:{POS if valor >= 0 else NEG};")


def _tabela(
    titulo: str, cabecalho: list[str], linhas: list[str], legenda: str = "", esq: int = 1, w0: str = "30%"
) -> str:
    ths = "".join(
        f'<th style="padding:8px;font-size:11px;color:#fff;background:{NAVY};text-align:'
        f'{"left" if i < esq else "right"};{"width:" + w0 + ";" if i == 0 else ""}">{h}</th>'
        for i, h in enumerate(cabecalho)
    )
    leg = f'<div style="font-size:11px;color:{MUTED};margin-top:6px">{legenda}</div>' if legenda else ""
    return (
        f'<div style="margin-top:22px;font-size:13px;font-weight:700;color:{NAVY}">{titulo}</div>'
        f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        f'style="margin-top:8px;border-collapse:collapse;background:#fff;border:1px solid {LINE}">'
        f"<tr>{ths}</tr>{''.join(linhas)}</table>{leg}"
    )


# ------------------------------------------------------------------- blocos
def _resultados(rel: dict[str, Periodo], data_ref: date, loja_unica: bool = False, loja_nova: bool = False) -> str:
    d = data_ref.strftime("%d/%m")
    nomes = {
        "dia": f"Dia anterior ({d})",
        "mes": f"Mês (01/{data_ref:%m} a {d})",
        "ano": f"Ano (01/01 a {d})",
    }
    linhas = []
    for k in ("dia", "mes", "ano"):
        p = rel[k]
        t, m = p.total, p.total_mesmas_lojas
        linhas.append(
            f"<tr>{_cell(f'<b>{nomes[k]}</b>', '', 'left')}"
            f"{_cell(f.moeda_compacta(t.venda))}"
            f"{_cell(f.moeda_compacta(t.meta))}"
            f"{_ating(t.atingimento)}"
            f"{_sinal(t.vs_ano_anterior, f.percentual(t.vs_ano_anterior, True))}"
            + ("" if loja_unica else f"{_sinal(m.vs_ano_anterior, f.percentual(m.vs_ano_anterior, True))}")
            + "</tr>"
        )
    mes = rel["mes"]
    novas = ", ".join(
        f"{c} - {n}" for c, n, i in mes.unidades if c in mes.lojas_novas and (i.venda or i.meta)
    )
    if loja_unica:
        return _tabela(
            "Resultado do período",
            ["Período", "Vendas", "Meta até a data", "% da meta", "vs. 2025"],
            linhas,
            "Loja nova (não operava desde janeiro de 2025): o comparativo com 2025 pode não ser equivalente." if loja_nova else "",
        )
    return _tabela(
        "Resultado do período",
        ["Período", "Vendas", "Meta até a data", "% da meta", "vs. 2025 (todas as lojas)", "vs. 2025 (mesmas lojas)"],
        linhas,
        f"Mesmas lojas: exclui lojas novas ({escape(novas) if novas else 'nenhuma'}).",
    )


def _tabela_unidades(rel: dict[str, Periodo], diretoria: bool = False) -> str:
    """Unidades mais distantes da meta de venda no mes (5 maiores deficits).

    diretoria=True: formato enxuto (saldo, % da meta, vs. 2025). Padrao (comprador): com % do dia e margem.
    """
    dia = {c: i for c, _, i in rel["dia"].unidades}
    pior = sorted((x for x in rel["mes"].unidades if x[2].tem_meta), key=lambda x: x[2].saldo)[:5]
    linhas = []
    for cod, nome, i in pior:
        desvio = None if i.desvio_margem is None else i.desvio_margem
        if diretoria:
            linhas.append(
                f"<tr>{_cell(escape(f'{cod} - {nome}'), '', 'left')}"
                f"{_sinal(i.saldo, f.moeda_compacta(i.saldo, True))}"
                f"{_ating(i.atingimento)}"
                f"{_sinal(i.vs_ano_anterior, f.percentual(i.vs_ano_anterior, True))}</tr>"
            )
        else:
            linhas.append(
                f"<tr>{_cell(escape(f'{cod} - {nome}'), '', 'left')}"
                f"{_ating(i.atingimento)}"
                f"{_sinal(i.saldo, f.moeda_compacta(i.saldo, True))}"
                f"{_ating(dia[cod].atingimento)}"
                f"{_sinal(i.vs_ano_anterior, f.percentual(i.vs_ano_anterior, True))}"
                f"{_sinal(desvio, f.pontos_percentuais(desvio) if desvio is not None else '-')}</tr>"
            )
    if diretoria:
        return _tabela(
            "Unidades com maior distância da meta de venda no mês",
            ["Unidade", "Saldo vs. meta (mês)", "% da meta (mês)", "vs. 2025 (mês)"],
            linhas, w0="40%",
        )
    return _tabela(
        "Unidades com maior distância da meta de venda no mês",
        ["Unidade", "% da meta (mês)", "Saldo vs. meta (mês)", "% da meta (dia)", "vs. 2025 (mês)", "Margem vs. meta"],
        linhas,
    )


def _tabela_departamentos(rel: dict[str, Periodo]) -> str:
    lo, hi = FAIXA_ATING_PLAUSIVEL
    itens = [
        i for _, _, g in rel["mes"].grupos for i in g
        if i[2].tem_meta and lo <= i[2].atingimento <= hi
    ]
    pior = sorted(itens, key=lambda x: x[2].saldo)[:5]
    linhas = []
    for _, nome, i in pior:
        linhas.append(
            f"<tr>{_cell(escape(nome), '', 'left')}"
            f"{_sinal(i.saldo, f.moeda_compacta(i.saldo, True))}"
            f"{_ating(i.atingimento)}"
            f"{_sinal(i.vs_ano_anterior, f.percentual(i.vs_ano_anterior, True))}</tr>"
        )
    return _tabela(
        "Departamentos com maior distância da meta no mês",
        ["Departamento", "Saldo vs. meta (mês)", "% da meta (mês)", "vs. 2025 (mês)"],
        linhas,
        "Departamentos com meta possivelmente desalinhada ficam fora deste ranking.",
        w0="40%",
    )


def _tabela_distorcoes(rel: dict[str, Periodo]) -> str:
    itens = distorcoes(rel)
    if not itens:
        return ""
    linhas = [
        f"<tr>{_cell(escape(x['item']), '', 'left')}"
        f"{_cell(escape(x['indicador']), f'color:{AMBAR_TX};font-weight:700;background:{BG_AMBAR};')}"
        f"{_cell(escape(x['obs']), f'color:{MUTED};', 'left')}</tr>"
        for x in itens
    ]
    return _tabela("Dados a conferir", ["Item", "Indicador", "Observação"], linhas, esq=3, w0="28%")


def _item(i: dict) -> str:
    alta = i["prioridade"] == "alta"
    cor = NEG if alta else "#c77d0a"
    return (
        f'<div style="border:1px solid {LINE};border-left:4px solid {cor};border-radius:8px;background:#fff;'
        f'padding:11px 14px;margin-top:10px">'
        f'<div style="font-size:14px;font-weight:700;color:{NAVY}">{escape(i["titulo"])}</div>'
        f'<div style="font-size:12.5px;color:#33415c;line-height:1.5;margin-top:5px">{escape(i["evidencia"])}</div>'
        f'<div style="font-size:12.5px;color:{MUTED};line-height:1.5;margin-top:3px">'
        f'<b>Possível leitura:</b> {escape(i["possivel_leitura"])}</div>'
        f"</div>"
    )


def _avisos(avisos: list[str]) -> str:
    """Avisos importantes de validacao dos dados, em texto corrido (a tabela 'Dados a conferir' foi removida)."""
    if not avisos:
        return ""
    itens = "".join(f'<li style="margin:3px 0">{escape(a)}</li>' for a in avisos)
    return (
        f'<div style="margin-top:16px;border:1px solid {LINE};border-left:4px solid #c77d0a;border-radius:8px;'
        f'background:#fff;padding:10px 14px">'
        f'<div style="font-size:11px;font-weight:700;color:{AMBAR_TX};letter-spacing:.4px">AVISOS SOBRE OS DADOS</div>'
        f'<ul style="margin:5px 0 0;padding-left:18px;font-size:12.5px;color:#33415c;line-height:1.5">{itens}</ul></div>'
    )


def _loja_nova(b: dict | None) -> str:
    """Bloco de acompanhamento da loja recem-inaugurada (texto escrito pela IA)."""
    if not b:
        return ""
    obs = "".join(
        f'<li style="margin:3px 0">{escape(o)}</li>' for o in b.get("observacoes", [])
    )
    return (
        f'<div style="margin-top:16px;border:1px solid {LINE};border-left:4px solid #2a6df4;border-radius:8px;'
        f'background:#fff;padding:12px 14px">'
        f'<div style="font-size:11px;font-weight:700;color:#2a6df4;letter-spacing:.4px">LOJA NOVA EM ACOMPANHAMENTO</div>'
        f'<div style="font-size:14px;font-weight:700;color:{NAVY};margin-top:3px">{escape(b["unidade"])}</div>'
        f'<div style="font-size:12.5px;color:#33415c;line-height:1.5;margin-top:5px">{escape(b["resumo"])}</div>'
        f'<ul style="margin:6px 0 0;padding-left:18px;font-size:12.5px;color:#33415c;line-height:1.5">{obs}</ul>'
        f'<div style="font-size:12.5px;color:{NAVY};line-height:1.5;margin-top:6px">'
        f'<b>Para acompanhar:</b> {escape(b["monitorar"])}</div></div>'
    )


def _descobertas(itens: list[dict] | None) -> str:
    if not itens:
        return ""
    cards = "".join(
        f'<div style="border:1px solid {LINE};border-radius:8px;background:#fff;padding:10px 14px;margin-top:8px">'
        f'<div style="font-size:13px;font-weight:700;color:{NAVY}">{escape(d["titulo"])}</div>'
        f'<div style="font-size:12.5px;color:#33415c;line-height:1.5;margin-top:3px">{escape(d["texto"])}</div></div>'
        for d in itens
    )
    return (
        f'<div style="margin-top:18px;font-size:13px;font-weight:700;color:{NAVY}">O que os números revelam</div>{cards}'
    )


def montar_email(
    rel: dict[str, Periodo], data_ref: date, briefing: dict | None, logo_uri: str | None = None
) -> str:
    """logo_uri so e usado na versao em imagem (clientes de e-mail bloqueiam data URI)."""
    d = data_ref.strftime("%d/%m/%Y")
    if briefing:
        resumo = (
            f'<div style="font-size:14px;color:#33415c;line-height:1.55;margin-top:16px">{escape(briefing["resumo"])}</div>'
        )
        if briefing["itens"]:
            itens = (
                f'<div style="margin-top:18px;font-size:13px;font-weight:700;color:{NAVY}">Pontos de atenção</div>'
                + "".join(_item(i) for i in briefing["itens"])
            )
        else:
            itens = ""
        destaque = (
            f'<div style="margin-top:14px;padding:10px 14px;border-radius:8px;background:{BG_POS};'
            f'font-size:12.5px;color:{POS};line-height:1.5"><b>Em destaque:</b> '
            f'{escape(briefing["destaque_positivo"])}</div>'
            if briefing.get("destaque_positivo") else ""
        )
        texto_resumo = resumo + _loja_nova(briefing.get("loja_nova")) + _avisos(avisos_de_dados(rel, data_ref))
        texto_itens = itens + _descobertas(briefing.get("descobertas")) + destaque
    else:
        texto_itens = ""
        texto_resumo = (
            f'<div style="font-size:12.5px;color:{MUTED};margin-top:16px">'
            f"A leitura automática não ficou disponível hoje; seguem as tabelas e o relatório em anexo.</div>"
        ) + _avisos(avisos_de_dados(rel, data_ref))

    corpo = f"""{texto_resumo}
{_resultados(rel, data_ref)}
{texto_itens}
{_tabela_unidades(rel, diretoria=True)}
{_tabela_departamentos(rel)}"""
    rodape = "O relatório completo (unidades e departamentos) segue em anexo em PDF."
    return _moldura(d, "", corpo, rodape, logo_uri, usa_ia=True)


def _moldura(d: str, subtitulo: str, corpo: str, rodape: str, logo_uri: str | None, usa_ia: bool = False) -> str:
    sub = f'<div style="font-size:12.5px;color:#c3cfeb;margin-top:6px">{subtitulo}</div>' if subtitulo else ""
    logo = (
        f'<td width="64" align="right"><img src="{logo_uri}" width="56" height="56" alt="GTOP" '
        f'style="display:block;border-radius:10px"></td>' if logo_uri else ""
    )
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Gestão de resultados - {d}</title></head>
<body style="margin:0;background:{SOFT};font-family:'Segoe UI',Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:20px 12px">
<table role="presentation" width="640" cellspacing="0" cellpadding="0" style="max-width:640px;width:100%">
<tr><td style="background:{NAVY};border-radius:12px 12px 0 0;padding:20px 24px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td>
{etiqueta_topo()}
<div style="font-size:11px;font-weight:700;color:#c3cfeb;letter-spacing:.4px">GRUPO GTOP / GESTÃO DE RESULTADOS</div>
<div style="font-size:22px;font-weight:700;color:#fff;margin-top:4px">Resumo do dia · {d}</div>{sub}</td>{logo}</tr></table></td></tr>
<tr><td style="padding:6px 24px 24px;background:{SOFT}">
{corpo}
<div style="margin-top:22px;padding-top:12px;border-top:1px solid {LINE};font-size:11px;color:{MUTED};line-height:1.5">
{rodape}</div>
{bloco_assinatura(usa_ia=usa_ia)}
</td></tr></table></td></tr></table></body></html>"""


def montar_email_comprador(rel: dict[str, Periodo], data_ref: date, comprador, logo_uri: str | None = None) -> str:
    """E-mail por departamento: so tabelas (sem IA); nao cita nomes de pessoas."""
    d = data_ref.strftime("%d/%m/%Y")
    com_meta = [x for x in rel["mes"].unidades if x[2].tem_meta]
    abaixo = [x for x in com_meta if x[2].saldo < 0]
    mes = rel["mes"].total
    resumo = (
        f'<div style="font-size:14px;color:#33415c;line-height:1.55;margin-top:16px">'
        f"Bom dia. Segue o acompanhamento do departamento <b>{escape(comprador.nome)}</b>: "
        f"no mês, {f.percentual(mes.atingimento)} da meta acumulada, com {len(abaixo)} de {len(com_meta)} "
        f"unidades abaixo da meta.</div>"
    )
    melhores = sorted(com_meta, key=lambda x: -x[2].saldo)[:3]
    linhas = [
        f"<tr>{_cell(escape(f'{c} - {n}'), '', 'left')}{_ating(i.atingimento)}"
        f"{_sinal(i.saldo, f.moeda_compacta(i.saldo, True))}"
        f"{_sinal(i.vs_ano_anterior, f.percentual(i.vs_ano_anterior, True))}</tr>"
        for c, n, i in melhores if i.saldo > 0
    ]
    destaque = _tabela("Unidades com melhor resultado no mês", ["Unidade", "% da meta (mês)", "Saldo vs. meta (mês)", "vs. 2025 (mês)"], linhas) if linhas else ""
    corpo = f"{resumo}{_resultados(rel, data_ref)}{_tabela_unidades(rel)}{destaque}"
    rodape = "O relatório completo (dia, mês e ano por unidade) segue em anexo em PDF."
    return _moldura(d, f"Departamento: {escape(comprador.nome)}", corpo, rodape, logo_uri)


def montar_email_unidade(rel: dict[str, Periodo], data_ref: date, cod: str, nome: str, loja_nova: bool = False,
                         logo_uri: str | None = None) -> str:
    """E-mail de quem recebe so uma loja: mini-resumo da propria loja, sem IA e sem dados de outras lojas."""
    d = data_ref.strftime("%d/%m/%Y")
    mes = rel["mes"].total
    resumo = (
        f'<div style="font-size:14px;color:#33415c;line-height:1.55;margin-top:16px">'
        f"Bom dia. Segue o acompanhamento da unidade <b>{escape(cod)} - {escape(nome)}</b>: "
        f"no mês, {f.percentual(mes.atingimento)} da meta acumulada até {d}.</div>"
    )
    deptos = _tabela_departamentos(rel) if rel["mes"].grupos else ""
    corpo = f"{resumo}{_resultados(rel, data_ref, loja_unica=True, loja_nova=loja_nova)}{deptos}"
    rodape = "O relatório da unidade (resumo e departamentos, em dia, mês e ano) segue em anexo em PDF."
    return _moldura(d, f"Unidade: {escape(cod)} - {escape(nome)}", corpo, rodape, logo_uri)


def montar_email_lojas(rel: dict[str, Periodo], data_ref: date, lojas: list[tuple[str, str]],
                       logo_uri: str | None = None) -> str:
    """E-mail do gerente com varias lojas: somatorio das lojas dele, sem IA e sem dados de outras lojas."""
    d = data_ref.strftime("%d/%m/%Y")
    mes = rel["mes"].total
    nomes = ", ".join(f"{escape(c)} - {escape(n)}" for c, n in lojas)
    resumo = (
        f'<div style="font-size:14px;color:#33415c;line-height:1.55;margin-top:16px">'
        f"Bom dia. Segue o acompanhamento das <b>{len(lojas)} unidades</b> sob sua responsabilidade "
        f"({nomes}), com os resultados somados: no mês, {f.percentual(mes.atingimento)} da meta acumulada "
        f"até {d}.</div>"
    )
    deptos = _tabela_departamentos(rel) if rel["mes"].grupos else ""
    corpo = f"{resumo}{_resultados(rel, data_ref)}{_tabela_unidades(rel, diretoria=True)}{deptos}"
    rodape = "O relatório das suas unidades (somatório, por unidade e por departamento, em dia, mês e ano) segue em anexo em PDF."
    return _moldura(d, f"{len(lojas)} unidades", corpo, rodape, logo_uri)
