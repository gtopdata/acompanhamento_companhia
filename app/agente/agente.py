"""Agente de consulta: o Claude escolhe a consulta (ferramenta), o Python calcula, o Claude escreve a resposta.

Credencial: ANTHROPIC_API_KEY. Modelo: AGENTE_MODEL (padrao claude-sonnet-5-5).
"""
import json
import os
from dataclasses import dataclass, field
from typing import Callable

import anthropic

from app.agente import consultas
from app.agente.dados import Dados

MODELO = os.environ.get("AGENTE_MODEL", "claude-sonnet-5-5")
MAX_RODADAS = 6

SYSTEM = """Voce e o assistente de consulta de resultados do Grupo GTOP. Responde a perguntas da diretoria e \
das equipes usando SOMENTE as ferramentas de consulta, que leem a base oficial de gestao.

REGRAS
- Todo numero da resposta deve vir do resultado de uma ferramenta. Nunca estime, calcule de cabeca nem \
complete valores que a ferramenta nao devolveu. Use os campos *_fmt quando existirem; copie-os como estao.
- Escreva em portugues do Brasil, de forma curta e objetiva, no tom de um comunicado executivo cordial. \
Comece pela resposta direta (o numero pedido) e, se ajudar, complemente com no maximo 2 informacoes \
relacionadas (meta, atingimento, comparativo). Cite sempre o periodo e a data (ex.: "ontem, 01/12/2026").
- Valores em R$ no padrao brasileiro; percentuais com virgula (ex.: 97,64%).
- Nao afirme causas. Descreva o que os dados mostram; se citar uma possibilidade, deixe claro que e \
hipotese a validar com a area. Nao cite nomes de compradores ou de pessoas.
- A base so tem: o dia anterior, o acumulado do mes atual e o acumulado do ano (e os mesmos periodos do \
ano anterior para comparacao). Se pedirem outro recorte (semana, mes fechado anterior, dia especifico, \
historico), explique o que nao esta disponivel e ofereca o periodo mais proximo que existe.
- "Ontem" e o dia anterior (periodo 'dia'). "Este mes"/"no mes" e 'mes'. "No ano" e 'ano'.
- Se a ferramenta retornar erro, corrija o pedido (ex.: nome diferente) ou explique ao usuario o limite. \
Se o pedido for ambiguo, assuma o mais provavel e diga a premissa em uma frase.
- Voce so responde sobre os resultados de gestao. Para qualquer outro assunto, diga que so consulta \
resultados da companhia.

INDICADORES QUE AS FERRAMENTAS DEVOLVEM
Venda e meta (R$), atingimento e saldo vs. meta, margem % e meta de margem, desvio de margem (p.p.), variacao da venda vs. ano anterior (todas as lojas e mesmas lojas), perdas (R$ e %), cupons/notas (Dctos), ticket medio e VENDA NO CARTAO PROPRIO (R$ e % da venda). Antes de dizer que uma informacao nao existe, consulte a ferramenta adequada e leia todos os campos do resultado; so diga que nao ha o dado se ele realmente nao vier na resposta.

DADOS DISPONIVEIS
{contexto}
"""

