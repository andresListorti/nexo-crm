import csv
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.activities.models import Activity
from app.audit.models import AuditEntry
from app.companies.models import Company
from app.contacts.models import Contact
from app.db import admin_session, tenant_session
from app.deals.models import Deal
from app.tenancy.models import Tenant
from tests.conftest import create_user
from tests.test_cli import run_cli


@pytest.fixture
def job_tenant(tenant_a):
    with admin_session() as session:
        session.execute(text("SELECT set_config('app.tenant_id', :tid, true)"), {"tid": str(tenant_a)})
        session.get(Tenant, tenant_a).pack_key = "job_search"
    create_user(tenant_a, "private|owner", "admin")
    return tenant_a


def rows():
    return [
        {"company": "Example Alpha", "role": "Engineer", "stage": "applied", "source": "linkedin",
             "salary_range": "100-120", "remote": "sí", "applied_on": "2026-12-01",
             "url": "https://example.com/job", "contact_name": "Fictional Recruiter",
             "contact_email": "recruiter@example.com", "notes": "Fictional note"},
        {"company": "Example Beta", "role": "Analyst", "stage": "offer", "remote": "no"},
        {"company": "Example Gamma", "role": "Developer", "stage": "rejected"},
    ]


def snapshot(tenant):
    with tenant_session(tenant) as session:
        return {
            model.__tablename__: [row.id for row in session.scalars(select(model))]
            for model in (Company, Contact, Deal, Activity, AuditEntry)
        }


def test_happy_path_custom_fields_notes_audit_and_rls(job_tenant, tenant_b):
    from app.imports.job_csv import import_job_csv

    with tenant_session(job_tenant) as session:
        report = import_job_csv(session, job_tenant, rows(), False)
        assert (report.created_companies, report.created_contacts, report.created_deals) == (3, 3, 3)
        assert report.skipped == []
        deals = session.scalars(select(Deal).order_by(Deal.title)).all()
        by_role = {deal.custom["role"]: deal for deal in deals}
        assert {deal.stage_key for deal in deals} == {"applied", "offer", "rejected"}
        assert by_role["Engineer"].custom == {
            "role": "Engineer", "source": "linkedin", "salary_range": "100-120", "remote": True,
        }
        assert by_role["Engineer"].title == "Engineer — Example Alpha"
        assert all(deal.amount_cents == 0 for deal in deals)
        assert by_role["Analyst"].outcome == "won"
        assert by_role["Developer"].outcome == "lost"
        assert by_role["Analyst"].closed_at is not None
        contacts = session.scalars(select(Contact)).all()
        assert {(c.first_name, c.last_name) for c in contacts} == {
            ("Fictional", "Recruiter"), ("Hiring", "Team"),
        }
        note = session.scalar(select(Activity))
        assert note.type == "note" and note.deal_id == by_role["Engineer"].id
        assert all(value in note.body for value in (
            "Fictional note", "https://example.com/job", "2026-12-01",
        ))
        assert len(session.scalars(select(AuditEntry)).all()) == 10
    # Deliberately bypass repository filters to exercise database RLS.
    assert all(not values for values in snapshot(tenant_b).values())


def test_bad_rows_continue_and_case_insensitive_duplicates(job_tenant):
    from app.imports.job_csv import import_job_csv

    data = [rows()[0],
            {"company": "example alpha", "role": "engineer", "stage": "saved"},
            {"company": "Invalid Stage", "role": "Engineer", "stage": "unknown"},
            {"company": "Missing Role", "role": " ", "stage": "saved"},
            {"company": "Invalid URL", "role": "Engineer", "stage": "saved", "url": "javascript:alert(1)"},
            rows()[1], {"company": "EXAMPLE ALPHA", "role": "Manager", "stage": "saved"}]
    with tenant_session(job_tenant) as session:
        report = import_job_csv(session, job_tenant, data, False)
        assert (report.created_companies, report.created_contacts, report.created_deals) == (2, 3, 3)
        assert report.skipped == [(3, "duplicate"), (4, "invalid stage"),
                                  (5, "missing role"), (6, "invalid url")]
    with tenant_session(job_tenant) as session:
        assert import_job_csv(session, job_tenant, [rows()[0]], False).skipped == [(2, "duplicate")]


def test_dry_run_rolls_back_all_records_including_audit(job_tenant):
    from app.imports.job_csv import import_job_csv

    before = snapshot(job_tenant)
    with tenant_session(job_tenant) as session:
        report = import_job_csv(session, job_tenant, rows() + [rows()[0]], True)
        assert report.created_deals == 3
        assert report.skipped == [(5, "duplicate")]
    assert snapshot(job_tenant) == before


def test_wrong_pack_rejected(tenant_a):
    from app.imports.job_csv import import_job_csv

    with tenant_session(tenant_a) as session, pytest.raises(ValueError, match="job_search"):
        import_job_csv(session, tenant_a, rows(), False)


def write_csv(path, data, encoding="utf-8-sig"):
    with path.open("w", encoding=encoding, newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows()[0]))
        writer.writeheader()
        writer.writerows(data)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_cli_output_contains_only_counts_and_safe_reasons(job_tenant, auth_settings, tmp_path, encoding):
    path = tmp_path / "input.csv"
    write_csv(path, rows() + [{"company": "Private Value", "role": "", "stage": "saved"}], encoding)
    result = run_cli("import-csv", "--tenant", str(job_tenant), "--file", str(path),
                     settings=auth_settings)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "created_companies: 3", "created_contacts: 3", "created_deals: 3", "row 5: missing role",
    ]
    assert not result.stderr


