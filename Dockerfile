# TrustMed web app (FastAPI + the single-page chat UI).
# The knowledge graph lives in the separate Neo4j container (see docker-compose.yml);
# the FDA label index (data/processed/labels.sqlite) is mounted at run time.
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY trustmed ./trustmed
COPY web ./web
COPY kg ./kg

ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
CMD ["python", "-m", "trustmed.server"]
