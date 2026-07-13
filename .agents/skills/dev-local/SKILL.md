---
name: dev-local
description: Start, inspect, restart, or stop the Lexical local stack with scripts/dev-local.sh. Use for "start Lexical", "run locally", "local logs", or "restart the API".
---

# Lexical local stack

| Service | Command | Port | Depends on |
| --- | --- | --- | --- |
| PostgreSQL | Docker Compose | 5432 | Docker |
| MinIO/API console | Docker Compose | 9000/9001 | Docker |
| FastAPI | `.venv` uvicorn | 8000 | PostgreSQL, MinIO, migrations |
| Ingestion worker | `.venv` Python module | — | PostgreSQL, MinIO, migrations |
| React/Vite | npm | 5173 | FastAPI |

Prerequisites: Docker Desktop, tmux in WSL/Linux/macOS, Node.js 22, `.env`, `.venv`, and `frontend/node_modules`.

```bash
scripts/dev-local.sh migrate
scripts/dev-local.sh up
scripts/dev-local.sh status
scripts/dev-local.sh logs api
scripts/dev-local.sh restart web
scripts/dev-local.sh attach
scripts/dev-local.sh down
scripts/dev-local.sh down --all
```

If a port is occupied, stop the other process before `up`. If a tmux window exited, inspect `logs <name>` and use `restart <name>`. `down --all` preserves database and object-storage volumes.
