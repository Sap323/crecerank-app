# Gunicorn: 1 worker Uvicorn + reciclado periódico para liberar RSS (Python).
# Ver comentarios en render.yaml y .env.example (GUNICORN_*).
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
worker_class = "app.uvicorn_worker.CreceRankUvicornWorker"
workers = int(os.environ.get("WEB_CONCURRENCY", "1"))

max_requests = int(os.environ.get("GUNICORN_MAX_REQUESTS", "600"))
max_requests_jitter = int(os.environ.get("GUNICORN_MAX_REQUESTS_JITTER", "100"))

# Cierre ordenado del worker; scans en daemon thread pueden cortarse si coincide el reciclado
# (mitigado con max_requests alto).
graceful_timeout = int(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "120"))
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "300"))

keepalive = int(os.environ.get("GUNICORN_KEEPALIVE", "5"))

accesslog = "-"
errorlog = "-"
capture_output = True
