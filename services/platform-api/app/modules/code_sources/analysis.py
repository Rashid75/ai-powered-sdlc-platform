"""Analysing one commit of a connected repository, as a background job.

A request queues the analysis (status ``queued``) and returns; `run_in_background` then reads the
commit from GitHub, checks, redacts and indexes each file in memory, and stores metadata only:
file paths, sizes, languages, blob ids, and the code index (names with file and line, never code).
The commit archive is a temporary file, closed and so deleted however the job ends.

Incremental analysis: when an earlier completed analysis of the repository exists, the commit's
file tree is compared with it by git blob id. Files whose content is unchanged keep their metadata
and index rows (copied in the database); only changed or new files are read from GitHub. When the
tree is too large to list, or too much changed, the job falls back to a full analysis.

Retention: the per-file metadata and index of older analyses are removed beyond the newest
``code_keep_snapshot_details`` completed analyses of each repository; the analysis records
themselves (commit, counts, who and when) are kept for traceability.

Nothing here calls an AI model."""

import hashlib
import logging
import tarfile
import traceback
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import IO
from uuid import UUID

from sqlalchemy import delete, func, insert, literal, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BusinessRuleError, ValidationFailedError
from app.modules.audit.contracts import record_event
from app.modules.code_sources import filters, indexer, installations, redact
from app.modules.code_sources.models import Dependency, Repository, Snapshot, SnapshotFile, Symbol
from app.modules.code_sources.provider import (
    Credentials,
    InstallationRevokedError,
    ProviderAccessError,
    RepoRef,
    RepositoryProvider,
)
from app.shared.actor import Actor

logger = logging.getLogger(__name__)

# An archive with more entries, or more declared content, is refused before anything is stored.
MAX_ARCHIVE_MEMBERS = 200_000
MAX_ARCHIVE_DECLARED_BYTES = 4 * 1024 * 1024 * 1024
# A queued or running analysis older than this was interrupted (for example by a restart).
STALE_AFTER = timedelta(minutes=30)

# Builds the provider for one connection. The only place that knows about auth methods.
ProviderFactory = Callable[[Settings, Credentials], RepositoryProvider]
SessionFactory = Callable[[], Session]


def safe_trace(exc: BaseException) -> str:
    """Where an unexpected error happened, without its message: a message can quote the input
    (repository content), and logs must never hold code."""
    frames = traceback.extract_tb(exc.__traceback__)[-6:]
    where = " < ".join(f"{f.name}@{f.filename.rsplit('/', 1)[-1]}:{f.lineno}" for f in frames[::-1])
    return f"{type(exc).__name__} at {where}"


def git_blob_sha(data: bytes) -> str:
    """Git's id for a file's content, the same id GitHub shows in a commit's file tree."""
    return hashlib.sha1(b"blob %d\x00" % len(data) + data, usedforsecurity=False).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def credentials_of(repo: Repository) -> Credentials:
    if repo.auth_method != "app" or repo.installation_id is None:
        # Connected through the removed token option: it needs connecting again through the App.
        raise ProviderAccessError(
            "This repository was connected with an access method that is no longer supported. "
            "Disconnect it and connect it again through the GitHub App."
        )
    return Credentials("app", repo.installation_id)


# ---------------------------------------------------------------- queueing


def in_progress(session: Session, repo: Repository) -> Snapshot | None:
    """The analysis of this repository still queued or running, if any. One that has not moved for
    STALE_AFTER was interrupted: it is marked failed so a new one can start."""
    snap = session.scalar(
        select(Snapshot)
        .where(Snapshot.repository_id == repo.id, Snapshot.status.in_(("queued", "running")))
        .order_by(Snapshot.created_at.desc())
        .limit(1)
    )
    if snap is None:
        return None
    if snap.created_at.astimezone(UTC) < _now() - STALE_AFTER:
        snap.status, snap.finished_at = "failed", _now()
        snap.error = "The analysis was interrupted before it finished. Analyse again."
        session.flush()
        return None
    return snap


