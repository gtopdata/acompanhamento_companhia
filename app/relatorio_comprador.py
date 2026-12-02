"""Modelo 'comprador': 4 paginas (resumo + dia/mes/ano por unidade) filtradas por departamento."""
from datetime import date

import pandas as pd

from app import email_html, metrics, render
from app.compradores import Comprador, filtrar_base
from app.metrics import Periodo

TAG = "RELATÓRIO DO COMPRADOR"


def calcular(df_loja: pd.DataFrame, df_dpto: pd.DataFrame, data_ref: date, comprador: Comprador) -> dict[str, Periodo]:
    base = filtrar_base(df_dpto, comprador.departamentos)
    # loja nova segue a base completa (a base filtrada nao tem 'Primeiro Mes Venda')
    novas = metrics.identificar_lojas_novas(df_loja, data_ref.year)
    return metrics.calcular_relatorio(base, data_ref, None, lojas_novas=novas)


def montar_paginas(rel: dict[str, Periodo], data_ref: date, comprador: Comprador) -> list[dict]:
    ident = f"Comprador: {comprador.nome} | Departamento(s): {comprador.nomes_departamentos}"
    d = data_ref.strftime("%d/%m/%Y")
    paginas = [render.pagina_resumo(rel, data_ref, com_departamentos=False, com_cupons=False, subtitulo=ident)]
    periodo = {"dia": d, "mes": f"01/{data_ref:%m} a {d}", "ano": f"01/01 a {d}"}
    for nome in ("dia", "mes", "ano"):
        paginas.append(
            render.pagina_unidades(rel[nome], data_ref, com_cupons=False, subtitulo=f"{periodo[nome]} | {ident}")
        )
    for n, pg in enumerate(paginas, 1):
        pg["num"] = f"{n:02d} / {len(paginas):02d}"
    return paginas


def gerar_html(rel, data_ref: date, comprador: Comprador) -> str:
    return render.renderizar_html(rel, data_ref, paginas=montar_paginas(rel, data_ref, comprador), tag=TAG)


def gerar_email(rel, data_ref: date, comprador: Comprador) -> str:
    return email_html.montar_email_comprador(rel, data_ref, comprador)
