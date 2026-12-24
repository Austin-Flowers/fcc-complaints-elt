# One environment for Airflow, dbt and the loader, installed from the same uv.lock that CI tests.
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    AIRFLOW_HOME=/opt/airflow

RUN useradd --create-home --uid 1000 airflow \
    && mkdir -p /opt/airflow/logs /opt/fcc /opt/venv /data \
    && chown -R airflow /opt/airflow /opt/fcc /opt/venv /data
USER airflow
WORKDIR /opt/fcc

# Dependencies first: they change less often than the code, so this layer stays cached.
COPY --chown=airflow pyproject.toml uv.lock ./
RUN uv sync --frozen --no-default-groups --group dbt --group airflow --no-install-project

COPY --chown=airflow README.md ./
COPY --chown=airflow src ./src
COPY --chown=airflow dbt ./dbt
COPY --chown=airflow dags ./dags
RUN uv sync --frozen --no-default-groups --group dbt --group airflow --no-editable
