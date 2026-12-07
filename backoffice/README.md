# Backoffice

Python, SQLAlchemy 2.0 and Alembic. The web app (FastAPI + Jinja2) comes in Task 2.

## Layout

```
app/
  config.py                  settings from env vars
  db.py                      engine, session, Base (with a naming convention)
  models.py                  Branch, User, Stock
  security.py                argon2id hash and verify
  services/product_client.py Product API client
  services/stock_service.py  stock rules (validation and authorization)
alembic/versions/            migrations (0001_initial_schema)
scripts/seed.py              idempotent seed (seed_data.json)
tests/                       pytest suite (SQLite in memory)
```

## Run with Docker

From the repo root:

```bash
cp .env.example .env    # then set the passwords
docker compose up --build
```

`backoffice-migrate` runs `alembic upgrade head` and then the seed.

## Run locally

```bash
pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg://hbntory:change-me@localhost:5432/hbntory
export PRODUCT_API_URL=http://localhost:5001
export ADMIN_PASSWORD=...  DEMO_USER_PASSWORD=...
alembic upgrade head
python -m scripts.seed          # add --skip-product-check if the Product API is down
pytest -q
```
