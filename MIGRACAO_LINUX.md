# Migração para o servidor Linux (produção)

Visão geral: o servidor Linux monta a pasta do coordenador (CIFS), o Docker roda 2 serviços
(`relatorios` = API e `telegram` = bot) e o n8n chama a API todo dia às 06:00 e envia os e-mails.

```
servidor do coordenador (SMB) ──CIFS──► /DKR/volumes/scripts/MOUNT-BI (no host Linux, 1 vez só)
                                              │ (este projeto: só leitura)
n8n 06:00 ──HTTP──► container "relatorios" ◄──┘   gera PDF + e-mail + texto da IA
   └─► envia e-mails (e PDF)                      container "telegram-bot" (perguntas + /relatorio)
```

## Etapa 1 — Montar a pasta do servidor de arquivos (CIFS), uma vez só

**Padrão adotado: uma única montagem no host, em `/DKR/volumes/scripts/MOUNT-BI`, usada por todos os projetos**,
com permissão de **leitura e escrita**. Cada projeto aponta (no `.env`) para a subpasta de que precisa.
Montar de novo para cada projeto geraria credenciais duplicadas (e senhas para trocar em vários lugares).

Como o compartilhamento é de leitura e escrita, a proteção fica **em cada projeto**, no `docker-compose.yml`:
- projeto que só consome dados (este): `- ${DADOS_BI}/gestao_diaria:/app/data/fato:ro` (o container não consegue alterar nada);
- projeto que precisa salvar arquivos: mesma linha **sem** `:ro` (ou aponte só para a subpasta dele).

Cuidados:
- `MOUNT-BI` fica **fora** das pastas dos projetos e do git (nunca clone um projeto dentro dela).
- Prefira uma **conta de serviço** (ex.: `svc_bi`) criada pela TI, com senha que não expira e permissão só nas pastas
  necessárias, em vez da sua conta pessoal. Assim a troca da sua senha não derruba os projetos.

### Passo a passo

1. Veja o que já existe: `mount | grep cifs` e `cat /etc/fstab`. Se já estiver montado, pule para a Etapa 2.
2. Instale e crie a pasta (use `sudo`):
   ```bash
   sudo apt install -y cifs-utils
   sudo mkdir -p /DKR/volumes/scripts/MOUNT-BI      # MOUNT-BI é o ponto de montagem
   ```
3. Crie o arquivo de credenciais (**é o único lugar onde a senha fica guardada**):
   ```bash
   sudo nano /root/.smb_mount_bi
   ```
   ```
   username=USUARIO_DE_REDE
   password=SENHA
   domain=DOMINIO
   ```
   ```bash
   sudo chmod 600 /root/.smb_mount_bi
   sudo chown root:root /root/.smb_mount_bi
   ```
4. Descubra o seu usuário/grupo no Linux (dono dos arquivos criados): `id` mostra `uid=` e `gid=`
   (se os containers rodam como root, o `uid=0` também funciona; use o do usuário que administra o Docker).
5. Acrescente ao `/etc/fstab` (**uma única linha**; troque `IP`, `COMPARTILHAMENTO`, `1000`):
   ```
   //IP_DO_SERVIDOR/COMPARTILHAMENTO  /DKR/volumes/scripts/MOUNT-BI  cifs  credentials=/root/.smb_mount_bi,rw,uid=1000,gid=1000,file_mode=0664,dir_mode=0775,iocharset=utf8,vers=3.0,_netdev,nofail,x-systemd.automount  0  0
   ```
   - `rw` = leitura e escrita (`file_mode`/`dir_mode` definem as permissões vistas no Linux);
   - `_netdev,nofail` = não trava o boot se a rede cair; `x-systemd.automount` = monta no primeiro acesso.
6. Ative e teste:
   ```bash
   sudo systemctl daemon-reload
   sudo mount -a
   ls /DKR/volumes/scripts/MOUNT-BI                         # deve listar as pastas/arquivos
   touch /DKR/volumes/scripts/MOUNT-BI/SUBPASTA/teste.txt && rm /DKR/volumes/scripts/MOUNT-BI/SUBPASTA/teste.txt
   ```
   Se o `touch` falhar com "Permission denied", a permissão de **escrita** precisa ser liberada pela TI para o usuário de rede
   (ela é controlada no servidor de arquivos, não no Linux). Se a montagem der erro de versão, tente `vers=2.1`.

