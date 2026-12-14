FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    TZ=America/Sao_Paulo \
    PLAYWRIGHT_CHANNEL= \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# fontes (o PDF usa Noto Sans), fuso horario e curl para o healthcheck
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-noto-core tzdata curl libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium

COPY app ./app
COPY gerar_relatorio.py servidor.py portal.py telegram_bot.py enviar_telegram.py enviar_manifesto.py ./

# data/input (bases do coordenador) e data/output (arquivos gerados) entram por volume
RUN mkdir -p data/input data/output

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD curl -fs http://localhost:8000/saude || exit 1

CMD ["uvicorn", "servidor:app", "--host", "0.0.0.0", "--port", "8000"]
