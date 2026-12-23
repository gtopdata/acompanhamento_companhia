'''calculo das metricas do relatorio a partir da base fato_gestao_diaria_loja

Flags da base:
    FlagMes=0, FlagDia=0 -> acumulado do ano
    FlagMes=1, FlagDia=0 -> acumulado do mes atual
    FlagMes=1, FlagDia=1 -> dia anterior
'''
from dataclasses import dataclass, field, replace
from datetime import date

import pandas as pd

from app.departamentos import GRUPOS
from app.unidades import NAO_LOJAS, UNIDADES

COL_UNIDADE = "%IdUnidade"
COL_DEPTO = "%IdDepartamento"
COL_TELE = "FlagTeleVendas"  # 1 = venda Tele-Vendas, 0 = Piso (loja); ausente nas bases antigas

PERIODOS = {
    "dia": (1, 1),
    "mes": (1, 0),
    "ano": (0, 0),
}


def _mascara_periodo(df: pd.DataFrame, nome: str) -> pd.Series:
    """As linhas das bases fato sao particoes que se somam:
    0/0 = ano ate o fim do mes anterior; 1/0 = mes atual ate antes do dia; 1/1 = dia de referencia.
    Logo: ano = todas as linhas; mes = 1/0 + 1/1; dia = 1/1.
    FlagDiaRealizado = 0 e meta futura (ainda nao aconteceu): fica fora da meta proporcional.
    """
    if nome == "dia":
        m = df["FlagDia"] == 1
    elif nome == "mes":
        m = df["FlagMes"] == 1
    else:
        m = df["FlagMes"].isin([0, 1])
    if "FlagDiaRealizado" in df.columns:
        # != 0 (e nao == 1): a base traz linhas com FlagDiaRealizado vazio que carregam so
        # Qtde. Dcto (valores e metas zerados); elas precisam entrar para os cupons.
        m &= df["FlagDiaRealizado"] != 0
    return m


def _div(a, b):
    '''divisao segura: None quando denominador e zero/ausente'''
    if b is None or pd.isna(b) or b == 0 or a is None or pd.isna(a):
        return None
    return a / b


@dataclass
class Indicadores:
    venda: float = 0.0
    meta: float = 0.0
    margem_valor: float = 0.0
    meta_margem_valor: float = 0.0
    cupons: float = 0.0
    perda: float = 0.0
    venda_ano_anterior: float | None = None
    margem_ano_anterior: float | None = None
    cartao: float = 0.0  # venda no cartao proprio (R$)
    cupons_ano_anterior: float | None = None
    venda_tele: float = 0.0  # parte da venda/margem que e Tele-Vendas (FlagTeleVendas = 1)
    margem_tele: float = 0.0
    meta_tele: float = 0.0  # parcela da meta de venda que esta nas linhas de Tele-Vendas
    meta_mes_total: float | None = None  # meta do mes de referencia inteiro (periodos mes e ano); meta = acumulada ate a data

    @property
    def meta_piso(self) -> float:
        return self.meta - self.meta_tele

    @property
    def atingimento_piso(self):
        """atingimento so da Loja (piso): venda sem Tele-Vendas / meta sem Tele-Vendas"""
        return _div(self.venda_piso, self.meta_piso)

    @property
    def tem_tele(self) -> bool:
        return self.venda_tele > 0

    @property
    def venda_piso(self) -> float:
        return self.venda - self.venda_tele

    @property
    def margem_piso_valor(self) -> float:
        return self.margem_valor - self.margem_tele

    @property
    def tele_pct(self):
        """participacao do Tele-Vendas na venda"""
        return _div(self.venda_tele, self.venda)

    @property
    def margem_tele_pct(self):
        """participacao do Tele-Vendas na margem (R$)"""
        return _div(self.margem_tele, self.margem_valor)

    @property
    def margem_tele_taxa(self):
        """margem % so do Tele-Vendas"""
        return _div(self.margem_tele, self.venda_tele)

    @property
    def margem_piso(self):
        """margem % so do Piso (loja), sem o Tele-Vendas"""
        return _div(self.margem_piso_valor, self.venda_piso)

    @property
    def vs_cupons(self):
        """variacao do fluxo (cupons) vs. ano anterior"""
        r = _div(self.cupons, self.cupons_ano_anterior)
        return None if r is None else r - 1

    @property
    def vs_ticket(self):
        """variacao do ticket medio vs. ano anterior"""
        ant = _div(self.venda_ano_anterior, self.cupons_ano_anterior)
        atual = self.ticket
        r = _div(atual, ant)
        return None if r is None else r - 1

    @property
    def cartao_pct(self):
        """representatividade do cartao proprio sobre a venda"""
        return _div(self.cartao, self.venda)

    @property
    def tem_meta(self) -> bool:
        return self.meta > 0

    @property
    def atingimento(self):
        return _div(self.venda, self.meta)

    @property
    def saldo(self):
        return self.venda - self.meta if self.tem_meta else None

    @property
    def margem(self):
        return _div(self.margem_valor, self.venda)

    @property
    def meta_margem(self):
        return _div(self.meta_margem_valor, self.meta)

    @property
    def desvio_margem(self):
        if self.margem is None or self.meta_margem is None:
            return None
        return self.margem - self.meta_margem

    @property
    def perda_pct(self):
        return _div(self.perda, self.venda)

    @property
    def ticket(self):
        return _div(self.venda, self.cupons)

    @property
    def vs_ano_anterior(self):
        r = _div(self.venda, self.venda_ano_anterior)
        return None if r is None else r - 1


