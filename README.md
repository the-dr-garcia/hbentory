# HBntory: Inventory Management System

This is a multi-branch inventory system. It has two sides:
- **Backoffice:** for staff, with users and stock.
- **Client Web:** an AI chat where anyone can ask about products and stock.

## Quick start
```bash
cp .env.example .env        # set the passwords
docker compose up --build
```
| Service | URL |
|---|---|
| Product API (provided) | http://localhost:5001 |
| PostgreSQL | localhost:5432 |

## Docs
- [Task 0: Architecture & Planning](docs/00-architecture-and-planning.md)
- [Task 1: Database Design & Backoffice Foundation](docs/01-database-and-backoffice-foundation.md)

## Structure
```
backoffice/            FastAPI + SQLAlchemy + Alembic (DB layer done)
ai_service/            (pending)
product_mcp_server/    (pending)
client_web/            (pending)
docs/                  task docs
docker-compose.yml
```
