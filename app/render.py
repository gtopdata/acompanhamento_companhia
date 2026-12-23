"""monta o contexto das paginas e gera o PDF (Jinja2 + Chromium via Playwright)"""
import base64
import os
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app import config
from app import formatters as f
from app.metrics import Indicadores, Periodo, _somar
from app.unidades import NAO_LOJAS, ORDEM_BANDEIRAS, bandeiras_por_unidade

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
MESES = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]

# Largura x altura da pagina em px (mesma proporcao da proposta)
PAGE_W, PAGE_H = 1308, 924


def _tom(valor, limite=0.0):
    """classe de cor: positivo (verde) / negativo (vermelho) / neutro"""
    if valor is None:
        return ""
    return "pos" if valor >= limite else "neg"


def _sinal_tom(valor):
    return _tom(valor, 0.0)


def _ating_tom(valor):
    return _tom(valor, 1.0)


# ---------------------------------------------------------------- pagina 1
def _saldo_rs(valor) -> str:
    """+R$ 509.014 / -R$ 1.489.881 (inteiro, sem centavos e sem abreviacao)"""
    if valor is None:
        return "-"
    s = "-" if round(valor) < 0 else "+"
    return f"{s}R$ {f.inteiro(abs(valor))}"


def cartao_proprio(p: Periodo) -> str:
    """Linha 'Cartao Proprio' do fim da pagina 1.

    Venda no cartao proprio do periodo (so o valor em R$, sem variacao %), vinda da coluna
    'Venda Cartão Próprio' da base por loja.
    """
    return f"R$ {f.inteiro(p.total.cartao)}"


def _rs(valor, sinal: bool = False) -> str:
    """R$ 1.234 (com sinal explicito quando sinal=True: +R$ 1.234 / -R$ 1.234)"""
    if valor is None:
        return "-"
    s = "-" if round(valor) < 0 else ("+" if sinal else "")
    return f"{s}R$ {f.inteiro(abs(valor))}"


def _margem_lado_a_lado(t: Indicadores, p: Periodo) -> dict:
    """Margem no formato 'R$ | %' (relatorio por departamento)."""
    desvio_rs = t.margem_valor - t.meta_margem_valor
    vs_rs = vs_pct = vs_pp = None
    if t.margem_ano_anterior:
        vs_rs = t.margem_valor - t.margem_ano_anterior
        vs_pct = t.margem_valor / t.margem_ano_anterior - 1
        if t.venda_ano_anterior and t.margem is not None:  # diferenca da taxa de margem (p.p.)
            vs_pp = t.margem - t.margem_ano_anterior / t.venda_ano_anterior
    # mesmas lojas: mesma logica da venda (exclui lojas novas)
    ml = p.total_mesmas_lojas
    vs_rs_ml = vs_pct_ml = None
    if ml.margem_ano_anterior:
        vs_rs_ml = ml.margem_valor - ml.margem_ano_anterior
        vs_pct_ml = ml.margem_valor / ml.margem_ano_anterior - 1
    return {
        "m_vs_ml_rs": _rs(vs_rs_ml, True),
        "m_vs_ml_rs_tom": _sinal_tom(vs_rs_ml),
        "m_vs_ml_pct": f.percentual(vs_pct_ml, True),
        "m_vs_ml_pct_tom": _sinal_tom(vs_pct_ml),
        "m_meta": f"{_rs(t.meta_margem_valor)} | {f.percentual(t.meta_margem)}",
        "m_real": f"{_rs(t.margem_valor)} | {f.percentual(t.margem)}",
        # R$ e % de desvio / vs 2025 levam cor propria (o R$ pode divergir do % quando a venda fica abaixo da meta)
        "m_desvio_rs": _rs(desvio_rs, True),
        "m_desvio_rs_tom": _sinal_tom(desvio_rs if t.meta_margem_valor else None),
        "m_desvio_pp": f.pontos_percentuais(t.desvio_margem),
        "m_desvio_pp_tom": _sinal_tom(t.desvio_margem),
        "m_vs_rs": _rs(vs_rs, True),
        "m_vs_rs_tom": _sinal_tom(vs_rs),
        "m_vs_pct": f.percentual(vs_pct, True),
        "m_vs_pct_tom": _sinal_tom(vs_pct),
        "m_vs_pp": f.pontos_percentuais(vs_pp),
        "m_vs_pp_tom": _sinal_tom(vs_pp),
        "mostra_m_vs": p.nome != "dia",  # margem vs 2025 so no acumulado do mes e do ano
    }


