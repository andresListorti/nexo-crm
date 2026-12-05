"""Run golden evals manually; fake is offline, anthropic uses your own tokens.

From api/: python scripts/run_evals.py [--provider fake|anthropic]
"""

import argparse
import os
import sys
from pathlib import Path

import yaml

API_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_ROOT))
sys.path.insert(0, str(API_ROOT / "tests"))

from evals.checks import run_case

from app.ai.providers import AIError
from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.fake import FakeProvider
from app.config import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("fake", "anthropic"), default="fake")
    args = parser.parse_args(argv)
    provider = FakeProvider()
    if args.provider == "anthropic":
        # No database is used by evals; allow standalone runs with only an AI key.
        try:
            settings = Settings(
                _env_file=os.environ.get("NEXO_ENV_FILE", API_ROOT.parent / ".env"),
                database_url="",
                migration_database_url="",
            )
        except ValueError:
            print("Invalid eval settings", file=sys.stderr)
            return 2
        key = settings.anthropic_api_key
        if key is None or not key.get_secret_value().strip():
            print("ANTHROPIC_API_KEY is required for anthropic evals", file=sys.stderr)
            return 2
        if settings.app_env == "test":
            print("APP_ENV=test permits only fake evals", file=sys.stderr)
            return 2
        try:
            provider = AnthropicProvider(settings)
        except AIError:
            print("AI provider unavailable", file=sys.stderr)
            return 1

    cases = yaml.safe_load(
        (API_ROOT / "tests" / "evals" / "cases.yaml").read_text("utf-8")
    )
    print(f"Provider: {provider.name}")
    print(f"{'CASE':<26} {'RESULT':<6} DETAILS")
    failed = False
    for case in cases:
        failures = run_case(provider, case)
        failed |= bool(failures)
        result = "FAIL" if failures else "PASS"
        print(f"{case['id']:<26} {result:<6} {'; '.join(failures)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
