'''grupos e departamentos exibidos no relatorio (ordem fixa)

Cada departamento: (%IdDepartamento, nome de exibicao).
O agrupamento segue o layout do relatorio; departamentos que aparecerem
na base e nao estiverem aqui sao ignorados.
'''

GRUPOS = [
    ("PERECÍVEIS", [
        ("109", "Açougue"),
        ("106", "Congelados"),
        ("113", "Floricultura"),
        ("110", "FLV"),
        ("126", "Frios e Laticínios"),
        ("111", "Padaria"),
    ]),
    ("ALIMENTAR", [
        ("101", "Bebidas"),
        ("107", "Leite Longa Vida"),
        ("125", "Mercearia Básica"),
        ("104", "Mercearia Doce"),
        ("105", "Mercearia Salgada"),
        ("116", "Saudáveis"),
    ]),
    ("NÃO ALIMENTAR", [
        ("108", "Bazar"),
        ("117", "Eletro"),
        ("103", "Limpeza"),
        ("102", "Perfumaria"),
        ("112", "Petshop"),
        ("115", "Tabacaria"),
    ]),
    ("OUTROS", [
        ("199", "Almoxarifado"),
        ("198", "Insumos"),
        ("118", "Padaria Infinito Sabor"),
        ("114", "Serviços"),
    ]),
]
