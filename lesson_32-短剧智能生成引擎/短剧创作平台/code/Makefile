SHELL := /bin/sh
CODE_ROOT := $(CURDIR)
WORKSPACE_ROOT := $(abspath $(CODE_ROOT)/..)
RUNTIME_DIR ?= $(WORKSPACE_ROOT)/runtime
E2E_RUNTIME_DIR := $(RUNTIME_DIR)/var/e2e
E2E_DATABASE_URL := sqlite:///$(E2E_RUNTIME_DIR)/app.db
E2E_STORAGE_DIR := $(E2E_RUNTIME_DIR)/storage

# 运行数据统一放在工程目录外的 runtime/，避免源码区与可变数据混在一起。
export DATABASE_URL ?= sqlite:///$(RUNTIME_DIR)/var/app.db
export STORAGE_DIR ?= $(RUNTIME_DIR)/var/storage
export GENERATION_MODE ?= mock
API_PORT ?= 8000

.PHONY: dev dev-api dev-web db seed contracts test-api test-web e2e-reset e2e-api e2e check

dev:
	$(MAKE) -j2 dev-api dev-web

dev-api:
	cd apps/api && poetry run uvicorn app.main:app --reload --host 0.0.0.0 --port $(API_PORT)

dev-web:
	npm --prefix apps/web run dev

db:
	cd apps/api && poetry run alembic upgrade head

seed: db
	cd apps/api && poetry run python -m app.seed

contracts:
	cd apps/api && poetry run python ../../scripts/export_openapi.py
	npx --yes openapi-typescript@7.13.0 --enum packages/contracts/openapi.json -o packages/contracts/src/types.ts

test-api:
	cd apps/api && GENERATION_MODE=mock poetry run pytest -q

test-web:
	npm --prefix apps/web run test

e2e-reset:
	rm -rf "$(E2E_RUNTIME_DIR)"

e2e-api: seed
	cd apps/api && poetry run uvicorn app.main:app --host 127.0.0.1 --port $(API_PORT)

e2e: e2e-reset
	DATABASE_URL="$(E2E_DATABASE_URL)" STORAGE_DIR="$(E2E_STORAGE_DIR)" \
	npm --prefix apps/web run e2e

check: test-api
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run lint
	$(MAKE) test-web
