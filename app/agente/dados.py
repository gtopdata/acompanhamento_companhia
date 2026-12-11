"""Dados do agente de consulta: carrega as bases e resolve nomes (bandeira, unidade, departamento)."""
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from app import config, extract, metrics
from app.compradores import NOMES_DEPTO
from app.departamentos import GRUPOS
from app.unidades import UNIDADES, bandeiras_por_unidade

ARQ_LOJA = "fato_gestao_diaria_loja.parquet"
ARQ_DPTO = "fato_gestao_diaria_loja_dpto.parquet"
ARQ_DIM = "dim_unidade.parquet"


def norm(s) -> str:
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().strip()


def caminho(nome: str, pasta: Path | None = None) -> Path:
    """Caminho de uma base: dim_* vem da pasta de dimensoes; as demais, da pasta de fatos."""
    return (pasta or (config.DIM_DIR if nome.startswith("dim_") else config.FATO_DIR)) / nome


def data_referencia_padrao(pasta: Path | None = None) -> date:
    """Dia anterior ao da geracao das bases (as bases trazem o 'dia anterior' como FlagDia=1)."""
    arq = (pasta or config.FATO_DIR) / ARQ_LOJA
    if arq.exists():
        return datetime.fromtimestamp(arq.stat().st_mtime).date() - timedelta(days=1)
    return date.today() - timedelta(days=1)


@dataclass
class Restricao:
    """Limita o que o usuario enxerga (aplicado no codigo, nao pelo modelo)."""

    rotulo: str = "Diretoria (acesso total)"
    departamentos: list[str] | None = None
    unidades: list[str] | None = None


@dataclass
class Dados:
    data_ref: date
    loja: pd.DataFrame
    dpto: pd.DataFrame
    bandeira_de: dict[str, str]
    lojas_novas: frozenset = frozenset()
    restricao: Restricao = field(default_factory=Restricao)

    # ------------------------------------------------------------ listas
    @property
    def bandeiras(self) -> list[str]:
        return sorted(set(self.bandeira_de.values()))

    def unidades_da_bandeira(self, bandeira: str) -> list[str]:
        return [u for u in UNIDADES if self.bandeira_de.get(u) == bandeira]

    # ------------------------------------------------------------ resolucao de nomes
    def resolver_bandeira(self, valor: str) -> str | None:
        v = norm(valor)
        for b in self.bandeiras:
            if v == norm(b) or v in norm(b) or norm(b) in v:
                return b
        return None

    def resolver_unidade(self, valor: str) -> str | None:
        v = str(valor).strip()
        if v.zfill(3) in UNIDADES:
            return v.zfill(3)
        n = norm(v)
        for c, nome in UNIDADES.items():
            if n == norm(nome):
                return c
        achados = [c for c, nome in UNIDADES.items() if n in norm(nome)]
        return achados[0] if len(achados) == 1 else None

    def resolver_departamentos(self, valor: str) -> list[str] | None:
        """codigo, nome de departamento ou nome de grupo (Perecíveis, Alimentar...) -> lista de codigos"""
        v = str(valor).strip()
        if v.zfill(3) in NOMES_DEPTO:
            return [v.zfill(3)]
        n = norm(v)
        for id_, nome in NOMES_DEPTO.items():
            if n == norm(nome):
                return [id_]
        for nome_grupo, itens in GRUPOS:
            if n == norm(nome_grupo):
                return [i for i, _ in itens]
        achados = [i for i, nome in NOMES_DEPTO.items() if n in norm(nome)]
        return achados if achados else None


def carregar(data_ref: date | None = None, pasta: Path | None = None) -> Dados:
    ref = data_ref or data_referencia_padrao(pasta)
    loja = extract.load_data(caminho(ARQ_LOJA, pasta))
    dpto = extract.load_data(caminho(ARQ_DPTO, pasta))
    return Dados(
        data_ref=ref,
        loja=loja,
        dpto=dpto,
        bandeira_de=bandeiras_por_unidade(caminho(ARQ_DIM, pasta)),
        lojas_novas=metrics.identificar_lojas_novas(loja, ref.year),
    )
