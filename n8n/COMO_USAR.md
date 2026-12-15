# Envio diário pelo n8n

## Como funciona

```
n8n (agenda 06:00) ──► POST /gerar ──► serviço "relatorios" gera PDFs + e-mails e devolve a lista de envios
                                   └─► para cada envio: baixa o PDF (GET /arquivo) e envia o e-mail
```

- O serviço `relatorios` (container Docker) roda o `gerar_relatorio.py` e devolve o **manifesto**: um item por
  e-mail, com `para`, `assunto`, `corpo_html_texto` e o caminho do PDF em `anexos`.
- O n8n só agenda, baixa o PDF e envia. Nenhuma regra de negócio fica no n8n.
- Se um envio não tem destinatário (`para` vazio), o n8n o ignora.

## 1. Subir o serviço no servidor

1. Copie o projeto para o servidor (sem a pasta `.venv`).
2. `cp .env.exemplo .env` e preencha: `ANTHROPIC_API_KEY`, `API_TOKEN` (invente uma senha longa) e
   `EMAIL_TESTE` (seu e-mail, para o primeiro envio).
3. No `docker-compose.yml`, ajuste o caminho da pasta do coordenador (volume `data/input`) e escolha como o n8n
   enxerga o serviço (mesma rede Docker, ou porta publicada).
4. `docker compose up -d --build`
5. Teste: `curl http://localhost:8000/saude` deve responder `{"status":"ok"}` (se publicou a porta).

## 2. Importar o workflow no n8n

1. n8n → *Workflows* → *Import from file* → `n8n/workflow_relatorios_gtop.json`.
2. Nos dois nós HTTP (**Gerar relatórios** e **Baixar PDF**), troque `TROQUE_PELO_API_TOKEN` pelo `API_TOKEN`.
   Se o n8n não estiver na mesma rede do serviço, troque `http://relatorios:8000` pelo endereço real.
3. No nó **Enviar e-mail**, escolha a credencial SMTP (ou troque o nó por Gmail/Outlook) e ajuste o remetente.
4. O horário está em `Todo dia às 06:00`. **Programe depois do horário em que o coordenador atualiza as bases.**

## 3. Primeiro envio (seguro)

1. Com `EMAIL_TESTE` preenchido no `.env`, **todos os e-mails vão só para esse endereço**, com o assunto
   começando por `[TESTE]`. Os destinatários reais ficam no campo `para_original` do manifesto.
2. No n8n, clique em *Execute workflow*. Com `modelo = diretoria`, chega 1 e-mail com o PDF.
3. Confira o e-mail e o PDF. Quando estiver tudo certo:
   - esvazie `EMAIL_TESTE` no `.env` e preencha `EMAILS_DIRETORIA` (e `EMAIL_PRESIDENTE`);
   - `docker compose up -d` (para recarregar o `.env`);
   - ative o workflow (chave *Active*).
4. Para enviar também os departamentos e as unidades, troque `modelo` para `todos` e preencha:
   - `data/input/departamentos.json` (e-mails por departamento);
   - `data/input/gerentes.json` (e-mail por unidade: `{"007": ["gerente@empresa.com"]}`).

## Proteções

- **Base desatualizada:** se a base do dia não foi atualizada hoje, `/gerar` responde erro 412 e o workflow
  falha, em vez de enviar números de outro dia. (`forcar=true` ignora; `EXIGIR_BASE_DO_DIA=0` desliga.)
- **Uma geração por vez:** uma segunda chamada simultânea recebe 409.
- **Token:** sem o `X-API-Token` correto o serviço responde 401. Não exponha a porta na internet.
- **Aviso de falha:** em *Settings* do workflow, defina um *Error workflow* que mande um aviso (e-mail ou chat)
  quando alguma etapa falhar.

## Itens de e-mail que o manifesto devolve

