"""Modelo 'Acompanhamento Comercial por Unidade' (replica do relatorio NPrinting).

Uma pagina por unidade (mais uma de total). Cada gerente recebe a pagina da sua unidade.

Fontes: fato_gestao_diaria_loja_dpto (dia e acumulado do mes por departamento), fato_gestao_diaria_dia
(venda diaria, usada nas tabelas VENDA DIA / VENDA ACUMULADA e no dia do ano anterior),
fato_gestao_diaria_loja (cupons) e dim_unidade (m2 e PDVs).
Nao disponiveis nas bases atuais (ficam fora): Padaria, Acougue, Estoque, Quebra ID e funcionarios.
"""
import calendar
from datetime import date, datetime, timedelta
from html import escape

import pandas as pd

from app import formatters as f
from app.metrics import COL_UNIDADE
from app.unidades import UNIDADES

COL_DEPTO = "%IdDepartamento"
SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]

# Ordem e grupos do relatorio NPrinting
GRUPOS = [
    ("1 - Perecíveis", [("109", "Acougue"), ("126", "Frios e Laticinios"), ("106", "Congelados"), ("111", "Padaria"),
                        ("118", "Padaria Infinito Sabor"), ("110", "Flv"), ("113", "Floricultura")]),
    ("2 - Alimentar", [("101", "Bebidas"), ("104", "Mercearia Doce"), ("105", "Mercearia Salgada"),
                       ("125", "Mercearia Básica"), ("107", "Leite Longa Vida"), ("116", "Saudaveis")]),
    ("3 - Não Alimentar", [("103", "Limpeza"), ("108", "Bazar"), ("102", "Perfumaria"), ("112", "Petshop"),
                           ("117", "Eletro"), ("115", "Tabacaria")]),
    ("4 - Outros", [("199", "Almoxarifado"), ("198", "Insumos"), ("114", "Servicos")]),
]
IDS = [i for _, itens in GRUPOS for i, _ in itens]
VAL = ["Venda", "Meta Venda", "Margem", "Meta Margem", "Perda"]

AZUL, CINZA, CINZA_G, VERDE, VERMELHO = "#9bc2e6", "#d9d9d9", "#c9c9c9", "#00a650", "#e00000"


# ------------------------------------------------------------------ dados
def carregar_dia(arquivo) -> pd.DataFrame | None:
    """fato_gestao_diaria_dia: acrescenta a coluna 'data' (serial do Excel -> date)."""
    try:
        d = pd.read_parquet(arquivo)
    except (OSError, ValueError):
        return None
    d = d.copy()
    d["data"] = pd.to_datetime(d["%Data"], unit="D", origin="1899-12-30")
    return d


def _mm_dd_anterior(ref: date) -> date:
    try:
        return ref.replace(year=ref.year - 1)
    except ValueError:  # 29/02
        return ref.replace(year=ref.year - 1, day=28)


class Fontes:
    def __init__(self, df_loja, df_dpto, df_dia, dim_unidade=None):
        self.loja, self.dpto, self.dia = df_loja, df_dpto, df_dia
        self.m2, self.pdvs = {}, {}
        if dim_unidade is not None:
            cod = next((c for c in dim_unidade.columns if c.startswith("C") and c.endswith("d. Unidade")
                        and "Empresa" not in c), None)
            pdv = next((c for c in dim_unidade.columns if c.startswith("N") and "PDVs" in c), None)
            if cod:
                g = dim_unidade.drop_duplicates(cod).set_index(cod)
                if "M2 Unidade" in g:
                    self.m2 = g["M2 Unidade"].fillna(0).to_dict()
                if pdv:
                    self.pdvs = g[pdv].fillna(0).to_dict()


def _escopo(df, cod):
    if df is None:
        return None
    m = df[COL_UNIDADE].isin(UNIDADES) if cod is None else df[COL_UNIDADE] == cod
    return df[m]


def _por_depto(df, filtro) -> pd.DataFrame:
    """soma por departamento, reindexada em IDS (zeros onde nao ha venda)"""
    if df is None or df.empty:
        sel = pd.DataFrame(columns=[COL_DEPTO] + VAL)
    else:
        sel = df[filtro]
    cols = [c for c in VAL if c in sel.columns]
    g = sel.groupby(COL_DEPTO)[cols].sum() if len(sel) else pd.DataFrame(columns=cols)
    return g.reindex(IDS).fillna(0.0).reindex(columns=VAL, fill_value=0.0)


