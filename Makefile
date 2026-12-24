# vkata developer commands. Everything runs in Docker, so the only host requirements are
# Docker Desktop and make (Windows: `winget install ezwinports.make`).
# Python and Node tools run in containers because Windows Smart App Control blocks some native
# wheels/binaries on this machine (ADR 0004).

COMPOSE  := docker compose
TOOLS    := $(COMPOSE) --profile tools run --rm tools
WEBTOOLS := $(COMPOSE) --profile tools run --rm --no-deps web-tools
NEXTTOOLS := $(COMPOSE) --profile tools run --rm --no-deps web-next-tools

.PHONY: help up down logs ps migrate test test-py test-web lint lint-py lint-web \
        typecheck typecheck-py typecheck-web fmt tunnel tools-build check \
        web-next-dev web-next-build test-web-next lint-web-next typecheck-web-next

help:
	@echo "make up         build and start every service, wait until healthy"
	@echo "make down       stop everything (data volumes are kept)"
	@echo "make logs       follow logs (S=api to pick one service)"
	@echo "make migrate    apply database migrations (alembic upgrade head)"
	@echo "make test       python + web tests"
	@echo "make lint       ruff + eslint"
	@echo "make typecheck  mypy (strict) + tsc"
	@echo "make fmt        auto-format and auto-fix lint issues"
	@echo "make tunnel     public HTTPS/WSS URLs for Plivo via ngrok"
	@echo "make check      lint + typecheck + test (what CI runs)"
	@echo "make web-next-build  rebuild and restart the web app on :5174"
	@echo "make web-legacy     start the old web app (backup) on :5176"
	@echo "make web-next-dev    web app with hot reload on :5175"

up:
	-$(COMPOSE) --profile legacy rm -sf web
	$(COMPOSE) up -d --build --wait

down:
	$(COMPOSE) --profile tools --profile legacy down

logs:
	$(COMPOSE) logs -f --tail 200 $(S)

ps:
	$(COMPOSE) ps

migrate:
	$(COMPOSE) run --rm --no-deps api alembic upgrade head

tools-build:
	$(COMPOSE) --profile tools build tools web-tools web-next-tools

test: test-py test-web test-web-next
test-py:
	$(TOOLS) pytest
test-web:
	$(WEBTOOLS) npm test

lint: lint-py lint-web lint-web-next
lint-py:
	$(TOOLS) sh -c "ruff check . && ruff format --check ."
lint-web:
	$(WEBTOOLS) npm run lint

typecheck: typecheck-py typecheck-web typecheck-web-next
typecheck-py:
	$(TOOLS) mypy apps/api/app apps/worker/worker apps/voice-engine/voice_engine packages/shared-schemas/src
typecheck-web:
	$(WEBTOOLS) npm run typecheck

test-web-next:
	$(NEXTTOOLS) npm test
lint-web-next:
	$(NEXTTOOLS) npm run lint
typecheck-web-next:
	$(NEXTTOOLS) npm run typecheck

# The web app (web-next). Built image on :5174 and :5173; dev server with hot reload on :5175.
web-next-build:
	$(COMPOSE) up -d --build --wait web-next
web-next-dev:
	$(COMPOSE) --profile tools run --rm --no-deps --service-ports web-next-tools npm run dev

# The old web app is a backup: it never starts by itself.
web-legacy:
	$(COMPOSE) --profile legacy up -d --build --wait web

fmt:
	$(TOOLS) sh -c "ruff check --fix . && ruff format ."

check: lint typecheck test

# ngrok must be installed and logged in once (`ngrok config add-authtoken <token>`).
tunnel:
	python scripts/tunnel.py
