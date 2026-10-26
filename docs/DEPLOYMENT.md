# Deployment

**Status:** `docker-compose.yml` passes `docker compose config`, and the same steps the images perform (clean `pip install`, `alembic upgrade head` then uvicorn as a non-root user with `ENV=production`, nginx serving the built SPA with the repo's `nginx.conf`) were run and exercised by a 21-check browser suite. The **images themselves have not been built** (Docker Hub was unreachable from the build environment), and no hosted deployment has been tried. Expect to fix small things on first `docker compose up --build`.

## Option A: docker compose (single machine)

```bash
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD, SECRET_KEY (random, 32+ chars), DEMO_PASSWORD,
# and optionally LLM_PROVIDER / LLM_API_KEY / LLM_MODEL. Set ENV=production for real use.
docker compose up --build
```

- Web: http://localhost:8080 (nginx serves the SPA and proxies `/api/` to the API)
- API docs: http://localhost:8000/docs
- The API container runs `alembic upgrade head` on start, then uvicorn.
- Demo data: `docker compose exec api python -m app.seed`

## Option B: managed services

| Part | Suggested host | Settings |
|---|---|---|
| Postgres | any managed Postgres | copy its connection string into `DATABASE_URL` using the `postgresql+psycopg://` scheme |
| API | any container host (Render, Railway, Fly.io) from `backend/Dockerfile` | env vars from `.env.example`, `ENV=production`, `CORS_ORIGINS=https://your-frontend` |
| Frontend | any static host (Vercel, Netlify, Cloudflare Pages) | build `npm run build`, publish `dist/`, set `VITE_API_URL=https://your-api` at build time, add an SPA fallback to `index.html` |

## Production checklist

- [ ] Random `SECRET_KEY` (the app will refuse to start otherwise when `ENV=production`)
- [ ] HTTPS on both the API and the frontend
- [ ] `CORS_ORIGINS` set to the real frontend origin only
- [ ] `LLM_API_KEY` stored as a secret in the host, never in the repo or the frontend build
- [ ] Spending limit set at the LLM provider (rate limits here protect your key only per-process)
- [ ] Database backups
- [ ] Do not run `python -m app.seed` against a production database you care about: it deletes and recreates `demo@example.com`
- [ ] Run more than one API process only after moving the rate limiter to Redis (it is in memory)