@dataclass
class Periodo:
    nome: str
    total: Indicadores
    total_mesmas_lojas: Indicadores
    unidades: list = field(default_factory=list)  # [(codigo, nome, Indicadores)]
    # [(nome_grupo, Indicadores, [(id, nome, Indicadores)])]; vazio sem base de departamentos
    grupos: list = field(default_factory=list)
    lojas_novas: frozenset = frozenset()  # codigos; ver identificar_lojas_novas


def _col_cartao(linhas: pd.DataFrame) -> str | None:
    return next((c for c in linhas.columns if c.startswith("Venda Cart")), None)


def _indicadores(linhas: pd.DataFrame, linhas_ant: pd.DataFrame) -> Indicadores:
    col_cartao = _col_cartao(linhas)
    venda_ant = linhas_ant["Venda"].sum() if len(linhas_ant) else None
    margem_ant = linhas_ant["Margem"].sum() if len(linhas_ant) else None
    cup_ant = linhas_ant["Qtde. Dcto"].sum() if len(linhas_ant) and "Qtde. Dcto" in linhas_ant else None
    tele = linhas[linhas[COL_TELE] == 1] if COL_TELE in linhas.columns else linhas.iloc[0:0]
    return Indicadores(
        venda_tele=float(tele["Venda"].sum()),
        margem_tele=float(tele["Margem"].sum()),
        meta_tele=float(tele["Meta Venda"].sum()),
        venda=float(linhas["Venda"].sum()),
        meta=float(linhas["Meta Venda"].sum()),
        margem_valor=float(linhas["Margem"].sum()),
        meta_margem_valor=float(linhas["Meta Margem"].sum()),
        cupons=float(linhas["Qtde. Dcto"].sum()) if "Qtde. Dcto" in linhas else 0.0,
        perda=float(linhas["Perda"].sum()),
        cartao=float(linhas[col_cartao].sum()) if col_cartao else 0.0,
        venda_ano_anterior=None if venda_ant is None else float(venda_ant),
        margem_ano_anterior=None if margem_ant is None else float(margem_ant),
        cupons_ano_anterior=float(cup_ant) if cup_ant else None,
    )


def identificar_lojas_novas(df: pd.DataFrame, ano: int) -> frozenset:
    """Loja nova = 'Primeiro Mês Venda' do ano anterior diferente de 1 (nao vendia em janeiro).

    CDs e a 008 (NAO_LOJAS) nunca sao consideradas. Sem a coluna na base, retorna vazio.
    """
    col = next((c for c in df.columns if c.startswith("Primeiro M") and c.endswith("s Venda")), None)
    if col is None:
        return frozenset()
    ant = df[(df["Ano"] == ano - 1) & (df["FlagMes"] == 0)]
    primeiro = ant.groupby(COL_UNIDADE)[col].min()
    return frozenset(
        cod for cod in UNIDADES
        if cod not in NAO_LOJAS and (cod not in primeiro.index or primeiro[cod] != 1)
    )


