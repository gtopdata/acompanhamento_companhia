"""Relatorio por departamento (antes 'do comprador'): cadastro de envio e filtro da base.

O relatorio e identificado apenas pelo departamento; nomes de pessoas nao aparecem em nenhum relatorio
ou e-mail. Varios e-mails podem receber o mesmo departamento.

Cadastro (data/input/departamentos.json):
    {"departamentos": [{"departamento": "101", "emails": ["a@empresa.com", "b@empresa.com"]}]}
"departamento" aceita o codigo ou o nome. O formato antigo (compradores.json com "nome"/"departamentos") ainda
e lido: os nomes sao ignorados e os e-mails sao agrupados por departamento.
"""
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.departamentos import GRUPOS
from app.metrics import COL_UNIDADE

COL_DEPTO = "%IdDepartamento"
NOMES_DEPTO = {id_: nome for _, itens in GRUPOS for id_, nome in itens}
COLUNAS_VALOR = ["Perda", "Venda", "Margem", "Meta Venda", "Meta Margem"]


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().strip()


@dataclass
class Comprador:
    """Um relatorio de departamento (nome da classe mantido por compatibilidade)."""

    depto_id: str
    emails: list[str] = field(default_factory=list)

    @property
    def nome(self) -> str:
        return NOMES_DEPTO.get(self.depto_id, self.depto_id)

    @property
    def nomes_departamentos(self) -> str:
        return self.nome

    @property
    def departamentos(self) -> list[str]:
        return [self.depto_id]

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", _norm(self.nome)).strip("_") or self.depto_id


def _id_do_departamento(valor) -> str | None:
    v = str(valor).strip()
    if v.zfill(3) in NOMES_DEPTO:
        return v.zfill(3)
    for id_, nome in NOMES_DEPTO.items():
        if _norm(nome) == _norm(v):
            return id_
    return None


def carregar_compradores(arquivo: Path) -> list[Comprador]:
    if not arquivo.exists():
        raise FileNotFoundError(f"Cadastro de departamentos nao encontrado: {arquivo}")
    bruto = json.loads(arquivo.read_text(encoding="utf-8-sig"))
    if isinstance(bruto, dict):
        itens = bruto.get("departamentos") or bruto.get("compradores") or []
    else:
        itens = bruto
    por_depto: dict[str, list[str]] = {}
    for x in itens:
        emails = x.get("emails") or x.get("email") or []
        emails = [emails] if isinstance(emails, str) else list(emails)
        if "departamento" in x:
            deptos = [x["departamento"]]
        else:  # formato antigo: um item por pessoa, com varios departamentos
            deptos = x.get("departamentos", [])
        for d in deptos:
            id_ = _id_do_departamento(d)
            if id_ is None:
                print(f"Departamento desconhecido ignorado: {d}")
                continue
            lista = por_depto.setdefault(id_, [])
            lista += [e for e in emails if e not in lista]
    return [Comprador(i, e) for i, e in por_depto.items()]


def filtrar_base(df_dpto: pd.DataFrame, departamentos: list[str]) -> pd.DataFrame:
    """Base de departamento -> mesmo formato da base por loja, so com os departamentos do relatorio."""
    sel = df_dpto[df_dpto[COL_DEPTO].isin(departamentos)]
    chaves = [c for c in ["Ano", "FlagMes", "FlagDia", "FlagDiaRealizado", COL_UNIDADE] if c in sel.columns]
    valores = [c for c in COLUNAS_VALOR if c in sel.columns]
    return sel.groupby(chaves, dropna=False, as_index=False)[valores].sum()
