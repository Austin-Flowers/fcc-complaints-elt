.PHONY: setup lint test demo run build docs airflow

export FCC_DATA_DIR ?= $(CURDIR)/data
export FCC_DUCKDB_PATH ?= $(FCC_DATA_DIR)/fcc.duckdb
DBT = uv run dbt
IN_DBT = --project-dir dbt --profiles-dir dbt

setup:  ## Install everything, Airflow included
	uv sync --group airflow

lint: export FCC_DUCKDB_PATH = :memory:
lint:
	uv run ruff check .
	uv run ruff format --check .
	cd dbt && uv run sqlfluff lint models tests
	cd snowflake && uv run sqlfluff lint .

test:
	uv run --group airflow pytest

demo docs: export FCC_DUCKDB_PATH = $(CURDIR)/data/demo.duckdb
demo:  ## Load the committed sample and build the marts, no network needed
	FCC_DATA_DIR=$(CURDIR)/sample uv run fcc-elt load --load-id 20261201T000000
	$(MAKE) build
	FCC_DATA_DIR=$(CURDIR)/sample uv run fcc-elt load --load-id 20261220T000000
	$(MAKE) build

run:  ## Load everything the FCC changed since the last run, check it, build the marts
	uv run fcc-elt run
	$(DBT) source freshness $(IN_DBT)
	$(MAKE) build

build:
	$(DBT) build --exclude-resource-type unit_test $(IN_DBT)

docs: demo  ## One HTML file, dbt/target/static_index.html
	$(DBT) docs generate --static $(IN_DBT)

airflow:  ## http://localhost:8097. With podman: make airflow COMPOSE=podman-compose
	$(or $(COMPOSE),docker compose) up --build