def calcular_periodo(df: pd.DataFrame, nome: str, ano: int, lojas_novas=None) -> Periodo:
    # O total considera todas as unidades da base (inclusive as fora da lista exibida).
    base = df[_mascara_periodo(df, nome)]
    atual_todas = base[base["Ano"] == ano]
    anterior_todas = base[base["Ano"] == ano - 1]
    base = base[base[COL_UNIDADE].isin(UNIDADES)]
    atual = base[base["Ano"] == ano]
    anterior = base[base["Ano"] == ano - 1]

    unidades = []
    for codigo, nome_unidade in UNIDADES.items():
        ind = _indicadores(
            atual[atual[COL_UNIDADE] == codigo],
            anterior[anterior[COL_UNIDADE] == codigo],
        )
        unidades.append((codigo, nome_unidade, ind))

    total = _indicadores(atual_todas, anterior_todas)
    if nome in ("mes", "ano"):
        # A base traz a meta dos dias que ainda nao aconteceram (FlagDiaRealizado = 0): meta do mes inteiro
        mes_todo = df[df["Ano"] == ano] if nome == "ano" else df[(df["FlagMes"] == 1) & (df["Ano"] == ano)]
        meta_mes = mes_todo.groupby(COL_UNIDADE)["Meta Venda"].sum()
        unidades = [(c, n, replace(i, meta_mes_total=float(meta_mes.get(c, 0.0)))) for c, n, i in unidades]
        total = replace(total, meta_mes_total=float(mes_todo["Meta Venda"].sum()))

    novas = identificar_lojas_novas(df, ano) if lojas_novas is None else frozenset(lojas_novas)
    mesmas = _somar([i for cod, _, i in unidades if cod not in novas])
    return Periodo(
        nome=nome,
        total=total,
        total_mesmas_lojas=mesmas,
        unidades=unidades,
        lojas_novas=novas,
    )


def _somar(itens: list[Indicadores]) -> Indicadores:
    anteriores = [i.venda_ano_anterior for i in itens if i.venda_ano_anterior is not None]
    margens_ant = [i.margem_ano_anterior for i in itens if i.margem_ano_anterior is not None]
    cupons_ant = [i.cupons_ano_anterior for i in itens if i.cupons_ano_anterior is not None]
    return Indicadores(
        venda=sum(i.venda for i in itens),
        meta=sum(i.meta for i in itens),
        margem_valor=sum(i.margem_valor for i in itens),
        meta_margem_valor=sum(i.meta_margem_valor for i in itens),
        cupons=sum(i.cupons for i in itens),
        perda=sum(i.perda for i in itens),
        cartao=sum(i.cartao for i in itens),
        venda_ano_anterior=sum(anteriores) if anteriores else None,
        margem_ano_anterior=sum(margens_ant) if margens_ant else None,
        cupons_ano_anterior=sum(cupons_ant) if cupons_ant else None,
        venda_tele=sum(i.venda_tele for i in itens),
        margem_tele=sum(i.margem_tele for i in itens),
        meta_tele=sum(i.meta_tele for i in itens),
        meta_mes_total=(sum(i.meta_mes_total or 0 for i in itens)
                        if any(i.meta_mes_total is not None for i in itens) else None),
    )


def calcular_grupos(df_dpto: pd.DataFrame, nome: str, ano: int) -> list:
    base = df_dpto[_mascara_periodo(df_dpto, nome) & (df_dpto[COL_UNIDADE].isin(UNIDADES))]
    atual = base[base["Ano"] == ano]
    anterior = base[base["Ano"] == ano - 1]
    meta_mes = None
    if nome in ("mes", "ano"):  # meta do mes de referencia inteiro (inclui os dias que ainda nao aconteceram)
        mes_todo = df_dpto[(df_dpto["Ano"] == ano) & df_dpto[COL_UNIDADE].isin(UNIDADES)]
        if nome == "mes":
            mes_todo = mes_todo[mes_todo["FlagMes"] == 1]
        meta_mes = mes_todo.groupby(COL_DEPTO)["Meta Venda"].sum()

    grupos = []
    for nome_grupo, deptos in GRUPOS:
        itens = []
        for id_depto, nome_depto in deptos:
            ind = _indicadores(
                atual[atual[COL_DEPTO] == id_depto],
                anterior[anterior[COL_DEPTO] == id_depto],
            )
            if meta_mes is not None:
                ind = replace(ind, meta_mes_total=float(meta_mes.get(id_depto, 0.0)))
            itens.append((id_depto, nome_depto, ind))
        grupos.append((nome_grupo, _somar([i for _, _, i in itens]), itens))
    return grupos


def calcular_relatorio(
    df: pd.DataFrame, data_ref: date, df_dpto: pd.DataFrame | None = None, lojas_novas=None
) -> dict[str, Periodo]:
    """lojas_novas: opcional; use para fixar a lista (ex.: relatorio do comprador, cuja base
    filtrada nao traz a coluna de primeiro mes de venda)."""
    rel = {nome: calcular_periodo(df, nome, data_ref.year, lojas_novas) for nome in PERIODOS}
    if df_dpto is not None:
        for nome, periodo in rel.items():
            periodo.grupos = calcular_grupos(df_dpto, nome, data_ref.year)
    return rel