### Como trocar a senha de acesso

A senha existe em **um lugar só**: `/root/.smb_mount_bi`. Quando ela mudar:
1. Edite o arquivo e altere a linha `password=`:
   ```bash
   sudo nano /root/.smb_mount_bi
   ```
2. Remonte para a nova senha valer (a montagem atual continua com a senha antiga em memória até ser refeita):
   ```bash
   docker ps                                   # veja quais containers usam a pasta
   sudo umount /DKR/volumes/scripts/MOUNT-BI   # se disser "target is busy": pare os containers antes (docker compose down) ou use: sudo umount -l ...
   ls /DKR/volumes/scripts/MOUNT-BI            # o acesso remonta sozinho (automount); confira que lista normalmente
   ```
3. Reinicie os containers que usam a pasta (senão podem ficar com "Stale file handle"): `docker compose restart` em cada projeto.

**Atenção:** se a senha mudar no servidor e o arquivo **não** for atualizado, nada quebra na hora, mas na próxima remontagem
(ou no reboot) o acesso falha. Pior: tentativas seguidas com senha errada podem **bloquear a conta** de rede.
Por isso a conta de serviço com senha estável é o ideal. Nunca coloque a senha em `docker-compose.yml`, `.env` de projeto ou no git.

## Etapa 2 — Baixar o projeto

A pasta já existe; entre nela e clone **dentro** dela (o `.` no fim):
```bash
cd /caminho/da/pasta/do/projeto
git clone https://github.com/gtopdata/acompanhamento_companhia.git .
git checkout main        # ou develop, conforme onde está a versão final
```
- O repositório é privado: o Git pedirá usuário e **token de acesso pessoal** do GitHub (Settings > Developer settings > Tokens, permissão só de leitura do repositório) no lugar da senha.
- Antes, no seu PC, confirme que a versão que quer em produção foi enviada: `git push origin develop` e, se for usar a `main`, faça o merge. O repositório remoto só tinha a `main`.
- Atualizar depois: `git pull && docker compose up -d --build`.

## Etapa 3 — Configurar o `.env`

```bash
cp .env.exemplo .env
nano .env
chmod 600 .env
```
Preencha (**o `.env` nunca vai para o git**):
- `ANTHROPIC_API_KEY`, `API_TOKEN` (invente uma senha longa).
- `DADOS_BI=/DKR/volumes/scripts/MOUNT-BI/analytics` (o compartilhamento montado; o projeto usa `\\BI\analytics\gestao_diaria` para as tabelas fato e `\\BI\analytics\dimensao_publica` para as dimensões, ambas montadas só para leitura).
- `EMAIL_TESTE=seu@email` (**mantenha no começo**, assim nada vai para outras pessoas) e `EMAILS_DIRETORIA=...`.
- `TELEGRAM_BOT_TOKEN` e `TELEGRAM_IDS_AUTORIZADOS`.
- Confira: `ls /DKR/volumes/scripts/MOUNT-BI/analytics/gestao_diaria` e `.../dimensao_publica` mostram os `.parquet`
  (`fato_gestao_diaria_loja.parquet`, `fato_gestao_diaria_loja_dpto.parquet`, `dim_unidade.parquet` etc.).
- **Arquivos de configuração (não vão para o git):** crie `data/input` no servidor e copie do seu PC os logos
  (`logo.png`, `logo redetop.png`, `logo preceiro.png`) e `departamentos.json` (e `gerentes.json`, se for enviar por unidade):
  ```bash
  mkdir -p data/input
  # no seu PC (PowerShell), na pasta do projeto:
  scp data\input\logo*.png data\input\departamentos.json USUARIO@IP_DO_SERVIDOR:/CAMINHO/DO/PROJETO/data/input/
  ```

