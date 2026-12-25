# Contributing

## Development setup

1. Copy `.env.example` to `.env` and replace both password placeholders with local values.
2. Start PostgreSQL and Odoo:

   ```text
   docker compose up -d
   ```

3. Open `http://localhost:8069` and initialize a development database with the `t4_sqc` and `t4_sqc_kios` modules.
4. Run the RFID terminal or virtual device using the instructions in [the terminal README](addons/t4_sqc_terminal/README.md).

Do not commit `.env`, database volumes, runtime logs, generated build output, or credentials.

## Validation before a commit

Run the checks that apply to your change:

```text
python -m compileall -q addons
POSTGRES_PASSWORD=local-db-password ODOO_ADMIN_PASSWORD=local-admin-password docker compose config --quiet
git diff --check
```

For API contract changes, validate [docs/openapi.yaml](docs/openapi.yaml) and update [api_inter.md](api_inter.md) when the human-readable contract also changes.

## Commit conventions

Use a short imperative subject, for example:

```text
Add enrollment expiry cleanup
```

Keep unrelated changes in separate commits. Include migration files when a model or database schema changes.

## Pull requests

Describe the user-visible behavior, affected modules, migration impact, and validation commands. For kiosk changes, include the affected endpoint and whether both a physical RFID gateway and the virtual device were checked.
