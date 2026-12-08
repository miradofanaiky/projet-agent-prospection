# Conteneur Cloud v2 — Agent IA Prospection B2B (Streamlit + Serveur MCP + PostgreSQL)
# Compatible Google Cloud Run, Render.com et tout hébergeur Docker standard.
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8501

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8501

CMD ["sh", "-c", "streamlit run app.py --server.headless=true --server.address=0.0.0.0 --server.port=${PORT:-8501} --browser.gatherUsageStats=false"]
