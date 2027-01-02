FROM python:3.14.11-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FLASK_SKIP_DOTENV=1
WORKDIR /app

FROM base AS build
COPY requirements.txt requirements-hosted.txt ./
RUN python -m venv /opt/runtime \
    && /opt/runtime/bin/pip install --no-cache-dir --only-binary=:all: -r requirements-hosted.txt \
    && /opt/runtime/bin/pip check
COPY backend/*.py backend/
COPY backend/services/*.py backend/services/
COPY backend/migrations/*.sql backend/migrations/
COPY backend/questions/DBMS.json backend/questions/DS.json backend/questions/Java.json backend/questions/python.json backend/questions/
COPY frontend/ frontend/
RUN /opt/runtime/bin/python -m backend.install_vision && /opt/runtime/bin/python -m backend.bundle

FROM base AS runtime
ENV PATH=/opt/runtime/bin:$PATH AUTH_MODE=oidc DB_POOL_SIZE=4
COPY --from=build /opt/runtime /opt/runtime
COPY --from=build /app/backend backend/
COPY --from=build /app/dist/frontend frontend/
COPY --from=build /app/.cache/camera .cache/camera/
COPY deploy/gunicorn.conf.py LICENSE ./
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-m", "backend.probe"]
CMD ["gunicorn", "-c", "gunicorn.conf.py", "backend.wsgi:app"]
