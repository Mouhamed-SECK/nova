# Étape 7 · l'image de Nova (Cloud Run, ou tout hébergeur de conteneurs).
# 1) le centre d'aide de Kixora, construit en pages statiques
FROM python:3.12-slim AS aide
RUN pip install --no-cache-dir "mkdocs-material>=9.6,<10"
COPY docs-kixora /docs
RUN cd /docs && mkdocs build --strict -d /site

# 2) l'application
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY nova nova
COPY data/catalog.json data/catalog.json
COPY docs-kixora/docs docs-kixora/docs
COPY --from=aide /site docs-kixora/site
RUN useradd --create-home nova
USER nova
# Cloud Run donne le port dans $PORT ; les secrets arrivent par l'environnement (Secret Manager), jamais dans l'image.
# exec : uvicorn reçoit lui-même le signal d'arrêt de Cloud Run et ferme proprement le pool de connexions (10 s accordées).
# --forwarded-allow-ips='*' : seul le frontal de Google atteint le conteneur sur Cloud Run (ailleurs, mettre l'adresse du proxy).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*' --timeout-graceful-shutdown 8"]
