'''unidades exibidas no relatorio (ordem fixa por codigo)

Unidades fora deste dicionario (ex.: pre-venda) nao entram no relatorio.
'''

UNIDADES = {
    "005": "Cd Atac/Adm",
    "007": "Bela Vista",
    "008": "Gtopinho",
    "009": "General Osorio",
    "010": "Gravatá",
    "011": "São Domingos",
    "012": "Piçarras",
    "013": "Penha",
    "014": "São Francisco Do Sul",
    "015": "Camboriú",
    "016": "Barra Velha",
    "017": "Rodeio",
    "018": "Camboriu Rio Pequeno",
    "019": "Fortaleza",
    "020": "Escola Agricola",
    "021": "Belchior Central",
    "022": "Porto Belo",
    "101": "Itoupava Central",
    "102": "Marg.Esq.Bnu",
    "103": "Tribess",
    "104": "Velha Central",
    "201": "Ibirama",
    "202": "Presidente Getúlio",
    "301": "Lontras",
    "401": "Rio Dos Cedros",
    "402": "Tapajos",
    "403": "Pomerode",
    "405": "Br 470",
    "406": "Coloninha",
    "407": "Gaspar Centro",
    "410": "Santa Terezinha",
    "411": "Marg.Esq.Gaspar",
}

# Nao sao lojas: 001-006 (centros de distribuicao) e 008. Nunca sao avaliadas como "loja nova".
NAO_LOJAS = {"001", "002", "003", "004", "005", "006", "008"}


# ------------------------------------------------------------------ bandeiras
ORDEM_BANDEIRAS = ["REDE TOP", "PRECEIRO", "GTOP DISTRIBUIÇÃO"]


def _nome_bandeira(valor) -> str:
    v = str(valor).strip().upper()
    if v.startswith("GTOP"):
        return "GTOP DISTRIBUIÇÃO"
    return v


def bandeiras_por_unidade(arquivo) -> dict[str, str]:
    """codigo da unidade -> bandeira (coluna 'Bandeira' da dim_unidade).

    A dimensao repete a unidade em varias linhas (historico); vale a bandeira mais frequente.
    Sem a dimensao, retorna vazio e o relatorio sai sem subtotais por bandeira.
    """
    import pandas as pd

    try:
        dim = pd.read_parquet(arquivo)
    except (OSError, ValueError):
        return {}
    col_cod = next((c for c in dim.columns if c.startswith("C") and c.endswith("d. Unidade") and "Empresa" not in c), None)
    if col_cod is None or "Bandeira" not in dim.columns:
        return {}
    dim = dim[dim[col_cod].isin(UNIDADES) & dim["Bandeira"].notna()]
    dim = dim.assign(_b=dim["Bandeira"].map(_nome_bandeira))
    return {cod: g["_b"].mode().iloc[0] for cod, g in dim.groupby(col_cod)}


# Data de inauguracao das lojas novas acompanhadas de perto no briefing (nao vem das bases).
# Acrescente aqui a proxima loja que abrir; ela passa a ter o bloco "Loja nova" no e-mail.
from datetime import date as _date  # noqa: E402

INAUGURACOES = {
    "022": _date(2026, 12, 3),  # Porto Belo (Rede Top)
}