class Visao:
    """Todos os numeros de uma unidade (ou do total) para a data de referencia."""

    def __init__(self, fontes: Fontes, cod: str | None, ref: date):
        self.cod, self.ref = cod, ref
        ano = ref.year
        dp = _escopo(fontes.dpto, cod)
        realizado = dp["FlagDiaRealizado"] != 0 if "FlagDiaRealizado" in dp.columns else True
        a26, a25 = dp["Ano"] == ano, dp["Ano"] == ano - 1
        self.dia26 = _por_depto(dp, a26 & (dp["FlagDia"] == 1) & realizado)
        self.mes26 = _por_depto(dp, a26 & (dp["FlagMes"] == 1) & realizado)
        self.mes_total26 = _por_depto(dp, a26 & (dp["FlagMes"] == 1))  # inclui a meta dos dias futuros
        self.mes25 = _por_depto(dp, a25 & (dp["FlagMes"] == 1) & realizado)

        fd = _escopo(fontes.dia, cod)
        self.fd = fd
        if fd is not None and len(fd):
            dia25 = _mm_dd_anterior(ref)
            self.dia25 = _por_depto(fd, fd["data"].dt.date == dia25)
        else:
            self.dia25 = _por_depto(None, None)

        # cupons e eficiencia
        lj = _escopo(fontes.loja, cod)
        self.cupons = {"mes26": 0.0, "dia26": 0.0, "mes25": 0.0, "venda_mes26": 0.0, "venda_dia26": 0.0, "venda_mes25": 0.0}
        if lj is not None and "Qtde. Dcto" in lj.columns:
            real = lj["FlagDiaRealizado"] != 0 if "FlagDiaRealizado" in lj.columns else True
            for nome, filtro in (
                ("mes26", (lj["Ano"] == ano) & (lj["FlagMes"] == 1) & real),
                ("dia26", (lj["Ano"] == ano) & (lj["FlagDia"] == 1) & real),
                ("mes25", (lj["Ano"] == ano - 1) & (lj["FlagMes"] == 1) & real),
            ):
                s = lj[filtro]
                self.cupons[nome] = float(s["Qtde. Dcto"].sum())
                self.cupons["venda_" + nome] = float(s["Venda"].sum())
        unidades = list(UNIDADES) if cod is None else [cod]
        self.m2 = sum(fontes.m2.get(u, 0) or 0 for u in unidades)
        self.pdvs = sum(fontes.pdvs.get(u, 0) or 0 for u in unidades)


# ------------------------------------------------------------------ formatacao
def _n(v, casas=2) -> str:
    if v is None or (isinstance(v, float) and v != v):
        return "-"
    if abs(v) < 0.5 * 10 ** -casas:
        v = 0.0
    return f"{'-' if v < 0 else ''}{f._br(v, casas)}"


def _p(v) -> str:
    if v is None:
        return "-"
    return f"{f._br(v * 100)}%".replace("-0,00%", "0,00%") if v >= 0 else f"-{f._br(v * 100)}%"


def _div(a, b):
    return None if not b else a / b


def _cor(v, texto: str) -> str:
    if v is None or abs(v) < 1e-9:
        return texto
    return f'<span style="color:{VERDE if v > 0 else VERMELHO}">{texto}</span>'


def _td(texto, cls="", extra="") -> str:
    return f'<td class="{cls}" {extra}>{texto}</td>'


# ------------------------------------------------------------------ tabelas por departamento
def _linhas_depto(funcao, cabecalho_cols: int) -> str:
    """funcao(ids) -> lista de celulas (html) para o conjunto de departamentos; monta grupos + total."""
    out = []
    for nome_grupo, itens in GRUPOS:
        ids = [i for i, _ in itens]
        out.append(f'<tr class="grp"><td class="l">{escape(nome_grupo)}</td>{"".join(funcao(ids))}</tr>')
        for i, nome in itens:
            out.append(f'<tr><td class="l">{escape(nome)}</td>{"".join(funcao([i]))}</tr>')
    out.append(f'<tr class="tot"><td class="l">Total</td>{"".join(funcao(IDS))}</tr>')
    return "".join(out)


