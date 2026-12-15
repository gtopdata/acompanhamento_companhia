# Acompanhamento da Companhia — Relatório diário de gestão

Gera todos os dias, a partir de arquivos `.parquet`, o relatório de resultados do Grupo GTOP:
um PDF de 9 páginas (resumo GTOP, Rede Top e Preceiro; depois dia, mês e ano por unidade e por departamento), o corpo do e-mail
com um briefing escrito por IA e uma imagem do e-mail para compartilhar no WhatsApp.

## Como executar (colinha)

No terminal, dentro da pasta do projeto:

```powershell
.venv\Scripts\python.exe gerar_relatorio.py --data 26/11/2026
```

| Comando | O que faz |
|---|---|
| `gerar_relatorio.py` | Usa **ontem** como data de referência |
| `gerar_relatorio.py --data 26/11/2026` | Usa a data informada (DD/MM/AAAA) |
| `gerar_relatorio.py --sem-ia` | Gera tudo **sem chamar a API** (não gasta nada; bom para testar layout) |
| `gerar_relatorio.py --ver-sinais` | Só mostra no terminal os números enviados à IA; não gera arquivos nem chama a API |
| `gerar_relatorio.py --modelo departamento` | Um PDF (6 páginas: GTOP, Rede Top, Preceiro + dia/mês/ano por unidade) + e-mail para **cada departamento** (sem IA) |
| `gerar_relatorio.py --modelo departamento --departamento bebidas` | Só o departamento Bebidas (nome ou código) |
| `gerar_relatorio.py --modelo loja [--unidade 007]` | Quem recebe só a própria loja: PDF de 4 páginas (1 loja) ou 7 páginas com o somatório (gerente de várias lojas); 1 e-mail por pessoa/conjunto |
| `gerar_relatorio.py --modelo todos` | Rotina diária: diretoria + departamentos + lojas (destinatários em `dim_email_relatorio.parquet`) |
| `gerar_relatorio.py --modelo unidade` | Acompanhamento comercial por unidade (replica do NPrinting): consolidado de 33 páginas + 1 PDF por loja |
| `--cadastro caminho.json` | Usa outro cadastro de envio por departamento (padrão `data/input/departamentos.json`) |

> Com a IA ativa, cada execução gasta alguns centavos. Para mexer só no layout, use `--sem-ia`.

## Arquivos gerados (`data/output/`)

| Arquivo | O que é |
|---|---|
| `gestao_AAAAMMDD.pdf` | Relatório completo, 9 páginas: 1 GTOP, 2 Rede Top, 3 Preceiro e 4 a 9 detalhe por unidade/departamento (anexo do e-mail) |
| `email.html` | Corpo do e-mail — abra no navegador para conferir como fica |
| `briefing_AAAAMMDD.png` | Imagem do e-mail para enviar no WhatsApp (envie como **documento** para não perder nitidez) |
| `briefing_AAAAMMDD.json` | Texto do briefing escrito pela IA (resumo, pontos de atenção, ações) |
| `relatorio.html` | HTML intermediário do PDF (útil para depurar o layout) |
| `historico/AAAA-MM-DD.json` | "Foto" diária gravada a cada execução; alimenta a análise de tendência |
| `briefing_historico.json` | Temas já enviados nos últimos dias; evita que a IA repita o mesmo assunto |

Para começar limpo (ex.: ao entrar em produção, depois de testes), apague a pasta `historico/` e o arquivo `briefing_historico.json`.

## Relatório por departamento

Mesmo layout da diretoria, filtrado por **departamento** (não por pessoa: nenhum nome de comprador aparece
em relatórios ou e-mails), em 6 páginas: resumos GTOP, Rede Top e Preceiro e dia / mês / ano por unidade (com subtotais por bandeira).
Na página 1 não há Dctos nem ticket médio; Margem e Perdas usam o formato `R$ | %`
(meta de margem, margem realizada, desvio de margem e, no mês e no ano, margem vs. 2025).
Não usa IA: o e-mail traz resumo, resultado do período e tabelas com formatação condicional.

Cadastro de envio em `data/input/departamentos.json` (vários e-mails por departamento):

```json
{"departamentos": [{"departamento": "101", "emails": ["a@empresa.com", "b@empresa.com"]}]}
```

