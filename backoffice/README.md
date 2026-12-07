# Backoffice

Server-rendered FastAPI + Jinja2 app on SQLAlchemy 2.0 and Alembic. See docs/01 (database) and docs/02 (web app).

## Layout

```
app/
  main.py                    app factory: session middleware, routers, error pages
  deps.py                    DB session, current user, role guards, CSRF
  templating.py              Jinja2 setup, flash messages
  routes/                    auth, admin (users), stock
  templates/, static/        pages and stylesheet
  config.py                  settings from env vars
  db.py                      engine, session, Base (with a naming convention)
  models.py                  Branch, User, Stock
  security.py                argon2id hash and verify
  services/product_client.py Product API client
  services/stock_service.py  stock rules (validation and authorization)
  services/user_service.py   login and user management rules
alembic/versions/            migrations (0001_initial_schema)
scripts/seed.py              idempotent seed (seed_data.json)
scripts/readonly_role.py     read-only DB role for the MCP server's stock tools (MCP_DB_PASSWORD)
tests/                       pytest suite (SQLite in memory)
```

## Run with Docker

From the repo root:

```bash
cp .env.example .env    # then set the passwords
docker compose up --build
```

`backoffice-migrate` runs `alembic upgrade head` and then the seed. Then `backoffice` serves http://localhost:8000.

## Run locally

```bash
pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg://hbntory:change-me@localhost:5433/hbntory   # the compose DB
export PRODUCT_API_URL=http://localhost:5001
export ADMIN_PASSWORD=...  DEMO_USER_PASSWORD=...
alembic upgrade head
python -m scripts.seed          # add --skip-product-check if the Product API is down
export SESSION_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
uvicorn app.main:app --reload   # http://localhost:8000
pytest -q
```
