.PHONY: help setup backend frontend docker-up docker-down keys migrate

help:
	@echo "BeeWise Development Commands"
	@echo ""
	@echo "  make setup        - Initial setup (install deps, create DB)"
	@echo "  make keys         - Generate encryption and JWT keys"
	@echo "  make migrate      - Run database migrations"
	@echo "  make backend      - Start backend server"
	@echo "  make frontend     - Start frontend server"
	@echo "  make docker-up    - Start PostgreSQL and Redis in Docker (macOS and Linux)"
	@echo "  make docker-down  - Stop Docker services"

setup:
	@echo "Setting up BeeWise..."
	@echo "Creating database..."
	createdb beewise || echo "Database may already exist"
	@echo "Installing backend dependencies..."
	cd backend && pip install -r requirements.txt
	@echo "Installing frontend dependencies..."
	cd frontend && npm install
	@echo "Setup complete! Run 'make keys' to generate security keys."

keys:
	@cd backend && python3 scripts/generate_keys.py

migrate:
	@cd backend && alembic upgrade head

backend:
	@cd backend && uvicorn app.main:app --reload --port 8000

frontend:
	@cd frontend && npm run dev

docker-up:
	@bash -c '. scripts/platform.sh && compose up -d && print_docker_backend_env'

docker-down:
	@bash -c '. scripts/platform.sh && compose down'
