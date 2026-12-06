.PHONY: install dev-backend dev-frontend build check test docker-up docker-down

install:
	cd backend && uv sync
	cd frontend && npm install

dev-backend:
	cd backend && uv run learning-tracker serve --reload

dev-frontend:
	cd frontend && npm run dev

build:
	cd frontend && npm run build

test:
	cd backend && uv run pytest -q

check:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest -q
	cd frontend && npm run lint && npm run build

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down
