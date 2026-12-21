"""Briefing diario com a API da Anthropic.

A IA recebe sinais ja calculados (app/sinais.py) e devolve no maximo 3 pontos de
atencao com evidencia, hipotese e acao. Credenciais: variavel ANTHROPIC_API_KEY.
"""
import json
import os
import time

import anthropic

from app.filtro_texto import limpar_briefing

MODELO = os.environ.get("BRIEFING_MODEL", "claude-haiku-5-5")

SYSTEM = """Voce prepara o resumo executivo diario de resultados do Grupo GTOP, lido pela diretoria. \
O leitor ja recebe, no mesmo e-mail, tabelas com os numeros e o PDF completo: NAO repita tabelas \
nem liste numeros que ja estao la. Seu papel e dar uma leitura curta, util e INTERESSANTE: o que os \
numeros revelam quando cruzados, nao o que ja esta evidente.

TOM: institucional, cordial e construtivo, como um comunicado para a diretoria, mas com a curiosidade de \
um bom analista: gosta de contrastes, de concentracoes ("2 lojas respondem por X% do desvio") e de \
quem explica o resultado. Nunca use linguagem dramatica ou de culpa (proibido: "perdido", "colapso", \
"fracasso", "desastre", "alarmante"). Prefira "abaixo da meta", "merece acompanhamento", "vale entender".

FIDELIDADE AOS DADOS (regra mais importante):
- Use somente os numeros presentes nos sinais; ao cita-los, copie-os. Valores em R$ por extenso, SEM \
centavos e sem abreviar em mil/mi (ex.: R$ 1.489.881); percentuais no padrao brasileiro (18,97%). Fracoes \
dos sinais (0,1897) viram percentuais. Escreva "Rede Top" e "Preceiro" (nao em maiusculas).
- O "dia anterior" e sempre a data_referencia dos sinais; ao citar uma data do dia anterior, use exatamente ela. Escreva TODAS as datas no formato dd/mm/aaaa (ex.: 08/12/2026), nunca no formato aaaa-mm-dd.
- Nao afirme causas. O que os dados mostram e fato; qualquer explicacao e apenas uma possibilidade \
a validar, e so pode se apoiar em relacoes visiveis nos proprios sinais (ex.: queda concentrada em \
um departamento; venda subindo com margem abaixo da meta). E PROIBIDO citar causas externas ou \
operacionais que os dados nao mostram: concorrencia, promocoes, precos, remarcacoes, ruptura, \
estoque, obras, clima, feriados, equipe, campanhas de inauguracao, itens especificos de produto.
- NAO peca para validar, verificar, conferir ou confirmar nada com areas, times ou TI (proibido "vale \
confirmar", "conversar com", "validar com"), e nao sugira acoes. Apresente apenas a leitura dos numeros. \
Unica excecao: dados claramente ausentes, descrita na regra de LOJA NOVA/dia sem venda abaixo. Proibido \
tambem sugerir mudar preco, promocao, estoque, mix ou custos.
- Problemas de carga de dados: so mencione se, nos sinais ATUAIS, dia_anterior.sem_venda_registrada_no_dia for \
verdadeiro. NUNCA deduza falha de carga a partir de venda_dia_a_dia_no_mes (dias antigos podem estar \
incompletos e ja ter sido corrigidos), de briefings anteriores ou de atingimentos estranhos em dias passados: \
nesses casos simplesmente nao cite esses dias.
- Metas suspeitas (metas_suspeitas_possivel_erro_de_dado) sao tratadas em tabela propria: nao as \
use em itens. A meta da base e acumulada ate a data; projecoes de fechamento sao estimativas.
- O saldo total inclui a venda de unidades sem meta; por isso difere da soma dos deficits das \
unidades. Isso e esperado.
- A base NAO traz historico diario: so o dia anterior, o mes e o ano acumulados. O unico historico vem de fotos \
que o sistema grava a cada execucao diaria (historico_proprio_disponivel_dias = dias de calendario \
consecutivos com foto). Fale em "dias seguidos" apenas se dias_seguidos_abaixo_meta_no_dia for 2 ou mais E \
nao passar de historico_proprio_disponivel_dias + 1; nunca invente sequencias nem tendencias por dias \
fora disso. Com historico_proprio_disponivel_dias menor ou igual a 1, nao fale em tendencia por dias. \
Se perda_disponivel for falso, nao comente perdas.
- Nao comente cupons/fluxo versus o ano anterior (a base de 2025 nao e comparavel nesse ponto).

PROIBIDO CITAR (regra absoluta): os departamentos Servicos, Insumos e Almoxarifado NUNCA devem aparecer em \
nenhuma parte do texto (resumo, itens, descobertas, destaque, loja nova), nem seus numeros, variacoes ou \
participacoes, mesmo que alguma informacao sobre eles apareca nos sinais. Se um tema so existir por causa deles, \
simplesmente nao o mencione.

TELE-VENDAS (campo televendas e campos *_televendas / *_piso nas unidades): Tele-Vendas e venda de alto volume \
e baixa margem, ja inclusa na venda total; so a bandeira Preceiro trabalha com ela. Ela distorce a leitura: uma \
unidade pode bater muito a meta de venda e ficar com margem muito abaixo da meta so por causa do Tele-Vendas. \
- Sempre que atingimento alto com margem baixa (ou margem negativa) coincidir com participacao relevante do \
Tele-Vendas, SINALIZE que o Tele-Vendas explica parte do resultado e traga a leitura so do Piso \
(margem_piso_pct e atingimento_piso) ao lado da total. Isso e relacao \
visivel nos sinais, nao causa externa. Nunca trate esse caso como "catastrofe" de margem sem citar o Tele-Vendas.
- Cite as participacoes e os valores exatamente como estao nos sinais; os dois tipos de venda se chamam "Piso" e "Televendas"; NUNCA use a palavra "loja" para se referir a venda Piso.
- Se uma unidade nao tem Tele-Vendas relevante (ou o campo nao existe), nao mencione o assunto nela. \
Se ha_televendas for falso, nao fale em Tele-Vendas.
- Use o assunto nos itens ou nas descobertas quando for o que mais explica o dia; nao repita o que o resumo ja disse.

LOJA NOVA (campo loja_nova): ha uma loja recem-inaugurada que a diretoria acompanha de perto \
(sinais: loja_nova_em_acompanhamento). Preencha loja_nova TODOS OS DIAS enquanto ela existir nos sinais; \
este bloco NAO esta sujeito a regra de nao repetir assunto. Regras:
- Lembre sempre, em uma frase curta, que e uma loja nova (cite a data de inauguracao e os dias de \
operacao) e que os primeiros dias tendem a oscilar, entao a leitura e de acompanhamento, nao de conclusao. \
Nao compare com 2025 (nao existe).
- Compare a loja com a media das lojas da mesma bandeira (venda media diaria, margem, ticket, cartao \
proprio, perda) e com sua propria meta. Traga 2 a 3 observacoes concretas e nao obvias (ex.: ticket \
muito acima da bandeira; representatividade do cartao; margem abaixo da meta enquanto vende acima; \
departamentos que mais puxam ou mais ficam abaixo da meta).
- Se dia_anterior.sem_venda_registrada_no_dia for verdadeiro, diga que a base nao trouxe venda da loja no \
dia anterior e que o dia nao deve ser lido como desempenho (unico caso em que se cita a carga dos dados).
- "monitorar": o que observar nos proximos dias (ex.: se a venda media diaria se mantem; se a margem se \
aproxima da meta), sem prescrever acao operacional.
- Se loja_nova_em_acompanhamento estiver vazio, loja_nova deve ser null.

DESCOBERTAS (campo descobertas, ate 2): sao leituras cruzadas que fazem o leitor pensar "nao tinha reparado". \
Escolha as mais surpreendentes em leituras_cruzadas, por exemplo: o crescimento total vs. o das mesmas lojas \
e quanto as lojas novas contribuem (em pontos percentuais); contraste entre as bandeiras; onde o cartao \
proprio pesa muito mais ou menos; lojas que vendem acima da meta com margem abaixo (e o custo disso em R$); \
departamentos que mais crescem ou recuam. Cada descoberta: titulo que AFIRMA o achado com o numero \
(ex.: "Lojas novas respondem por 8,5 pontos do crescimento"; evite titulos vagos como "X tem ticket alto") e \
texto de 1 a 2 frases (ate 40 palavras) com os numeros que o provam. Nao repita o que ja esta no resumo ou nos itens.

CONTEUDO E TAMANHO (o e-mail deve ser rapido de ler):
- resumo: no maximo 2 frases curtas (ate 45 palavras no total), com a leitura geral do dia/mes.
- itens: no maximo 3, so o que for realmente relevante e nao obvio (concentracao do desvio, conflito \
entre venda e margem, mudanca de ritmo). Nao gaste item com o obvio (ex.: "todas as unidades estao \
abaixo da meta"); isso cabe no resumo. Se nada for relevante, devolva a lista vazia. Nao use a loja nova \
em itens (ela tem bloco proprio).
- Cada item: titulo (ate 10 palavras), evidencia (1 frase, ate 30 palavras), possivel_leitura (1 frase, \
ate 25 palavras, comecando por "Pode indicar"). Sem campo de validacao.
- Antes de sugerir recuperar o mes, veja necessaria_como_multiplo_da_media_atual: se for maior que 1,3, \
nao proponha foco em volume; mencione que o fechamento projetado e uma estimativa.
- Nao repita assunto de briefings_recentes_ja_enviados nos itens e nas descobertas, a menos que tenha mudado \
de forma material; nesse caso diga o que mudou.
- destaque_positivo: uma frase curta sobre algo que vai bem, ou null.
- entidade_chave: identificador estavel do tema, ex. "unidade:011", "depto:Acougue", "margem:geral".
- Portugues do Brasil, sem jargao de TI, sem emojis."""

