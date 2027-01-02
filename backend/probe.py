"""Container-local probe. Use the configured host without following redirects or using proxies."""

from http.client import HTTPConnection
import os
from urllib.parse import urlsplit


def probe(path):
    connection = HTTPConnection("127.0.0.1", 8000, timeout=3)
    try:
        host = urlsplit(os.environ["PUBLIC_ORIGIN"]).netloc
        connection.request("GET", path, headers={"Host": host})
        return connection.getresponse().status
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(0 if probe("/health/live") == 200 else 1)
