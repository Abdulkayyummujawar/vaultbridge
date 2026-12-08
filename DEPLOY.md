# Deploying VaultBridge on Vercel (services)

One repository, two services, one public domain:

| Service | Root | Framework | Public at |
| --- | --- | --- | --- |
| `vaultbridge-auth-ui` | `VaultBridge-auth-ui` | `vite` | `/` (the SPA) |
| `app` | `.` | `fastapi` | `/api/*`, `/health`, `/ready`, `/docs`, `/redoc`, `/openapi.json`, `/static/*`, `/app` |

Routing lives in [`vercel.json`](./vercel.json). The two services are wired only through the
browser: the SPA calls the API at the relative path `/api/v1/...`, which the top-level rewrite
`/api/(.*)` forwards to the `app` service. Because nothing calls another service **server-to-server**,
**no service bindings are used**.

Build output is reconciled in [`VaultBridge-auth-ui/vite.config.ts`](./VaultBridge-auth-ui/vite.config.ts):
when Vercel builds (`VERCEL=1`) the SPA is emitted to `dist/` with root-relative `/assets/...` URLs;
locally it still builds into `app/static/spa/` and is served from `/static/spa/`.

Run the whole project locally with `vercel dev`.

## Required environment variables (set in the Vercel project)

The `app` service refuses to boot with `ENVIRONMENT=production` unless the production
guards in [`app/core/config.py`](./app/core/config.py#L112-L123) are satisfied. Set these:

| Variable | Required | Notes |
| --- | --- | --- |
| `ENVIRONMENT` | yes | `production`. Setting anything else skips the production guards (not recommended for a live deploy). |
| `JWT_SECRET` | yes | ≥ 32 chars. Generate with `openssl rand -hex 32`. |
| `DATABASE_URL` | yes | Postgres, async driver, e.g. `postgresql+asyncpg://user:pass@host:5432/db`. **SQLite does not persist on serverless.** Use Vercel Postgres / Neon / Supabase. |
| `TELEGRAM_BOT_TOKEN` | yes | Storage provider credential (required by the production guard). |
| `TELEGRAM_CHAT_ID` | yes | Storage provider chat id (required by the production guard). |
| `DEFAULT_PROVIDER` | yes | `telegram` in production. The `local` provider writes to disk and does not persist on Vercel. |
| `CORS_ORIGINS` | yes | Must be set explicitly in production. Same-origin requests need none, so set it to your deployment origin, e.g. `https://<your-project>.vercel.app`. |
| `REDIS_URL` | if rate limiting is on | Broker/cache for rate limiting. Use a managed Redis (Upstash, etc.). |
| `AUTO_CREATE_TABLES` | recommended | `true` to create tables on boot, or run `alembic upgrade head` against your Postgres before the first request. |

Recommended for serverless:

| Variable | Value | Why |
| --- | --- | --- |
| `STAGING_DIR` | `/tmp/vaultbridge-staging` | Vercel's filesystem is read-only except `/tmp`; the default `/var/lib/vaultbridge/staging` is not writable. |
| `INLINE_ASSEMBLY` | `true` | Long-running Celery workers can't run on serverless functions; assemble chunks inline. |
| `RATE_LIMIT_ENABLED` | `true` + `REDIS_URL` | Keep limiting, backed by managed Redis (needs `REDIS_URL`). |

## Notes / limits

- **Serverless storage**: `local` provider and SQLite only work locally. Production needs a managed
  Postgres and the `telegram` provider.
- **Background workers**: Celery/Redis workers are not supported by Vercel services. Keep
  `INLINE_ASSEMBLY=true`, or move workers to a separate platform.