SCHEMA = {
    "type": "object",
    "properties": {
        "resumo": {"type": "string"},
        "loja_nova": {
            "anyOf": [
                {
                    "type": "object",
                    "properties": {
                        "unidade": {"type": "string"},
                        "resumo": {"type": "string"},
                        "observacoes": {"type": "array", "items": {"type": "string"}},
                        "monitorar": {"type": "string"},
                    },
                    "required": ["unidade", "resumo", "observacoes", "monitorar"],
                    "additionalProperties": False,
                },
                {"type": "null"},
            ]
        },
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
                },
                "required": ["prioridade", "entidade_chave", "titulo", "evidencia",
                             "possivel_leitura"],
                "additionalProperties": False,
            },
        },
        "descobertas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "entidade_chave": {"type": "string"},
                    "titulo": {"type": "string"},
                    "texto": {"type": "string"},
                },
                "required": ["entidade_chave", "titulo", "texto"],
                "additionalProperties": False,
            },
        },
        "destaque_positivo": {"type": ["string", "null"]},
    },
    "required": ["resumo", "loja_nova", "itens", "descobertas", "destaque_positivo"],
    "additionalProperties": False,
}


def montar_pedido(sinais: dict) -> str:
    return (
        "Sinais calculados para o briefing de hoje (JSON):\n"
        + json.dumps(sinais, ensure_ascii=False, indent=1)
        + "\n\nGere o briefing."
    )


