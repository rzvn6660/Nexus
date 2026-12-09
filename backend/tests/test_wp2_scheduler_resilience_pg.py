"""WP-2A Scheduler Resilience — PostgreSQL 16 Concurrency, Recovery & Session Isolation Suite.

Verifies:
1. PulseScheduler.process_due_schedules() row-level locking (FOR UPDATE SKIP LOCKED) prevents duplicate execution.
2. Transaction rollback on a claimed Pulse schedule safely releases the lock for subsequent claiming.
3. Abandoned/stale RUNNING FindingScanRun recovery without reclaiming genuinely active scans.
4. Recovery idempotency and max_recovery_attempts terminal-state enforcement.
5. Tenant isolation across Continuous Intelligence recovery and Pulse schedule execution.
6. Per-business isolated database sessions and guaranteed session cleanup on exceptions.
"""

from __future__ import annotations

import concurrent.futures
import os
import threading
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from app.analytics.continuous.scheduler import ContinuousIntelligenceScheduler
from app.analytics.continuous.service import ContinuousIntelligenceService
from app.analytics.pulse.scheduler import PulseScheduler
from app.analytics.pulse.service import PulseService
from app.models.continuous import FindingScanRun
from app.models.pulse import PulseGeneratedReport, PulseReportSchedule
from app.models.tenant import Business, IngestionJob, Organization, UploadedDataset
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker


def _normalize_pg_url(url: str) -> str:
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    return url.replace("@localhost:", "@127.0.0.1:")


