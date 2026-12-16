"""Quem recebe cada relatorio: tabela dim_email_relatorio.parquet (pasta das dimensoes).

Colunas: EMAIL, RELATORIO, TIPO_FILTRO, FILTRO.
  RELATORIO
    ACOMPANHAMENTO VENDA     -> relatorio da diretoria (gestao_AAAAMMDD.pdf) ou da loja
    ACOMPANHAMENTO COMPRADOR -> relatorio por departamento
    ACOMPANHAMENTO MARGEM    -> outro projeto: ignorado aqui
  FILTRO: "F" + codigo (ex.: F007). O "F" e removido; so "F" (sem codigo) = tudo.
  TIPO_FILTRO: UNIDADE (VENDA) ou DEPARTAMENTO (COMPRADOR) diz o que o codigo significa.

Regras:
  VENDA  + "F"        -> relatorio completo (rede toda)
  VENDA  + "F007"     -> so a loja 007 (PDF proprio, sem dados de outras lojas)
  VENDA  + varias lojas para a mesma pessoa -> UM relatorio com o somatorio das lojas dela
  COMPRADOR + "F101"  -> departamento 101 (rede toda)
  COMPRADOR + "F"     -> todos os departamentos
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app import config
from app.compradores import NOMES_DEPTO
from app.unidades import UNIDADES

ARQUIVO = "dim_email_relatorio.parquet"
REL_VENDA = "ACOMPANHAMENTO VENDA"
REL_COMPRADOR = "ACOMPANHAMENTO COMPRADOR"


@dataclass
class Destinatarios:
    rede_toda: list[str] = field(default_factory=list)  # VENDA sem codigo
    por_unidade: dict[str, list[str]] = field(default_factory=dict)  # VENDA com codigo de unidade
    # (lojas da pessoa, em ordem) -> e-mails com exatamente esse conjunto: 1 relatorio por conjunto
    grupos_de_lojas: dict[tuple, list[str]] = field(default_factory=dict)
    por_departamento: dict[str, list[str]] = field(default_factory=dict)  # COMPRADOR com codigo
    todos_departamentos: list[str] = field(default_factory=list)  # COMPRADOR sem codigo
    avisos: list[str] = field(default_factory=list)

    def emails_do_departamento(self, depto: str) -> list[str]:
        return _unicos(self.por_departamento.get(depto, []) + self.todos_departamentos)


def _unicos(itens: list[str]) -> list[str]:
    return list(dict.fromkeys(itens))


def _codigo(filtro) -> str:
    """'F007' -> '007'; 'F' ou vazio -> ''. Aceita minusculas e espacos."""
    return re.sub(r"^F", "", str(filtro).strip().upper()).strip()


def _lista_env(var: str) -> list[str]:
    """E-mails (minusculos, sem repetir) de uma variavel de ambiente separada por virgula."""
    import os

    bruto = [e.strip().lower() for e in os.environ.get(var, "").split(",")]
    return _unicos([e for e in bruto if "@" in e])


def extras_rede_toda(var: str = "EMAILS_REDE_TODA_EXTRA") -> list[str]:
    """E-mails fixos (variavel de ambiente, separados por virgula) que recebem so o relatorio da rede toda,
    alem dos da tabela. Nao recebem departamento nem loja. Os de EMAILS_IGNORAR nao entram."""
    ignorar = set(_lista_env("EMAILS_IGNORAR"))
    return [e for e in _lista_env(var) if e not in ignorar]


def caminho_padrao() -> Path:
    return config.DIM_DIR / ARQUIVO


def carregar(arquivo: Path | None = None) -> Destinatarios | None:
    """None quando o arquivo nao existe (o chamador usa os cadastros antigos)."""
    arq = arquivo or caminho_padrao()
    if not arq.exists():
        return None
    df = pd.read_parquet(arq)
    falta = {"EMAIL", "FILTRO", "TIPO_FILTRO", "RELATORIO"} - set(df.columns)
    if falta:
        raise SystemExit(f"{arq.name}: colunas ausentes: {', '.join(sorted(falta))}")

    d = Destinatarios()
    pessoas: dict[str, list[str]] = {}  # e-mail -> lojas
    vistos_avisos = set()
    ignorar = set(_lista_env("EMAILS_IGNORAR"))
    so_rede_toda = set(_lista_env("EMAILS_REDE_TODA_EXTRA"))

    def avisar(msg: str) -> None:
        if msg not in vistos_avisos:
            vistos_avisos.add(msg)
            d.avisos.append(msg)

    for _, r in df.iterrows():
        rel = str(r["RELATORIO"]).strip().upper()
        if rel not in (REL_VENDA, REL_COMPRADOR):
            continue  # MARGEM e outros: nao fazem parte deste projeto
        email = str(r["EMAIL"]).strip().lower()
        if "@" not in email:
            avisar(f"E-mail inválido ignorado: {email!r}")
            continue
        tipo = str(r["TIPO_FILTRO"]).strip().upper()
        cod = _codigo(r["FILTRO"])
        if email in ignorar:
            continue  # EMAILS_IGNORAR: nao recebe nada pela tabela (ex.: so copia oculta)
        if email in so_rede_toda and not (rel == REL_VENDA and not cod):
            continue  # EMAILS_REDE_TODA_EXTRA: da tabela, so vale a linha de VENDA sem codigo

        if rel == REL_VENDA:
            if not cod:
                d.rede_toda.append(email)
            elif tipo != "UNIDADE":
                avisar(f"{email}: VENDA com TIPO_FILTRO={tipo}; esperado UNIDADE (ignorado)")
            elif cod not in UNIDADES:
                avisar(f"{email}: unidade {cod} não existe no cadastro (ignorado)")
            else:
                d.por_unidade.setdefault(cod, []).append(email)
                pessoas.setdefault(email, []).append(cod)
        else:
            if not cod:
                d.todos_departamentos.append(email)
            elif tipo != "DEPARTAMENTO":
                avisar(f"{email}: COMPRADOR com TIPO_FILTRO={tipo}; esperado DEPARTAMENTO (ignorado)")
            elif cod not in NOMES_DEPTO:
                avisar(f"{email}: departamento {cod} não existe no cadastro (ignorado)")
            else:
                d.por_departamento.setdefault(cod, []).append(email)

    d.rede_toda = _unicos(d.rede_toda)
    d.todos_departamentos = _unicos(d.todos_departamentos)
    d.por_unidade = {k: _unicos(v) for k, v in sorted(d.por_unidade.items())}
    d.por_departamento = {k: _unicos(v) for k, v in sorted(d.por_departamento.items())}
    for email, lojas in pessoas.items():
        d.grupos_de_lojas.setdefault(tuple(sorted(set(lojas))), []).append(email)
    d.grupos_de_lojas = dict(sorted(d.grupos_de_lojas.items()))
    return d
