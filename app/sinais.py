"""Sinais deterministicos para o briefing.

Tudo o que a IA recebe e calculado aqui, em Python. A IA nao faz conta:
ela so interpreta, prioriza e sugere acao em cima destes numeros.
"""
import calendar
import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from app.departamentos import GRUPOS
from app.filtro_texto import DEPTOS_NAO_CITAR, limpar_briefing
from app.metrics import COL_DEPTO, COL_UNIDADE, Indicadores, Periodo, _somar
from app.unidades import INAUGURACOES, NAO_LOJAS, UNIDADES

NOMES_DEPTO = {id_: nome for _, deptos in GRUPOS for id_, nome in deptos}

# Atingimento fora desta faixa em departamento sugere meta desalinhada, nao problema comercial
FAIXA_ATING_PLAUSIVEL = (0.25, 2.0)


def _r(valor, casas=4):
    return None if valor is None or pd.isna(valor) else round(float(valor), casas)


def _tele(i: Indicadores) -> dict:
    """Quebra Loja (piso) x Tele-Vendas; vazio quando nao ha Tele-Vendas no recorte."""
    if not i.tem_tele:
        return {}
    return {
        "venda_televendas": _r(i.venda_tele, 0),
        "participacao_televendas_na_venda": _r(i.tele_pct),
        "margem_televendas_pct": _r(i.margem_tele_taxa),
        "margem_piso_pct": _r(i.margem_piso),
        "atingimento_piso": _r(i.atingimento_piso),
    }


def _resumo(i: Indicadores) -> dict:
    return {
        **_tele(i),
        "venda": _r(i.venda, 0),
        "meta": _r(i.meta, 0),
        "atingimento": _r(i.atingimento),
        "saldo": _r(i.saldo, 0),
        "margem": _r(i.margem),
        "meta_margem": _r(i.meta_margem),
        "desvio_margem_pp": None if i.desvio_margem is None else _r(i.desvio_margem * 100, 2),
        "vs_ano_anterior": _r(i.vs_ano_anterior),
        "ticket_medio": _r(i.ticket, 2),
        "perda_pct": _r(i.perda_pct),
    }


# ------------------------------------------------------------------ historico
def carregar_snapshots(pasta: Path, antes_de: date, max_dias: int = 30) -> list[dict]:
    """Fotos diarias que o proprio script grava a cada execucao (mais recente primeiro)."""
    if not pasta.exists():
        return []
    snaps = []
    for arq in pasta.glob("*.json"):
        try:
            s = json.loads(arq.read_text(encoding="utf-8"))
            if date.fromisoformat(s["data"]) < antes_de:
                snaps.append(s)
        except (ValueError, KeyError, OSError):
            continue
    snaps.sort(key=lambda s: s["data"], reverse=True)
    return snaps[:max_dias]


def salvar_snapshot(pasta: Path, data_ref: date, rel: dict[str, Periodo]) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    dia = {c: i for c, _, i in rel["dia"].unidades}
    mes = {c: i for c, _, i in rel["mes"].unidades}
    snap = {
        "data": data_ref.isoformat(),
        "unidades": {
            c: {
                "ating_dia": _r(dia[c].atingimento),
                "saldo_dia": _r(dia[c].saldo, 0),
                "ating_mes": _r(mes[c].atingimento),
                "saldo_mes": _r(mes[c].saldo, 0),
            }
            for c in dia
        },
        "totais": {p: _resumo(rel[p].total) for p in rel},
    }
    destino = pasta / f"{data_ref.isoformat()}.json"
    destino.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    return destino