def _pct_inteiro(frac) -> int:
    return int(round((frac or 0) * 100))


def _larg(frac: float) -> str:
    """largura (%) da parte Loja na barra, limitada a 0-100 (a margem do Tele-Vendas pode ser negativa)"""
    return f"{min(max(frac, 0.0), 1.0) * 100:.2f}"


def _pct_ou_vazio(frac) -> str:
    """'82%' (inteiro); vazio quando a fatia nao cabe em 0-100% (ex.: margem negativa do Tele-Vendas)"""
    if frac is None or not 0 <= frac <= 1:
        return ""
    return f" {_pct_inteiro(frac)}%"


def _bloco_tele(t: Indicadores) -> dict:
    """Venda e margem divididas em Piso x Televendas, para o cartao do resumo (so quando ha Tele-Vendas)."""
    return {
        "tele_venda_pct_piso": _pct_ou_vazio(None if t.tele_pct is None else 1 - t.tele_pct),
        "tele_venda_pct_tele": _pct_ou_vazio(t.tele_pct),
        "tele_venda_larg_piso": _larg(1 - (t.tele_pct or 0)),
        "tele_venda_piso": f"R$ {f.inteiro(t.venda_piso)}",
        "tele_venda_tele": f"R$ {f.inteiro(t.venda_tele)}",
        "tele_margem_total": f"R$ {f.inteiro(t.margem_valor)}",
        "tele_margem_pct_piso": _pct_ou_vazio(None if t.margem_tele_pct is None else 1 - t.margem_tele_pct),
        "tele_margem_pct_tele": _pct_ou_vazio(t.margem_tele_pct),
        "tele_margem_larg_piso": _larg(1 - (t.margem_tele_pct or 0)),
        "tele_margem_piso": f"R$ {f.inteiro(t.margem_piso_valor)}",
        "tele_margem_tele": f"R$ {f.inteiro(t.margem_tele)}",
        "tele_taxa_piso": f.percentual(t.margem_piso),
        "tele_taxa_tele": f.percentual(t.margem_tele_taxa),
        "tele_margem_pct_total": f.percentual(t.margem),
        "tele_meta_margem": f"R$ {f.inteiro(t.meta_margem_valor)} | {f.percentual(t.meta_margem)}",
        "tele_desvio_margem": f.pontos_percentuais(t.desvio_margem),
        "tele_desvio_tom": _sinal_tom(t.desvio_margem),
    }


def _cartao_resumo(titulo, datas, classe, p: Periodo, com_cupons: bool = True, loja_unica: bool = False,
                   com_tele: bool = False):
    t: Indicadores = p.total
    return {
        "tele": com_tele,
        **(_bloco_tele(t) if com_tele else {}),
        "titulo": titulo,
        "datas": datas,
        "classe": classe,
        "venda": f"R$ {f.inteiro(t.venda)}",
        "meta_label": "Meta do dia" if p.nome == "dia" else "Meta acumulada até a data",
        "meta": f"R$ {f.inteiro(t.meta)}",
        "ating": f.percentual(t.atingimento),
        "ating_tom": _ating_tom(t.atingimento),
        "saldo": _saldo_rs(t.saldo),
        "saldo_tom": _sinal_tom(t.saldo),
        "margem": f.percentual(t.margem),
        "cupons": f.inteiro(t.cupons) if t.cupons else "-",
        "ticket": f.ticket(t.ticket),
        "vs": f.percentual(t.vs_ano_anterior, mostrar_mais=True),
        "vs_tom": _sinal_tom(t.vs_ano_anterior),
        "mostra_mesmas": p.nome != "dia",
        "mostra_mesmas_lojas": not loja_unica,  # relatorio de uma loja: "mesmas lojas" nao se aplica
        "vs_mesmas": f.percentual(p.total_mesmas_lojas.vs_ano_anterior, mostrar_mais=True),
        "vs_mesmas_tom": _sinal_tom(p.total_mesmas_lojas.vs_ano_anterior),
        "lojas_novas": ", ".join(
            f"{c} - {n}" for c, n, i in p.unidades if c in p.lojas_novas and (i.venda or i.meta)
        ),
        "cartao_proprio": cartao_proprio(p),
        "cartao_proprio_pct": f.percentual(t.cartao_pct),
        "meta_margem": f.percentual(t.meta_margem),
        "desvio_margem": f.pontos_percentuais(t.desvio_margem),
        "desvio_tom": _sinal_tom(t.desvio_margem),
        "perda": f"R$ {f.inteiro(t.perda)}",
        "perda_pct": f.percentual(t.perda_pct),
        "mostra_perda_pct": p.nome != "dia",
        "mostra_dctos": com_cupons,
        "modo_comprador": not com_cupons,  # margem e perdas no formato "R$ | %"
        **(_margem_lado_a_lado(t, p) if not com_cupons else {}),
    }


