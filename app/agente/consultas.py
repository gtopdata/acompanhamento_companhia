"""Consultas deterministicas usadas pelo agente. Todos os numeros vem daqui (nunca do modelo).

Reaproveitam os mesmos calculos dos relatorios (app.metrics): flags, meta proporcional, loja nova etc.
"""
from app import formatters as f
from app.agente.dados import Dados
from app.compradores import NOMES_DEPTO, filtrar_base
from app.metrics import COL_UNIDADE, Indicadores, Periodo, _somar, calcular_grupos, calcular_relatorio
from app.unidades import UNIDADES

PERIODOS = ("dia", "mes", "ano")
ORDENS = {
    "venda": lambda i: i.venda,
    "meta": lambda i: i.meta,
    "saldo": lambda i: i.saldo,
    "atingimento": lambda i: i.atingimento,
    "vs_2025": lambda i: i.vs_ano_anterior,
    "margem": lambda i: i.margem,
    "cartao_proprio": lambda i: i.cartao,
    "cartao_proprio_pct": lambda i: i.cartao_pct,
    "desvio_margem": lambda i: i.desvio_margem,
}


class ConsultaInvalida(Exception):
    """Pedido que nao pode ser atendido (mensagem devolvida ao modelo)."""


# ------------------------------------------------------------------ apoio
def _pct(v):
    return None if v is None else round(v * 100, 2)


def _rs(v):
    return None if v is None else f"R$ {f.inteiro(v)}"


def descrever(i: Indicadores) -> dict:
    """Indicadores em numeros + texto ja formatado (padrao brasileiro)."""
    return {
        "venda": round(i.venda, 2), "venda_fmt": _rs(i.venda),
        "meta": round(i.meta, 2), "meta_fmt": _rs(i.meta),
        "atingimento_pct": _pct(i.atingimento) if i.tem_meta else None,
        "saldo_vs_meta": round(i.saldo, 2) if i.tem_meta else None,
        "saldo_vs_meta_fmt": _rs(i.saldo) if i.tem_meta else None,
        "margem_pct": _pct(i.margem),
        "meta_margem_pct": _pct(i.meta_margem),
        "desvio_margem_pp": _pct(i.desvio_margem),
        "venda_vs_ano_anterior_pct": _pct(i.vs_ano_anterior),
        "perda": round(i.perda, 2), "perda_fmt": _rs(i.perda), "perda_pct": _pct(i.perda_pct),
        "venda_cartao_proprio": round(i.cartao, 2) if i.cartao else None,
        "venda_cartao_proprio_fmt": _rs(i.cartao) if i.cartao else None,
        "cartao_proprio_pct_da_venda": _pct(i.cartao_pct) if i.cartao else None,
        "cupons": round(i.cupons) if i.cupons else None,
        "ticket_medio": round(i.ticket, 2) if i.ticket else None,
    }


def _datas(d: Dados, periodo: str) -> str:
    r = d.data_ref
    return {"dia": f"{r:%d/%m/%Y}", "mes": f"01/{r:%m/%Y} a {r:%d/%m/%Y}", "ano": f"01/01/{r:%Y} a {r:%d/%m/%Y}"}[periodo]


def _exigir_periodo(periodo: str) -> str:
    if periodo not in PERIODOS:
        raise ConsultaInvalida(
            "Periodo invalido. Use 'dia' (dia anterior), 'mes' (acumulado do mes atual) ou 'ano' (acumulado do ano). "
            "A base nao traz outros periodos (ex.: meses fechados anteriores, semanas)."
        )
    return periodo


def _aplicar_restricao_unidades(d: Dados, unidades: list[str] | None) -> list[str] | None:
    perm = d.restricao.unidades
    if perm is None:
        return unidades
    if unidades is None:
        return perm
    fora = [u for u in unidades if u not in perm]
    if fora:
        raise ConsultaInvalida(f"Acesso restrito: este perfil so consulta as unidades {', '.join(perm)}.")
    return unidades