def carregar_briefings_anteriores(arquivo: Path, antes_de: date, dias: int = 14) -> list[dict]:
    if not arquivo.exists():
        return []
    try:
        todos = json.loads(arquivo.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    corte = (antes_de - timedelta(days=dias)).isoformat()
    return [limpar_briefing(b) for b in todos if corte <= b["data"] < antes_de.isoformat()]


def salvar_briefing(arquivo: Path, data_ref: date, briefing: dict) -> None:
    try:
        todos = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else []
    except (ValueError, OSError):
        todos = []
    todos = [b for b in todos if b["data"] != data_ref.isoformat()]
    todos.append({
        "data": data_ref.isoformat(),
        "itens": [{"chave": i["entidade_chave"], "titulo": i["titulo"]}
                  for i in briefing.get("itens", []) + briefing.get("descobertas", [])],
    })
    arquivo.write_text(json.dumps(todos[-60:], ensure_ascii=False), encoding="utf-8")


def _snapshots_consecutivos(snapshots: list[dict], data_ref: date) -> list[dict]:
    """Fotos diarias em dias de calendario CONSECUTIVOS imediatamente antes de data_ref (mais recente primeiro).

    A base nao guarda historico: ele vem das fotos que este script grava a cada execucao. Se houver
    falha na sequencia (dia sem execucao), a contagem para ali; nao se pode afirmar nada alem disso.
    """
    saida, esperado = [], data_ref - timedelta(days=1)
    for s in snapshots:  # do mais recente para o mais antigo
        if date.fromisoformat(s["data"]) != esperado:
            break
        saida.append(s)
        esperado -= timedelta(days=1)
    return saida


def _sequencia_abaixo_meta(cod: str, ating_hoje, snapshots: list[dict], data_ref: date) -> int | None:
    """Quantos dias CONSECUTIVOS (incluindo hoje) a unidade ficou abaixo da meta no dia.

    So conta dias de calendario seguidos com foto gravada; um buraco no historico encerra a contagem.
    """
    if ating_hoje is None:
        return None
    if ating_hoje >= 1:
        return 0
    n = 1
    for s in _snapshots_consecutivos(snapshots, data_ref):
        a = s["unidades"].get(cod, {}).get("ating_dia")
        if a is None or a >= 1:
            break
        n += 1
    return n


# --------------------------------------------------------------------- sinais
def _drill_departamentos(df_dpto: pd.DataFrame, cod: str, ano: int, saldo_unidade: float) -> list[dict]:
    base = df_dpto[
        (df_dpto["Ano"] == ano) & (df_dpto["FlagMes"] == 1) & (df_dpto["FlagDiaRealizado"] != 0)
        & (df_dpto[COL_UNIDADE] == cod) & ~df_dpto[COL_DEPTO].isin(DEPTOS_NAO_CITAR)
    ]
    g = base.groupby(COL_DEPTO)[["Venda", "Meta Venda"]].sum()
    g = g[g["Meta Venda"] > 0]
    g["saldo"] = g["Venda"] - g["Meta Venda"]
    g["ating"] = g["Venda"] / g["Meta Venda"]
    lo, hi = FAIXA_ATING_PLAUSIVEL
    g = g[(g["ating"] >= lo) & (g["ating"] <= hi)]  # ignora metas suspeitas
    g = g[g["saldo"] < 0].sort_values("saldo").head(2)
    return [
        {
            "departamento": NOMES_DEPTO.get(d, d),
            "saldo": _r(r["saldo"], 0),
            "atingimento": _r(r["ating"]),
            "parcela_do_deficit_da_unidade": _r(r["saldo"] / saldo_unidade) if saldo_unidade else None,
        }
        for d, r in g.iterrows()
    ]


def _pp(v):
    return None if v is None else _r(v * 100, 2)


def _agregado(itens: list[Indicadores]) -> dict | None:
    """Indicadores agregados de um grupo de lojas (media ponderada pelo proprio total)."""
    itens = [i for i in itens if i.venda]
    if not itens:
        return None
    t = _somar(itens)
    return {
        "lojas": len(itens),
        "venda": _r(t.venda, 0),
        "atingimento": _r(t.atingimento) if t.tem_meta else None,
        "saldo": _r(t.saldo, 0) if t.tem_meta else None,
        "margem": _r(t.margem),
        "desvio_margem_pp": _pp(t.desvio_margem),
        "ticket_medio": _r(t.ticket, 2),
        "perda_pct": _r(t.perda_pct),
        "cartao_proprio_pct": _r(t.cartao_pct),
        "vs_ano_anterior": _r(t.vs_ano_anterior),
    }


def _departamentos_da_unidade(df_dpto: pd.DataFrame, cod: str, ano: int) -> dict:
    """Mix e desempenho por departamento de uma unidade no mes (ignora metas suspeitas)."""
    base = df_dpto[
        (df_dpto["Ano"] == ano) & (df_dpto["FlagMes"] == 1) & (df_dpto["FlagDiaRealizado"] != 0)
        & (df_dpto[COL_UNIDADE] == cod)
    ]
    g = base.groupby(COL_DEPTO)[["Venda", "Meta Venda", "Margem", "Meta Margem"]].sum()
    total = g["Venda"].sum()
    if not total:
        return {}
    g = g[~g.index.isin(DEPTOS_NAO_CITAR)]  # participacao calculada sobre o total; esses departamentos nao aparecem
    g["part"] = g["Venda"] / total
    mix = [{"departamento": NOMES_DEPTO.get(d, d), "participacao_na_venda": _r(r["part"])}
           for d, r in g.sort_values("Venda", ascending=False).head(3).iterrows()]
    c = g[g["Meta Venda"] > 0].copy()
    c["ating"] = c["Venda"] / c["Meta Venda"]
    lo, hi = FAIXA_ATING_PLAUSIVEL
    c = c[(c["ating"] >= lo) & (c["ating"] <= hi)]
    c["saldo"] = c["Venda"] - c["Meta Venda"]

    def _lista(df):
        return [{"departamento": NOMES_DEPTO.get(d, d), "atingimento": _r(r["ating"]), "saldo": _r(r["saldo"], 0)}
                for d, r in df.iterrows()]

    return {
        "maiores_participacoes_no_mix": mix,
        "departamentos_mais_acima_da_meta": _lista(c[c["saldo"] > 0].sort_values("saldo", ascending=False).head(2)),
        "departamentos_mais_abaixo_da_meta": _lista(c[c["saldo"] < 0].sort_values("saldo").head(2)),
    }


def _serie_diaria(df_dia: pd.DataFrame | None, cod: str, data_ref: date) -> list[dict]:
    """Venda dia a dia da unidade no mes (quando a base diaria trouxer o ano corrente)."""
    if df_dia is None or "data" not in df_dia.columns:
        return []
    x = df_dia[(df_dia[COL_UNIDADE] == cod) & (df_dia["data"].dt.year == data_ref.year)
               & (df_dia["data"].dt.month == data_ref.month)]
    if x.empty:
        return []
    g = x.groupby(x["data"].dt.day)[["Venda", "Meta Venda"]].sum()
    return [{"dia": int(d), "venda": _r(r["Venda"], 0),
             "atingimento": _r(r["Venda"] / r["Meta Venda"]) if r["Meta Venda"] else None}
            for d, r in g.iterrows()]


def _lojas_novas_em_acompanhamento(rel, df_dpto, df_dia, data_ref, snapshots, bandeira_de) -> list[dict]:
    """Bloco dedicado as lojas novas com data de inauguracao conhecida (INAUGURACOES)."""
    mes, dia = rel["mes"], rel["dia"]
    un_mes = {c: (n, i) for c, n, i in mes.unidades}
    un_dia = {c: i for c, _, i in dia.unidades}
    dias_dec = data_ref.day
    saida = []
    for cod, inaug in INAUGURACOES.items():
        if cod not in un_mes or cod not in mes.lojas_novas or inaug > data_ref:
            continue
        nome, i = un_mes[cod]
        aberta = (data_ref - inaug).days + 1
        dias_aberta = min(aberta, dias_dec)
        bandeira = bandeira_de.get(cod)
        pares = [ii for c, (n, ii) in un_mes.items()
                 if c != cod and c not in NAO_LOJAS and c not in mes.lojas_novas and ii.venda]
        pares_b = [ii for c, (n, ii) in un_mes.items()
                   if bandeira_de.get(c) == bandeira and c != cod and c not in NAO_LOJAS
                   and c not in mes.lojas_novas and ii.venda]
        media_diaria = i.venda / dias_aberta if dias_aberta else None
        medias_pares = [ii.venda / dias_dec for ii in pares]
        # posicao entre TODAS as lojas do grupo com venda (inclui outras lojas novas; CDs ficam de fora)
        todas = [ii for c, (n, ii) in un_mes.items() if c != cod and c not in NAO_LOJAS and ii.venda]
        ranking = 1 + sum(1 for ii in todas if media_diaria is not None and ii.venda / dias_dec > media_diaria)
        media_b = (sum(medias_pares_b := [ii.venda / dias_dec for ii in pares_b]) / len(pares_b)) if pares_b else None
        d = un_dia[cod]
        item = {
            "unidade": f"{cod} - {nome}",
            "bandeira": bandeira,
            "inauguracao": inaug.isoformat(),
            "dias_desde_a_inauguracao": aberta,
            "observacao": "Loja nova: nao ha base de 2025; numeros nos primeiros dias tendem a oscilar.",
            "venda_acumulada": _r(i.venda, 0),
            "meta_acumulada": _r(i.meta, 0),
            "atingimento": _r(i.atingimento) if i.tem_meta else None,
            "saldo_vs_meta": _r(i.saldo, 0) if i.tem_meta else None,
            "venda_media_diaria_desde_a_abertura": _r(media_diaria, 0),
            "venda_media_diaria_media_das_lojas_da_bandeira": _r(media_b, 0),
            "posicao_na_venda_media_diaria_entre_lojas": f"{ranking}a de {len(todas) + 1}",
            "dia_anterior": {
                "data": data_ref.isoformat(),
                "venda": _r(d.venda, 0),
                "meta": _r(d.meta, 0),
                "atingimento": _r(d.atingimento) if d.tem_meta else None,
                "vs_media_diaria_da_loja": _r(d.venda / media_diaria - 1) if media_diaria and d.venda > 0 else None,
                "sem_venda_registrada_no_dia": d.venda <= 0 and d.meta > 0,
            },
            "margem": _r(i.margem), "meta_margem": _r(i.meta_margem), "desvio_margem_pp": _pp(i.desvio_margem),
            "margem_media_das_lojas_da_bandeira": (_agregado(pares_b) or {}).get("margem"),
            "ticket_medio": _r(i.ticket, 2),
            "ticket_medio_das_lojas_da_bandeira": (_agregado(pares_b) or {}).get("ticket_medio"),
            "cupons_no_periodo": _r(i.cupons, 0),
            "cartao_proprio_pct_da_venda": _r(i.cartao_pct),
            "cartao_proprio_pct_medio_das_lojas_da_bandeira": (_agregado(pares_b) or {}).get("cartao_proprio_pct"),
            "perda_pct": _r(i.perda_pct),
            "perda_pct_media_das_lojas_da_bandeira": (_agregado(pares_b) or {}).get("perda_pct"),
            "historico_do_dia_nos_briefings_anteriores": [
                {"data": s["data"], "atingimento_dia": s["unidades"].get(cod, {}).get("ating_dia"),
                 "saldo_dia": s["unidades"].get(cod, {}).get("saldo_dia")}
                for s in _snapshots_consecutivos(snapshots, data_ref)[:7] if cod in s.get("unidades", {})
            ],
            "venda_dia_a_dia_no_mes": _serie_diaria(df_dia, cod, data_ref),
        }
        if df_dpto is not None:
            item["departamentos"] = _departamentos_da_unidade(df_dpto, cod, data_ref.year)
        saida.append(item)
    return saida


def _televendas(rel: dict[str, Periodo], bandeira_de: dict) -> dict:
    """Tele-Vendas: venda de alto volume e margem baixa que distorce atingimento e margem de venda (FlagTeleVendas).

    So a bandeira Preceiro trabalha com Tele-Vendas. Aqui vao os totais e as unidades onde ele pesa,
    sempre com a leitura 'so piso' (sem Tele-Vendas) ao lado da leitura total.
    """
    if not any(rel[n].total.tem_tele for n in ("dia", "mes", "ano")):
        return {"ha_televendas": False}

    def _ind(i: Indicadores) -> dict:
        return {"venda": _r(i.venda, 0), "atingimento": _r(i.atingimento), "margem": _r(i.margem),
                "meta_margem": _r(i.meta_margem), **_tele(i)}

    def _preceiro(p: Periodo) -> Indicadores:
        return _somar([i for c, _, i in p.unidades if bandeira_de.get(c) == "PRECEIRO"])

    out = {
        "ha_televendas": True,
        "como_ler": "Tele-Vendas = venda de alto volume e baixa margem, ja inclusa na venda total. Quando pesar, "
                    "atingimento alto e margem baixa podem ser efeito do Tele-Vendas; compare com a leitura so da loja.",
        "total_grupo": {n: _ind(rel[n].total) for n in ("dia", "mes", "ano")},
        "preceiro": {n: _ind(_preceiro(rel[n])) for n in ("dia", "mes", "ano")},
    }
    for nome, chave in (("dia", "unidades_onde_televendas_pesa_dia_anterior"), ("mes", "unidades_onde_televendas_pesa_mes")):
        itens = [(c, n, i) for c, n, i in rel[nome].unidades
                 if c not in NAO_LOJAS and i.venda > 0 and (i.tele_pct or 0) >= 0.15]
        itens.sort(key=lambda x: x[2].venda_tele, reverse=True)
        out[chave] = [
            {"unidade": f"{c} - {n}", **_ind(i), "desvio_margem_pp":
             None if i.desvio_margem is None else _r(i.desvio_margem * 100, 2)}
            for c, n, i in itens[:5]
        ]
    return out


def _insights_cruzados(rel, bandeira_de: dict, linhas_mes: list[dict]) -> dict:
    """Leituras que cruzam indicadores (o que 'brilha' alem do obvio). Tudo deterministico."""
    mes, ano = rel["mes"], rel["ano"]
    out = {}

    # 1) quem explica o crescimento: lojas novas x mesmas lojas
    novas = [i for c, _, i in mes.unidades if c in mes.lojas_novas and i.venda]
    base_ant = mes.total.venda_ano_anterior
    if novas and base_ant:
        v_novas = sum(i.venda for i in novas)
        a_novas = sum(i.venda_ano_anterior or 0 for i in novas)  # lojas que ja existiam em 2025 mas sao "novas"
        out["crescimento_e_lojas_novas_mes"] = {
            "vs_ano_anterior_todas_as_lojas": _r(mes.total.vs_ano_anterior),
            "vs_ano_anterior_mesmas_lojas": _r(mes.total_mesmas_lojas.vs_ano_anterior),
            "contribuicao_das_lojas_novas_ao_crescimento_pp": _pp((v_novas - a_novas) / base_ant),
            "lojas_novas": [f"{c} - {n}" for c, n, i in mes.unidades if c in mes.lojas_novas and i.venda],
        }

    # 2) bandeiras lado a lado (mes e dia)
    def _por_bandeira(periodo):
        grupos = {}
        for c, _, i in periodo.unidades:
            b = bandeira_de.get(c)
            if b and c not in NAO_LOJAS and i.venda:
                grupos.setdefault(b, []).append(i)
        return {b: _agregado(itens) for b, itens in grupos.items()}

    out["bandeiras"] = {"mes": _por_bandeira(mes), "dia_anterior": _por_bandeira(rel["dia"]), "ano": _por_bandeira(ano)}

    # 3) cartao proprio: onde pesa mais / menos (lojas, mes)
    lojas = [(c, n, i) for c, n, i in mes.unidades if c not in NAO_LOJAS and i.venda > 0]
    por_cartao = sorted(lojas, key=lambda x: x[2].cartao_pct or 0, reverse=True)
    out["cartao_proprio_mes"] = {
        "pct_da_venda_total": _r(mes.total.cartao_pct),
        "valor": _r(mes.total.cartao, 0),
        "maiores_representatividades": [{"unidade": f"{c} - {n}", "pct": _r(i.cartao_pct)} for c, n, i in por_cartao[:3]],
        "menores_representatividades": [{"unidade": f"{c} - {n}", "pct": _r(i.cartao_pct)} for c, n, i in por_cartao[-3:]],
    }

    # 4) venda acima da meta com margem abaixo da meta (e o custo em R$ da margem)
    cruz = [x for x in linhas_mes if x["saldo_mes"] > 0 and (x["desvio_margem_mes_pp"] or 0) < 0]
    cruz.sort(key=lambda x: x["impacto_margem_mes_rs"] or 0)
    out["acima_da_meta_de_venda_com_margem_abaixo_da_meta_mes"] = [
        {"unidade": x["unidade"], "atingimento_mes": x["atingimento_mes"],
         "desvio_margem_pp": x["desvio_margem_mes_pp"], "impacto_margem_rs": x["impacto_margem_mes_rs"]}
        for x in cruz[:3]
    ]

    # 5) perdas: onde pesam mais (lojas, mes)
    perdas = sorted(lojas, key=lambda x: x[2].perda_pct or 0, reverse=True)
    out["perdas_mes"] = {
        "perda_pct_total": _r(mes.total.perda_pct),
        "maiores_perda_pct": [{"unidade": f"{c} - {n}", "perda_pct": _r(i.perda_pct)} for c, n, i in perdas[:3]],
    }

    # 6) departamentos que mais cresceram / recuaram vs ano anterior (mes, metas plausiveis nao importam aqui)
    deps = [(nome, i) for _, _, itens in mes.grupos for id_, nome, i in itens
            if id_ not in DEPTOS_NAO_CITAR and i.venda > 50_000 and i.vs_ano_anterior is not None]
    deps.sort(key=lambda x: x[1].vs_ano_anterior, reverse=True)
    out["departamentos_vs_ano_anterior_mes"] = {
        "maiores_crescimentos": [{"departamento": n, "vs_ano_anterior": _r(i.vs_ano_anterior)} for n, i in deps[:3]],
        "maiores_recuos": [{"departamento": n, "vs_ano_anterior": _r(i.vs_ano_anterior)}
                           for n, i in deps[::-1] if i.vs_ano_anterior < 0][:3],
    }
    return out


def coletar_sinais(
    rel: dict[str, Periodo],
    df_dpto: pd.DataFrame | None,
    data_ref: date,
    snapshots: list[dict],
    briefings_anteriores: list[dict],
    bandeira_de: dict | None = None,
    df_dia: pd.DataFrame | None = None,
) -> dict:
    dias_mes = calendar.monthrange(data_ref.year, data_ref.month)[1]
    dias_dec = data_ref.day
    mes, dia, ano = rel["mes"], rel["dia"], rel["ano"]

    # ---- ritmo do mes (a meta da base e acumulada ate a data; a projecao assume meta linear)
    media_dia = mes.total.venda / dias_dec
    meta_media_dia = mes.total.meta / dias_dec
    ritmo = {
        "dias_decorridos": dias_dec,
        "dias_no_mes": dias_mes,
        "venda_media_diaria_mes": _r(media_dia, 0),
        "meta_media_diaria_mes": _r(meta_media_dia, 0),
        "venda_dia_anterior": _r(dia.total.venda, 0),
        "dia_anterior_vs_media_do_mes": _r(dia.total.venda / media_dia - 1) if media_dia else None,
        "projecao_venda_fechamento_mes": _r(media_dia * dias_mes, 0),
        "projecao_meta_mes_linear_estimada": _r(meta_media_dia * dias_mes, 0),
        "dias_restantes": dias_mes - dias_dec,
        "nota": "meta total do mes nao existe na base; projecao assume meta distribuida linearmente",
    }

    restante = meta_media_dia * dias_mes - mes.total.venda
    dias_rest = dias_mes - dias_dec
    if dias_rest > 0 and media_dia:
        necessaria = restante / dias_rest
        ritmo["venda_diaria_necessaria_para_bater_meta_estimada"] = _r(necessaria, 0)
        ritmo["necessaria_como_multiplo_da_media_atual"] = _r(necessaria / media_dia, 2)

    sem_meta_mes = sum(i.venda for _, _, i in mes.unidades if not i.tem_meta)

    # ---- unidades
    un_dia = {c: i for c, _, i in dia.unidades}
    un_ano = {c: i for c, _, i in ano.unidades}
    linhas = []
    for cod, nome, i in mes.unidades:
        if not i.tem_meta:
            continue
        d = un_dia[cod]
        linhas.append({
            "unidade": f"{cod} - {nome}",
            "_cod": cod,
            "saldo_mes": _r(i.saldo, 0),
            "atingimento_mes": _r(i.atingimento),
            "atingimento_dia": _r(d.atingimento),
            "saldo_dia": _r(d.saldo, 0),
            "atingimento_ano": _r(un_ano[cod].atingimento),
            "margem_mes": _r(i.margem),
            "desvio_margem_mes_pp": None if i.desvio_margem is None else _r(i.desvio_margem * 100, 2),
            "impacto_margem_mes_rs": _r(i.desvio_margem * i.venda, 0) if i.desvio_margem is not None else None,
            "vs_ano_anterior_mes": _r(i.vs_ano_anterior),
            **{f"{k}_mes": v for k, v in _tele(i).items()},
            **{f"{k}_dia": v for k, v in _tele(d).items()},
            "margem_dia": _r(d.margem),
            "dias_seguidos_abaixo_meta_no_dia": _sequencia_abaixo_meta(cod, _r(d.atingimento), snapshots, data_ref),
        })

    deficit_total = sum(x["saldo_mes"] for x in linhas if x["saldo_mes"] < 0)
    pior = sorted(linhas, key=lambda x: x["saldo_mes"])[:5]
    for x in pior:
        x["parcela_do_deficit_total_mes"] = _r(x["saldo_mes"] / deficit_total) if deficit_total else None
        if df_dpto is not None:
            x["departamentos_que_mais_explicam"] = _drill_departamentos(
                df_dpto, x["_cod"], data_ref.year, x["saldo_mes"]
            )

    def _delta(x):
        a, b = x["atingimento_dia"], x["atingimento_mes"]
        return None if a is None or b is None else a - b

    com_delta = [x for x in linhas if _delta(x) is not None]
    piora = sorted(com_delta, key=_delta)[:3]
    melhora = sorted(com_delta, key=_delta, reverse=True)[:2]
    margem_pior = sorted(
        [x for x in linhas if x["impacto_margem_mes_rs"] is not None and x["impacto_margem_mes_rs"] < 0],
        key=lambda x: x["impacto_margem_mes_rs"],
    )[:3]
    superavit = sorted([x for x in linhas if x["saldo_mes"] > 0], key=lambda x: -x["saldo_mes"])[:3]
    yoy_pior = sorted(
        [x for x in linhas if x["vs_ano_anterior_mes"] is not None], key=lambda x: x["vs_ano_anterior_mes"]
    )[:3]

    # ---- departamentos (mes)
    deptos, suspeitos = [], []
    lo, hi = FAIXA_ATING_PLAUSIVEL
    for grupo, _, itens in mes.grupos:
        for id_, nome, i in itens:
            if id_ in DEPTOS_NAO_CITAR or not i.tem_meta:
                continue
            item = {"departamento": nome, "grupo": grupo, "saldo_mes": _r(i.saldo, 0),
                    "atingimento_mes": _r(i.atingimento), "desvio_margem_pp":
                    None if i.desvio_margem is None else _r(i.desvio_margem * 100, 2),
                    "vs_ano_anterior": _r(i.vs_ano_anterior)}
            if i.atingimento < lo or i.atingimento > hi:
                suspeitos.append({"departamento": nome, "atingimento_mes": _r(i.atingimento),
                                  "meta_mes": _r(i.meta, 0), "venda_mes": _r(i.venda, 0)})
            else:
                deptos.append(item)
    deptos_deficit = sorted(deptos, key=lambda x: x["saldo_mes"])[:4]

    sinais = {
        "data_referencia": data_ref.isoformat(),
        "totais": {"dia_anterior": _resumo(dia.total), "mes": _resumo(mes.total), "ano": _resumo(ano.total)},
        "vs_ano_anterior_mesmas_lojas": {
            "mes": _r(mes.total_mesmas_lojas.vs_ano_anterior),
            "ano": _r(ano.total_mesmas_lojas.vs_ano_anterior),
            "lojas_novas_excluidas": [f"{c} - {n}" for c, n, _ in mes.unidades if c in mes.lojas_novas],
        },
        "ritmo_mes": ritmo,
        "venda_mes_de_unidades_sem_meta_incluida_no_total": _r(sem_meta_mes, 0),
        "unidades": {
            "total_com_meta": len(linhas),
            "abaixo_da_meta_no_mes": sum(1 for x in linhas if x["saldo_mes"] < 0),
            "deficit_total_mes": _r(deficit_total, 0),
            "maiores_deficits_mes": pior,
            "deterioracao_recente_dia_vs_mes": piora,
            "melhora_recente_dia_vs_mes": melhora,
            "maior_impacto_negativo_de_margem_mes": margem_pior,
            "maiores_superavits_mes": superavit,
            "piores_vs_ano_anterior_mes": yoy_pior,
        },
        "departamentos": {
            "maiores_deficits_mes": deptos_deficit,
            "metas_suspeitas_possivel_erro_de_dado": suspeitos,
        },
        "loja_nova_em_acompanhamento": _lojas_novas_em_acompanhamento(
            rel, df_dpto, df_dia, data_ref, snapshots, bandeira_de or {}
        ),
        "leituras_cruzadas": _insights_cruzados(rel, bandeira_de or {}, linhas),
        "televendas": _televendas(rel, bandeira_de or {}),
        "historico_proprio_disponivel_dias": len(_snapshots_consecutivos(snapshots, data_ref)),
        "perda_disponivel": any(
            (i.perda or 0) != 0 for p in rel.values() for _, _, i in p.unidades
        ),
        "briefings_recentes_ja_enviados": briefings_anteriores,
    }
    # remove campo interno
    for lista in (pior, piora, melhora, margem_pior, superavit, yoy_pior):
        for x in lista:
            x.pop("_cod", None)
    return sinais


def distorcoes(rel: dict[str, Periodo]) -> list[dict]:
    """Pontos de dados que merecem conferencia (deterministico, sem IA)."""
    out = []
    mes = rel["mes"]
    lo, hi = FAIXA_ATING_PLAUSIVEL
    for _, _, itens in mes.grupos:
        for _, nome, i in itens:
            if i.tem_meta and not (lo <= i.atingimento <= hi):
                out.append({"item": f"Departamento {nome}",
                            "indicador": f"{_pct(i.atingimento)} da meta no mês",
                            "obs": "Meta possivelmente desalinhada com a venda; validar o cadastro."})
            elif not i.tem_meta and i.venda >= 100_000:
                out.append({"item": f"Departamento {nome}",
                            "indicador": f"{_brl(i.venda)} vendidos sem meta",
                            "obs": "Venda sem meta cadastrada."})
    for cod, nome, i in mes.unidades:
        if not i.tem_meta and i.venda >= 100_000:
            out.append({"item": f"Unidade {cod} - {nome}",
                        "indicador": f"{_brl(i.venda)} vendidos sem meta",
                        "obs": "Entra no total, mas não tem meta cadastrada."})
        elif i.vs_ano_anterior is not None and abs(i.vs_ano_anterior) > 0.5 and cod not in mes.lojas_novas:
            out.append({"item": f"Unidade {cod} - {nome}",
                        "indicador": f"{i.vs_ano_anterior*100:+.1f}% vs. 2025 no mês".replace(".", ","),
                        "obs": "Variação atípica; confirmar se houve mudança na unidade."})
    return out[:6]


def avisos_de_dados(rel: dict[str, Periodo], data_ref: date) -> list[str]:
    """Avisos de dados CRITICOS (so aparecem quando ha problema real; caso contrario a lista vem vazia).

    Hoje: (1) a base nao trouxe venda do dia para uma loja que tem meta no dia (provavel falha de carga);
    (2) o total da companhia no dia esta zerado.
    """
    avisos = []
    dia = rel["dia"]
    if dia.total.venda <= 0:
        avisos.append(
            f"A base não trouxe venda em {data_ref:%d/%m/%Y} para a companhia. "
            "Vale confirmar a carga dos dados com a TI antes de ler este relatório."
        )
        return avisos
    sem_venda = [
        f"{c} - {n}" for c, n, i in dia.unidades
        if c not in NAO_LOJAS and i.meta > 0 and i.venda <= 0
    ]
    if sem_venda:
        avisos.append(
            f"A base não trouxe venda em {data_ref:%d/%m/%Y} para: {', '.join(sem_venda)}. "
            "Vale confirmar a carga dos dados com a TI antes de ler o dia dessa(s) unidade(s)."
        )
    return avisos


def _pct(v: float) -> str:
    return f"{v*100:.2f}%".replace(".", ",")


def _brl(v: float) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")
