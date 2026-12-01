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
from app.metrics import COL_DEPTO, COL_UNIDADE, Indicadores, Periodo

NOMES_DEPTO = {id_: nome for _, deptos in GRUPOS for id_, nome in deptos}

# Atingimento fora desta faixa em departamento sugere meta desalinhada, nao problema comercial
FAIXA_ATING_PLAUSIVEL = (0.25, 2.0)


def _r(valor, casas=4):
    return None if valor is None or pd.isna(valor) else round(float(valor), casas)


def _resumo(i: Indicadores) -> dict:
    return {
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
    return [b for b in todos if corte <= b["data"] < antes_de.isoformat()]


def salvar_briefing(arquivo: Path, data_ref: date, briefing: dict) -> None:
    try:
        todos = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else []
    except (ValueError, OSError):
        todos = []
    todos = [b for b in todos if b["data"] != data_ref.isoformat()]
    todos.append({
        "data": data_ref.isoformat(),
        "itens": [{"chave": i["entidade_chave"], "titulo": i["titulo"]} for i in briefing.get("itens", [])],
    })
    arquivo.write_text(json.dumps(todos[-60:], ensure_ascii=False), encoding="utf-8")


def _sequencia_abaixo_meta(cod: str, ating_hoje, snapshots: list[dict]) -> int | None:
    """Quantos dias seguidos (incluindo hoje) a unidade ficou abaixo da meta no dia."""
    if ating_hoje is None:
        return None
    if ating_hoje >= 1:
        return 0
    n = 1
    for s in snapshots:  # do mais recente para o mais antigo
        a = s["unidades"].get(cod, {}).get("ating_dia")
        if a is None or a >= 1:
            break
        n += 1
    return n


# --------------------------------------------------------------------- sinais
def _drill_departamentos(df_dpto: pd.DataFrame, cod: str, ano: int, saldo_unidade: float) -> list[dict]:
    base = df_dpto[
        (df_dpto["Ano"] == ano) & (df_dpto["FlagMes"] == 1) & (df_dpto["FlagDiaRealizado"] != 0)
        & (df_dpto[COL_UNIDADE] == cod)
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


def coletar_sinais(
    rel: dict[str, Periodo],
    df_dpto: pd.DataFrame | None,
    data_ref: date,
    snapshots: list[dict],
    briefings_anteriores: list[dict],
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
            "dias_seguidos_abaixo_meta_no_dia": _sequencia_abaixo_meta(cod, _r(d.atingimento), snapshots),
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
        for _, nome, i in itens:
            if not i.tem_meta:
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
        "historico_proprio_disponivel_dias": len(snapshots),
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


def _pct(v: float) -> str:
    return f"{v*100:.2f}%".replace(".", ",")


def _brl(v: float) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")
