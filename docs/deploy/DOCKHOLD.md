# Deploy TimeTracker on Dockhold

Manual deploy from the published Docker image with Dockhold’s managed Postgres, optional private first-run access, and App storage for uploads.

## Manual deploy

1. Create an app at [dockhold.eu](https://dockhold.eu) from Docker image `ghcr.io/drytrix/timetracker:latest` (or `drytrix/timetracker:latest`).
2. Enable a **managed database** (new-app checkbox or the app’s Data tab). Dockhold injects `DATABASE_URL` — read it, do not define or override it. TimeTracker accepts bare `postgresql://` and rewrites it for SQLAlchemy.
3. Enable **App storage** (Size tab) so invoice receipts and other files under `UPLOAD_FOLDER` survive restarts. Dockhold injects `DATA_DIR`; when `UPLOAD_FOLDER` / `INSTALLATION_CONFIG_DIR` are unset, TimeTracker uses `{DATA_DIR}/uploads` and `{DATA_DIR}` automatically.
4. Set environment variables:

| Variable | Value |
|----------|--------|
| `SECRET_KEY` | `openssl rand -hex 32` |
| `FLASK_ENV` | `production` |
| `AUTH_METHOD` | `local` |
| `REDIS_ENABLED` | `false` |
| `ALLOW_SELF_REGISTER` | `false` |

5. HTTP port **8080**, health check **`/_health`** or **`/_ready`**.

## Protect first-run setup

`/setup` is reachable without login until setup completes, and the first admin password is chosen at `/login`. On a paid Dockhold plan, lock the app before the first visit:

1. Open the app → **Access** tab → set visibility to **Private**.
2. Create an access token and keep it safe.
3. Open the app URL, authenticate with the token (browser Basic prompt: password field = token), complete `/setup`, then set the admin password at `/login`.
4. Switch visibility back to **Public** if the instance should be generally reachable, or leave it Private for an internal tool.

See [Dockhold private apps](https://dockhold.eu/docs/concepts/private-apps).

## After deploy

1. Open the Dockhold URL (with the private-app token if still Private).
2. Complete the setup wizard, then create the admin password on first login.
3. Confirm App storage is enabled if you attach receipts or other uploads — without it, files on the container filesystem are wiped on restart. Expense/invoice receipts use `UPLOAD_FOLDER`; some other attachment paths are still repo-relative and may be ephemeral on PaaS.

## Related

- [Distribution Guide](../admin/deployment/DISTRIBUTION.md)
- [Railway](RAILWAY.md) · [DigitalOcean](DIGITALOCEAN.md) · [Render](RENDER.md)
- Dockhold: [managed Postgres](https://dockhold.eu/docs/recipes/connect-a-postgres-database) · [App storage](https://dockhold.eu/docs/concepts/app-storage) · [databases & storage](https://dockhold.eu/docs/concepts/databases)
