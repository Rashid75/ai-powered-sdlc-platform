"""GitHub repositories of the existing system: connected to a project, analysed per commit in
the background (incrementally when possible), indexed, kept up to date by webhooks, disconnected
with their history kept, and never storing file contents."""

import hashlib
import hmac
import io
import json
import tarfile
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError
from app.modules.audit.models import AuditEvent
from app.modules.code_sources.github_user import VerifiedUser
from app.modules.code_sources.models import (
    Installation,
    Repository,
    Snapshot,
    SnapshotFile,
    Symbol,
)
from app.modules.code_sources.provider import (
    CommitInfo,
    Credentials,
    InstallationInfo,
    InstallationRevokedError,
    ProviderAccessError,
    ProviderError,
    RepoInfo,
    RepoRef,
    Tree,
    TreeEntry,
)
from app.modules.code_sources.service import git_blob_sha
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

PM = as_user("pm@example.test")
BA = as_user("ba@example.test")
DEV = as_user("dev@example.test")
SHA1 = "1111111111111111111111111111111111111111"
SHA2 = "2222222222222222222222222222222222222222"
# Distinctive text inside the fixture's files: it must never appear anywhere in the database.
MARKER = "qx7_unique_marker_zebra"


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def _secret() -> str:
    return "Pr0d" + "Passw0rd!"


