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
