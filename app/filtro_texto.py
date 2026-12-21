"""Assuntos que NUNCA podem aparecer no texto da IA: os departamentos Servicos, Insumos e Almoxarifado.

Tres camadas: (1) os dados enviados a IA nao trazem esses departamentos (app/sinais.py); (2) o prompt proibe citar
(app/briefing.py); (3) esta funcao e a rede de seguranca: apaga do texto pronto qualquer frase que os cite.
"""
import re

# Codigos de departamento que a IA nao pode ver nem citar: 114 Servicos, 198 Insumos, 199 Almoxarifado
DEPTOS_NAO_CITAR = {"114", "198", "199"}

_PROIBIDO = re.compile(r"servi[çc]os?\b|insumos?\b|almoxarifado", re.IGNORECASE)
_FRASES = re.compile(r"(?<=[.!?])\s+")


def cita_proibido(texto) -> bool:
    return isinstance(texto, str) and bool(_PROIBIDO.search(texto))


def _frases_limpas(texto: str) -> str:
    return " ".join(f for f in _FRASES.split(texto) if not _PROIBIDO.search(f))


def _contem(valor) -> bool:
    if isinstance(valor, str):
        return cita_proibido(valor)
    if isinstance(valor, dict):
        return any(_contem(v) for v in valor.values())
    if isinstance(valor, list):
        return any(_contem(v) for v in valor)
    return False


def limpar_briefing(b: dict | None) -> dict | None:
    """Remove do briefing (resultado da IA) tudo o que cita Servicos, Insumos ou Almoxarifado.

    Campos de texto livre perdem so a frase; itens e descobertas inteiros que citem o assunto saem da lista."""
    if not b:
        return b
    for campo in ("resumo", "destaque_positivo"):
        if isinstance(b.get(campo), str):
            b[campo] = _frases_limpas(b[campo]) or None if campo == "destaque_positivo" else _frases_limpas(b[campo])
    for campo in ("itens", "descobertas"):
        if isinstance(b.get(campo), list):
            b[campo] = [x for x in b[campo] if not _contem(x)]
    ln = b.get("loja_nova")
    if isinstance(ln, dict):
        for campo in ("resumo", "monitorar"):
            if isinstance(ln.get(campo), str):
                ln[campo] = _frases_limpas(ln[campo])
        if isinstance(ln.get("observacoes"), list):
            ln["observacoes"] = [o for o in ln["observacoes"] if not cita_proibido(o)]
    return b