## Etapa 4 — Subir os containers

```bash
docker compose up -d --build        # na 1ª vez demora (baixa Chromium e fontes)
docker compose ps                    # os dois devem estar "Up"
docker compose logs -f relatorios    # Ctrl+C para sair
```
Para o n8n alcançar a API, escolha **uma** opção no `docker-compose.yml`:
- **Mesma rede do n8n (recomendado):** `docker network ls` para achar a rede do n8n; no compose, descomente `networks:` (nos dois pontos) e coloque o nome. A URL no n8n fica `http://relatorios:8000`.
- **Porta no host:** descomente `ports: - "127.0.0.1:8000:8000"`; a URL fica `http://IP-DO-SERVIDOR:8000` (use o IP/host do servidor, não `localhost`, se o n8n estiver em container).

Teste: `docker compose exec relatorios curl -s localhost:8000/saude` deve responder `{"status":"ok"}`.

## Etapa 5 — Teste manual da geração (sem n8n)

```bash
docker compose exec relatorios python gerar_relatorio.py --modelo diretoria
ls data/output | tail
```
Gera PDF + e-mail + texto da IA (~R$ 0,05). Confira o PDF (copie com `scp` para seu PC).

## Etapa 6 — n8n às 06:00

1. n8n > Workflows > *Import from file* > `n8n/workflow_relatorios_gtop.json`.
2. Nos 2 nós HTTP troque `TROQUE_PELO_API_TOKEN` pelo `API_TOKEN` do `.env` e ajuste a URL da API (Etapa 4).
3. No nó **Enviar e-mail**, escolha a credencial SMTP e o remetente.
4. **Fuso horário:** o workflow já traz `America/Sao_Paulo`. Confira também no n8n a variável `GENERIC_TIMEZONE=America/Sao_Paulo` (senão 06:00 pode virar 06:00 UTC = 03:00).
5. Clique em **Execute workflow** (com `EMAIL_TESTE` preenchido): chega 1 e-mail `[TESTE]` só para você.
6. Em *Settings* do workflow, configure um *Error workflow* que avise (e-mail/Telegram) se algo falhar.
7. Quando tudo estiver certo: esvazie `EMAIL_TESTE` no `.env`, `docker compose up -d` (recarrega) e **ative** o workflow.

**Importante:** o coordenador precisa atualizar as bases **antes das 06:00**. Se a base não foi atualizada no dia,
a API responde erro 412 e o workflow falha, em vez de mandar números velhos (e o Error workflow avisa você).

## Etapa 7 — Telegram

O container `telegram-bot` já sobe junto. Confira: `docker compose logs telegram` (deve mostrar "Bot @IAGtop_bot em execucao").
**Pare o bot do seu PC** (feche o `.bat`): dois bots com o mesmo token brigam entre si.
Para receber o PDF todo dia no celular, adicione ao final do workflow do n8n o nó **Telegram > Send Document**
(mesmo token do bot) ou rode `docker compose exec telegram python enviar_telegram.py --enviar` depois da geração.

## Rotina e problemas comuns

| Situação | O que fazer |
|---|---|
| Ver o que aconteceu | `docker compose logs --tail 100 relatorios` |
| Atualizar o código | `git pull && docker compose up -d --build` |
| Mudou o `.env` | `docker compose up -d` |
| Após reiniciar o servidor, os containers veem a pasta vazia | O `x-systemd.automount` evita isso na maioria dos casos; se ocorrer, `docker compose restart` |
| `ls /DKR/volumes/scripts/MOUNT-BI` vazio ou "Stale file handle" | `sudo umount -l /DKR/volumes/scripts/MOUNT-BI && sudo mount -a`; reinicie os containers |
| Container não vê os arquivos novos | Ele lê a pasta montada em tempo real; confira `ls` dentro: `docker compose exec relatorios ls /app/data/input` |
| Erro 412 no n8n | Base do dia não atualizada (proteção); confira com o coordenador |
| Histórico dos relatórios | Fica em `./data/output` (inclui `briefing_historico.json`); faça backup se quiser mantê-lo |
