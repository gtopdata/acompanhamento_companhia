"""Relatorio de UMA unidade (4 paginas), para quem so pode ver a propria loja.

Paginas: 1) resumo da loja (dia, mes e ano) e 2 a 4) departamentos da loja (dia, mes, ano).
Nao tem paginas de grupo, de bandeira nem tabelas por unidade: nada de outras lojas.
"""
from datetime import date

import pandas as pd

from app import email_html, metrics, render
from app.metrics import COL_UNIDADE, Periodo
from app.unidades import UNIDADES

TAG = "RELATÓRIO DA UNIDADE"
# bandeira (chave de dim_unidade) -> arquivo da logo
LOGOS = {chave: arq for chave, _, arq in render.BANDEIRAS_RESUMO}


def calcular(df_loja: pd.DataFrame, df_dpto: pd.DataFrame | None, data_ref: date, cod: str,
             lojas_novas: frozenset) -> dict[str, Periodo]:
    base = df_loja[df_loja[COL_UNIDADE] == cod]
    dpto = df_dpto[df_dpto[COL_UNIDADE] == cod] if df_dpto is not None else None
    return metrics.calcular_relatorio(base, data_ref, dpto, lojas_novas=lojas_novas)


def _nota(cod: str, lojas_novas: frozenset) -> str:
    return "Loja nova (não operava desde janeiro de 2025): o comparativo com 2025 pode não ser equivalente." if cod in lojas_novas else ""


def montar_paginas(rel: dict[str, Periodo], data_ref: date, cod: str, bandeira: str | None,
                   lojas_novas: frozenset) -> list[dict]:
    nome = UNIDADES[cod]
    ident = f"Unidade {cod} - {nome}"
    d = data_ref.strftime("%d/%m/%Y")
    paginas = [render.pagina_resumo(
        rel, data_ref, com_departamentos=bool(rel["dia"].grupos), marca=f"{cod} - {nome}",
        logo=render._logo_uri(LOGOS[bandeira]) if bandeira in LOGOS else None,
        subtitulo=f"{ident} | Metas e resultados sempre comparados dentro do mesmo período",
        loja_unica=True, nota=_nota(cod, lojas_novas),
    )]
    periodo = {"dia": d, "mes": f"01/{data_ref:%m} a {d}", "ano": f"01/01 a {d}"}
    if rel["dia"].grupos:
        for nome_p in ("dia", "mes", "ano"):
            paginas.append(render.pagina_departamentos(
                rel[nome_p], data_ref, subtitulo=f"{periodo[nome_p]} | {ident} | Departamentos da unidade"
            ))
    for n, pg in enumerate(paginas, 1):
        pg["num"] = f"{n:02d} / {len(paginas):02d}"
    return paginas


def gerar_html(rel, data_ref: date, cod: str, bandeira: str | None, lojas_novas: frozenset) -> str:
    return render.renderizar_html(rel, data_ref, paginas=montar_paginas(rel, data_ref, cod, bandeira, lojas_novas), tag=TAG)


def gerar_email(rel, data_ref: date, cod: str, lojas_novas: frozenset) -> str:
    return email_html.montar_email_unidade(rel, data_ref, cod, UNIDADES[cod], cod in lojas_novas)
