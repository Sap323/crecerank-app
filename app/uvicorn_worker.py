"""
Worker Gunicorn → Uvicorn con mismo criterio que `uvicorn --forwarded-allow-ips='*'`
(Render/proxy delante del contenedor).
"""
from uvicorn.workers import UvicornWorker


class CreceRankUvicornWorker(UvicornWorker):
    CONFIG_KWARGS = {
        **UvicornWorker.CONFIG_KWARGS,
        "proxy_headers": True,
        "forwarded_allow_ips": "*",
    }