def _archive(files: dict[str, bytes], root: str = "acme-payments-1111111") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, data in files.items():
            info = tarfile.TarInfo(f"{root}/{path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo(f"{root}/link.py")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    return buf.getvalue()


SERVICE_PY = (
    f'DB_PASSWORD = "{_secret()}"\n'
    "MAX_TRANSFER_SAR = 20000\n"
    f"def transfer(amount):  # {MARKER}\n"
    "    return amount <= MAX_TRANSFER_SAR\n"
).encode()
ROUTES_TS = (
    f"// {MARKER}\nrouter.post('/payments/transfer', handler);\n"
    "export class PaymentController {}\n"
).encode()
MODELS_PY = b"class Payment(Base):\n    __tablename__ = 'payments'\n"
V1 = {
    "src/payments/service.py": SERVICE_PY,
    "src/payments/routes.ts": ROUTES_TS,
    "src/payments/models.py": MODELS_PY,
    "requirements.txt": b"fastapi==0.115.0\nsqlalchemy>=2\n",
    ".env": f"APP_SECRET={MARKER}".encode(),
    "node_modules/x/index.js": b"x",
    "assets/data.py": b"\x00\x01binary",
}


class FakeGitHub:
    """Stands in for GitHub. `head` is the commit the branch points to; `commits` maps commits to
    their files; `broken` commits have an unreadable archive. Records what was read: archives
    handed out (and whether they were closed) and single files fetched."""

    head: ClassVar[str] = SHA1
    commits: ClassVar[dict[str, dict[str, bytes]]] = {}
    broken: ClassVar[set[str]] = set()
    opened: ClassVar[list[io.BytesIO]] = []
    fetched: ClassVar[list[str]] = []
    credentials: ClassVar[list[Credentials]] = []
    # "ok", "denied" (no access), "revoked" (installation removed), or "job_denied" (access is
    # lost while the background analysis runs)
    access: ClassVar[str] = "ok"
    github_id: ClassVar[int] = 42
    name = "github"

    def __init__(self, _settings: Any, credentials: Credentials) -> None:
        self.credentials.append(credentials)
        self.auth_method = credentials.method

    def __enter__(self) -> "FakeGitHub":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def get_repository(self, repo: RepoRef) -> RepoInfo:
        if repo.repo == "private" or self.access == "denied":
            raise ProviderAccessError("The repository was not found, or no access")
        if self.access == "revoked":
            raise InstallationRevokedError("The installation was removed")
        return RepoInfo(self.github_id, "acme", "payments", "acme/payments", "private", "main")

    def resolve_commit(self, repo: RepoRef, ref: str | None) -> tuple[str, str]:
        if ref == "missing":
            raise ProviderError("The branch missing was not found")
        return ref or "main", self.head

    def get_commit(self, repo: RepoRef, sha: str) -> CommitInfo:
        if self.access == "job_denied":
            raise ProviderAccessError("Access to the repository was removed")
        return CommitInfo(sha, datetime(2026, 12, 20, tzinfo=UTC), [])

    def get_tree(self, repo: RepoRef, sha: str) -> Tree:
        files = self.commits[sha]
        return Tree(
            [TreeEntry(p, git_blob_sha(d), len(d)) for p, d in files.items()], truncated=False
        )

    def get_file(self, repo: RepoRef, sha: str, path: str, max_bytes: int) -> bytes:
        self.fetched.append(path)
        return self.commits[sha][path]

    def download_archive(self, repo: RepoRef, sha: str) -> io.BytesIO:
        data = b"not a tar archive" if sha in self.broken else _archive(self.commits[sha])
        archive = io.BytesIO(data)
        self.opened.append(archive)
        return archive


class FakeApp:
    """Stands in for the GitHub App's installation-level calls."""

    permissions: ClassVar[dict[str, str]] = {"contents": "read", "metadata": "read"}
    gone: ClassVar[bool] = False

    def __init__(self, _settings: Any) -> None:
        pass

    def __enter__(self) -> "FakeApp":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def installation(self, installation_id: int) -> InstallationInfo:
        return InstallationInfo(
            installation_id, "acme", "Organization", 99, "selected", dict(self.permissions)
        )

    def repositories(self, installation_id: int) -> list[RepoInfo]:
        if self.gone:
            raise InstallationRevokedError("The installation was removed")
        return [
            RepoInfo(42, "acme", "payments", "acme/payments", "private", "main", installation_id)
        ]


VERIFIED: list[tuple[str, Any]] = []


# Installations the signed-in person can use on GitHub, for a sign-in without an installation id.
MINE: list[int] = []


def _verify_installation(*args: Any) -> VerifiedUser:
    VERIFIED.append(("installation", args[3:]))
    if args[5] is None:
        return VerifiedUser(5, "priya-gh", tuple(MINE))
    if args[5] == 666:
        raise BusinessRuleError("not yours")
    return VerifiedUser(5, "priya-gh", (args[5],))


@pytest.fixture
def github(db_app: FastAPI) -> type[FakeGitHub]:
    db_app.state.github_client_factory = FakeGitHub
    db_app.state.github_installation_verifier = _verify_installation
    db_app.state.github_app_factory = FakeApp
    FakeGitHub.head, FakeGitHub.commits, FakeGitHub.broken = SHA1, {SHA1: dict(V1)}, set()
    FakeGitHub.opened, FakeGitHub.fetched, FakeGitHub.credentials = [], [], []
    FakeGitHub.access, FakeGitHub.github_id = "ok", 42
    FakeApp.permissions, FakeApp.gone = {"contents": "read", "metadata": "read"}, False
    VERIFIED.clear()
    MINE[:] = [7]
    return FakeGitHub


def _connect(client: TestClient, team: Any, headers: Any = PM, **body: Any) -> Any:
    """Connect through the GitHub App installation 7, linked to the project first (linking
    again only refreshes it)."""
    _link(client, team)
    payload = {
        "auth_method": "app",
        "installation_id": 7,
        "repository": "https://github.com/acme/payments",
        "authorised": True,
        **body,
    }
    return client.post(
        f"/api/v1/projects/{team['project']}/repositories", headers=headers, json=payload
    )


def _listed(client: TestClient, team: Any, headers: Any = PM) -> list[dict[str, Any]]:
    r = client.get(f"/api/v1/projects/{team['project']}/repositories", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def test_a_repository_is_connected_analysed_and_indexed_without_storing_code(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    assert _connect(db_client, team, headers=BA).status_code == 403
    assert _connect(db_client, team, authorised=False).status_code == 422
    assert _connect(db_client, team, repository="https://gitlab.com/a/b").status_code == 422
    assert _connect(db_client, team, repository="acme/private").status_code == 409
    assert _connect(db_client, team, branch="../main").status_code == 422
    assert _connect(db_client, team, branch="missing").status_code == 409  # checked at once

    r = _connect(db_client, team)
    assert r.status_code == 201, r.text
    queued = r.json()
    assert queued["latest_snapshot"]["status"] == "queued"  # analysed in the background
    repo = _listed(db_client, team, DEV)[0]
    assert (repo["full_name"], repo["owner"], repo["visibility"]) == (
        "acme/payments",
        "acme",
        "private",
    )
    assert (repo["tracked_branch"], repo["latest_commit_sha"], repo["status"]) == (
        "main",
        SHA1,
        "connected",
    )
    assert repo["stale"] is False
    # No token is configured in tests, so the token option reads anonymously.
    assert (repo["auth_method"], repo["installation_id"]) == ("app", 7)
    assert github.credentials[-1] == Credentials("app", 7)
    snap = repo["current_snapshot"]
    assert (snap["commit_sha"], snap["status"], snap["mode"]) == (SHA1, "completed", "full")
    assert snap["commit_date"].startswith("2026-12-20")
    assert snap["file_count"] == 4
    assert snap["skipped"] == {"secret_file": 1, "excluded_folder": 1, "binary": 1}
    assert snap["redactions"] == {"assigned_secret": 1}
    assert snap["languages"] == {"Python": 2, "TypeScript": 1, "Text": 1}
    assert snap["index_stats"] == {
        "rule": 1,
        "function": 1,
        "route": 1,
        "class": 2,
        "entity": 1,
        "dependency": 2,
    }
    assert all(a.closed for a in github.opened)  # the archive was closed (temp file deleted)

    # File metadata only: path, language, size and git's blob id of the original bytes.
    files = db_client.get(f"/api/v1/snapshots/{snap['id']}/files?q=service", headers=DEV).json()
    assert files["total"] == 1
    item = files["items"][0]
    assert item["path"] == "src/payments/service.py"
    assert item["blob_sha"] == git_blob_sha(SERVICE_PY)
    assert item["redactions"] == 1
    assert "content" not in item
    assert not hasattr(SnapshotFile, "content")

    # The code index: names with file and line. The credential constant is not indexed.
    url = f"/api/v1/snapshots/{snap['id']}/symbols"
    rules = db_client.get(f"{url}?kind=rule", headers=DEV).json()["items"]
    assert [(r["name"], r["detail"], r["path"], r["line"]) for r in rules] == [
        ("MAX_TRANSFER_SAR", "20000", "src/payments/service.py", 2)
    ]
    routes = db_client.get(f"{url}?kind=route", headers=DEV).json()["items"]
    assert [(r["detail"], r["path"], r["line"]) for r in routes] == [
        ("POST /payments/transfer", "src/payments/routes.ts", 2)
    ]
    entity = db_client.get(f"{url}?q=payments&kind=entity", headers=DEV).json()["items"]
    assert [(e["name"], e["detail"]) for e in entity] == [("Payment", "table payments")]
    assert db_client.get(f"{url}?kind=secret", headers=DEV).status_code == 422
    deps = db_client.get(f"/api/v1/snapshots/{snap['id']}/dependencies", headers=DEV).json()
    assert [(d["name"], d["version"]) for d in deps["items"]] == [
        ("fastapi", "==0.115.0"),
        ("sqlalchemy", ">=2"),
    ]

    # The proof: no text of any analysed (or skipped) file is anywhere in the database.
    db_session.flush()
    assert _columns_containing(db_session, MARKER) == []
    assert _columns_containing(db_session, _secret()) == []
    assert _columns_containing(db_session, "return amount") == []
    # Positive control: the scan does find the text when a column holds it.
    with db_session.begin_nested() as probe:
        db_session.execute(
            text("UPDATE code_sources.snapshots SET error = :e WHERE id = :i"),
            {"e": f"probe {MARKER}", "i": snap["id"]},
        )
        assert _columns_containing(db_session, MARKER) == ["code_sources.snapshots.error"]
        probe.rollback()

    assert _connect(db_client, team).status_code == 409  # already connected
    assert [x["id"] for x in _listed(db_client, team, DEV)] == [repo["id"]]


def _columns_containing(session: Session, needle: str) -> list[str]:
    """Every text-like column (text, varchar, json, jsonb, bytea) of every application schema
    that holds `needle` in any row."""
    columns = session.execute(
        text(
            "SELECT table_schema, table_name, column_name, data_type "
            "FROM information_schema.columns "
            "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
            "AND table_schema NOT LIKE 'pg_%' "
            "AND data_type IN ('text', 'character varying', 'json', 'jsonb', 'bytea')"
        )
    ).all()
    found = []
    for schema, table, column, data_type in columns:
        expr = (
            f"convert_from(\"{column}\", 'UTF8')" if data_type == "bytea" else f'"{column}"::text'
        )
        sql = f'SELECT 1 FROM "{schema}"."{table}" WHERE position(:n in {expr}) > 0 LIMIT 1'  # noqa: S608
        try:
            with session.begin_nested():
                hit = session.execute(text(sql), {"n": needle}).first()
        except Exception:
            hit = None
        if hit:
            found.append(f"{schema}.{table}.{column}")
    return found


def _analyse(client: TestClient, repo: dict[str, Any], headers: Any = PM) -> Any:
    return client.post(f"/api/v1/repositories/{repo['id']}/analyse", headers=headers)


def test_re_analysis_is_incremental_and_reads_only_changed_files(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    repo = _connect(db_client, team).json()
    assert _analyse(db_client, repo, BA).status_code == 403
    same = _analyse(db_client, repo)
    assert same.status_code == 409
    assert "already analysed at commit 1111111" in same.json()["error"]["message"]

    # A push: the analysis is out of date once someone checks for updates.
    changed = SERVICE_PY.replace(b"20000", b"50000")
    github.head = SHA2
    github.commits[SHA2] = {**V1, "src/payments/service.py": changed}
    del github.commits[SHA2]["src/payments/models.py"]
    check = db_client.post(f"/api/v1/repositories/{repo['id']}/check", headers=PM)
    assert check.status_code == 200, check.text
    assert (check.json()["stale"], check.json()["latest_commit_sha"]) == (True, SHA2)

    downloads = len(github.opened)
    second = _analyse(db_client, repo)
    assert second.status_code == 202, second.text
    assert second.json()["status"] == "queued"
    assert len(github.opened) == downloads  # no archive: only the changed file was read
    # The changed file, plus the one whose content was refused last time (binary): files that
    # were not kept have no blob id to compare with, so they are read again and refused again.
    assert github.fetched == ["src/payments/service.py", "assets/data.py"]

    history = db_client.get(f"/api/v1/repositories/{repo['id']}/snapshots", headers=DEV).json()
    new, old = history
    assert (new["commit_sha"], new["mode"], new["status"]) == (SHA2, "incremental", "completed")
    assert (new["changed_files"], new["reused_files"], new["deleted_files"]) == (2, 2, 1)
    assert new["base_snapshot_id"] == old["id"]
    assert new["file_count"] == 3
    assert old["superseded_at"] is not None
    assert new["redactions"] == {"assigned_secret": 1}
    # The index of unchanged files was carried over; the changed file was indexed again.
    symbols = db_client.get(f"/api/v1/snapshots/{new['id']}/symbols?limit=200", headers=DEV)
    by_kind = {(s["kind"], s["name"]): s for s in symbols.json()["items"]}
    assert by_kind[("rule", "MAX_TRANSFER_SAR")]["detail"] == "50000"
    assert ("route", "POST /payments/transfer") in by_kind
    assert ("entity", "Payment") not in by_kind  # its file was deleted
    assert new["index_stats"]["dependency"] == 2
    listed = _listed(db_client, team, DEV)[0]
    assert (listed["current_snapshot"]["commit_sha"], listed["stale"]) == (SHA2, False)


def test_a_large_change_falls_back_to_a_full_analysis_and_old_details_expire(
    db_client: TestClient, db_app: FastAPI, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    _settings(db_app, code_incremental_max_changed=0, code_keep_snapshot_details=1)
    repo = _connect(db_client, team).json()
    github.head = SHA2
    github.commits[SHA2] = {**V1, "src/payments/service.py": b"x = 1\n"}
    assert _analyse(db_client, repo).status_code == 202
    new, old = db_client.get(f"/api/v1/repositories/{repo['id']}/snapshots", headers=DEV).json()
    assert (new["mode"], new["reused_files"], github.fetched) == ("full", 0, [])
    # Retention: only the newest analysis keeps its file details; the record of the old stays.
    assert old["details_purged_at"] is not None
    assert old["file_count"] == 4
    assert (
        db_session.scalar(select(SnapshotFile).where(SnapshotFile.snapshot_id == old["id"])) is None
    )
    assert db_session.scalar(select(Symbol).where(Symbol.snapshot_id == old["id"])) is None
    assert "code_repository.details_purged" in _actions(db_session, repo["id"])
    db_app.dependency_overrides.clear()


def _actions(session: Session, repository_id: str) -> list[str]:
    return list(
        session.scalars(
            select(AuditEvent.action)
            .where(AuditEvent.entity_id == repository_id)
            .order_by(AuditEvent.occurred_at, AuditEvent.id)
        )
    )


def test_one_analysis_at_a_time_and_interrupted_ones_are_released(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    repo = _connect(db_client, team).json()
    github.head = SHA2
    github.commits[SHA2] = dict(V1)
    stuck = Snapshot(
        repository_id=repo["id"],
        project_id=team["project"],
        commit_sha=SHA2,
        ref="main",
        mode="full",
        status="running",
        created_by=PM_ID(db_session),
        updated_by=PM_ID(db_session),
    )
    db_session.add(stuck)
    db_session.flush()
    busy = _analyse(db_client, repo)
    assert busy.status_code == 409
    assert "already being analysed" in busy.json()["error"]["message"]
    stuck.created_at = datetime.now(UTC) - timedelta(hours=1)
    db_session.flush()
    assert _analyse(db_client, repo).status_code == 202
    db_session.refresh(stuck)
    assert (stuck.status, stuck.error) == (
        "failed",
        "The analysis was interrupted before it finished. Analyse again.",
    )


def PM_ID(session: Session) -> Any:  # noqa: N802 - reads like a constant at call sites
    from app.modules.identity.models import User

    return session.scalar(select(User.id).where(User.email == "pm@example.test"))


def test_disconnecting_keeps_history_and_allows_connecting_again(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    repo = _connect(db_client, team).json()
    url = f"/api/v1/repositories/{repo['id']}/disconnect"
    assert db_client.post(url, headers=PM, json={"reason": "short"}).status_code == 422
    assert (
        db_client.post(url, headers=DEV, json={"reason": "Replaced by monorepo"}).status_code == 403
    )
    gone = db_client.post(url, headers=PM, json={"reason": "Replaced by monorepo"})
    assert gone.status_code == 200, gone.text
    assert gone.json()["status"] == "disconnected"
    assert gone.json()["current_snapshot"]["commit_sha"] == SHA1  # history is kept
    assert _analyse(db_client, repo).status_code == 409

    again = _connect(db_client, team)
    assert again.status_code == 201
    assert [x["status"] for x in _listed(db_client, team)] == ["connected", "disconnected"]
    assert _actions(db_session, repo["id"]) == [
        "code_repository.connected",
        "code_repository.analysis_requested",
        "code_repository.analysed",
        "code_repository.disconnected",
    ]


def test_a_failed_analysis_is_recorded_stores_no_files_and_closes_the_archive(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    github.broken.add(SHA1)
    r = _connect(db_client, team)
    assert r.status_code == 201
    repo = _listed(db_client, team)[0]
    assert repo["current_snapshot"] is None
    failed = repo["latest_snapshot"]
    assert (failed["status"], failed["error"]) == (
        "failed",
        "The repository archive could not be read",
    )
    assert all(a.closed for a in github.opened)
    assert (
        db_session.scalar(select(SnapshotFile).where(SnapshotFile.snapshot_id == failed["id"]))
        is None
    )
    assert "code_repository.analysis_failed" in _actions(db_session, repo["id"])

    github.broken.clear()
    github.commits[SHA1] = {"logo.png": b"x", ".env": b"x"}
    assert _analyse(db_client, repo).status_code == 202  # a failed analysis can be retried
    empty = _listed(db_client, team)[0]["latest_snapshot"]
    assert empty["error"] == "No source files were found at that commit"

    # Access removed while the job runs: recorded, and the repository is marked.
    github.commits[SHA1] = dict(V1)
    github.access = "job_denied"
    assert _analyse(db_client, repo).status_code == 202
    after = _listed(db_client, team)[0]
    assert (after["status"], after["latest_snapshot"]["status"]) == ("access_revoked", "failed")


def test_github_status_shows_no_secret(db_client: TestClient, team: Any) -> None:
    url = f"/api/v1/projects/{team['project']}/repositories/github"
    assert db_client.get(url, headers=DEV).status_code == 403
    assert db_client.get(url, headers=PM).json() == {
        "api_host": "api.github.com",
        "web_host": "github.com",
        "app_configured": False,
    }


def _settings(db_app: FastAPI, **values: Any) -> None:
    db_app.dependency_overrides[get_settings] = lambda: Settings(**values)


def test_token_and_anonymous_options_are_gone_and_old_token_connections_must_reconnect(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    for method in ("pat", "public"):
        assert _connect(db_client, team, auth_method=method).status_code == 422
    assert _connect(db_client, team, installation_id=None).status_code == 422
    assert _connect(db_client, team, verification={"code": "x", "state": "y"}).status_code == 422
    assert (
        db_client.post(
            f"/api/v1/projects/{team['project']}/repositories/github/authorize", headers=PM
        ).status_code
        == 404
    )

    # A repository connected through the removed token option cannot be analysed: it is marked
    # access revoked, with a message telling people to connect it again through the App.
    repo = _connect(db_client, team).json()
    row = db_session.get(Repository, repo["id"])
    assert row is not None
    row.auth_method, row.installation_id = "pat", None
    db_session.commit()
    r = db_client.post(f"/api/v1/repositories/{repo['id']}/analyse", headers=PM)
    assert r.status_code == 409
    assert "no longer supported" in r.json()["error"]["message"]
    db_session.refresh(row)
    assert row.status == "access_revoked"


def _link(
    db_client: TestClient, team: Any, installation_id: int | None = 7, headers: Any = PM
) -> Any:
    body: dict[str, Any] = {"code": "c0de", "state": "signed-state"}
    if installation_id is not None:
        body["installation_id"] = installation_id
    return db_client.post(
        f"/api/v1/projects/{team['project']}/github/installations", headers=headers, json=body
    )


def test_github_app_installation_is_linked_and_its_repository_connected(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    project = team["project"]
    assert _link(db_client, team, headers=DEV).status_code == 403
    assert _link(db_client, team, installation_id=666).status_code == 409  # not their installation
    linked = _link(db_client, team)
    assert linked.status_code == 201, linked.text
    assert [(i["account_login"], i["installation_id"]) for i in linked.json()] == [("acme", 7)]
    assert _link(db_client, team).status_code == 201  # linking again updates, no duplicate
    links = db_client.get(f"/api/v1/projects/{project}/github/installations", headers=DEV).json()
    assert len(links) == 1

    repos = db_client.get(
        f"/api/v1/projects/{project}/github/installations/7/repositories", headers=PM
    )
    assert [r["full_name"] for r in repos.json()] == ["acme/payments"]
    assert (
        db_client.get(
            f"/api/v1/projects/{project}/github/installations/8/repositories", headers=PM
        ).status_code
        == 404
    )

    assert _connect(db_client, team, installation_id=8).status_code == 422
    r = _connect(db_client, team, installation_id=7)
    assert r.status_code == 201, r.text
    assert (r.json()["auth_method"], r.json()["installation_id"]) == ("app", 7)
    assert github.credentials[-1] == Credentials("app", 7)
    event = db_session.scalar(
        select(AuditEvent).where(AuditEvent.action == "github_installation.linked")
    )
    assert event is not None
    assert event.event_metadata["verified_github_login"] == "priya-gh"
    assert "token" not in str(event.event_metadata).lower()


def test_an_existing_installation_is_linked_by_signing_in_without_changing_github(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    # The App is already installed: GitHub's install page offers only "Update access", so the
    # person just signs in and the server links what they can use.
    MINE[:] = []
    r = _link(db_client, team, installation_id=None)
    assert r.status_code == 404
    assert "Install it on GitHub first" in r.json()["error"]["message"]
    assert r.json()["error"]["details"] == {"github_login": "priya-gh"}

    MINE[:] = [7, 9]
    r = _link(db_client, team, installation_id=None)
    assert r.status_code == 201, r.text
    assert sorted(i["installation_id"] for i in r.json()) == [7, 9]
    assert VERIFIED[-1] == ("installation", ("c0de", "signed-state", None))
    events = db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "github_installation.linked")
    ).all()
    assert len(events) == 2
    assert _link(db_client, team, installation_id=0).status_code == 422


def test_an_app_with_write_access_is_refused(
    db_client: TestClient, team: Any, github: type[FakeGitHub]
) -> None:
    FakeApp.permissions = {"contents": "write", "metadata": "read"}
    r = _link(db_client, team)
    assert r.status_code == 409
    assert "more than read access" in r.json()["error"]["message"]


def test_unlinking_or_removing_the_installation_revokes_access_and_is_recorded(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    project = team["project"]
    link = _link(db_client, team).json()[0]
    repo = _connect(db_client, team).json()

    # Removed on GitHub: found at the next analysis; recorded even though the request fails.
    github.access = "revoked"
    r = db_client.post(f"/api/v1/repositories/{repo['id']}/analyse", headers=PM)
    assert r.status_code == 409
    assert db_session.get(Repository, repo["id"]).status == "access_revoked"  # type: ignore[union-attr]
    assert db_session.get(Installation, link["id"]).status == "revoked"  # type: ignore[union-attr]

    # Linked again and access is back: checking again restores the repository.
    github.access, github.head = "ok", SHA2
    github.commits[SHA2] = {"src/a.py": b"x = 1\n"}
    _link(db_client, team)
    again = db_client.post(f"/api/v1/repositories/{repo['id']}/analyse", headers=PM)
    assert again.status_code == 202, again.text
    assert db_session.get(Repository, repo["id"]).status == "connected"  # type: ignore[union-attr]

    # Unlinked from the project: its repositories here lose access.
    new_link = db_client.get(f"/api/v1/projects/{project}/github/installations", headers=PM).json()
    out = db_client.post(
        f"/api/v1/projects/{project}/github/installations/{new_link[0]['id']}/unlink", headers=PM
    )
    assert out.status_code == 200
    assert db_session.get(Repository, repo["id"]).status == "access_revoked"  # type: ignore[union-attr]
    actions = set(
        db_session.scalars(select(AuditEvent.action).where(AuditEvent.project_id == project))
    )
    assert {
        "github_installation.linked",
        "github_installation.revoked",
        "github_installation.unlinked",
        "code_repository.access_revoked",
        "code_repository.access_restored",
    } <= actions


def test_a_replaced_repository_is_not_analysed_until_it_is_the_right_one_again(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    repo = _connect(db_client, team).json()
    url = f"/api/v1/repositories/{repo['id']}/analyse"
    github.github_id = 4242  # same name on GitHub, different repository
    r = db_client.post(url, headers=PM)
    assert r.status_code == 409
    assert "no longer the repository" in r.json()["error"]["message"]
    assert db_session.get(Repository, repo["id"]).status == "access_revoked"  # type: ignore[union-attr]

    github.github_id, github.head = 42, SHA2
    github.commits[SHA2] = dict(V1)
    assert db_client.post(url, headers=PM).status_code == 202  # the right repository again
    assert db_session.get(Repository, repo["id"]).status == "connected"  # type: ignore[union-attr]
    current = _listed(db_client, team)[0]["current_snapshot"]
    assert (current["commit_sha"], current["mode"], current["reused_files"]) == (
        SHA2,
        "incremental",
        4,
    )


# ---------------------------------------------------------------- webhooks

HOOK_SECRET = "hook-" + "secret-value"


def _hook(
    client: TestClient, event: str, payload: dict[str, Any], delivery: str, secret: str = ""
) -> Any:
    body = json.dumps(payload).encode()
    key = (secret or HOOK_SECRET).encode()
    signature = "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()
    return client.post(
        "/api/v1/github/webhooks",
        content=body,
        headers={
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": delivery,
            "X-Hub-Signature-256": signature,
            "Content-Type": "application/json",
        },
    )


def test_webhooks_need_a_valid_signature_and_mark_analyses_out_of_date_once(
    db_client: TestClient,
    db_session: Session,
    team: Any,
    github: type[FakeGitHub],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _connect(db_client, team).json()
    push = {"ref": "refs/heads/main", "after": SHA2, "repository": {"id": 42}}
    assert _hook(db_client, "push", push, "d1").status_code == 404  # no secret configured
    monkeypatch.setenv("APP_SECRET_GITHUB_WEBHOOK_SECRET", HOOK_SECRET)
    assert _hook(db_client, "push", push, "d1", secret="wrong").status_code == 401  # noqa: S106
    unsigned = db_client.post(
        "/api/v1/github/webhooks",
        content=b"{}",
        headers={"X-GitHub-Event": "ping", "X-GitHub-Delivery": "d0"},
    )
    assert unsigned.status_code == 401

    other = {"ref": "refs/heads/feature", "after": SHA2, "repository": {"id": 42}}
    assert _hook(db_client, "push", other, "d2").json()["handled"] is False  # untracked branch
    r = _hook(db_client, "push", push, "d3")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "event": "push",
        "handled": True,
        "detail": "1 repositories marked out of date",
    }
    assert _hook(db_client, "push", push, "d3").json()["detail"] == "already handled"
    listed = _listed(db_client, team)[0]
    assert (listed["stale"], listed["latest_commit_sha"]) == (True, SHA2)
    assert "code_repository.new_commit" in _actions(db_session, repo["id"])
    assert (
        db_session.scalar(select(Snapshot).where(Snapshot.commit_sha == SHA2)) is None
    )  # not analysed


def test_webhooks_revoke_access_when_the_installation_or_a_repository_is_removed(
    db_client: TestClient,
    db_session: Session,
    team: Any,
    github: type[FakeGitHub],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_GITHUB_WEBHOOK_SECRET", HOOK_SECRET)
    link = _link(db_client, team).json()[0]
    repo = _connect(db_client, team).json()
    removed = {
        "action": "removed",
        "installation": {"id": 7},
        "repositories_removed": [{"id": 42}],
    }
    assert _hook(db_client, "installation_repositories", removed, "r1").json()["handled"]
    assert db_session.get(Repository, repo["id"]).status == "access_revoked"  # type: ignore[union-attr]
    deleted = {"action": "deleted", "installation": {"id": 7}}
    assert _hook(db_client, "installation", deleted, "r2").json()["handled"]
    assert db_session.get(Installation, link["id"]).status == "revoked"  # type: ignore[union-attr]


# ---------------------------------------------------------------- Requirement Analyst


def test_the_requirement_analyst_cites_the_code_index_of_its_own_project(
    db_client: TestClient, db_session: Session, team: Any, github: type[FakeGitHub]
) -> None:
    repo = _connect(db_client, team).json()
    req = db_client.post(
        f"/api/v1/projects/{team['project']}/requirements",
        headers=BA,
        json={
            "title": "Raise the corporate transfer limit",
            "description": "Corporate users can transfer up to 50,000 SAR per day through the "
            "payments transfer service.",
            "requirement_type": "payment_workflow",
        },
    ).json()
    run = db_client.post(
        f"/api/v1/requirements/{req['id']}/agent-runs",
        headers=BA,
        json={"agent_key": "requirement_analyst"},
    )
    assert run.status_code == 202, run.text
    view = db_client.get(f"/api/v1/requirements/{req['id']}/analysis", headers=BA).json()
    assert view["run"]["status"] == "succeeded", view["run"]["error"]
    assert view["grounding"]["code_repositories"] == 1
    assert view["grounding"]["code_passages"] >= 2
    cited = {
        c["ref"]: (f, c) for f in view["findings"] for c in f["citations"] if c["status"] == "code"
    }
    rule, cite = cited["acme/payments:src/payments/service.py#L2"]
    assert rule["kind"] == "impact"
    assert "MAX_TRANSFER_SAR = 20000" in rule["text"]
    assert (cite["path"], cite["line"], cite["commit_sha"]) == ("src/payments/service.py", 2, SHA1)
    assert cite["repository_id"] == repo["id"]
    assert "acme/payments:src/payments/routes.ts#L2" in cited
    # Once disconnected, the repository is no longer used as knowledge.
    db_client.post(
        f"/api/v1/repositories/{repo['id']}/disconnect",
        headers=PM,
        json={"reason": "Replaced by monorepo"},
    )
    from app.modules.code_sources.contracts import code_knowledge

    assert code_knowledge(db_session, team["project"], "transfer limit")["passages"] == []