def pagina_resumo(rel, data_ref: date, com_departamentos: bool, com_cupons: bool = True,
                  subtitulo: str | None = None, logo: str | None = None, marca: str | None = None,
                  loja_unica: bool = False, nota: str | None = None, tele: bool | None = None) -> dict:
    dia, mes, ano = rel["dia"], rel["mes"], rel["ano"]
    d = data_ref.strftime("%d/%m/%Y")
    # Tele-Vendas: so aparece quando ha venda Tele-Vendas no recorte
    # tele=False forca desligado (pagina da Rede Top, que nao trabalha com Tele-Vendas); None = automatico
    com_tele = com_cupons and tele is not False and any(r.total.tem_tele for r in (dia, mes, ano))
    cartoes = [
        _cartao_resumo("DIA ANTERIOR", d, "azul", dia, com_cupons, loja_unica, com_tele),
        _cartao_resumo("ACUMULADO DO MÊS", f"01/{data_ref:%m} a {d}", "verde-agua", mes, com_cupons, loja_unica, com_tele),
        _cartao_resumo("ACUMULADO DO ANO", f"01/01 a {d}", "roxo", ano, com_cupons, loja_unica, com_tele),
    ]
    return {
        "tipo": "resumo",
        "tele": com_tele,
        "titulo": "Gestão do dia, mês e ano" + (f" | {marca}" if marca else ""),
        "logo": logo,
        "subtitulo": subtitulo if subtitulo is not None else "",
        "acento": "azul",
        "cartoes": cartoes,
        "nota_rodape": nota if nota is not None else "Mesmas lojas: exclui lojas novas ("
        + (", ".join(c["lojas_novas"] for c in cartoes[1:2] if c["lojas_novas"]) or "nenhuma")
        + ")",
    }


def _perdas(i: Indicadores, destaque: str = ""):
    return [_c(f.inteiro(i.perda)), _c(f.percentual(i.perda_pct), destaque)]