`departamento` aceita código ou nome. Só os departamentos listados geram relatório. Saída em
`data/output/departamentos/<departamento>/`. O formato antigo (`compradores.json`) ainda é lido, mas os nomes são ignorados.

## Acompanhamento comercial por unidade (replica do NPrinting)

Uma página por unidade (32) mais uma de total, no layout do relatório NPrinting: VENDA DIA / VENDA ACUMULADA
(dia a dia do mês), acompanhamento de venda, margem e quebras por departamento (dia e acumulado do mês),
meta do mês, cupons/ticket e indicadores. Saída em `data/output/unidades/`: `acompanhamento_comercial_AAAAMMDD.pdf`
(consolidado, para o presidente — variável `EMAIL_PRESIDENTE`) e `<unidade>_AAAAMMDD.pdf` (um por loja).
Gerentes: `data/input/gerentes.json` no formato `{"007": ["gerente@empresa.com"]}`; sem o arquivo o e-mail fica vazio no manifesto.

Fontes: bases por departamento e por loja, `fato_gestao_diaria_dia.parquet` (venda dia a dia; precisa ter todos os dias do mês
atual e do mesmo mês do ano anterior) e `dim_unidade` (m² e PDVs). **Fora por falta de dados:** blocos de Padaria e Açougue,
Estoque e indicador por funcionário; "Δ Qtde." e "% Part Oferta" aparecem com "-". Nas tabelas de quebras, só Perdas e Quebra Total (ambos = coluna `Perda`).

### Manifesto de envios

Toda execução grava `data/output/manifesto.json` com um item por e-mail (`para`, `assunto`, `corpo_html`, `anexos`).
O n8n só precisa ler essa lista e enviar. Destinatários da diretoria: variável `EMAILS_DIRETORIA` (separados por vírgula).

## Portal de consulta (chatbot)

Portal em Streamlit onde se pergunta em linguagem natural (ex.: "Quanto a bandeira Rede Top vendeu ontem?").
O Claude escolhe a consulta, o Python calcula os números nas bases (mesmas regras dos relatórios) e o Claude escreve a resposta;
o modelo não inventa números. Perguntas sobre períodos que a base não tem (semana, mês fechado, histórico) recebem a explicação.

```powershell
.venv\Scripts\python.exe -m streamlit run portal.py
```

- Precisa de `ANTHROPIC_API_KEY` no `.env`. Modelo: `AGENTE_MODEL` (padrão `claude-sonnet-5-5`).
- Perfil de acesso na barra lateral (Diretoria, Departamento ou Unidade): a restrição é aplicada no código das consultas.
  No piloto a escolha é manual; para produção o perfil deve vir do login.
- Senha opcional: defina `PORTAL_SENHA` para exigir senha antes de mostrar qualquer dado.
- A data de referência padrão é o dia anterior à geração das bases e pode ser alterada na barra lateral.
- Código: `portal.py` (interface), `app/agente/` (`consultas.py` cálculos, `agente.py` ferramentas e prompt, `dados.py` bases).

## Arquivos de entrada (`data/input/`)

| Arquivo | Conteúdo |
|---|---|
| `fato_gestao_diaria_loja.parquet` | Venda, venda no cartão próprio, margem, meta, cupons e perda por unidade |
| `fato_gestao_diaria_loja_dpto.parquet` | Venda, margem, meta e perda por unidade e departamento |
| `dim_unidade.parquet`, `dim_departamento.parquet` | Cadastros |
| `logo.png` | Logo exibido no cabeçalho (opcional) |

Regra das flags nas bases fato:

| FlagMes | FlagDia | Período |
|---|---|---|
| 0 | 0 | Ano até o fim do mês anterior |
| 1 | 0 | Mês atual até antes do dia de referência |
| 1 | 1 | Dia de referência (último dia) |

- As linhas se somam: **Ano** = 0/0 + 1/0 + 1/1. **Mês** = 1/0 + 1/1. **Dia** = 1/1.
- `FlagDiaRealizado = 1` marca a meta proporcional até a data; `0` é meta futura e fica de fora do relatório.

