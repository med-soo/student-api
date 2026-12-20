FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY index.html .

# À fournir au lancement : ADMIN_USERNAME, ADMIN_PASSWORD et une SECRET_KEY stable.
# Pour un déploiement HTTPS, définir aussi SESSION_COOKIE_SECURE=true.

# La base SQLite est stockée dans /data (à monter en volume)
RUN mkdir /data
ENV DATABASE_URL=sqlite:////data/students.db

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health')" || exit 1

# Un seul worker : SQLite n'aime pas les écritures concurrentes
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "4", "app:app"]
