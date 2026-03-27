# mumpitz — Application Repository

Python Flask REST API deployed to AWS ECS Fargate via CodePipeline + CodeDeploy blue/green.

> **Two-repo model:** This repo contains application source code only.
> Terraform infrastructure lives in the companion **iac-repo** (`mumpitz-iac`).

---

## Repository Structure

```
app-repo/
├── src/
│   ├── __init__.py
│   └── app.py              # Flask REST API (CRUD + /health + /version)
├── tests/
│   ├── unit/
│   │   └── test_app.py     # ~40 unit tests (target: ≥80% coverage)
│   └── integration/
│       └── test_integration.py  # End-to-end tests against live ALB
├── buildspecs/
│   ├── buildspec-lint.yml        # Stage 2: flake8
│   ├── buildspec-test.yml        # Stage 3: pytest + coverage
│   ├── buildspec-security.yml    # Stage 4: bandit + pip-audit
│   ├── buildspec-build.yml       # Stage 5: Docker build + ECR push
│   └── buildspec-integration.yml # Stage 7: pytest vs live service
├── Dockerfile              # Multi-stage build (builder + runtime)
├── appspec.yaml            # CodeDeploy ECS blue/green AppSpec
├── requirements.txt        # Production: Flask, gunicorn
├── requirements-dev.txt    # Dev/CI: pytest, flake8, bandit, pip-audit
├── pyproject.toml          # pytest + bandit config
└── .flake8                 # flake8 config
```

---

## Pipeline Trigger

Any push to the `main` branch triggers the CodePipeline automatically via EventBridge.

```
git push origin main
```

---

## Run Tests Locally

```bash
pip install -r requirements-dev.txt

# Unit tests with coverage
pytest tests/unit/ -v --cov=src --cov-report=term-missing

# Integration tests (requires running app)
FLASK_ENV=development python -m flask --app src/app run --port 5000 &
APP_BASE_URL=http://localhost:5000 pytest tests/integration/ -v

# Linting
flake8 src/

# Security scan
bandit -r src/ -ll -ii
pip-audit --requirement requirements.txt
```

---

## Iterate & Experiment

Push any of these changes to `main` to watch the pipeline catch them:

- **Lint failure** — add a line longer than 100 chars in `src/app.py`
- **Test failure** — delete a test, push, watch Stage 3 fail
- **Coverage gate** — remove a function and its tests, watch Stage 3 fail at < 80%
- **Security finding** — add `password = "hunter2"` to `app.py`, watch Stage 4 catch it
- **Version verification** — check `/version` endpoint after a blue/green deploy