**Mesmas lojas:** uma unidade é *loja nova* se, no ano anterior, a coluna `Primeiro Mês Venda` for diferente de 1
(ex.: 007 abriu no mês 4 de 2025). Lojas novas ficam fora de "mesmas lojas". As unidades 001–006 (CDs) e 008 nunca
são avaliadas (lista `NAO_LOJAS` em `app/unidades.py`).

`Ano` identifica o ano; o comparativo "vs. 2025" usa as linhas de `Ano - 1` com as mesmas flags.

## Configuração

- **Chave da API:** arquivo `.env` na raiz com `ANTHROPIC_API_KEY=...` (já está no `.gitignore`; nunca versionar).
- **Pasta das bases:** por padrão `data/input`. Para apontar outra pasta, defina a variável `INPUT_DIR`.
- **Modelo do briefing:** `BRIEFING_MODEL` (padrão `claude-opus-5-5`).
- **Navegador do PDF:** no Windows usa o Edge instalado. No Docker/Linux, defina `PLAYWRIGHT_CHANNEL=` (vazio) para usar o Chromium do Playwright.

Instalação das dependências: `.venv\Scripts\python.exe -m pip install -r requirements.txt`.

## Onde mexer

| Quero alterar… | Arquivo |
|---|---|
| Visual do PDF (cores, tamanhos, textos fixos) | `app/templates/report.html` |
| Conteúdo e colunas das páginas | `app/render.py` |
| Cálculos (atingimento, saldo, margem, vs. ano anterior, mesmas lojas) | `app/metrics.py` |
| Unidades exibidas, nomes, ordem e unidades que não são lojas (CDs e 008) | `app/unidades.py` |
| Grupos e departamentos exibidos | `app/departamentos.py` |
| Números que a IA recebe | `app/sinais.py` |
| Instruções e tom da IA | `app/briefing.py` |
| Layout do e-mail | `app/email_html.py` |
| Portal de consulta (perguntas e respostas) | `portal.py`, `app/agente/` |
| Relatório por departamento (páginas e filtro) | `app/relatorio_comprador.py`, `app/compradores.py` (cadastro) |

## Pendências

- **Meta total do mês e do ano:** a base traz meta futura (`FlagDiaRealizado = 0`) só no ano; o relatório usa a meta proporcional até a data.
- **Produção:** Dockerfile, serviço HTTP (`servidor.py`) e workflow do n8n prontos (ver `n8n/COMO_USAR.md`); falta validar o build no servidor e o primeiro envio.

## Briefing da IA: loja nova e descobertas

O e-mail da diretoria traz, além do resumo e dos pontos de atenção:
- **Loja nova em acompanhamento:** bloco diário para as lojas listadas em `INAUGURACOES` (`app/unidades.py`, hoje a 022 - Porto Belo, inaugurada em 03/12/2026). Compara com a média da bandeira (venda média diária, margem, ticket, cartão próprio, perda) e lembra que é loja nova. Para acompanhar uma nova abertura, acrescente a loja e a data nesse dicionário.
- **O que os números revelam:** até 2 leituras cruzadas (ex.: quanto as lojas novas contribuem para o crescimento, contraste entre bandeiras, cartão próprio, venda acima da meta com margem abaixo).

Os números dessas leituras são calculados em `app/sinais.py`; a IA só interpreta. Regras e tom: `app/briefing.py`.


## Produção (Docker + n8n)

- `Dockerfile` e `docker-compose.yml`: sobem o serviço `servidor.py` (FastAPI) que gera os relatórios e devolve o manifesto de envios.
- `n8n/workflow_relatorios_gtop.json`: workflow para importar no n8n (agenda, gera, baixa o PDF e envia o e-mail).
- Passo a passo e primeiro envio seguro (`EMAIL_TESTE`): `n8n/COMO_USAR.md`. Variáveis: `.env.exemplo`.

## Bot do Telegram

Mesmas perguntas do portal, pelo celular. No `.env`: `TELEGRAM_BOT_TOKEN` (do @BotFather) e `TELEGRAM_IDS_AUTORIZADOS` (IDs separados por virgula; cada pessoa descobre o seu mandando `/meuid` ao bot). Executar: `abrir_telegram.bat` (ou `.venv\Scripts\python.exe telegram_bot.py`). Quem nao esta na lista nao recebe dado algum. Comandos: `/nova`, `/meuid`, `/ajuda`.
