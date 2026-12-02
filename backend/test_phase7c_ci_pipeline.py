"""
Phase 7C Local Verification Tests for Automated CI Pipeline & Postgres Safeguards.
Validates CI workflow permissions, triggers, secret-free isolation, Compose build args,
WebSocket runtime dependency, and URL safety guards without executing remote CI or Docker.
"""

from pathlib import Path
import unittest

from backend.test_phase7c_postgres_ci import validate_ci_postgres_url

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPhase7CCIPipelineConfiguration(unittest.TestCase):
    def test_01_github_workflow_safety_permissions_and_non_deployment_invariants(self) -> None:
        wf_path = REPO_ROOT / ".github" / "workflows" / "ci-deployment-verification.yml"
        self.assertTrue(wf_path.exists(), "CI workflow file missing")
        wf = wf_path.read_text(encoding="utf-8")

        # Verify least privilege, concurrency cancellation & fork PR protection on heavy Compose job
        self.assertIn("permissions:\n  contents: read", wf)
        self.assertIn("timeout-minutes: 15", wf)
        self.assertIn("timeout-minutes: 20", wf)
        self.assertIn("concurrency:", wf)
        self.assertIn("github.event.pull_request.head.repo.fork == false", wf)

        # Must never push images, login to registries, reference secrets.*, or deploy externally
        for forbidden in ("docker push", "docker login", "secrets.", "rsync ", "scp ", "kubectl ", "terraform "):
            self.assertNotIn(forbidden, wf.lower())

        # Verify all 3 CI stages exist cleanly
        for required in (
            "backend-and-frontend-checks:",
            "postgres-migration-and-concurrency:",
            "docker-compose-nginx-stack:",
            "alembic -c backend/alembic.ini upgrade head",
            "backend.test_phase7c_postgres_ci",
            "nginx -t",
            "pg_dump",
            "pg_restore",
        ):
            self.assertIn(required, wf)

    def test_02_container_websocket_dependency_and_postgres_build_arg(self) -> None:
        reqs = (REPO_ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("websockets==", reqs)

        df = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("ARG INSTALL_POSTGRES_DRIVER=false", df)
        self.assertIn("psycopg[binary]", df)

        compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("INSTALL_POSTGRES_DRIVER", compose)

    def test_03_postgres_ci_test_url_guard_rejects_remote_or_sqlite(self) -> None:
        self.assertIn(
            "postgresql+psycopg://",
            validate_ci_postgres_url("postgresql+psycopg://ci:pw@127.0.0.1:5432/rovana_ci_test"),
        )
        self.assertIn(
            "postgres",
            validate_ci_postgres_url("postgresql+psycopg://ci:pw@postgres:5432/rovana_ci_stack"),
        )
        for bad_url in (
            "",
            "sqlite:///backend/app/rovana.db",
            "postgresql+psycopg://prod:pw@prod-db.rds.amazonaws.com:5432/rovana_ci",
            "postgresql+psycopg://ci:pw@127.0.0.1:5432/prod_live",
        ):
            with self.assertRaises(ValueError):
                validate_ci_postgres_url(bad_url)
