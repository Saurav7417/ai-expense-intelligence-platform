"""Regenerates docs/openapi.json and docs/API.md from the live FastAPI app (so docs can't drift)."""
import json
from pathlib import Path

from app.main import app

docs = Path(__file__).resolve().parents[2] / "docs"
spec = app.openapi()
(docs / "openapi.json").write_text(json.dumps(spec, indent=2))
lines = ["# API reference", "", "Generated from the running app by `backend/scripts/export_openapi.py`. "
         "Interactive docs: `/docs` (Swagger UI) and `/redoc` when the API is running. "
         "All routes except register, login, `/api/meta` and `/health` need `Authorization: Bearer <token>`.", "",
         "| Method | Path | Summary / function | Auth |", "|---|---|---|---|"]
public = {"/api/auth/register", "/api/auth/login", "/api/meta", "/health"}
for path, ops in spec["paths"].items():
    for method, op in ops.items():
        lines.append(f"| {method.upper()} | `{path}` | {op.get('summary', '')} | {'no' if path in public else 'yes'} |")
(docs / "API.md").write_text("\n".join(lines) + "\n")
print(f"{sum(len(o) for o in spec['paths'].values())} endpoints documented")