def _caixa(titulo: str, colunas: list[str], corpo: str, spans: list[tuple[str, int]] | None = None,
           classe: str = "") -> str:
    ths = "".join(f"<th>{escape(c)}</th>" for c in colunas)
    topo = ""
    if spans:
        topo = "<tr>" + "".join(f'<th class="faixa" colspan="{n}">{escape(t)}</th>' for t, n in spans) + "</tr>"
    else:
        topo = f'<tr><th class="faixa" colspan="{len(colunas)}">{escape(titulo)}</th></tr>'
    return f'<table class="t {classe}">{topo}<tr class="cab">{ths}</tr>{corpo}</table>'


def _s(df, ids, col):
    return float(df.loc[ids, col].sum())


def tabela_venda(v: Visao, periodo: str, d: str) -> str:
    dia = periodo == "dia"
    ant = v.dia25 if dia else v.mes25
    atual = v.dia26 if dia else v.mes26
    tot_real = _s(atual, IDS, "Venda")

    def cel(ids):
        v25, obj, real = _s(ant, ids, "Venda"), _s(atual, ids, "Meta Venda"), _s(atual, ids, "Venda")
        d25 = _div(real, v25)
        d25 = None if d25 is None or not real else d25 - 1
        return [
            _td(_n(v25), "r"), _td(_n(obj), "r"), _td(_n(real), "r"),
            _td(_cor(real - obj, _n(real - obj)), "r"),
            _td(_cor(d25, _p(d25) if d25 is not None else "0,00%"), "r"),
            _td("-", "r"),
            _td(_p(_div(real, tot_real) or 0.0), "r"),
        ]

    nome = "Dia" if dia else "Acumulado"
    return _caixa(
        f"Acompanhamento {nome} Venda - {d}",
        ["Departamento", "2025", "Obj-2026", "Realizado-2026", "Realizado X Meta", "Δ 2025", "Δ Qtde. 2025", "Participação"],
        _linhas_depto(cel, 8),
    )


def tabela_margem(v: Visao, periodo: str, d: str) -> str:
    dia = periodo == "dia"
    ant = v.dia25 if dia else v.mes25
    atual = v.dia26 if dia else v.mes26

    def cel(ids):
        m25, v25 = _s(ant, ids, "Margem"), _s(ant, ids, "Venda")
        mo, vo = _s(atual, ids, "Meta Margem"), _s(atual, ids, "Meta Venda")
        mr, vr = _s(atual, ids, "Margem"), _s(atual, ids, "Venda")
        p25, po, pr = _div(m25, v25), _div(mo, vo), _div(mr, vr)
        d25 = _div(mr, m25)
        d25 = None if d25 is None or not mr else d25 - 1
        gap = None if po is None or pr is None else pr - po
        return [
            _td(_n(m25), "r"), _td(_p(p25 or 0.0), "r"), _td(_n(mo), "r"), _td(_p(po or 0.0), "r"),
            _td(_n(mr), "r"), _td(_cor(d25, _p(d25) if d25 is not None else "0,00%"), "r"),
            _td(_p(pr or 0.0), "r"), _td(_cor(gap, _p(gap) if gap is not None else "-"), "r"),
        ]

    nome = "Dia" if dia else "Acumulado"
    return _caixa(
        f"Acompanhamento {nome} Margem - {d}",
        ["2025", "2025 %", "Obj-2026", "Obj-2026 %", "Realizado-2026", "Δ 2025", "Realizado-2026 %", "Realizado X Meta"],
        _linhas_depto(cel, 8).replace('<td class="l">', '<td class="l inv">', 0),
    )


def tabela_quebras(v: Visao, periodo: str, d: str) -> str:
    dia = periodo == "dia"
    atual = v.dia26 if dia else v.mes26

    def cel(ids):
        perda, venda = _s(atual, ids, "Perda"), _s(atual, ids, "Venda")
        pct = _div(perda, venda) or 0.0
        return [_td("-", "r"), _td("-", "r"), _td(_n(perda), "r"), _td(_p(pct), "r"), _td(_n(perda), "r"), _td(_p(pct), "r")]

    nome = "Dia" if dia else "Acumulado"
    return _caixa(
        f"Acompanhamento {nome} Quebras - {d}",
        ["Quebra ID", "%", "Perdas", "%", "Quebra Total", "%"],
        _linhas_depto(cel, 6),
    )


# o primeiro <td> (nome do departamento) so existe na tabela de venda; nas demais as linhas
# sao desenhadas sem a coluna de nome, alinhadas por linha com a tabela de venda
def _sem_nome(html: str) -> str:
    import re
    html = re.sub(r'<td class="l">[^<]*</td>', "", html)
    html = html.replace('<tr class="grp">', '<tr class="grp">').replace("<th>Departamento</th>", "")
    return html


