# Acompanhamento da Companhia — Relatório diário de gestão

Gera todos os dias, a partir de arquivos `.parquet`, o relatório de resultados do Grupo GTOP:
um PDF de 7 páginas (dia, mês e ano, por unidade e por departamento), o corpo do e-mail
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

> Com a IA ativa, cada execução gasta alguns centavos. Para mexer só no layout, use `--sem-ia`.

## Arquivos gerados (`data/output/`)

| Arquivo | O que é |
|---|---|
| `gestao_AAAAMMDD.pdf` | Relatório completo, 7 páginas (anexo do e-mail) |
| `email.html` | Corpo do e-mail — abra no navegador para conferir como fica |
| `briefing_AAAAMMDD.png` | Imagem do e-mail para enviar no WhatsApp (envie como **documento** para não perder nitidez) |
| `briefing_AAAAMMDD.json` | Texto do briefing escrito pela IA (resumo, pontos de atenção, ações) |
| `relatorio.html` | HTML intermediário do PDF (útil para depurar o layout) |
| `historico/AAAA-MM-DD.json` | "Foto" diária gravada a cada execução; alimenta a análise de tendência |
| `briefing_historico.json` | Temas já enviados nos últimos dias; evita que a IA repita o mesmo assunto |

Para começar limpo (ex.: ao entrar em produção, depois de testes), apague a pasta `historico/` e o arquivo `briefing_historico.json`.

## Arquivos de entrada (`data/input/`)

| Arquivo | Conteúdo |
|---|---|
| `fato_gestao_diaria_loja.parquet` | Venda, margem, meta, cupons e perda por unidade |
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

## Pendências

- **Meta total do mês e do ano:** a base traz meta futura (`FlagDiaRealizado = 0`) só no ano; o relatório usa a meta proporcional até a data.
- **Produção:** Dockerfile, leitura automática da pasta do coordenador e fluxo no n8n (agendamento e envio do e-mail com o PDF).
