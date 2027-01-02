"""A starting profile for one private Linux replica behind a managed HTTPS ingress."""

import os

bind = "0.0.0.0:8000"
workers = int(os.getenv("WEB_CONCURRENCY", "2"))
if not 1 <= workers <= 16:
    raise RuntimeError("WEB_CONCURRENCY must be between 1 and 16.")
worker_class = "gthread"
threads = 4
preload_app = False
reload = False
timeout = 60
graceful_timeout = 60
keepalive = 5
max_requests = 3000
max_requests_jitter = 300
# Flask emits only allowlisted fields. Never log a raw OIDC callback URL.
accesslog = None
errorlog = "-"
forwarded_allow_ips = ""