# ------------------------------------------------------------------ tabelas diarias (lado esquerdo)
def _serie(v: Visao, ano: int, ref: date, valor: str) -> dict[int, float]:
    fd = v.fd
    if fd is None or not len(fd):
        return {}
    m = (fd["data"].dt.year == ano) & (fd["data"].dt.month == ref.month)
    s = fd[m].groupby(fd.loc[m, "data"].dt.day)[valor].sum()
    return {int(k): float(x) for k, x in s.items()}


def tabela_diaria(v: Visao, acumulado: bool) -> str:
    ref = v.ref
    ano, mes = ref.year, ref.month
    dias = calendar.monthrange(ano, mes)[1]
    v25 = _serie(v, ano - 1, ref, "Venda")
    obj = _serie(v, ano, ref, "Meta Venda")
    real = _serie(v, ano, ref, "Venda")
    # dia de referencia: se a base diaria ainda nao o traz, usa a base por departamento
    if ref.day not in real:
        real[ref.day] = _s(v.dia26, IDS, "Venda")
    if ref.day not in obj:
        obj[ref.day] = _s(v.dia26, IDS, "Meta Venda")

    linhas, a25, aobj, areal = [], 0.0, 0.0, 0.0
    for d in range(1, dias + 1):
        if acumulado and d > ref.day:  # acumulado: so ate o dia de referencia; o restante fica em branco
            s25 = SEMANA[date(ano - 1, mes, min(d, calendar.monthrange(ano - 1, mes)[1])).weekday()]
            s26 = SEMANA[date(ano, mes, d).weekday()]
            linhas.append(
                f'<tr><td class="c">{d}</td><td class="c">{s25}</td><td></td><td class="c">{s26}</td>'
                f'<td></td><td></td><td></td><td></td><td></td></tr>'
            )
            continue
        x25, xo, xr = v25.get(d, 0.0), obj.get(d, 0.0), real.get(d, 0.0) if d <= ref.day else 0.0
        if acumulado:
            a25, aobj, areal = a25 + x25, aobj + xo, areal + xr
            x25, xo, xr = a25, aobj, areal
        diff = xr - xo if xr else 0.0
        pct = _div(diff, xo) if xr else None
        d25 = _div(xr, x25) if xr and x25 else None
        d25 = None if d25 is None else d25 - 1
        s25 = SEMANA[date(ano - 1, mes, min(d, calendar.monthrange(ano - 1, mes)[1])).weekday()]
        s26 = SEMANA[date(ano, mes, d).weekday()]
        linhas.append(
            f'<tr><td class="c">{d}</td><td class="c">{s25}</td><td class="r">{_n(x25, 0)}</td>'
            f'<td class="c">{s26}</td><td class="r">{_n(xo, 0)}</td><td class="r">{_n(xr, 0)}</td>'
            f'<td class="r">{_cor(diff, _n(diff, 0))}</td><td class="r">{_cor(pct, _p(pct) if pct is not None else "0,00%")}</td>'
            f'<td class="r">{_cor(d25, _p(d25) if d25 is not None else "0,00%")}</td></tr>'
        )
    tot_real = areal if acumulado else sum(x for k, x in real.items() if k <= ref.day)
    tot25 = sum(v25.values())
    tot_obj = _s(v.mes_total26, IDS, "Meta Venda")  # meta do mes inteiro
    obj_ate = sum(x for k, x in obj.items() if k <= ref.day)
    gap = tot_real - obj_ate
    linhas.append('<tr><td class="c"></td><td class="c"></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr>')
    pct_tot = _div(tot_real, tot_obj)
    d25t = _div(tot_real, tot25)
    linhas.append(
        f'<tr class="tot"><td class="c" colspan="2">Total</td><td class="r">{_n(tot25, 0)}</td><td></td>'
        f'<td class="r">{_n(tot_obj, 0)}</td><td class="r">{_n(tot_real, 0)}</td>'
        f'<td class="r">{_cor(gap, _n(gap, 0))}</td>'
        f'<td class="r">{_cor(None if pct_tot is None else pct_tot - 1, _p(None if pct_tot is None else pct_tot - 1))}</td>'
        f'<td class="r">{_cor(None if d25t is None else d25t - 1, _p(None if d25t is None else d25t - 1))}</td></tr>'
    )
    titulo = "VENDA ACUMULADA" if acumulado else "VENDA DIA"
    cod = v.cod or "Total"
    return (
        f'<table class="t dia"><tr><td class="canto">{cod}</td><th class="faixa" colspan="8">{titulo}</th></tr>'
        f'<tr class="cab"><th></th><th colspan="2">2025</th><th colspan="2">Obj-2026</th><th>Realizado-2026</th>'
        f'<th colspan="2">RealizadoXMeta</th><th>Δ 2025</th></tr>' + "".join(linhas) + "</table>"
    )