def _aplicar_restricao_deptos(d: Dados, deptos: list[str] | None) -> list[str] | None:
    perm = d.restricao.departamentos
    if perm is None:
        return deptos
    if deptos is None:
        return perm
    fora = [x for x in deptos if x not in perm]
    if fora:
        nomes = ", ".join(NOMES_DEPTO.get(x, x) for x in perm)
        raise ConsultaInvalida(f"Acesso restrito: este perfil so consulta o(s) departamento(s) {nomes}.")
    return deptos


def _resolver_escopo(d: Dados, escopo: str, valor: str | None):
    """-> (unidades|None, descricao)"""
    if escopo == "total" or not escopo:
        return None, "Total da companhia"
    if not valor:
        raise ConsultaInvalida(f"Informe 'valor' para o escopo '{escopo}'.")
    if escopo == "bandeira":
        b = d.resolver_bandeira(valor)
        if not b:
            raise ConsultaInvalida(f"Bandeira '{valor}' nao encontrada. Bandeiras: {', '.join(d.bandeiras)}.")
        return d.unidades_da_bandeira(b), f"Bandeira {b}"
    if escopo == "unidade":
        u = d.resolver_unidade(valor)
        if not u:
            raise ConsultaInvalida(f"Unidade '{valor}' nao encontrada (use o codigo, ex.: 007, ou o nome).")
        return [u], f"Unidade {u} - {UNIDADES[u]}"
    raise ConsultaInvalida("Escopo invalido. Use 'total', 'bandeira' ou 'unidade'.")


def _resolver_deptos(d: Dados, departamento: str | None):
    if not departamento:
        return None, None
    ids = d.resolver_departamentos(departamento)
    if not ids:
        raise ConsultaInvalida(f"Departamento '{departamento}' nao encontrado.")
    return ids, ", ".join(NOMES_DEPTO.get(i, i) for i in ids)


def _relatorio(d: Dados, unidades: list[str] | None, deptos: list[str] | None) -> dict[str, Periodo]:
    """Periodos (dia/mes/ano) para o recorte pedido."""
    if deptos is None:
        base = d.loja if unidades is None else d.loja[d.loja[COL_UNIDADE].isin(unidades)]
    else:
        dp = d.dpto if unidades is None else d.dpto[d.dpto[COL_UNIDADE].isin(unidades)]
        base = filtrar_base(dp, deptos)
    return calcular_relatorio(base, d.data_ref, None, lojas_novas=d.lojas_novas)


# ------------------------------------------------------------------ consultas
def resultado(d: Dados, periodo: str, escopo: str = "total", valor: str | None = None,
              departamento: str | None = None) -> dict:
    """Resultado de um periodo para a companhia, uma bandeira ou uma unidade (opcionalmente de um departamento)."""
    periodo = _exigir_periodo(periodo)
    unidades, desc = _resolver_escopo(d, escopo, valor)
    deptos, desc_dep = _resolver_deptos(d, departamento)
    unidades = _aplicar_restricao_unidades(d, unidades)
    deptos = _aplicar_restricao_deptos(d, deptos)
    if unidades is not None and d.restricao.unidades is not None and escopo == "total":
        desc = "Unidades do seu perfil"
    if deptos is not None and desc_dep is None:
        desc_dep = ", ".join(NOMES_DEPTO.get(i, i) for i in deptos)
    p = _relatorio(d, unidades, deptos)[periodo]
    out = {
        "periodo": periodo,
        "datas": _datas(d, periodo),
        "escopo": desc + (f" | departamento(s): {desc_dep}" if desc_dep else ""),
        "resultado": descrever(p.total),
        "venda_vs_ano_anterior_mesmas_lojas_pct": _pct(p.total_mesmas_lojas.vs_ano_anterior),
        "observacoes": [],
    }
    if deptos is not None:
        out["observacoes"].append("Com filtro de departamento nao ha cupons nem ticket medio.")
    if periodo == "dia":
        out["observacoes"].append("O comparativo com o ano anterior nao existe para o dia.")
    return out


