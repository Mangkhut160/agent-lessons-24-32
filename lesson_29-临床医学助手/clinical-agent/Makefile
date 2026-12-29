.PHONY: install test unit integration lint smoke api web check

install:
	python -m pip install -e ".[dev]"

test:
	python -m pytest

unit:
	python -m pytest tests/unit

integration:
	python -m pytest tests/integration

lint:
	python -m ruff check .

smoke:
	clinical-agent smoke

api:
	clinical-agent serve --reload

web:
	clinical-agent web

check: lint test
