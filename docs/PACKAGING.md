# Packaging and deployment

## Current package scope

The current repository contains the B01 API/domain foundation. It does **not** yet contain the complete customer web app, admin console, supplier adapters, live inventory verification, or a standalone desktop UX. Packages produced from this revision must therefore be labelled as API/foundation packages.

## Source ZIP

The GitHub Actions workflow named **Package** creates a source archive artifact. Run it manually from Actions, or push a version tag such as `v0.1.0`. The workflow artifact is named `kl-stay-finder-ai-source`.

A GitHub-generated source archive is also available from the repository's **Code → Download ZIP** menu.

## Online deployment (Docker)

1. Copy `.env.example` to `.env` and configure a strong database password and production CORS origins.
2. Create a production environment file with:
   - `POSTGRES_DB`
   - `POSTGRES_USER`
   - `POSTGRES_PASSWORD`
   - `API_BIND=127.0.0.1` (keep the API behind a TLS reverse proxy)
   - `DATABASE_URL` is injected by Compose for the API service.
3. Start the stack:

   ```bash
   docker compose -f compose.production.yml up -d --build
   ```

4. Check `docker compose -f compose.production.yml logs -f api`, then open `http://127.0.0.1:8000/docs` from the host or through your secured reverse proxy.

Database migrations run when the API container starts. Back up the PostgreSQL volume using a tested `pg_dump` schedule before production use. Configure TLS, firewall rules, monitoring, alerting, secret rotation and restore drills before exposing the service publicly.

## Windows API installer

The **Package** workflow builds a Windows API executable bundle and wraps it in an Inno Setup installer. Run it manually from Actions or push a version tag, then download the `kl-stay-finder-ai-windows-installer` artifact.

The installer is **not a self-contained desktop application**. The API still requires a reachable PostgreSQL database configured through `DATABASE_URL`. The installer does not include a database server, frontend, automatic service registration, or a production secrets manager.

For local development instead, run:

```powershell
Copy-Item .env.example .env
.\scripts\run_windows.ps1
```

## Release verification checklist

- Confirm the Package workflow completed successfully.
- Download and inspect both artifacts.
- Install the Windows package on a clean Windows 10/11 test VM.
- Verify database connectivity, migrations, API startup and shutdown.
- Run API tests and a database backup/restore drill.
- Do not claim a release is production-ready until the complete frontend, authentication/authorization, source integrations, live inventory, security review and end-to-end tests are delivered.