def _por_entidade(d: Dados, periodo: str, dimensao: str, unidades, deptos) -> list[tuple[str, Indicadores]]:
    if dimensao == "unidade":
        rel = _relatorio(d, unidades, deptos)[periodo]
        return [(f"{c} - {n}", i) for c, n, i in rel.unidades if (i.venda or i.meta) and (unidades is None or c in unidades)]
    if dimensao == "bandeira":
        rel = _relatorio(d, unidades, deptos)[periodo]
        grupos: dict[str, list[Indicadores]] = {}
        for c, _, i in rel.unidades:
            if (i.venda or i.meta) and d.bandeira_de.get(c):
                grupos.setdefault(d.bandeira_de[c], []).append(i)
        return [(b, _somar(itens)) for b, itens in grupos.items()]
    if dimensao == "departamento":
        dp = d.dpto if unidades is None else d.dpto[d.dpto[COL_UNIDADE].isin(unidades)]
        itens = []
        for _, _, deps in calcular_grupos(dp, periodo, d.data_ref.year):
            for id_, nome, i in deps:
                if (i.venda or i.meta) and (deptos is None or id_ in deptos):
                    itens.append((nome, i))
        return itens
    raise ConsultaInvalida("Dimensao invalida. Use 'unidade', 'bandeira' ou 'departamento'.")


def ranking(d: Dados, periodo: str, dimensao: str, ordenar_por: str = "saldo", ordem: str = "asc",
            limite: int = 5, bandeira: str | None = None, unidade: str | None = None,
            departamento: str | None = None) -> dict:
    """Ranking de unidades, bandeiras ou departamentos por uma metrica."""
    periodo = _exigir_periodo(periodo)
    if ordenar_por not in ORDENS:
        raise ConsultaInvalida(f"ordenar_por invalido. Use: {', '.join(ORDENS)}.")
    if periodo == "dia" and ordenar_por == "vs_2025":
        raise ConsultaInvalida("Nao ha comparativo com o ano anterior para o dia.")
    unidades = None
    filtros = []
    if bandeira:
        unidades, desc = _resolver_escopo(d, "bandeira", bandeira)
        filtros.append(desc)
    if unidade:
        unidades, desc = _resolver_escopo(d, "unidade", unidade)
        filtros.append(desc)
    deptos, desc_dep = _resolver_deptos(d, departamento)
    if desc_dep:
        filtros.append(f"departamento(s): {desc_dep}")
    unidades = _aplicar_restricao_unidades(d, unidades)
    deptos = _aplicar_restricao_deptos(d, deptos)
    itens = _por_entidade(d, periodo, dimensao, unidades, deptos)
    chave = ORDENS[ordenar_por]
    itens = [(n, i) for n, i in itens if chave(i) is not None]
    itens.sort(key=lambda x: chave(x[1]), reverse=(ordem == "desc"))
    limite = max(1, min(int(limite or 5), 40))
    return {
        "periodo": periodo,
        "datas": _datas(d, periodo),
        "dimensao": dimensao,
        "ordenado_por": f"{ordenar_por} ({'maior' if ordem == 'desc' else 'menor'} primeiro)",
        "filtros": filtros or ["nenhum"],
        "total_de_itens": len(itens),
        "itens": [{"nome": n, **descrever(i)} for n, i in itens[:limite]],
    }


def contexto(d: Dados) -> str:
    """Texto curto para o prompt do agente: datas e nomes validos."""
    r = d.data_ref
    unidades = "; ".join(f"{c} {n} ({d.bandeira_de.get(c, '?')})" for c, n in UNIDADES.items())
    deptos = "; ".join(f"{i} {n}" for i, n in NOMES_DEPTO.items())
    return (
        f"Data de referencia (dia anterior): {r:%d/%m/%Y}. Mes atual: {r:%m/%Y}. Ano: {r.year}.\n"
        f"Bandeiras: {', '.join(d.bandeiras)}.\nUnidades: {unidades}.\nDepartamentos: {deptos}.\n"
        f"Perfil do usuario: {d.restricao.rotulo}."
    )