def test_cli_wrong_pack_exit_two(tenant_a, auth_settings, tmp_path):
    path = tmp_path / "input.csv"
    write_csv(path, rows())
    result = run_cli("import-csv", "--tenant", str(tenant_a), "--file", str(path),
                     settings=auth_settings)
    assert result.returncode == 2
    assert "job_search" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("field,value,reason", [
    ("remote", "perhaps", "invalid remote"), ("source", "invalid", "invalid source"),
    ("applied_on", "2026-02-30", "invalid applied_on"),
    ("applied_on", "20261201", "invalid applied_on"),
    ("contact_email", "bad email", "invalid contact"),
    ("company", "x" * 201, "invalid company"),
    ("notes", "x" * 10001, "invalid note"),
])
def test_validation_does_not_leave_partial_records(job_tenant, field, value, reason):
    from app.imports.job_csv import import_job_csv

    with tenant_session(job_tenant) as session:
        report = import_job_csv(session, job_tenant, [{**rows()[0], field: value}, rows()[1]], False)
        assert report.skipped == [(2, reason)]
        assert (report.created_companies, report.created_contacts, report.created_deals) == (1, 1, 1)


@pytest.mark.parametrize("content,reason", [
    ("Example Alpha,Engineer,saved\n", "header"),
    ("company,role,stage\n" + "a,b,saved\n" * 5001, "5000"),
    ("company,role,stage\n" + "x" * (5 * 1024 * 1024), "5 MB"),
    (b"company,role,stage\n\xff", "UTF-8"),
])
def test_file_limits_leave_database_unchanged(job_tenant, auth_settings, tmp_path, content, reason):
    path = tmp_path / "input.csv"
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    before = snapshot(job_tenant)
    result = run_cli("import-csv", "--tenant", str(job_tenant), "--file", str(path),
                     settings=auth_settings)
    assert result.returncode == 2
    assert reason in result.stderr
    assert snapshot(job_tenant) == before


def test_example_has_three_fictional_rows():
    path = Path(__file__).resolve().parents[2] / "examples/job_search_example.csv"
    with path.open(encoding="utf-8-sig", newline="") as file:
        assert len(list(csv.DictReader(file))) == 3


def private_script():
    path = Path(__file__).resolve().parents[2] / "scripts/private_instance.py"
    spec = importlib.util.spec_from_file_location("private_instance", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_private_init_is_idempotent_and_does_not_print_secrets(tmp_path, monkeypatch, capsys):
    module = private_script()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    template = Path(__file__).resolve().parents[2] / ".env.example"
    (tmp_path / ".env.example").write_bytes(template.read_bytes())
    assert module.main(["init"]) == 0
    path = tmp_path / "PRIVATE/.env"
    initial = path.read_text()
    assert "change-me" not in initial
    passwords = [line.split("=", 1)[1] for line in initial.splitlines()
                 if line.startswith(("NEXO_POSTGRES_PASSWORD=", "NEXO_OWNER_PASSWORD=",
                                     "NEXO_APP_PASSWORD="))]
    assert len(set(passwords)) == 3
    assert all(len(password) == 64 for password in passwords)
    assert module.main(["init"]) == 0
    assert path.read_text() == initial
    output = capsys.readouterr()
    assert all(password not in output.out + output.err for password in passwords)


def test_private_token_captured_to_file_and_compose_env_isolated(tmp_path, monkeypatch, capsys):
    import subprocess

    module = private_script()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "PRIVATE").mkdir()
    (tmp_path / "PRIVATE/.env").write_text("APP_ENV=dev\n")
    monkeypatch.setenv("DATABASE_URL", "must-not-inherit")
    monkeypatch.setenv("COMPOSE_ENV_FILES", "must-not-inherit")
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout="fictional-token\n", stderr="")

    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.main(["token"]) == 0
    assert (tmp_path / "PRIVATE/token.txt").read_text().strip() == "fictional-token"
    output = capsys.readouterr()
    assert output.out.strip() == str(tmp_path / "PRIVATE/token.txt")
    assert "fictional-token" not in output.err
    command, kwargs = calls[0]
    assert command[:2] == ["docker", "compose"]
    assert command[command.index("--env-file") + 1] == str(tmp_path / "PRIVATE/.env")
    assert command[command.index("-f") + 1] == str(tmp_path / "docker-compose.private-instance.yml")
    assert "DATABASE_URL" not in kwargs["env"]
    assert "COMPOSE_ENV_FILES" not in kwargs["env"]
    assert kwargs["capture_output"] is True
    assert "minutes=720" in command[-1]


def test_private_compose_standalone_and_isolated():
    import yaml

    root = Path(__file__).resolve().parents[2]
    config = yaml.safe_load((root / "docker-compose.private-instance.yml").read_text())
    assert config["name"] == "nexo-private"
    services = config["services"]
    assert services["db"]["ports"] == ["127.0.0.1:5433:5432"]
    assert services["api"]["ports"] == ["127.0.0.1:8001:8000"]
    assert services["web"]["ports"] == ["127.0.0.1:5174:8080"]
    assert services["api"]["env_file"] == ["PRIVATE/.env"]
    assert services["api"]["environment"]["CORS_ORIGINS"] == '["http://localhost:5174"]'
    assert services["web"]["build"]["args"]["VITE_API_URL"] == "http://localhost:8001"
    assert all(volume.startswith("nexo_private_") for volume in config["volumes"])