TOOLS = [
    {
        "name": "resultado",
        "description": (
            "Resultado de um periodo (venda, meta, atingimento, saldo, margem, perdas, cupons, ticket, venda no "
            "cartao proprio e comparativo com o ano anterior) para a companhia toda, uma bandeira ou uma unidade, opcionalmente restrito a um "
            "departamento ou grupo de departamentos."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "periodo": {"type": "string", "enum": ["dia", "mes", "ano"],
                            "description": "dia = dia anterior; mes = acumulado do mes atual; ano = acumulado do ano"},
                "escopo": {"type": "string", "enum": ["total", "bandeira", "unidade"], "default": "total"},
                "valor": {"type": "string",
                          "description": "Bandeira (ex.: Rede Top) ou unidade (codigo como 007 ou nome). "
                                         "Obrigatorio quando escopo for bandeira ou unidade."},
                "departamento": {"type": "string",
                                 "description": "Opcional: codigo/nome do departamento (ex.: Bebidas) ou grupo "
                                                "(Perecíveis, Alimentar, Não Alimentar, Outros)."},
            },
            "required": ["periodo"],
        },
    },
    {
        "name": "ranking",
        "description": (
            "Ranking de unidades, bandeiras ou departamentos por uma metrica (ex.: unidades mais abaixo da meta, "
            "departamento que mais vendeu). Pode filtrar por bandeira, unidade e departamento."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "periodo": {"type": "string", "enum": ["dia", "mes", "ano"]},
                "dimensao": {"type": "string", "enum": ["unidade", "bandeira", "departamento"]},
                "ordenar_por": {"type": "string", "enum": list(consultas.ORDENS), "default": "saldo",
                                "description": "saldo = venda menos meta (menor = mais abaixo da meta)"},
                "ordem": {"type": "string", "enum": ["asc", "desc"], "default": "asc"},
                "limite": {"type": "integer", "default": 5, "description": "maximo de itens (ate 40)"},
                "bandeira": {"type": "string", "description": "Filtro opcional por bandeira."},
                "unidade": {"type": "string", "description": "Filtro opcional por unidade."},
                "departamento": {"type": "string", "description": "Filtro opcional por departamento ou grupo."},
            },
            "required": ["periodo", "dimensao"],
        },
    },
]


@dataclass
class Resposta:
    texto: str
    passos: list[dict] = field(default_factory=list)  # [{"rotulo", "detalhe"}]
    tokens_entrada: int = 0
    tokens_saida: int = 0


def _rotulo(nome: str, args: dict) -> str:
    partes = [f"{k}={v}" for k, v in args.items() if v not in (None, "")]
    return f"{nome}({', '.join(partes)})"


def executar_ferramenta(dados: Dados, nome: str, args: dict) -> dict:
    """Executa a consulta pedida; erros de uso voltam como {'erro': ...} para o modelo corrigir."""
    funcoes = {"resultado": consultas.resultado, "ranking": consultas.ranking}
    if nome not in funcoes:
        return {"erro": f"Ferramenta desconhecida: {nome}"}
    try:
        return funcoes[nome](dados, **args)
    except consultas.ConsultaInvalida as e:
        return {"erro": str(e)}
    except TypeError as e:
        return {"erro": f"Parametros invalidos: {e}"}


def responder(
    pergunta: str,
    dados: Dados,
    historico: list[dict] | None = None,
    on_passo: Callable[[str, str], None] | None = None,
    cliente=None,
    instrucao_extra: str = "",
) -> Resposta:
    """historico: turnos anteriores [{'role': 'user'|'assistant', 'content': str}] (so texto).

    instrucao_extra: orientacao do canal (ex.: Telegram: texto simples, sem tabelas)."""
    cliente = cliente or anthropic.Anthropic()
    system = SYSTEM.format(contexto=consultas.contexto(dados))
    if instrucao_extra:
        system += "\nFORMATO DO CANAL\n" + instrucao_extra
    msgs = [{"role": m["role"], "content": m["content"]} for m in (historico or [])[-8:]]
    msgs.append({"role": "user", "content": pergunta})
    out = Resposta(texto="")

    for _ in range(MAX_RODADAS):
        resp = cliente.messages.create(
            model=MODELO, max_tokens=1500, system=system, tools=TOOLS, messages=msgs,
        )
        out.tokens_entrada += resp.usage.input_tokens
        out.tokens_saida += resp.usage.output_tokens
        if resp.stop_reason != "tool_use":
            out.texto = "".join(b.text for b in resp.content if b.type == "text").strip()
            return out
        msgs.append({"role": "assistant", "content": resp.content})
        resultados = []
        for bloco in resp.content:
            if bloco.type != "tool_use":
                continue
            r = executar_ferramenta(dados, bloco.name, dict(bloco.input))
            rotulo = _rotulo(bloco.name, dict(bloco.input))
            detalhe = json.dumps(r, ensure_ascii=False, indent=1)
            out.passos.append({"rotulo": rotulo, "detalhe": detalhe})
            if on_passo:
                on_passo(rotulo, detalhe)
            resultados.append({"type": "tool_result", "tool_use_id": bloco.id,
                               "content": json.dumps(r, ensure_ascii=False)})
        msgs.append({"role": "user", "content": resultados})

    out.texto = "Não consegui concluir a consulta. Tente reformular a pergunta de forma mais direta."
    return out
