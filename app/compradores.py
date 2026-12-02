"""Relatorio do comprador: cadastro (compradores.json) e filtro da base por departamento.

Formato do arquivo (data/input/compradores.json):
    {"compradores": [{"nome": "...", "email": "a@b.com", "departamentos": ["101", "107"]}]}
Tambem aceita uma lista direta na raiz. "email" pode ser uma lista. Um comprador pode ter varios departamentos.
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


@dataclass
class Comprador:
    nome: str
    emails: list[str] = field(default_factory=list)
    departamentos: list[str] = field(default_factory=list)

    @property
    def slug(self) -> str:
        s = unicodedata.normalize("NFKD", self.nome).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "comprador"

    @property
    def nomes_departamentos(self) -> str:
        return ", ".join(NOMES_DEPTO.get(d, d) for d in self.departamentos)


def carregar_compradores(arquivo: Path) -> list[Comprador]:
    if not arquivo.exists():
        raise FileNotFoundError(f"Cadastro de compradores nao encontrado: {arquivo}")
    bruto = json.loads(arquivo.read_text(encoding="utf-8-sig"))
    itens = bruto["compradores"] if isinstance(bruto, dict) else bruto
    saida = []
    for x in itens:
        email = x.get("email") or x.get("emails") or []
        deptos = [str(d).zfill(3) for d in x.get("departamentos", [])]
        if not x.get("nome") or not deptos:
            print(f"Comprador ignorado (sem nome ou departamentos): {x}")
            continue
        saida.append(Comprador(x["nome"], [email] if isinstance(email, str) else list(email), deptos))
    return saida


def filtrar_base(df_dpto: pd.DataFrame, departamentos: list[str]) -> pd.DataFrame:
    """Base de departamento -> mesmo formato da base por loja, so com os departamentos do comprador."""
    sel = df_dpto[df_dpto[COL_DEPTO].isin(departamentos)]
    chaves = [c for c in ["Ano", "FlagMes", "FlagDia", "FlagDiaRealizado", COL_UNIDADE] if c in sel.columns]
    valores = [c for c in COLUNAS_VALOR if c in sel.columns]
    return sel.groupby(chaves, dropna=False, as_index=False)[valores].sum()
