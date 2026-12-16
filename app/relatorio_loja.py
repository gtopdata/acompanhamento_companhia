"""Relatorio de uma ou mais unidades, para quem so pode ver a(s) propria(s) loja(s).

Uma loja: 4 paginas (resumo da loja + departamentos da loja em dia, mes e ano).
Varias lojas (gerente com mais de uma): 7 paginas com o SOMATORIO das lojas dele: resumo, e para dia, mes e ano
a tabela das suas unidades e a dos departamentos (somados). Nada de outras lojas, bandeiras ou grupo.
"""
from datetime import date

import pandas as pd

from app import email_html, metrics, render
from app.metrics import COL_UNIDADE, Periodo
from app.unidades import UNIDADES

TAG = "RELATÓRIO DA UNIDADE"
TAG_VARIAS = "RELATÓRIO DAS LOJAS"
# bandeira (chave de dim_unidade) -> arquivo da logo
LOGOS = {chave: arq for chave, _, arq in render.BANDEIRAS_RESUMO}
NOTA_LOJA_NOVA = "Loja nova (não operava desde janeiro de 2025): o comparativo com 2025 pode não ser equivalente."


def calcular(df_loja: pd.DataFrame, df_dpto: pd.DataFrame | None, data_ref: date, cods: tuple,
             lojas_novas: frozenset) -> dict[str, Periodo]:
    base = df_loja[df_loja[COL_UNIDADE].isin(cods)]
    dpto = df_dpto[df_dpto[COL_UNIDADE].isin(cods)] if df_dpto is not None else None
    return metrics.calcular_relatorio(base, data_ref, dpto, lojas_novas=lojas_novas)


def _lista(cods: tuple, limite: int = 300) -> str:
    """Todas as lojas, com nome (quebra em ate 2 linhas no subtitulo). Com muitas lojas, so os codigos."""
    texto = " · ".join(f"{c} - {UNIDADES[c]}" for c in cods)
    return texto if len(texto) <= limite else " · ".join(cods)


def montar_paginas(rel: dict[str, Periodo], data_ref: date, cods: tuple, bandeira_de: dict,
                   lojas_novas: frozenset) -> list[dict]:
    d = data_ref.strftime("%d/%m/%Y")
    periodo = {"dia": d, "mes": f"01/{data_ref:%m} a {d}", "ano": f"01/01 a {d}"}
    com_deptos = bool(rel["dia"].grupos)
    bandeiras = {bandeira_de.get(c) for c in cods}
    tele = False if bandeiras == {"REDE TOP"} else None  # Rede Top nao trabalha com Tele-Vendas
    logo = render._logo_uri(LOGOS[next(iter(bandeiras))]) if len(bandeiras) == 1 and next(iter(bandeiras)) in LOGOS else None

    if len(cods) == 1:
        cod = cods[0]
        ident = f"Unidade {cod} - {UNIDADES[cod]}"
        paginas = [render.pagina_resumo(
            rel, data_ref, com_departamentos=com_deptos, marca=f"{cod} - {UNIDADES[cod]}", logo=logo,
            subtitulo=ident,
            loja_unica=True, nota=NOTA_LOJA_NOVA if cod in lojas_novas else "", tele=tele,
        )]
        if com_deptos:
            for nome in ("dia", "mes", "ano"):
                paginas.append(render.pagina_departamentos(
                    rel[nome], data_ref, subtitulo=f"{periodo[nome]} | {ident} | Departamentos da unidade"))
    else:
        ident = f"{len(cods)} unidades"
        paginas = [render.pagina_resumo(
            rel, data_ref, com_departamentos=com_deptos, marca=ident, logo=logo,
            subtitulo=f"Somatório das lojas: {_lista(cods)}", tele=tele,
        )]
        for nome in ("dia", "mes", "ano"):
            paginas.append(render.pagina_unidades(
                rel[nome], data_ref, somente=set(cods), subtitulo=f"{periodo[nome]} | {ident}"))
            if com_deptos:
                paginas.append(render.pagina_departamentos(
                    rel[nome], data_ref, subtitulo=f"{periodo[nome]} | {ident} somadas | Departamentos"))
    for n, pg in enumerate(paginas, 1):
        pg["num"] = f"{n:02d} / {len(paginas):02d}"
    return paginas


def gerar_html(rel, data_ref: date, cods: tuple, bandeira_de: dict, lojas_novas: frozenset) -> str:
    return render.renderizar_html(
        rel, data_ref, paginas=montar_paginas(rel, data_ref, cods, bandeira_de, lojas_novas),
        tag=TAG if len(cods) == 1 else TAG_VARIAS,
    )


def gerar_email(rel, data_ref: date, cods: tuple, lojas_novas: frozenset) -> str:
    if len(cods) == 1:
        return email_html.montar_email_unidade(rel, data_ref, cods[0], UNIDADES[cods[0]], cods[0] in lojas_novas)
    return email_html.montar_email_lojas(rel, data_ref, [(c, UNIDADES[c]) for c in cods])
