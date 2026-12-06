FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY backend ./backend
RUN pip install --no-cache-dir . && useradd --system --create-home app && mkdir -p /app/data && chown app:app /app/data
EXPOSE 8000
# Starts as root only to hand the data volume to the app user, then runs as that user.
CMD ["sh","-c","chown -R app:app /app/data && exec setpriv --reuid=app --regid=app --init-groups sh -c 'alembic -c backend/alembic.ini upgrade head && exec uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000'"]
