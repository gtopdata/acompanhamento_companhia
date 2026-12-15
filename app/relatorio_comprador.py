"""Modelo por departamento (ex-comprador): 6 paginas filtradas por departamento.

Resumos (GTOP, Rede Top, Preceiro) + tabelas por unidade em dia, mes e ano."""
from datetime import date

import pandas as pd

from app import email_html, metrics, render
from app.compradores import Comprador, filtrar_base
from app.metrics import Periodo

TAG = "RELATÓRIO POR DEPARTAMENTO"


def calcular(df_loja: pd.DataFrame, df_dpto: pd.DataFrame, data_ref: date, comprador: Comprador) -> dict[str, Periodo]:
    base = filtrar_base(df_dpto, comprador.departamentos)
    # loja nova segue a base completa (a base filtrada nao tem 'Primeiro Mes Venda')
    novas = metrics.identificar_lojas_novas(df_loja, data_ref.year)
    return metrics.calcular_relatorio(base, data_ref, None, lojas_novas=novas)


def calcular_bandeiras(df_loja: pd.DataFrame, df_dpto: pd.DataFrame, data_ref: date, comprador: Comprador,
                       bandeira_de: dict[str, str]) -> dict[str, dict[str, Periodo]]:
    """Resultado do departamento por bandeira (Rede Top, Preceiro), para as paginas 2 e 3."""
    base = filtrar_base(df_dpto, comprador.departamentos)
    novas = metrics.identificar_lojas_novas(df_loja, data_ref.year)
    saida = {}
    for chave, _, _ in render.BANDEIRAS_RESUMO:
        unidades_b = [u for u, b in bandeira_de.items() if b == chave]
        if unidades_b:
            saida[chave] = metrics.calcular_relatorio(
                base[base[metrics.COL_UNIDADE].isin(unidades_b)], data_ref, None, lojas_novas=novas
            )
    return saida


def montar_paginas(rel: dict[str, Periodo], data_ref: date, comprador: Comprador,
                   rel_bandeiras: dict | None = None) -> list[dict]:
    ident = f"Departamento: {comprador.nome}"
    d = data_ref.strftime("%d/%m/%Y")
    paginas = [render.pagina_resumo(rel, data_ref, com_departamentos=False, com_cupons=False, subtitulo=ident)]
    for chave, nome, arq_logo in render.BANDEIRAS_RESUMO:
        if rel_bandeiras and chave in rel_bandeiras:
            paginas.append(render.pagina_resumo(
                rel_bandeiras[chave], data_ref, com_departamentos=False, com_cupons=False, marca=nome,
                logo=render._logo_uri(arq_logo), subtitulo=f"Bandeira {nome} | {ident}",
            ))
    periodo = {"dia": d, "mes": f"01/{data_ref:%m} a {d}", "ano": f"01/01 a {d}"}
    for nome in ("dia", "mes", "ano"):
        paginas.append(
            render.pagina_unidades(rel[nome], data_ref, com_cupons=False, subtitulo=f"{periodo[nome]} | {ident}")
        )
    for n, pg in enumerate(paginas, 1):
        pg["num"] = f"{n:02d} / {len(paginas):02d}"
    return paginas


def gerar_html(rel, data_ref: date, comprador: Comprador, rel_bandeiras: dict | None = None) -> str:
    return render.renderizar_html(rel, data_ref, paginas=montar_paginas(rel, data_ref, comprador, rel_bandeiras), tag=TAG)


def gerar_email(rel, data_ref: date, comprador: Comprador) -> str:
    return email_html.montar_email_comprador(rel, data_ref, comprador)
