.PHONY: setup test lint verify dev dev-web test-python test-web lint-python lint-web

VENV := .venv
PY   := $(VENV)/bin/python
RUFF := $(VENV)/bin/ruff

setup:
	python -m venv $(VENV)
	$(PY) -m pip install -e ".[dev]"
	cd web && npm install

test-python:
	$(VENV)/bin/pytest tests/ -v

test-web:
	cd web && npm run test

lint-python:
	$(RUFF) check src tests

lint-web:
	cd web && npm run lint

test: test-python test-web

lint: lint-python lint-web

verify: lint test

dev:
	$(PY) -m legacy_modernizer.main

dev-web:
	cd web && npm run dev
