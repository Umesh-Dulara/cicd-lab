[![CI](https://github.com/Umesh-Dulara/cicd-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/Umesh-Dulara/cicd-lab/actions/workflows/ci.yml)
[![Release](https://github.com/Umesh-Dulara/cicd-lab/actions/workflows/release.yml/badge.svg?event=push)](https://github.com/Umesh-Dulara/cicd-lab/actions/workflows/release.yml)

# cicd-lab

A Flask + PostgreSQL counter application used to practice containerization, automated testing, and CI/CD pipelines with GitHub Actions.

![CI-CD Diagram](./Assets/CI-CDskeleton.svg)

## Architecture & Files

- **`app.py` / `init.sql`**: Flask application served via `gunicorn` on port `5000`, backed by PostgreSQL.
- **`Dockerfile`**: Multi-stage build using `python:3.11-alpine` (`builder` installs dependencies from `requirements.txt`, `runtime` copies installed packages and `app.py`, runs as non-root `appuser`, and includes a `HEALTHCHECK`).
- **`docker-compose.yml`**: Runs the `web` (Flask) and database (PostgreSQL) services together locally.
- **`tests/test_app.py`**: `pytest` suite supporting both unit tests and PostgreSQL integration tests (`RUN_INTEGRATION=1`).
- **`scripts/service_check.sh`**: Utility script linted with `shellcheck` in CI.

## GitHub Actions Workflows

- **CI (`.github/workflows/ci.yml`)**: Triggered on pushes to `main`, pull requests (ignoring `*.md`, `docs/**`, and `LICENSE`), and manual `workflow_dispatch`:
  1. **`lint`**: Runs `ruff`, `shellcheck scripts/*.sh`, and `hadolint` on `Dockerfile`.
  2. **`test`**: Runs `pytest` across a Python `3.10` / `3.11` / `3.12` matrix against a `postgres:16` service container, and uploads `report.xml` as a workflow artifact (`retention-days: 7`).
  3. **`download-artifact`**: Downloads the `test-report` artifact after `test`.
  4. **`docker-build`**: Builds the Docker image with Buildx and GitHub Actions layer caching (`type=gha`) after `lint` and `test` pass.
- **Release (`.github/workflows/release.yml`)**: Triggered on semver tag pushes (`v*.*.*`). Builds and pushes the container image to `ghcr.io` tagged with both the semver version and the full commit SHA, then creates a GitHub Release with auto-generated notes.
- **Additional lab workflows**: `cd-skeleton.yml`, `cache-lab.yml`, `vars.yml`, and `hello.yml`.

## Local Usage

Run the app and PostgreSQL locally with Docker Compose:

```bash
docker compose up -d
```

Run tests locally with `pytest`:

```bash
python -m pytest -v
```

The `Makefile` also provides `build`, `run`, `push`, and `clean` targets for local Docker Compose workflows.
