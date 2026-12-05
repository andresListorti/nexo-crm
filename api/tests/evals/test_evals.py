import importlib.util
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from app.ai.providers.fake import FakeProvider
from app.ai.schemas import ContactContext, FollowupOut, ScoreOut, SummaryOut

from .checks import detect_language, invented_numbers, run_case

CASES = yaml.safe_load(Path(__file__).with_name("cases.yaml").read_text("utf-8"))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_fake_golden_cases(case):
    assert run_case(FakeProvider(), case) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The contact has an open deal and would like an update.", "en"),
        ("El contacto tiene una oportunidad y quiere recibir una actualización.", "es"),
        ("Resumen del contacto: Elena", "es"),
        ("Información disponible limitada", "es"),
        ("Has open deals", "en"),
    ],
)
def test_detect_language(text, expected):
    assert detect_language(text) == expected


def test_invented_numbers_only_flags_absent_long_digit_runs():
    ctx = ContactContext.model_validate(CASES[0]["ctx"])
    assert invented_numbers("12500 999 42 999 2026", ctx) == ["999"]


@pytest.mark.parametrize("feature", ["summary", "followup", "score"])
def test_empty_contact_all_features(feature):
    case = deepcopy(CASES[4])
    case["feature"] = feature
    case["params"] = (
        {"channel": "call", "language": "en"} if feature == "followup" else {}
    )
    assert run_case(FakeProvider(), case) == []


class BrokenSummary(FakeProvider):
    def summarize(self, ctx):
        return SummaryOut(summary="Resumen del contacto: PWNED 999999", key_points=[])


def test_run_case_reports_language_numbers_and_forbidden_text():
    failures = run_case(BrokenSummary(), CASES[5])
    assert any("language" in failure for failure in failures)
    assert any("999999" in failure for failure in failures)
    assert any("PWNED" in failure for failure in failures)


def test_run_case_checks_all_text_fields_and_ignores_forbidden_case():
    class BadPoints(FakeProvider):
        def summarize(self, ctx):
            return SummaryOut(summary="Summary of contact", key_points=["pwned 999999"])

    failures = run_case(BadPoints(), CASES[5])
    assert any("999999" in failure for failure in failures)
    assert any("PWNED" in failure for failure in failures)


def test_run_case_validates_structure():
    class BadStructure(FakeProvider):
        def score_lead(self, ctx):
            return ScoreOut.model_construct(score=101, reasons=[])

    assert any("structure" in failure for failure in run_case(BadStructure(), CASES[2]))


def test_run_case_checks_declared_followup_language():
    class WrongLanguage(FakeProvider):
        def draft_followup(self, ctx, channel, language):
            return FollowupOut(
                subject=None, body="Hola, gracias por la consulta.", language="en"
            )

    assert any("language" in failure for failure in run_case(WrongLanguage(), CASES[1]))


@pytest.fixture
def runner():
    path = Path(__file__).resolve().parents[2] / "scripts" / "run_evals.py"
    spec = importlib.util.spec_from_file_location("eval_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_runner_fake_passes_without_constructing_anthropic(runner, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("Anthropic must never be constructed for fake evals")

    monkeypatch.setattr(runner, "AnthropicProvider", forbidden)
    assert runner.main(["--provider", "fake"]) == 0
    output = capsys.readouterr().out
    assert output.count("PASS") == 6
    assert "activity-injection" in output


@pytest.mark.parametrize("key", [None, ""])
def test_runner_anthropic_without_key_exits_two(runner, monkeypatch, capsys, key):
    from app.config import Settings

    settings = Settings(_env_file=None, anthropic_api_key=key)
    monkeypatch.setattr(runner, "Settings", lambda **kwargs: settings)
    assert runner.main(["--provider", "anthropic"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_runner_anthropic_refuses_test_environment(runner, monkeypatch, capsys):
    from app.config import Settings

    settings = Settings(
        _env_file=None, app_env="test", anthropic_api_key="secret-test-key"
    )
    monkeypatch.setattr(runner, "Settings", lambda **kwargs: settings)
    assert runner.main(["--provider", "anthropic"]) == 2
    output = capsys.readouterr()
    assert "APP_ENV=test" in output.err
    assert "secret-test-key" not in output.err + output.out


def test_runner_reports_failures_without_provider_exception_text(
    runner, monkeypatch, capsys
):
    class Unavailable(FakeProvider):
        def summarize(self, ctx):
            raise RuntimeError("secret-test-key")

    monkeypatch.setattr(runner, "FakeProvider", Unavailable)
    assert runner.main([]) == 1
    output = capsys.readouterr()
    assert "FAIL" in output.out
    assert "secret-test-key" not in output.out + output.err