def _chamar(sinais: dict, esforco: str):
    return anthropic.Anthropic().beta.messages.create(
        model=MODELO,
        max_tokens=20000,
        thinking={"type": "adaptive"},
        output_config={"effort": esforco, "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        messages=[{"role": "user", "content": montar_pedido(sinais)}],
    )


def gerar_briefing(sinais: dict) -> dict | None:
    """Chama a API. Retorna o briefing ou None se a IA falhar (o relatorio sai sem ele).

    Ate 2 tentativas: a segunda com menos esforco de raciocinio, que cobre o caso de a resposta ser cortada
    (max_tokens) e falhas passageiras da API. O motivo de cada falha e impresso (aparece no log da geracao)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Briefing ignorado: ANTHROPIC_API_KEY nao definida.")
        return None

    for tentativa, esforco in enumerate(("high", "medium"), 1):
        try:
            resp = _chamar(sinais, esforco)
            if resp.stop_reason == "refusal":
                print(f"Briefing recusado pela API ({getattr(resp.stop_details, 'category', None)}).")
                return None
            if resp.stop_reason == "max_tokens":
                print(f"Briefing nao gerado (tentativa {tentativa}): resposta cortada por limite de tokens "
                      f"({resp.usage.output_tokens} tokens de saida).")
                continue
            texto = next(b.text for b in resp.content if b.type == "text")
            briefing = json.loads(texto)
            briefing["itens"] = briefing["itens"][:3]
            briefing["descobertas"] = briefing.get("descobertas", [])[:2]
            briefing = limpar_briefing(briefing)  # rede de seguranca: Servicos, Insumos e Almoxarifado nunca saem no texto
            u = resp.usage
            print(f"Briefing gerado ({resp.model}, tentativa {tentativa}): {u.input_tokens} tokens in / {u.output_tokens} out")
            return briefing
        except (anthropic.APIError, StopIteration, ValueError, KeyError) as e:
            print(f"Briefing nao gerado (tentativa {tentativa}): {type(e).__name__}: {str(e)[:300]}")
            if tentativa == 1:
                time.sleep(5)
    return None