def _get_pg_url() -> str:
    port = os.getenv("POSTGRES_PORT", "5432" if os.getenv("CI") else "5433")
    raw = (
        os.getenv("TEST_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or f"postgresql+psycopg://nexus_user:nexus_password@localhost:{port}/nexus_test_db"
    )
    return _normalize_pg_url(raw)


def _is_strict_pg() -> bool:
    return (
        os.getenv("CI", "").strip().lower() in ("true", "1")
        or os.getenv("REQUIRE_POSTGRES", "").strip().lower() in ("true", "1")
    )


def _check_pg() -> tuple[bool, str | None]:
    url = _get_pg_url()
    if not url.startswith(("postgresql", "postgres")):
        return False, f"Non-PostgreSQL URL: {url}"
    try:
        eng = create_engine(url, connect_args={"connect_timeout": 2})
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        eng.dispose()
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


@pytest.fixture(scope="module")
def wp2_pg_session_factory():
    ok, err = _check_pg()
    if not ok:
        if _is_strict_pg():
            pytest.fail(f"PostgreSQL required (REQUIRE_POSTGRES/CI=true) but unreachable: {err}")
        pytest.skip(f"PostgreSQL unavailable: {err}")

    eng = create_engine(_get_pg_url(), pool_pre_ping=True, pool_size=8, max_overflow=8)
    SessionMaker = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    yield SessionMaker
    eng.dispose()


def _seed_tenant(db: Session, tag: str) -> tuple[Organization, Business]:
    org = Organization(id=f"org_wp2_{tag}", name=f"WP2 Org {tag}", slug=f"wp2-org-{tag}")
    biz = Business(
        id=f"biz_wp2_{tag}",
        organization_id=org.id,
        name=f"WP2 Biz {tag}",
        status="active",
    )
    db.add_all([org, biz])
    db.commit()
    return org, biz


def _seed_completed_job(db: Session, biz_id: str, org_id: str, tag: str) -> IngestionJob:
    ds = UploadedDataset(
        id=f"ds_wp2_{tag}",
        business_id=biz_id,
        organization_id=org_id,
        filename=f"wp2_{tag}.csv",
        file_type="csv",
        storage_key=f"/tmp/wp2_{tag}.csv",
        file_size_bytes=128,
        content_hash=f"hash_{tag}_{uuid4().hex[:12]}",
        readiness_status="READY",
    )
    job = IngestionJob(
        id=f"job_wp2_{tag}",
        business_id=biz_id,
        organization_id=org_id,
        dataset_id=ds.id,
        target_entity="Sale",
        status="COMPLETED",
        started_at=datetime.now(UTC) - timedelta(minutes=11),
        completed_at=datetime.now(UTC) - timedelta(minutes=10),
    )
    db.add_all([ds, job])
    db.commit()
    return job


def _seed_due_schedule(db: Session, biz_id: str, org_id: str, tag: str) -> PulseReportSchedule:
    sched = PulseReportSchedule(
        business_id=biz_id,
        organization_id=org_id,
        schedule_name=f"WP2 Weekly {tag}",
        report_type="WEEKLY_MANAGEMENT",
        frequency="WEEKLY",
        day_of_week=0,
        time_of_day="09:00",
        timezone="UTC",
        is_enabled=True,
        channel_types=[],
        recipients_json=[],
        next_run_at=datetime.now(UTC) - timedelta(minutes=5),
    )
    db.add(sched)
    db.commit()
    db.refresh(sched)
    return sched


def _fake_generate_report(**kwargs: Any) -> PulseGeneratedReport:
    session: Session = kwargs["session"]
    biz = session.execute(select(Business).where(Business.id == kwargs["business_id"])).scalar_one()
    report = PulseGeneratedReport(
        id=f"rep_wp2_{uuid4().hex[:10]}",
        business_id=kwargs["business_id"],
        organization_id=biz.organization_id,
        schedule_id=kwargs.get("schedule_id"),
        report_type=str(kwargs["report_type"].value if hasattr(kwargs["report_type"], "value") else kwargs["report_type"]),
        report_title=kwargs["report_title"],
        period_start=kwargs["period_start"],
        period_end=kwargs["period_end"],
        executive_summary="Synthetic WP2 test summary",
        messaging_summary="Synthetic WP2 test message",
        access_token=f"tok_{uuid4().hex[:12]}",
        token_expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    session.add(report)
    session.flush()
    return report


def test_wp2_01_pulse_schedule_concurrent_skip_locked_no_duplicates(wp2_pg_session_factory) -> None:
    """Two concurrent workers racing on the same due Pulse schedule must produce exactly 1 report."""
    tag = uuid4().hex[:8]
    with wp2_pg_session_factory() as setup_db:
        org, biz = _seed_tenant(setup_db, tag)
        sched = _seed_due_schedule(setup_db, biz.id, org.id, tag)

    barrier = threading.Barrier(2)

    def _worker() -> list[str]:
        with wp2_pg_session_factory() as worker_db:
            barrier.wait(timeout=10)
            return PulseScheduler().process_due_schedules(session=worker_db)

    with (
        patch.object(PulseService, "generate_report", side_effect=_fake_generate_report),
        concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool,
    ):
            f1 = pool.submit(_worker)
            f2 = pool.submit(_worker)
            res1 = f1.result(timeout=15)
            res2 = f2.result(timeout=15)

    assert len(res1) + len(res2) == 1
    with wp2_pg_session_factory() as verify_db:
        reports = verify_db.execute(
            select(PulseGeneratedReport).where(PulseGeneratedReport.schedule_id == sched.id)
        ).scalars().all()
        assert len(reports) == 1


def test_wp2_02_pulse_schedule_skip_locked_contention_and_rollback_recovery(wp2_pg_session_factory) -> None:
    """Locked schedule is skipped by Worker B, and after Worker A rolls back it is safely claimed."""
    tag = uuid4().hex[:8]
    with wp2_pg_session_factory() as setup_db:
        org, biz = _seed_tenant(setup_db, tag)
        sched = _seed_due_schedule(setup_db, biz.id, org.id, tag)

    lock_acquired = threading.Event()
    release_lock = threading.Event()

    def _holder() -> None:
        with wp2_pg_session_factory() as db_a:
            claimed = db_a.execute(
                select(PulseReportSchedule)
                .where(PulseReportSchedule.id == sched.id)
                .with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            assert claimed is not None
            lock_acquired.set()
            assert release_lock.wait(timeout=10)
            db_a.rollback()

    with patch.object(PulseService, "generate_report", side_effect=_fake_generate_report):
        t = threading.Thread(target=_holder)
        t.start()
        assert lock_acquired.wait(timeout=10)

        # While Worker A holds the row lock, Worker B skips it without blocking
        with wp2_pg_session_factory() as db_b:
            skipped_res = PulseScheduler().process_due_schedules(session=db_b)
            assert skipped_res == []

        release_lock.set()
        t.join(timeout=10)

        # After Worker A rollback, Worker B cleanly claims and processes the schedule
        with wp2_pg_session_factory() as db_b2:
            recovered_res = PulseScheduler().process_due_schedules(session=db_b2)
            assert len(recovered_res) == 1


def test_wp2_03_abandoned_ingestion_scan_recovery_after_crash(wp2_pg_session_factory) -> None:
    """Stale RUNNING FindingScanRun is marked FAILED and re-reconciled idempotently."""
    tag = uuid4().hex[:8]
    with wp2_pg_session_factory() as db:
        org, biz = _seed_tenant(db, tag)
        job = _seed_completed_job(db, biz.id, org.id, tag)
        stale_ts = datetime.now(UTC) - timedelta(minutes=30)
        stale_run = FindingScanRun(
            business_id=biz.id,
            organization_id=org.id,
            status="RUNNING",
            trigger_type="INGESTION",
            metrics_scanned=[],
            metadata_json={"ingestion_job_id": job.id},
        )
        db.add(stale_run)
        db.commit()
        db.execute(
            text("UPDATE continuous_scan_runs SET created_at = :ts, updated_at = :ts WHERE id = :rid"),
            {"ts": stale_ts, "rid": stale_run.id},
        )
        db.commit()

        res = ContinuousIntelligenceService.reconcile_pending_ingestion_scans(
            db=db,
            business_id=biz.id,
            stale_running_after_seconds=900,
        )
        assert len(res) == 1
        assert res[0].status == "COMPLETED"

        runs = db.execute(
            select(FindingScanRun).where(FindingScanRun.business_id == biz.id)
        ).scalars().all()
        assert len(runs) == 2
        statuses = {r.status for r in runs}
        assert statuses == {"FAILED", "COMPLETED"}
        recovered = next(r for r in runs if r.status == "FAILED")
        assert recovered.metadata_json is not None
        assert recovered.metadata_json.get("recovery_reason") == "stale_running_timeout"

        # Idempotent on subsequent call
        res_again = ContinuousIntelligenceService.reconcile_pending_ingestion_scans(
            db=db,
            business_id=biz.id,
            stale_running_after_seconds=900,
        )
        assert res_again == []


def test_wp2_04_active_running_scan_protected_from_reclaim(wp2_pg_session_factory) -> None:
    """A fresh RUNNING scan within the lease window must NOT be reclaimed."""
    tag = uuid4().hex[:8]
    with wp2_pg_session_factory() as db:
        org, biz = _seed_tenant(db, tag)
        job = _seed_completed_job(db, biz.id, org.id, tag)
        active_run = FindingScanRun(
            business_id=biz.id,
            organization_id=org.id,
            status="RUNNING",
            trigger_type="INGESTION",
            metrics_scanned=[],
            metadata_json={"ingestion_job_id": job.id},
        )
        db.add(active_run)
        db.commit()

        res = ContinuousIntelligenceService.reconcile_pending_ingestion_scans(
            db=db,
            business_id=biz.id,
            stale_running_after_seconds=900,
        )
        assert res == []
        db.refresh(active_run)
        assert active_run.status == "RUNNING"


def test_wp2_05_abandoned_scan_retry_limit_enforcement(wp2_pg_session_factory) -> None:
    """When prior FAILED attempts reach max_recovery_attempts, stale RUNNING is terminated without retry."""
    tag = uuid4().hex[:8]
    with wp2_pg_session_factory() as db:
        org, biz = _seed_tenant(db, tag)
        job = _seed_completed_job(db, biz.id, org.id, tag)
        for idx in range(3):
            db.add(
                FindingScanRun(
                    business_id=biz.id,
                    organization_id=org.id,
                    status="FAILED",
                    trigger_type="INGESTION",
                    metrics_scanned=[],
                    error_message=f"Prior failure {idx}",
                    metadata_json={"ingestion_job_id": job.id},
                )
            )
        stale_ts = datetime.now(UTC) - timedelta(minutes=30)
        stale_run = FindingScanRun(
            business_id=biz.id,
            organization_id=org.id,
            status="RUNNING",
            trigger_type="INGESTION",
            metrics_scanned=[],
            metadata_json={"ingestion_job_id": job.id},
        )
        db.add(stale_run)
        db.commit()
        db.execute(
            text("UPDATE continuous_scan_runs SET created_at = :ts, updated_at = :ts WHERE id = :rid"),
            {"ts": stale_ts, "rid": stale_run.id},
        )
        db.commit()

        res = ContinuousIntelligenceService.reconcile_pending_ingestion_scans(
            db=db,
            business_id=biz.id,
            stale_running_after_seconds=900,
            max_recovery_attempts=3,
        )
        assert res == []
        db.refresh(stale_run)
        assert stale_run.status == "FAILED"
        assert stale_run.metadata_json is not None
        assert stale_run.metadata_json.get("recovery_terminal") is True

        all_runs = db.execute(
            select(FindingScanRun).where(FindingScanRun.business_id == biz.id)
        ).scalars().all()
        assert len(all_runs) == 4


def test_wp2_06_tenant_isolation_and_session_cleanup_on_exception(wp2_pg_session_factory) -> None:
    """Per-business failure isolates cleanly: distinct sessions, all closed, healthy tenant commits."""
    tag_a = f"a_{uuid4().hex[:6]}"
    tag_b = f"b_{uuid4().hex[:6]}"
    with wp2_pg_session_factory() as setup_db:
        org_a, biz_a = _seed_tenant(setup_db, tag_a)
        org_b, biz_b = _seed_tenant(setup_db, tag_b)
        _seed_completed_job(setup_db, biz_a.id, org_a.id, tag_a)
        _seed_completed_job(setup_db, biz_b.id, org_b.id, tag_b)
        sched_b = _seed_due_schedule(setup_db, biz_b.id, org_b.id, tag_b)
        biz_a_id = biz_a.id
        biz_b_id = biz_b.id
        sched_b_id = sched_b.id

    opened_ids: list[int] = []
    closed_ids: list[int] = []

    class _TrackedSessionFactory:
        def __call__(self) -> Session:
            sess = wp2_pg_session_factory()
            opened_ids.append(id(sess))
            orig_close = sess.close

            def _tracked_close() -> None:
                closed_ids.append(id(sess))
                orig_close()

            sess.close = _tracked_close  # type: ignore[method-assign]
            return sess

    orig_reconcile = ContinuousIntelligenceService.reconcile_pending_ingestion_scans

    def _failing_for_a(db: Session, business_id: str, current_user: Any = None, limit: int = 10, **kwargs: Any):
        if business_id == biz_a_id:
            # Dirty the session before raising to prove isolation prevents PendingRollbackError
            db.execute(text("SELECT 1"))
            raise RuntimeError("Simulated isolated tenant DB failure")
        return orig_reconcile(db=db, business_id=business_id, current_user=current_user, limit=limit, **kwargs)

    with (
        patch.object(ContinuousIntelligenceService, "reconcile_pending_ingestion_scans", side_effect=_failing_for_a),
        patch.object(PulseService, "generate_report", side_effect=_fake_generate_report),
    ):
        summary = ContinuousIntelligenceScheduler.run_single_tick(
            max_businesses=200,
            batch_size=5,
            session_factory=_TrackedSessionFactory(),
        )

    assert len(opened_ids) >= 4
    assert len(set(opened_ids)) == len(opened_ids)
    assert set(opened_ids) == set(closed_ids)
    assert any(e["business_id"] == biz_a_id for e in summary["errors"])
    assert not any(e["business_id"] == biz_b_id for e in summary["errors"])

    with wp2_pg_session_factory() as verify_db:
        runs_b = verify_db.execute(
            select(FindingScanRun).where(FindingScanRun.business_id == biz_b_id)
        ).scalars().all()
        assert len(runs_b) == 1
        assert runs_b[0].status == "COMPLETED"

        reports_b = verify_db.execute(
            select(PulseGeneratedReport).where(PulseGeneratedReport.schedule_id == sched_b_id)
        ).scalars().all()
        assert len(reports_b) == 1