# ------------------------------------------------------------------ meta e caixas de resumo
def tabela_meta(v: Visao, d: str) -> str:
    def cel(ids):
        fat, mg = _s(v.dia26, ids, "Meta Venda"), _s(v.dia26, ids, "Meta Margem")
        mfat, mmg = _s(v.mes_total26, ids, "Meta Venda"), _s(v.mes_total26, ids, "Meta Margem")
        rv, rm = _s(v.mes26, ids, "Venda"), _s(v.mes26, ids, "Margem")
        p_meta, p_real = _div(mmg, mfat), _div(rm, rv)
        gap = None if p_meta is None or p_real is None else p_real - p_meta
        return [
            _td(_n(fat), "r"), _td(_n(mg), "r"), _td(_p(_div(mg, fat) or 0.0) if fat else "-", "r"),
            _td(_n(mfat), "r"), _td(_n(rv), "r"), _td(_n(mmg), "r"), _td(_n(rm), "r"),
            _td(_p(p_meta) if p_meta is not None else "-", "r"), _td(_p(p_real) if p_real is not None else "-", "r"),
            _td(_cor(gap, _p(gap) if gap is not None else "-"), "r"),
        ]

    return _caixa(
        "", ["Departamento", "Fat", "Marg", "Marg %", "Fat", "Realizado", "Marg", "Realizado", "Marg %", "Realizado", "<> %"],
        _linhas_depto(cel, 10),
        spans=[("", 1), (f"Meta - {d}", 3), ("Meta Mês", 7)],
    )


def _caixa_kv(titulo: str, linhas: list[tuple], cab: tuple | None = None) -> str:
    top = f'<tr><th class="faixa" colspan="{3 if cab else 2}">{escape(titulo)}</th></tr>' if not cab else (
        f'<tr><th class="faixa">{escape(titulo)}</th><th class="faixa">{cab[0]}</th><th class="faixa">{cab[1]}</th></tr>'
    )
    corpo = "".join(
        f'<tr><td class="c">{escape(k)}</td>' + "".join(f'<td class="c">{x}</td>' for x in vals) + "</tr>"
        for k, *vals in linhas
    )
    return f'<table class="t kv">{top}{corpo}</table>'


def caixas_resumo(v: Visao, d: str) -> str:
    c = v.cupons
    ano = v.ref.year
    tk = lambda venda, q: _n(_div(venda, q)) if q else "-"
    cupons = _caixa_kv("Cupons", [
        ("Cupons Acum", _n(c["mes25"], 0), _n(c["mes26"], 0)),
        ("Cupons Total", "-", "-"),
        ("Cupons Dia", "-", _n(c["dia26"], 0)),
        ("Ticket Médio Acum", tk(c["venda_mes25"], c["mes25"]), tk(c["venda_mes26"], c["mes26"])),
        ("Ticket Médio Total", "-", "-"),
        ("Ticket Médio Dia", "-", tk(c["venda_dia26"], c["dia26"])),
        ("% Part Oferta Acum", "-", "-"),
        ("% Part Oferta Total", "-", "-"),
        ("% Part Oferta Dia", "-", "-"),
    ], cab=(ano - 1, ano))
    perda = _s(v.mes26, IDS, "Perda")
    venda = _s(v.mes26, IDS, "Venda")
    meta = _s(v.mes26, IDS, "Meta Venda")
    quebras = _caixa_kv("Quebras", [("Percentual Quebras", _p(_div(perda, venda) or 0.0))])
    efic = _caixa_kv("Indicadores de Eficiência Vendas", [
        ("Por M2", _n(_div(venda, v.m2), 0) if v.m2 else "-"),
        ("Por Checkout", _n(_div(venda, v.pdvs), 0) if v.pdvs else "-"),
        ("Por Funcionário", "-"),
    ])
    desemp = _caixa_kv(f"Desempenho de Vendas Acumulado Até {d}", [
        ("Meta Acumulada", _n(meta)), ("Venda Acumulada", _n(venda)),
        ("Variação", _p(_div(venda, meta) - 1) if meta else "-"),
    ])
    venda25 = _s(v.mes25, IDS, "Venda")
    cresc = _caixa_kv(f"Crescimento de Vendas Acumulado Até {d}", [
        ("Sobre Ano Anterior", _p(_div(venda, venda25) - 1) if venda25 else "-"),
    ])
    return f'<div class="caixas">{cupons}{quebras}{efic}{desemp}{cresc}</div>'


