from pathlib import Path


def sub(path, a, b):
    p = Path(path)
    t = p.read_text(encoding="utf-8")
    assert a in t, (path, a[:80])
    p.write_text(t.replace(a, b, 1), encoding="utf-8")


# ---------------------------------------------------------------- unidades
u = "app/unidades.py"
t = Path(u).read_text(encoding="utf-8")
t += '''

# Data de inauguracao das lojas novas acompanhadas de perto no briefing (nao vem das bases).
# Acrescente aqui a proxima loja que abrir; ela passa a ter o bloco "Loja nova" no e-mail.
from datetime import date as _date  # noqa: E402

INAUGURACOES = {
    "022": _date(2026, 12, 3),  # Porto Belo (Rede Top)
}
'''
Path(u).write_text(t, encoding="utf-8")

# ---------------------------------------------------------------- metrics: cupons do ano anterior
m = "app/metrics.py"
sub(m, "    cartao: float = 0.0  # venda no cartao proprio (R$)\n",
    "    cartao: float = 0.0  # venda no cartao proprio (R$)\n    cupons_ano_anterior: float | None = None\n")
sub(m, "    @property\n    def cartao_pct(self):",
    '''    @property
    def vs_cupons(self):
        """variacao do fluxo (cupons) vs. ano anterior"""
        r = _div(self.cupons, self.cupons_ano_anterior)
        return None if r is None else r - 1

    @property
    def vs_ticket(self):
        """variacao do ticket medio vs. ano anterior"""
        ant = _div(self.venda_ano_anterior, self.cupons_ano_anterior)
        atual = self.ticket
        r = _div(atual, ant)
        return None if r is None else r - 1

    @property
    def cartao_pct(self):''')
sub(m, "    margem_ant = linhas_ant[\"Margem\"].sum() if len(linhas_ant) else None\n    col_cartao = _col_cartao(linhas)\n",
    "    margem_ant = linhas_ant[\"Margem\"].sum() if len(linhas_ant) else None\n    col_cartao = _col_cartao(linhas)\n"
    "    cup_ant = linhas_ant[\"Qtde. Dcto\"].sum() if len(linhas_ant) and \"Qtde. Dcto\" in linhas_ant else None\n")
sub(m, "        margem_ano_anterior=None if margem_ant is None else float(margem_ant),\n    )",
    "        margem_ano_anterior=None if margem_ant is None else float(margem_ant),\n"
    "        cupons_ano_anterior=float(cup_ant) if cup_ant else None,\n    )")
sub(m, "    margens_ant = [i.margem_ano_anterior for i in itens if i.margem_ano_anterior is not None]\n",
    "    margens_ant = [i.margem_ano_anterior for i in itens if i.margem_ano_anterior is not None]\n"
    "    cupons_ant = [i.cupons_ano_anterior for i in itens if i.cupons_ano_anterior is not None]\n")
sub(m, "        margem_ano_anterior=sum(margens_ant) if margens_ant else None,\n    )",
    "        margem_ano_anterior=sum(margens_ant) if margens_ant else None,\n"
    "        cupons_ano_anterior=sum(cupons_ant) if cupons_ant else None,\n    )")
print("ok")