| Tipo | Quando | Destinatários vêm de |
|---|---|---|
| `diretoria` | `modelo` = diretoria ou todos | `EMAILS_DIRETORIA` |
| `departamento` | departamento ou todos | `data/input/departamentos.json` |
| `unidade_consolidado` | unidade ou todos | `EMAIL_PRESIDENTE` |
| `unidade` (uma por loja) | unidade ou todos | `data/input/gerentes.json` |

A imagem para WhatsApp (`imagem_whatsapp`) é gerada, mas este workflow não a envia.

## Aviso de falha (Error workflow)

`n8n/workflow_aviso_falha.json` explica em portugues o motivo de uma falha (base desatualizada, token, servico fora do ar, SMTP...) e avisa por e-mail (e, opcionalmente, Telegram). Importe, ajuste a credencial SMTP/destinatario e, no workflow de envio diario, va em Settings > Error workflow e escolha "Relatorios GTOP - aviso de falha".

## Quem recebe o quê (tabela `dim_email_relatorio.parquet`)

Fica na pasta das dimensões (`dimensao_publica`). Colunas: `EMAIL`, `RELATORIO`, `TIPO_FILTRO`, `FILTRO` (o "F" do filtro é ignorado).

| RELATORIO | FILTRO | Recebe |
|---|---|---|
| ACOMPANHAMENTO VENDA | `F` | `gestao_AAAAMMDD.pdf` completo (rede toda) + texto de IA |
| ACOMPANHAMENTO VENDA | `F007` | só a unidade 007: PDF de 4 páginas (resumo da loja + departamentos da loja) e mini-resumo no e-mail, sem IA |
| ACOMPANHAMENTO VENDA | `F007`, `F009`, ... (várias linhas da mesma pessoa) | **um** e-mail com o somatório das lojas dela: PDF de 7 páginas (resumo somado + tabela das unidades e dos departamentos em dia, mês e ano) |
| ACOMPANHAMENTO COMPRADOR | `F101` | relatório do departamento 101 (rede toda) |
| ACOMPANHAMENTO COMPRADOR | `F` | relatório de todos os departamentos |
| ACOMPANHAMENTO MARGEM | qualquer | ignorado (é de outro projeto) |

- Modelo `todos` = diretoria + departamentos + lojas (1 e-mail por departamento e 1 por loja). O consolidado por unidade (NPrinting) continua à parte (`modelo=unidade`).
- A tabela é lida a cada geração: incluir ou remover alguém é só atualizar o parquet.
- Se a tabela não existir, valem `EMAILS_DIRETORIA` e `departamentos.json` (modo antigo).
- Linhas inválidas (unidade ou departamento que não existe, tipo de filtro trocado) são ignoradas e listadas como "Aviso (destinatários)" na saída da geração.

- Relatório por departamento: 6 páginas (GTOP, Rede Top, Preceiro e dia/mês/ano por unidade). Servicos, Tabacaria, Insumos e Almoxarifado nao recebem relatorio proprio (lista `DEPARTAMENTOS_SEM_RELATORIO` em `gerar_relatorio.py`), mesmo para quem recebe "todos".

## Anexo: acompanhamento comercial por unidade

Os e-mails de venda levam um **segundo PDF** (layout do NPrinting, 1 página por loja):

| Quem | Anexo 2 |
|---|---|
| Rede toda (diretoria) | `acompanhamento_comercial_AAAAMMDD.pdf`: 1 página por loja + página Total (33 páginas) |
| Uma loja | `acompanhamento_comercial_007_AAAAMMDD.pdf`: só a página da loja |
| Várias lojas | `acompanhamento_comercial_AAAAMMDD.pdf`: 1 página por loja dela |

O workflow do n8n baixa os dois arquivos (nós "Baixar PDF 1" e "Baixar PDF 2") e anexa ambos; e-mails de departamento levam só 1. Use `--sem-nprinting` para gerar sem esse anexo (testes mais rápidos). Depende de `fato_gestao_diaria_dia.parquet` com o dia do ano anterior correspondente à data de referência; se faltar, aparece um aviso e o comparativo diário sai vazio.