def queue(session: Session, actor: Actor, repo: Repository, sha: str, ref: str) -> Snapshot:
    snap = Snapshot(
        repository_id=repo.id,
        project_id=repo.project_id,
        commit_sha=sha,
        ref=ref,
        mode="full",
        status="queued",
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(snap)
    session.flush()
    record_event(
        session,
        actor,
        action="code_repository.analysis_requested",
        entity_type="code_repository",
        entity_id=repo.id,
        project_id=repo.project_id,
        summary=f"Requested analysis of {repo.full_name} at {sha[:7]} ({ref})",
        metadata={"snapshot_id": str(snap.id), "commit_sha": sha, "ref": ref},
    )
    return snap


# ---------------------------------------------------------------- processing (memory only)


class _Processing:
    """Checks each file of one commit and records its metadata and index. File text exists only
    inside `add` and is never stored."""

    def __init__(self, session: Session, settings: Settings, snap: Snapshot) -> None:
        self.session, self.settings, self.snap = session, settings, snap
        self.paths: set[str] = set()
        self.skipped: Counter[str] = Counter()
        self.redactions: Counter[str] = Counter()
        self.languages: Counter[str] = Counter()
        self.index: Counter[str] = Counter()
        self.symbols = 0

    def wants(self, raw_path: str, size: int) -> str | None:
        """The normalised path if this file would be kept (before reading it), else None."""
        path = filters.normalise_path(raw_path)
        if path is None:
            self.skipped["unsafe_path"] += 1
            return None
        verdict = filters.classify(path, size, self.settings.code_max_file_bytes)
        if not verdict.keep:
            self.skipped[verdict.reason] += 1
            return None
        if path in self.paths:
            self.skipped["duplicate"] += 1
            return None
        if (
            self.snap.file_count >= self.settings.code_max_files
            or self.snap.total_bytes + size > self.settings.code_max_total_bytes
        ):
            self.skipped["over_limit"] += 1
            return None
        return path

    def _count(self, path: str, size: int, language: str) -> None:
        self.paths.add(path)
        self.snap.file_count += 1
        self.snap.total_bytes += size
        self.languages[language] += 1

    def keep(self, old: SnapshotFile) -> None:
        """An unchanged file: its rows are copied from the earlier analysis."""
        self._count(old.path, old.size_bytes, old.language)
        if old.redactions:
            self.redactions["in_unchanged_files"] += old.redactions

    def add(self, path: str, data: bytes) -> None:
        verdict = filters.classify(path, len(data), self.settings.code_max_file_bytes)
        if not verdict.keep:  # the real size can differ from the declared one
            self.skipped[verdict.reason] += 1
            return
        text = filters.decode_text(data)
        if text is None:
            self.skipped["binary"] += 1
            return
        result = redact.redact(text)
        found = indexer.extract(path, verdict.language, result.text)
        del text  # only names and line numbers leave this method
        room = max(self.settings.code_max_symbols - self.symbols, 0)
        if len(found.symbols) > room:
            self.skipped["index_limit"] += 1
        for s in found.symbols[:room]:
            self.session.add(
                Symbol(
                    snapshot_id=self.snap.id,
                    path=path,
                    line=s.line,
                    kind=s.kind,
                    name=s.name,
                    detail=s.detail,
                    language=verdict.language,
                )
            )
            self.index[s.kind] += 1
        self.symbols += min(len(found.symbols), room)
        for d in found.dependencies:
            self.session.add(
                Dependency(
                    snapshot_id=self.snap.id,
                    manifest_path=path,
                    ecosystem=d.ecosystem,
                    name=d.name,
                    version=d.version,
                )
            )
            self.index["dependency"] += 1
        self.session.add(
            SnapshotFile(
                snapshot_id=self.snap.id,
                path=path,
                language=verdict.language,
                size_bytes=len(data),
                blob_sha=git_blob_sha(data),
                redactions=result.count,
            )
        )
        self._count(path, len(data), verdict.language)
        self.redactions.update(result.found)

    def finish(self) -> None:
        self.snap.skipped = dict(self.skipped)
        self.snap.redactions = dict(self.redactions)
        self.snap.languages = dict(self.languages)
        stats = Counter(self.index)
        self.session.flush()
        if self.snap.reused_files:
            # Add what the copied rows hold, so the counts describe the whole commit.
            for kind, n in self.session.execute(
                select(Symbol.kind, func.count())
                .where(Symbol.snapshot_id == self.snap.id)
                .group_by(Symbol.kind)
            ):
                stats[kind] = n
            stats["dependency"] = (
                self.session.scalar(
                    select(func.count())
                    .select_from(Dependency)
                    .where(Dependency.snapshot_id == self.snap.id)
                )
                or 0
            )
        self.snap.index_stats = {k: v for k, v in stats.items() if v}


def _archive_files(
    archive: IO[bytes],
) -> Iterator[tuple[str, int, tarfile.TarFile, tarfile.TarInfo]]:
    try:
        with tarfile.open(fileobj=archive, mode="r:gz") as tar:
            members = 0
            declared = 0
            for member in tar:
                members += 1
                declared += max(member.size, 0)
                if members > MAX_ARCHIVE_MEMBERS or declared > MAX_ARCHIVE_DECLARED_BYTES:
                    raise ValidationFailedError("The repository is too large to analyse")
                if not member.isreg():  # folders, links and devices are never read
                    continue
                yield filters.strip_root(member.name), member.size, tar, member
    except (tarfile.TarError, EOFError, OSError) as exc:
        raise BusinessRuleError("The repository archive could not be read") from exc


def _full(
    session: Session,
    settings: Settings,
    client: RepositoryProvider,
    repo: Repository,
    snap: Snapshot,
) -> _Processing:
    work = _Processing(session, settings, snap)
    snap.mode, snap.base_snapshot_id = "full", None
    # Closing the archive deletes its temporary file, on success and on any error.
    with client.download_archive(RepoRef(repo.owner, repo.name), snap.commit_sha) as archive:
        for raw_path, size, tar, member in _archive_files(archive):
            path = work.wants(raw_path, size)
            if path is None:
                continue
            handle = tar.extractfile(member)
            if handle is None:
                continue
            with handle:
                work.add(path, handle.read(settings.code_max_file_bytes + 1))
    snap.changed_files = snap.file_count
    return work


def _base(session: Session, repo: Repository, snap: Snapshot) -> Snapshot | None:
    return session.scalar(
        select(Snapshot)
        .where(
            Snapshot.repository_id == repo.id,
            Snapshot.id != snap.id,
            Snapshot.status == "completed",
            Snapshot.details_purged_at.is_(None),
        )
        .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
        .limit(1)
    )


def _incremental(
    session: Session,
    settings: Settings,
    client: RepositoryProvider,
    repo: Repository,
    snap: Snapshot,
    base: Snapshot,
) -> _Processing | None:
    """None when a full analysis is the better way (tree too large, or too much changed)."""
    ref = RepoRef(repo.owner, repo.name)
    tree = client.get_tree(ref, snap.commit_sha)
    if tree.truncated:
        return None
    old = {
        f.path: f
        for f in session.scalars(select(SnapshotFile).where(SnapshotFile.snapshot_id == base.id))
    }
    work = _Processing(session, settings, snap)
    unchanged: list[SnapshotFile] = []
    changed: list[str] = []
    for entry in tree.entries:
        path = work.wants(entry.path, entry.size)
        if path is None:
            continue
        before = old.get(path)
        if before is not None and before.blob_sha == entry.blob_sha:
            work.keep(before)
            unchanged.append(before)
        else:
            work.paths.add(path)  # reserved; counted when read
            changed.append(path)
    limit = max(settings.code_incremental_max_changed, 0)
    if len(changed) > limit:
        return None
    for path in changed:
        work.paths.discard(path)
    snap.mode, snap.base_snapshot_id = "incremental", base.id
    _copy_rows(session, base.id, snap.id, [f.path for f in unchanged])
    for path in changed:
        work.add(path, client.get_file(ref, snap.commit_sha, path, settings.code_max_file_bytes))
    snap.changed_files = len(changed)
    snap.reused_files = len(unchanged)
    snap.deleted_files = len(set(old) - work.paths)
    return work


def _copy_rows(session: Session, base_id: UUID, snap_id: UUID, paths: list[str]) -> None:
    """Copy the metadata and index rows of unchanged files from the earlier analysis."""
    for start in range(0, len(paths), 1000):
        chunk = paths[start : start + 1000]
        session.execute(
            insert(SnapshotFile).from_select(
                ["snapshot_id", "path", "language", "size_bytes", "blob_sha", "redactions"],
                select(
                    literal(snap_id, SnapshotFile.snapshot_id.type),
                    SnapshotFile.path,
                    SnapshotFile.language,
                    SnapshotFile.size_bytes,
                    SnapshotFile.blob_sha,
                    SnapshotFile.redactions,
                ).where(SnapshotFile.snapshot_id == base_id, SnapshotFile.path.in_(chunk)),
            )
        )
        session.execute(
            insert(Symbol).from_select(
                ["snapshot_id", "path", "line", "kind", "name", "detail", "language"],
                select(
                    literal(snap_id, Symbol.snapshot_id.type),
                    Symbol.path,
                    Symbol.line,
                    Symbol.kind,
                    Symbol.name,
                    Symbol.detail,
                    Symbol.language,
                ).where(Symbol.snapshot_id == base_id, Symbol.path.in_(chunk)),
            )
        )
        session.execute(
            insert(Dependency).from_select(
                ["snapshot_id", "manifest_path", "ecosystem", "name", "version"],
                select(
                    literal(snap_id, Dependency.snapshot_id.type),
                    Dependency.manifest_path,
                    Dependency.ecosystem,
                    Dependency.name,
                    Dependency.version,
                ).where(Dependency.snapshot_id == base_id, Dependency.manifest_path.in_(chunk)),
            )
        )


# ---------------------------------------------------------------- the job


def execute(
    session: Session,
    settings: Settings,
    actor: Actor,
    snapshot_id: UUID,
    provider_factory: ProviderFactory,
) -> Snapshot:
    snap = session.get(Snapshot, snapshot_id)
    if snap is None or snap.status != "queued":
        raise BusinessRuleError("This analysis is not waiting to run")
    repo = session.get(Repository, snap.repository_id)
    if repo is None or repo.status != "connected":
        raise BusinessRuleError("The repository is not connected")
    snap.status, snap.started_at = "running", _now()
    session.flush()
    # A lost installation or access ends the job; run_in_background records it after rollback.
    with provider_factory(settings, credentials_of(repo)) as client:
        commit = client.get_commit(RepoRef(repo.owner, repo.name), snap.commit_sha)
        snap.commit_date = commit.date
        base = _base(session, repo, snap) if settings.code_incremental_enabled else None
        work = None
        if base is not None:
            work = _incremental(session, settings, client, repo, snap, base)
        if work is None:
            work = _full(session, settings, client, repo, snap)
        work.finish()
    if snap.file_count == 0:
        raise ValidationFailedError("No source files were found at that commit")
    snap.status, snap.finished_at = "completed", _now()
    superseded = 0
    for older in session.scalars(
        select(Snapshot).where(
            Snapshot.repository_id == repo.id,
            Snapshot.id != snap.id,
            Snapshot.status == "completed",
            Snapshot.superseded_at.is_(None),
        )
    ):
        older.superseded_at = _now()
        superseded += 1
    session.flush()
    record_event(
        session,
        actor,
        action="code_repository.analysed",
        entity_type="code_repository",
        entity_id=repo.id,
        project_id=repo.project_id,
        summary=(
            f"Analysed {repo.full_name} at {snap.commit_sha[:7]} ({snap.ref}): "
            f"{snap.file_count} files ({snap.mode})"
        ),
        metadata={
            "snapshot_id": str(snap.id),
            "commit_sha": snap.commit_sha,
            "ref": snap.ref,
            "mode": snap.mode,
            "base_snapshot_id": str(snap.base_snapshot_id) if snap.base_snapshot_id else None,
            "auth_method": repo.auth_method,
            "file_count": snap.file_count,
            "changed_files": snap.changed_files,
            "reused_files": snap.reused_files,
            "deleted_files": snap.deleted_files,
            "total_bytes": snap.total_bytes,
            "skipped": snap.skipped,
            "redactions": snap.redactions,
            "index": snap.index_stats,
            "superseded": superseded,
        },
    )
    apply_retention(session, settings, actor, repo)
    return snap


def mark_failed(session: Session, actor: Actor, snapshot_id: UUID, error: str) -> None:
    """Record a failed analysis. Its partial rows were rolled back with the job's transaction."""
    snap = session.get(Snapshot, snapshot_id)
    if snap is None or snap.status not in ("queued", "running"):
        return
    repo = session.get(Repository, snap.repository_id)
    snap.status, snap.error, snap.finished_at = "failed", error[:1000], _now()
    snap.file_count = snap.total_bytes = 0
    snap.changed_files = snap.reused_files = snap.deleted_files = 0
    snap.skipped, snap.redactions, snap.languages, snap.index_stats = {}, {}, {}, {}
    session.flush()
    if repo is None:
        return
    record_event(
        session,
        actor,
        action="code_repository.analysis_failed",
        entity_type="code_repository",
        entity_id=repo.id,
        project_id=repo.project_id,
        summary=f"Analysis of {repo.full_name} at {snap.commit_sha[:7]} failed",
        metadata={
            "snapshot_id": str(snap.id),
            "commit_sha": snap.commit_sha,
            "error": snap.error,
            "access_revoked": repo.status == "access_revoked",
        },
    )


def lose_access(session: Session, actor: Actor, snapshot_id: UUID, reason: str) -> None:
    snap = session.get(Snapshot, snapshot_id)
    repo = session.get(Repository, snap.repository_id) if snap else None
    if repo is not None and repo.status == "connected":
        repo.status, repo.updated_by = "access_revoked", actor.id
        session.flush()
        record_event(
            session,
            actor,
            action="code_repository.access_revoked",
            entity_type="code_repository",
            entity_id=repo.id,
            project_id=repo.project_id,
            summary=f"The platform lost access to {repo.full_name}",
            metadata={"full_name": repo.full_name, "github_id": repo.github_id, "reason": reason},
        )


def run_in_background(
    session_factory: SessionFactory,
    settings: Settings,
    actor: Actor,
    snapshot_id: UUID,
    provider_factory: ProviderFactory,
) -> None:
    """Own transaction: the analysis is committed on success; on failure its partial rows are
    rolled back and the failure (and any lost access) is committed separately. Errors are logged
    without file contents: provider and processing errors carry no code."""
    session = session_factory()
    try:
        execute(session, settings, actor, snapshot_id, provider_factory)
        session.commit()
    except Exception as exc:
        session.rollback()
        if isinstance(exc, AppError):
            message = exc.message
        else:
            message = "Unexpected error while analysing the repository"
            logger.error(
                "code analysis failed",
                extra={"snapshot_id": str(snapshot_id), "error": safe_trace(exc)},
            )
        failure = session_factory()
        try:
            if isinstance(exc, InstallationRevokedError):
                snap = failure.get(Snapshot, snapshot_id)
                repo = failure.get(Repository, snap.repository_id) if snap else None
                if repo is not None and repo.installation_id is not None:
                    installations.mark_revoked(failure, actor, repo.installation_id, message)
            elif isinstance(exc, ProviderAccessError):
                lose_access(failure, actor, snapshot_id, message)
            mark_failed(failure, actor, snapshot_id, message)
            failure.commit()
        finally:
            failure.close()
    finally:
        session.close()


# ---------------------------------------------------------------- retention


def apply_retention(session: Session, settings: Settings, actor: Actor, repo: Repository) -> int:
    """Remove per-file metadata and index rows of completed analyses beyond the newest
    `code_keep_snapshot_details`. The analysis records stay. Returns how many were purged."""
    keep = max(settings.code_keep_snapshot_details, 1)
    old = list(
        session.scalars(
            select(Snapshot)
            .where(
                Snapshot.repository_id == repo.id,
                Snapshot.status == "completed",
                Snapshot.details_purged_at.is_(None),
            )
            .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
            .offset(keep)
        )
    )
    if not old:
        return 0
    ids = [s.id for s in old]
    for model in (Symbol, Dependency, SnapshotFile):
        session.execute(delete(model).where(model.snapshot_id.in_(ids)))
    for s in old:
        s.details_purged_at = _now()
    session.flush()
    record_event(
        session,
        actor,
        action="code_repository.details_purged",
        entity_type="code_repository",
        entity_id=repo.id,
        project_id=repo.project_id,
        summary=f"Removed file details of {len(old)} older analyses of {repo.full_name}",
        metadata={"snapshot_ids": [str(i) for i in ids], "kept": keep},
    )
    return len(old)