def _tres_extremos(itens: list[tuple[str, float]], maior_e_melhor: bool) -> dict[str, str]:
    """{codigo: 'dst-pos' | 'dst-neg'} para os 3 melhores e os 3 piores (sem repetir quando ha poucas lojas)."""
    validos = [(c, v) for c, v in itens if v is not None]
    validos.sort(key=lambda x: x[1], reverse=maior_e_melhor)  # melhores primeiro
    n = min(3, len(validos) // 2)
    saida = {c: "dst-pos" for c, _ in validos[:n]}
    saida.update({c: "dst-neg" for c, _ in validos[len(validos) - n:]} if n else {})
    return saida


# --------------------------------------------------------- paginas de unidades
def _c(texto, cls=""):
    return {"t": texto, "c": cls}


def _cartoes_unidades(p: Periodo):
    com_meta = [(cod, nome, i) for cod, nome, i in p.unidades if i.tem_meta]
    abaixo = [x for x in com_meta if x[2].saldo < 0]
    pior = min(com_meta, key=lambda x: x[2].saldo, default=None)
    melhor = max(com_meta, key=lambda x: x[2].saldo, default=None)
    cartoes = [
        {"rotulo": "ABAIXO DA META DE VENDAS", "valor": f"{len(abaixo)} de {len(com_meta)} unidades",
         "tom": "neg", "sub": "Recorte de unidades com meta"},
    ]
    if pior and pior[2].saldo < 0:
        cartoes.append({"rotulo": "MAIOR DÉFICIT", "valor": f.moeda_compacta(pior[2].saldo),
                        "tom": "neg", "sub": f"{pior[0]} - {pior[1]}"})
    else:
        cartoes.append({"rotulo": "MAIOR DÉFICIT", "valor": "Nenhum", "tom": "pos", "sub": "Todas na meta"})
    if melhor and melhor[2].saldo > 0:
        cartoes.append({"rotulo": "MAIOR SUPERÁVIT", "valor": f.moeda_compacta(melhor[2].saldo, True),
                        "tom": "pos", "sub": f"{melhor[0]} - {melhor[1]}"})
    else:
        cartoes.append({"rotulo": "MAIOR SUPERÁVIT", "valor": "Nenhum", "tom": "neg", "sub": "Nenhuma acima da meta"})
    return cartoes


CART_TXT = "Cartão R$ = venda no cartão próprio; Repres. % = cartão ÷ venda da loja."


def pagina_unidades(p: Periodo, data_ref: date, com_cupons: bool = True, subtitulo: str | None = None,
                    somente: set | None = None) -> dict:
    """somente: codigos de unidade a exibir (gerente com varias lojas); padrao: todas."""
    if somente is not None:
        p = replace(p, unidades=[x for x in p.unidades if x[0] in somente])
    d = data_ref.strftime("%d/%m/%Y")
    cfg = {
        "dia": dict(titulo="Dia anterior | Unidades", acento="azul", sub=d,
                    meta="Meta do Dia R$", venda="Venda do Dia R$"),
        "mes": dict(titulo="Acumulado do mês | Unidades", acento="verde-agua", sub=f"01/{data_ref:%m} a {d}",
                    meta="Meta acum.", venda="Venda acum."),
        "ano": dict(titulo="Acumulado do ano | Unidades", acento="roxo", sub=f"01/01 a {d}",
                    meta="Meta acum.", venda="Venda acum."),
    }[p.nome]

    if p.nome == "dia":
        colunas = [cfg["meta"], cfg["venda"], "Ating.", "Saldo R$", "Cartão R$", "Repres. %", "Margem", "Dctos", "Ticket R$", "Perda R$", "Perda %"]
    elif p.nome == "mes":
        colunas = [cfg["meta"], cfg["venda"], "Ating.", "Saldo R$", "Cartão R$", "Repres. %", "Margem", "Desvio marg.", "vs. 2025", "Dctos", "Ticket R$", "Perda R$", "Perda %"]
    else:
        colunas = [cfg["meta"], cfg["venda"], "Ating.", "Saldo R$", "Cartão R$", "Repres. %", "Margem", "vs. 2025", "Dctos", "Ticket R$", "Perda R$", "Perda %"]

    if p.nome in ("mes", "ano"):
        colunas.insert(0, "Meta mês" if p.nome == "mes" else "Meta ano")  # meta do mes inteiro, antes da meta acumulada
    k_venda = colunas.index(cfg["venda"])
    colunas.insert(k_venda + 1, "Tele R$")  # venda do Tele-Vendas (ja inclusa na Venda)

    def _tele(i: Indicadores):
        return _c(f.inteiro(i.venda_tele) if i.venda_tele else "-")

    linhas = []
    por_bandeira: dict = {}
    bandeira_de = bandeiras_por_unidade(config.DIM_DIR / "dim_unidade.parquet")

    # Destaques (3 melhores / 3 piores lojas; CDs e unidades fora de "loja" nao entram)
    lojas = [(cod, i) for cod, _, i in p.unidades if cod not in NAO_LOJAS and i.venda > 0]
    dst_cartao = _tres_extremos([(c, i.cartao_pct) for c, i in lojas], True) if com_cupons else {}
    mes_fechado = (data_ref + timedelta(days=1)).day == 1  # envio no dia 1 = ref e o ultimo dia do mes (d-1)
    perda_ativa = p.nome == "ano" or (p.nome == "mes" and mes_fechado)  # nunca no dia
    dst_perda = _tres_extremos([(c, i.perda_pct) for c, i in lojas], False) if perda_ativa else {}

    for cod, nome, i in p.unidades:
        base = [
            _c(f.inteiro(i.meta)),
            _c(f.inteiro(i.venda)),
            _c(f.percentual(i.atingimento), "b " + _ating_tom(i.atingimento)),
            _c(f.saldo(i.saldo), "b " + _sinal_tom(i.saldo)),
            _c(f.inteiro(i.cartao)),
            _c(f.percentual(i.cartao_pct), dst_cartao.get(cod, "")),
            _c(f.percentual(i.margem)),
        ]
        vs = _c(f.percentual(i.vs_ano_anterior, True), _sinal_tom(i.vs_ano_anterior))
        tk = _c(f.ticket(i.ticket))
        cupons = _c(f.inteiro(i.cupons))
        if p.nome == "dia":
            extra = [cupons, tk]
        elif p.nome == "mes":
            extra = [_c(f.pontos_percentuais(i.desvio_margem), _sinal_tom(i.desvio_margem)), vs, cupons, tk]
        else:
            extra = [vs, cupons, tk]
        base.insert(2, _tele(i))
        if p.nome in ("mes", "ano"):
            base.insert(0, _c(f.inteiro(i.meta_mes_total) if i.meta_mes_total else "-"))
        celulas_un = base + extra + _perdas(i, dst_perda.get(cod, ""))
        por_bandeira.setdefault(bandeira_de.get(cod), []).append((cod, nome, i, celulas_un))

    def _celulas_subtotal(i: Indicadores) -> list:
        sub = [
            _c(f.inteiro(i.meta)), _c(f.inteiro(i.venda)),
            _c(f.percentual(i.atingimento), "b " + _ating_tom(i.atingimento)),
            _c(f.saldo(i.saldo), "b " + _sinal_tom(i.saldo)),
            _c(f.inteiro(i.cartao)), _c(f.percentual(i.cartao_pct)), _c(f.percentual(i.margem)),
        ]
        sub.insert(2, _tele(i))
        if p.nome in ("mes", "ano"):
            sub.insert(0, _c(f.inteiro(i.meta_mes_total) if i.meta_mes_total else "-"))
        vs_s = _c(f.percentual(i.vs_ano_anterior, True), _sinal_tom(i.vs_ano_anterior))
        tk_s, cp_s = _c(f.ticket(i.ticket)), _c(f.inteiro(i.cupons))
        if p.nome == "dia":
            sub += [cp_s, tk_s]
        elif p.nome == "mes":
            sub += [_c(f.pontos_percentuais(i.desvio_margem), _sinal_tom(i.desvio_margem)), vs_s, cp_s, tk_s]
        else:
            sub += [vs_s, cp_s, tk_s]
        return sub + _perdas(i)

    ordem = [b for b in ORDEM_BANDEIRAS if b in por_bandeira] + [
        b for b in por_bandeira if b not in ORDEM_BANDEIRAS and b is not None
    ]
    if por_bandeira.get(None):
        ordem.append(None)
    for b in ordem:
        itens_b = por_bandeira[b]
        if b is not None:
            total_b = _somar([x[2] for x in itens_b])
            linhas.append({"unidade": b, "grupo": True, "celulas": _celulas_subtotal(total_b)})
        for cod, nome, _, cel in itens_b:
            linhas.append({"unidade": f"{cod} - {nome}", "grupo": False, "celulas": cel})

    nota1 = "Tele R$ = venda do Tele-Vendas (inclusa na Venda). Subtotais em azul por bandeira. Saldo = venda - meta do período. Cartão R$ = venda no cartão próprio; Repres. % = cartão ÷ venda da loja."
    nota2 = {
        "dia": "Meta zero: atingimento e saldo não calculados. Dctos = Cupons / Notas; ticket = venda ÷ Dctos.",
        "mes": 'Meta mês = meta do mês inteiro. Desvio de margem = margem - meta de margem (p.p.). Dctos = Cupons / Notas; ticket = venda ÷ Dctos. "-" = meta ou base não disponível.',
        "ano": "Atingimento anual sobre a meta acumulada até a data. Meta ano = meta do ano inteiro. Dctos = Cupons / Notas; ticket = venda ÷ Dctos.",
    }[p.nome]

    partes = []
    if com_cupons:
        partes.append("Repres. %: verde = 3 maiores, vermelho = 3 menores")
    if perda_ativa:
        partes.append("Perda %: verde = 3 menores, vermelho = 3 maiores")
    legenda = ("Destaques entre as lojas (CDs fora): " + "; ".join(partes) + ".") if partes else ""

    if not com_cupons:  # relatorio por departamento: sem Dctos, Ticket e Cartao Proprio
        fora = {k for k, h in enumerate(colunas) if h in ("Dctos", "Ticket R$", "Cartão R$", "Repres. %", "Tele R$")}
        colunas = [h for k, h in enumerate(colunas) if k not in fora]
        for ln in linhas:
            ln["celulas"] = [c for k, c in enumerate(ln["celulas"]) if k not in fora]
        nota1 = nota1.replace(" " + CART_TXT, "").replace("Tele R$ = venda do Tele-Vendas (inclusa na Venda). ", "")
        nota2 = nota2.replace(" Dctos = Cupons / Notas; ticket = venda ÷ Dctos.", "")

    return {
        "tipo": "unidades",
        "classe_tabela": "dep un",
        "coluna_inicial": "Bandeira / unidade",
        "titulo": cfg["titulo"],
        "subtitulo": subtitulo or f"{cfg['sub']} | Venda das unidades conforme a origem; linhas de pré-venda fora desta tabela",
        "acento": cfg["acento"],
        "cartoes": _cartoes_unidades(p),
        "colunas": colunas,
        "linhas": linhas,
        "notas": [n for n in (nota1, legenda, nota2) if n],
    }



# ---------------------------------------------------- paginas de departamentos
def _cartoes_departamentos(p: Periodo):
    deptos = [(nome, i) for _, _, itens in p.grupos for _, nome, i in itens if i.tem_meta and i.saldo < 0]
    deptos.sort(key=lambda x: x[1].saldo)
    return [
        {"rotulo": f"VARIAÇÃO META R$ | {nome.upper()}", "valor": f.moeda_compacta(i.saldo), "tom": "neg",
         "sub": f"{f.percentual(i.atingimento)} de atingimento"}
        for nome, i in deptos[:3]
    ]


def pagina_departamentos(p: Periodo, data_ref: date, subtitulo: str | None = None) -> dict:
    d = data_ref.strftime("%d/%m/%Y")
    cfg = {
        "dia": dict(titulo="Dia anterior | Departamentos", acento="azul", sub=d,
                    colunas=["Meta do dia R$", "Venda do dia R$", "Atingimento", "Saldo R$", "Margem do dia", "Perda R$", "Perda %"],
                    nota2="Comparação diária com 2025 e meta de margem diária não são exibidas neste recorte."),
        "mes": dict(titulo="Acumulado do mês | Departamentos", acento="verde-agua", sub=f"01/{data_ref:%m} a {d}",
                    colunas=["Meta mês R$", "Meta acum. R$", "Venda acum. R$", "Ating.", "Saldo R$", "Margem", "Desvio marg.", "vs. 2025", "Perda R$", "Perda %"],
                    nota2="Meta mês = meta do mês inteiro. Desvio de margem em pontos percentuais. Comparativos com 2025 calculados sobre o mesmo período do ano anterior."),
        "ano": dict(titulo="Acumulado do ano | Departamentos", acento="roxo", sub=f"01/01 a {d}",
                    colunas=["Meta ano R$", "Meta acum. R$", "Venda acum. R$", "Ating.", "Saldo R$", "Margem", "vs. 2025", "Perda R$", "Perda %"],
                    nota2="Meta acum. = meta até a data de referência. Meta ano = meta do ano inteiro."),
    }[p.nome]

    def celulas(i: Indicadores, forte: bool):
        b = "b " if forte else ""
        base = [
            _c(f.inteiro(i.meta)),
            _c(f.inteiro(i.venda)),
            _c(f.percentual(i.atingimento), "b " + _ating_tom(i.atingimento)),
            _c(f.saldo(i.saldo), "b " + _sinal_tom(i.saldo)),
            _c(f.percentual(i.margem)),
        ]
        if p.nome in ("mes", "ano"):
            base.insert(0, _c(f.inteiro(i.meta_mes_total) if i.meta_mes_total else "-"))
        if p.nome == "mes":
            base += [_c(f.pontos_percentuais(i.desvio_margem), _sinal_tom(i.desvio_margem)),
                     _c(f.percentual(i.vs_ano_anterior, True), _sinal_tom(i.vs_ano_anterior))]
        elif p.nome == "ano":
            base += [_c(f.percentual(i.vs_ano_anterior, True), _sinal_tom(i.vs_ano_anterior))]
        base += _perdas(i)
        if forte:
            base = [{**c, "c": ("b " + c["c"]).strip()} if "b" not in c["c"].split() else c for c in base]
        return base

    linhas = []
    for nome_grupo, total, itens in p.grupos:
        linhas.append({"unidade": nome_grupo, "grupo": True, "celulas": celulas(total, True)})
        for _, nome, i in itens:
            linhas.append({"unidade": nome, "grupo": False, "celulas": celulas(i, False)})

    return {
        "tipo": "unidades",
        "classe_tabela": "dep",
        "titulo": cfg["titulo"],
        "subtitulo": subtitulo or f"{cfg['sub']} | Consolidado dos departamentos; linhas de pré-venda fora desta tabela",
        "acento": cfg["acento"],
        "cartoes": _cartoes_departamentos(p),
        "coluna_inicial": "Grupo / departamento",
        "colunas": cfg["colunas"],
        "linhas": linhas,
        "notas": ['Subtotais em azul. Ordem fixa de grupos e departamentos nos três períodos. Sem meta, atingimento e saldo ficam como "-".',
                  cfg["nota2"]],
    }

# ------------------------------------------------------------------- render
# Bandeiras com pagina 1 propria na diretoria: (chave em rel_bandeiras, nome exibido, arquivo da logo)
BANDEIRAS_RESUMO = [("REDE TOP", "Rede Top", "logo redetop.png"), ("PRECEIRO", "Preceiro", "logo preceiro.png")]


def montar_paginas(rel, data_ref: date, rel_bandeiras: dict | None = None) -> list[dict]:
    """Pagina 1 = GTOP (total); depois uma pagina 1 por bandeira (se houver) e as paginas de detalhe."""
    com_deptos = bool(rel["dia"].grupos)
    paginas = [pagina_resumo(rel, data_ref, com_departamentos=com_deptos)]
    for chave, nome, arq_logo in BANDEIRAS_RESUMO:
        if rel_bandeiras and chave in rel_bandeiras:
            paginas.append(pagina_resumo(
                rel_bandeiras[chave], data_ref, com_departamentos=com_deptos, marca=nome,
                logo=_logo_uri(arq_logo), tele=chave != "REDE TOP",  # Rede Top nao trabalha com Tele-Vendas
                subtitulo=f"Bandeira {nome}",
            ))
    for nome in ("dia", "mes", "ano"):
        paginas.append(pagina_unidades(rel[nome], data_ref))
        if com_deptos:
            paginas.append(pagina_departamentos(rel[nome], data_ref))
    for n, pg in enumerate(paginas, 1):
        pg["num"] = f"{n:02d} / {len(paginas):02d}"
    return paginas


def _logo_uri(nome: str = "logo.png"):
    arq = config.INPUT_DIR / nome
    if not arq.exists():
        return None
    return "data:image/png;base64," + base64.b64encode(arq.read_bytes()).decode()


def renderizar_html(rel, data_ref: date, paginas: list[dict] | None = None,
                    tag: str = "RELATÓRIO DIÁRIO", rel_bandeiras: dict | None = None) -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html"]),
    )
    return env.get_template("report.html").render(
        paginas=paginas if paginas is not None else montar_paginas(rel, data_ref, rel_bandeiras),
        tag=tag,
        data_cabecalho=f"{data_ref.day:02d} {MESES[data_ref.month - 1]} {data_ref.year}",
        data_ref=data_ref.strftime("%d/%m/%Y"),
        logo_uri=_logo_uri(),
        page_w=PAGE_W,
        page_h=PAGE_H,
    )