# ------------------------------------------------------------------ pagina
CSS = """
@page { size: 1684px 1190px; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; font-family: Arial, Helvetica, sans-serif; color: #000; }
.page { width: 1684px; height: 1190px; padding: 10px 14px; position: relative; overflow: hidden;
        page-break-after: always; break-after: page; background: #fff; }
.topo { font-size: 12px; font-weight: 700; height: 16px; color: #1f3864; }
.linha { display: flex; gap: 14px; align-items: flex-start; margin-top: 6px; }
.col-esq { width: 355px; flex: none; } .col-meio { width: 530px; flex: none; } .col-dir { flex: 1; display: flex; gap: 10px; min-width: 0; }
table.t { border-collapse: collapse; width: 100%; font-size: 7.6px; border: 1.5px solid #000; table-layout: auto; }
table.t td, table.t th { border: 1px solid #000; padding: 0 3px; height: 10.2px; line-height: 10.2px; white-space: nowrap; }
table.t th.faixa { background: @@cinza@@; font-weight: 400; text-align: center; }
table.t tr.cab th { background: @@azul@@; font-weight: 400; text-align: center; }
table.t td.r { text-align: right; } table.t td.c { text-align: center; } table.t td.l { text-align: left; }
table.t tr.grp td { background: @@cg@@; font-weight: 700; }
table.t tr.tot td { background: @@azul@@; font-weight: 700; }
table.t td.canto { width: 30px; text-align: center; background: #fff; }
.par { display: flex; width: 100%; }
.par .a { flex: 0 0 auto; width: 50%; } .par .b { flex: 1; }
.caixas { display: flex; flex-direction: column; gap: 7px; }
table.kv { width: 100%; } table.kv td { text-align: center; }
.rodape { position: absolute; right: 14px; bottom: 6px; font-size: 9px; color: #666; }
""".replace("@@cinza@@", CINZA).replace("@@azul@@", AZUL).replace("@@cg@@", CINZA_G)


def pagina(v: Visao, nome_unidade: str) -> str:
    d = v.ref.strftime("%d/%m/%Y")
    titulo = f"{v.cod} - {nome_unidade}" if v.cod else "Total - todas as unidades"
    venda_dia = tabela_venda(v, "dia", d)
    venda_ac = tabela_venda(v, "acum", d)
    # margem e quebras acompanham as linhas da tabela de venda (sem a coluna de nome)
    mg_dia = _sem_nome(tabela_margem(v, "dia", d))
    mg_ac = _sem_nome(tabela_margem(v, "acum", d))
    qb_dia = _sem_nome(tabela_quebras(v, "dia", d))
    qb_ac = _sem_nome(tabela_quebras(v, "acum", d))
    return f"""<section class="page">
<div class="topo">Acompanhamento Comercial por Unidade · {escape(titulo)} · Referência {d}</div>
<div class="linha">
  <div class="col-esq">{tabela_diaria(v, False)}</div>
  <div class="col-meio">{venda_dia}</div>
  <div class="col-dir"><div style="flex:1">{mg_dia}</div><div style="flex:0.66">{qb_dia}</div></div>
</div>
<div class="linha">
  <div class="col-esq">{tabela_diaria(v, True)}</div>
  <div class="col-meio">{venda_ac}</div>
  <div class="col-dir"><div style="flex:1">{mg_ac}</div><div style="flex:0.66">{qb_ac}</div></div>
</div>
<div class="linha">
  <div class="col-esq"></div>
  <div class="col-meio" style="width:930px">{tabela_meta(v, d)}</div>
  <div class="col-dir">{caixas_resumo(v, d)}</div>
</div>
<div class="rodape">Blocos de Padaria, Açougue (com/sem manipulação) e Estoque, Quebra ID e indicadores por funcionário dependem de bases ainda não disponíveis.</div>
</section>"""


def documento(paginas: list[str]) -> str:
    return f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{"".join(paginas)}</body></html>'
