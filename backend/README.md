# BeeWise Backend

FastAPI backend for Plaid integration.

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Create `.env` file (see `.env.example`)

3. Generate encryption key:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

4. Create database:
```bash
createdb beewise
```

5. Run migrations:
```bash
alembic upgrade head
```

## Development

Run server (from the `backend` folder):
```bash
uvicorn app.main:app --reload --port 8000
```
If you get `uvicorn: command not found`, use:
```bash
python -m uvicorn app.main:app --reload --port 8000
```

Run Celery worker:
```bash
celery -A app.worker worker --loglevel=info
```

## API Docs

Visit http://localhost:8000/docs for interactive API documentation.