def gerar_pdf(html: str, destino: Path) -> Path:
    """Renderiza o HTML em PDF.

    Local (Windows): usa o Edge instalado (PLAYWRIGHT_CHANNEL=msedge, padrao).
    Docker: defina PLAYWRIGHT_CHANNEL= (vazio) para usar o Chromium do Playwright.
    """
    from playwright.sync_api import sync_playwright

    canal = os.environ.get("PLAYWRIGHT_CHANNEL", "msedge" if os.name == "nt" else "") or None
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=canal)
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(
            path=str(destino),
            width=f"{PAGE_W}px",
            height=f"{PAGE_H}px",
            print_background=True,
            prefer_css_page_size=True,
        )
        browser.close()
    return destino


def gerar_imagem(html: str, destino: Path, largura: int = 700) -> Path:
    """Captura o HTML (ex.: corpo do e-mail) como PNG, bom para compartilhar no WhatsApp."""
    from playwright.sync_api import sync_playwright

    canal = os.environ.get("PLAYWRIGHT_CHANNEL", "msedge" if os.name == "nt" else "") or None
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=canal)
        page = browser.new_page(viewport={"width": largura, "height": 900}, device_scale_factor=2)
        page.set_content(html, wait_until="load")
        page.screenshot(path=str(destino), full_page=True)
        browser.close()
    return destino
