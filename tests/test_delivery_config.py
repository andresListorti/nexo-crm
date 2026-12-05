"""Static delivery checks; no Docker daemon or database required."""

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class DeliveryConfigTests(unittest.TestCase):
    def test_container_runs_as_non_root_and_migrates_before_serving(self):
        dockerfile = (ROOT / "api/Dockerfile").read_text()
        self.assertIn("FROM python:3.13-slim", dockerfile)
        self.assertRegex(dockerfile, r"USER (?!root\b)\S+")
        self.assertIn("pip install --no-cache-dir .", dockerfile)
        self.assertIn('DATABASE_URL=\"$MIGRATION_DATABASE_URL\" alembic upgrade head',
                      dockerfile.replace('\\"', '"'))
        self.assertIn("&& exec uvicorn app.main:app --host 0.0.0.0 --port 8000", dockerfile)
        ignored = (ROOT / "api/.dockerignore").read_text().splitlines()
        for pattern in (".venv/", "__pycache__/", "tests/", ".env", ".dev-keys/"):
            self.assertIn(pattern, ignored)

    def test_compose_waits_for_healthy_database_and_uses_separate_roles(self):
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
        db = compose["services"]["db"]
        self.assertEqual(db["image"], "postgres:16")
        self.assertIn("pg_isready", " ".join(db["healthcheck"]["test"]))
        api = compose["services"]["api"]
        self.assertEqual(api["build"], "./api")
        self.assertEqual(api["env_file"], [".env"])
        self.assertEqual(api["depends_on"]["db"]["condition"], "service_healthy")
        self.assertIn("8000:8000", api["ports"])
        for key, role in (("DATABASE_URL", "nexo_app"),
                          ("MIGRATION_DATABASE_URL", "nexo_owner")):
            self.assertIn(f"//{role}:", api["environment"][key])
            self.assertIn("@db:5432/nexo", api["environment"][key])

    def test_ci_initialization_matches_local_sql_and_checks_backend(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
        backend = workflow["jobs"]["backend"]
        self.assertEqual(backend["services"]["postgres"]["image"], "postgres:16")
        steps = backend["steps"]
        commands = "\n".join(step.get("run", "") for step in steps)
        init = (ROOT / "docker/init-db.sh").read_text().split("<<'SQL'\n", 1)[1]
        sql = init.rsplit("\nSQL", 1)[0]
        self.assertIn(sql, commands)
        for command in ('pip install -e ".[dev]"', "ruff check .",
                        "env -u NEXO_ENV_FILE pytest -q", "pip-audit"):
            self.assertIn(command, commands)
        self.assertIn("DATABASE_URL", commands)
        self.assertIn("MIGRATION_DATABASE_URL", commands)
        secrets = workflow["jobs"]["secrets"]["steps"]
        self.assertTrue(any(step.get("with", {}).get("fetch-depth") == 0 for step in secrets))
        self.assertTrue(any(step.get("uses") == "gitleaks/gitleaks-action@v2"
                            for step in secrets))
        for job in workflow["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], r"@v\d+$")

    def test_readmes_cover_planned_cli_and_honest_status(self):
        for name in ("README.md", "README.es.md"):
            readme = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("v0.1 - foundation (in progress)", readme)
            self.assertIn("http://localhost:8000/docs", readme)
            for command in ("dev-keys", "create-tenant --name", "add-user --tenant",
                            "dev-token --tenant"):
                self.assertIn(f"python -m app.cli {command}", readme)
            for milestone in range(2, 13):
                self.assertIsNotNone(re.search(rf"\bM{milestone}\b", readme))


if __name__ == "__main__":
    unittest.main()
