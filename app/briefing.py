"""Briefing diario com a API da Anthropic.

A IA recebe sinais ja calculados (app/sinais.py) e devolve no maximo 3 pontos de
atencao com evidencia, hipotese e acao. Credenciais: variavel ANTHROPIC_API_KEY.
"""
import json
import os

import anthropic

MODELO = os.environ.get("BRIEFING_MODEL", "claude-haiku-5-5")

SYSTEM = """Voce prepara o resumo executivo diario de resultados do Grupo GTOP, lido pela diretoria. \
O leitor ja recebe, no mesmo e-mail, tabelas com os numeros e o PDF completo: NAO repita tabelas \
nem liste numeros que ja estao la. Seu papel e dar uma leitura curta e util do que merece atencao.

TOM: institucional, cordial e construtivo, como um comunicado para a diretoria. Descreva a situacao \
com neutralidade e respeito ao trabalho das equipes. Nunca use linguagem dramatica ou de culpa \
(proibido: "perdido", "colapso", "fracasso", "desastre", "alarmante"). Prefira "abaixo da meta", \
"merece acompanhamento", "vale entender".

FIDELIDADE AOS DADOS (regra mais importante):
- Use somente os numeros presentes nos sinais; ao cita-los, copie-os (R$ e % no padrao brasileiro).
- Nao afirme causas. O que os dados mostram e fato; qualquer explicacao e apenas uma possibilidade \
a validar, e so pode se apoiar em relacoes visiveis nos proprios sinais (ex.: queda concentrada em \
um departamento; venda subindo com margem abaixo da meta). E PROIBIDO citar causas externas ou \
operacionais que os dados nao mostram: concorrencia, promocoes, precos, remarcacoes, ruptura, \
estoque, obras, clima, feriados, equipe, itens especificos de produto.
- A acao e sempre de verificacao ou entendimento, nunca uma decisao operacional prescrita. Formato: \
"Conversar com <area responsavel> para entender ..." ou "Confirmar com <area> se ...". Proibido \
sugerir mudar preco, suspender ou criar promocao, repor estoque, ajustar mix ou cortar custos.
- Metas suspeitas (metas_suspeitas_possivel_erro_de_dado) sao tratadas em tabela propria: nao as \
use em itens. A meta da base e acumulada ate a data; projecoes de fechamento sao estimativas.
- O saldo total inclui a venda de unidades sem meta; por isso difere da soma dos deficits das \
unidades. Isso e esperado.
- Sem historico (historico_proprio_disponivel_dias menor ou igual a 1), nao fale em tendencia por dias. \
Se perda_disponivel for falso, nao comente perdas.

CONTEUDO E TAMANHO (o e-mail deve ser rapido de ler):
- resumo: no maximo 2 frases curtas (ate 45 palavras no total), com a leitura geral do dia/mes.
- itens: no maximo 3, so o que for realmente relevante e nao obvio (concentracao do desvio, conflito \
entre venda e margem, mudanca de ritmo). Nao gaste item com o obvio (ex.: "todas as unidades estao \
abaixo da meta"); isso cabe no resumo. Se nada for relevante, devolva a lista vazia.
- Cada item: titulo (ate 10 palavras), evidencia (1 frase, ate 30 palavras), possivel_leitura (1 frase, \
ate 25 palavras, comecando por "Pode indicar" ou "Vale verificar se"), verificar (1 frase, ate 25 palavras).
- Antes de sugerir recuperar o mes, veja necessaria_como_multiplo_da_media_atual: se for maior que 1,3, \
nao proponha foco em volume; mencione que o fechamento projetado e uma estimativa.
- Nao repita assunto de briefings_recentes_ja_enviados, a menos que tenha mudado de forma material; \
nesse caso diga o que mudou.
- vs_ano_anterior_mesmas_lojas separa crescimento das lojas comparaveis do crescimento por lojas \
novas; destaque se a diferenca for relevante.
- destaque_positivo: uma frase curta sobre algo que vai bem, ou null.
- entidade_chave: identificador estavel do tema, ex. "unidade:011", "depto:Acougue", "margem:geral".
- Portugues do Brasil, sem jargao de TI, sem emojis."""

SCHEMA = {
    "type": "object",
    "properties": {
        "resumo": {"type": "string"},
        "itens": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "prioridade": {"type": "string", "enum": ["alta", "media"]},
                    "entidade_chave": {"type": "string"},
                    "titulo": {"type": "string"},
                    "evidencia": {"type": "string"},
                    "possivel_leitura": {"type": "string"},
                    "verificar": {"type": "string"},
                },
                "required": ["prioridade", "entidade_chave", "titulo", "evidencia",
                             "possivel_leitura", "verificar"],
                "additionalProperties": False,
            },
        },
        "destaque_positivo": {"type": ["string", "null"]},
    },
    "required": ["resumo", "itens", "destaque_positivo"],
    "additionalProperties": False,
}


def montar_pedido(sinais: dict) -> str:
    return (
        "Sinais calculados para o briefing de hoje (JSON):\n"
        + json.dumps(sinais, ensure_ascii=False, indent=1)
        + "\n\nGere o briefing."
    )


def gerar_briefing(sinais: dict) -> dict | None:
    """Chama a API. Retorna o briefing ou None se a IA falhar (o relatorio sai sem ele)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Briefing ignorado: ANTHROPIC_API_KEY nao definida.")
        return None

    client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(
            model=MODELO,
            max_tokens=16000,
            thinking={"type": "adaptive"},
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            messages=[{"role": "user", "content": montar_pedido(sinais)}],
        )
        if resp.stop_reason == "refusal":
            print(f"Briefing recusado pela API ({getattr(resp.stop_details, 'category', None)}).")
            return None
        texto = next(b.text for b in resp.content if b.type == "text")
        briefing = json.loads(texto)
        briefing["itens"] = briefing["itens"][:3]
        u = resp.usage
        print(f"Briefing gerado ({resp.model}): {u.input_tokens} tokens in / {u.output_tokens} out")
        return briefing
    except (anthropic.APIError, StopIteration, ValueError, KeyError) as e:
        print(f"Briefing nao gerado: {type(e).__name__}: {e}")
        return None
