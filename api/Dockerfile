FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/srv/nexo

WORKDIR /srv/nexo
RUN groupadd --system nexo && useradd --system --gid nexo --create-home nexo
COPY . .
RUN pip install --no-cache-dir . && mkdir -p /srv/nexo/.dev-keys && chown -R nexo:nexo /srv/nexo
USER nexo
EXPOSE 8000

# Only the migration process receives the owner URL as DATABASE_URL.
CMD ["sh", "-c", ": \"${MIGRATION_DATABASE_URL:?Set MIGRATION_DATABASE_URL}\"; DATABASE_URL=\"$MIGRATION_DATABASE_URL\" alembic upgrade head && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000"]
