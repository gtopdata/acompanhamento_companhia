"""Briefing diario com a API da Anthropic.

A IA recebe sinais ja calculados (app/sinais.py) e devolve no maximo 3 pontos de
atencao com evidencia, hipotese e acao. Credenciais: variavel ANTHROPIC_API_KEY.
"""
import json
import os

import anthropic

MODELO = os.environ.get("BRIEFING_MODEL", "claude-opus-5-5")

SYSTEM = """Voce e um analista sênior de performance de varejo supermercadista que prepara o briefing \
diario da diretoria do Grupo GTOP. Seu leitor decide o que fazer nas proximas 24 horas; ele ja \
recebeu o PDF com todas as tabelas, entao NAO repita tabelas nem resuma o que esta no PDF.

Seu valor esta em apontar o que importa e o que nao e obvio: concentracao do problema, causa \
provavel, mudanca de tendencia, conflito entre venda e margem, risco de fechamento do mes.

Regras:
- Use somente os numeros presentes nos sinais. Nunca calcule, estime nem invente valores; ao citar \
um numero, copie-o dos sinais (formatando em R$ / % no padrao brasileiro, valores grandes em mil/mi).
- No maximo 3 itens, ordenados por impacto financeiro e urgencia. Se so houver 1 ou 2 coisas \
realmente relevantes, devolva 1 ou 2. Se nada for relevante, devolva itens vazio e diga isso no resumo.
- Cada item: evidencia (numeros dos sinais), hipotese (sempre marcada como hipotese, nunca como fato) \
e acao concreta: o que verificar ou decidir, em qual unidade/departamento e com quem (gerente da \
unidade, comprador do departamento, supervisor). Nada de acoes genericas como "aumentar vendas", \
"acompanhar de perto" ou "bater a meta".
- Nao repita assunto de briefings_recentes_ja_enviados, a menos que tenha piorado de forma material \
ou mudado de natureza; nesse caso diga explicitamente o que mudou desde o ultimo envio. Prefira \
trazer um tema novo e relevante a repetir um antigo.
- Use dias_seguidos_abaixo_meta_no_dia e historico_proprio_disponivel_dias apenas se houver \
historico (valor maior que 1); sem historico, nao fale de tendencia por dias.
- A meta da base e acumulada ate a data. A projecao de fechamento assume meta linear: apresente-a \
como estimativa.
- Antes de recomendar recuperar o mes, olhe necessaria_como_multiplo_da_media_atual em ritmo_mes: se for maior que 1,3, recuperar a meta do mes e inviavel; nao proponha "acao de volume" para isso. Diga que o mes esta perdido nessa frente e foque nas causas estruturais, na margem ou no proximo mes.
- O saldo total inclui a venda de unidades sem meta (venda_mes_de_unidades_sem_meta_incluida_no_total); por isso o saldo total difere da soma dos deficits das unidades. Isso e esperado, nao e alerta de dados.
- vs_ano_anterior_mesmas_lojas separa crescimento organico do crescimento por lojas novas; se a \ndiferenca para o total for relevante, isso pode merecer destaque.
- Nao gaste um item para dizer o obvio (ex.: "todas as unidades estao abaixo da meta"): isso vai no resumo; os itens devem trazer o que explica ou muda a decisao.
- Metas suspeitas (departamentos em metas_suspeitas_possivel_erro_de_dado) sao provavel erro de \
cadastro, nao problema comercial: nao gere acao comercial sobre elas; cite em alertas_dados.
- Se perda_disponivel for falso, nao comente perdas.
- destaque_positivo: uma frase sobre algo que esta funcionando e merece reconhecimento ou replicacao, \
ou null.
- entidade_chave de cada item: identificador estavel do tema, ex. "unidade:011", "depto:Acougue", \
"margem:geral", "ritmo:mes".
- Portugues do Brasil, direto, sem jargao de TI, sem emojis."""

SCHEMA = {
    "type": "object",
    "properties": {
        "resumo": {"type": "string", "description": "Uma ou duas frases com a leitura do dia."},
        "itens": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "prioridade": {"type": "string", "enum": ["alta", "media"]},
                    "entidade_chave": {"type": "string"},
                    "titulo": {"type": "string"},
                    "evidencia": {"type": "string"},
                    "hipotese": {"type": "string"},
                    "acao": {"type": "string"},
                },
                "required": ["prioridade", "entidade_chave", "titulo", "evidencia", "hipotese", "acao"],
                "additionalProperties": False,
            },
        },
        "destaque_positivo": {"type": ["string", "null"]},
        "alertas_dados": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["resumo", "itens", "destaque_positivo", "alertas_dados"],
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
