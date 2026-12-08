.PHONY: install dev-backend dev-frontend build check test docker-up docker-down

# pnpm (version pinned in frontend/package.json); falls back to Node's corepack when pnpm is not installed.
PNPM := $(shell command -v pnpm >/dev/null 2>&1 && echo pnpm || echo corepack pnpm)

install:
	cd backend && uv sync
	cd frontend && $(PNPM) install

dev-backend:
	cd backend && uv run learning-tracker serve --reload

dev-frontend:
	cd frontend && $(PNPM) run dev

build:
	cd frontend && $(PNPM) run build

test:
	cd backend && uv run pytest -q

check:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest -q
	cd frontend && $(PNPM) run lint && $(PNPM) run build

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down
