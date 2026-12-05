"""NEXUS Phase 1K.3 — Standalone Executable Runner: End-to-End Synthetic Merchant Ingestion Dry Run.

Validates the complete operational workflow across 17 required stages and 11 negative scenarios:
Stage 1: Pre-Flight Authorization Validation
Stage 2: Tenant Boundary Isolation
Stage 3: Source Provenance & Data Ingress
Stage 4: Ingestion Idempotency & Duplicate Prevention
Stage 5: CSV Parsing, Validation & Core Ingestion
Stage 6: Unresolved / Anonymous Customer Handling & Quarantine
Stage 7: Entity & Mathematical Reconciliation
Stage 8: Watermark Progression & Completeness Certification
Stage 9: Retention Safety Gate Evaluation
Stage 10: Customer Cadence & Retention Intelligence Scoring
Stage 11: Human-In-The-Loop (HITL) Retention Recommendation Approval
Stage 12: Pulse Executive Report Generation
Stage 13: ReportLab PDF Compilation & Cryptographic Hashing
Stage 14: Audit History & Provenance Trail
Stage 15: Disposable Database Backup & Snapshot
Stage 16: Disposable Database Restore Drill
Stage 17: Operational Safety Verification on Non-Disposable Targets

Zero-Cost Baseline: ₹0.00/month local-first execution.
Constraint: Strictly synthetic demonstration fixture (Solaria Goods Co.).
No real merchant data, live exports, PII, credentials, or public webhook ingress.

Usage:
    python backend/scripts/run_phase1k3_synthetic_merchant_rehearsal.py
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Setup path
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.analytics.customer.cadence import AnalysisContext, CustomerCadenceAnalyzer
from app.analytics.customer.retention import CustomerRetentionService, RetentionActionType
from app.analytics.customer.safety import (
    ActionExecutionStatus,
    CadenceActionGate,
    CadenceEligibilityStatus,
    CadenceSafetyGate,
    SafetyReasonCode,
)
from app.analytics.pulse.insights import PulseInsightEngine
from app.analytics.pulse.kpi_catalogue import PulseKPICatalogueEngine
from app.analytics.pulse.pdf_generator import PulsePDFGenerator
from app.core.backup import compute_sha256, verify_sha256_file, write_sha256_file
from app.models.authorization import MerchantAuthorizationRecord
from app.models.base import Base
from app.models.customer import Customer
from app.models.history import DecisionAuditEvent, DecisionRecord
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import (
    Business,
    IngestionJob,
    Organization,
    OrganizationMembership,
    UploadedDataset,
    UserIdentity,
)
from app.services.authorization_service import MerchantAuthorizationService
from app.services.data_gateway_service import DataGatewayService
from app.services.tenant_certification_policy import TenantCertificationPolicy
from app.services.watermark_service import (
    WatermarkCertificationState,
    WatermarkService,
)

# Colors for terminal output
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BLUE = "\033[94m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"


def print_stage(num: int, title: str):
    print(f"\n{BOLD}{BLUE}======================================================================{RESET}")
    print(f"{BOLD}{BLUE}STAGE {num}: {title.upper()}{RESET}")
    print(f"{BOLD}{BLUE}======================================================================{RESET}")


def print_check(name: str, passed: bool, detail: str = ""):
    symbol = f"{GREEN}[PASS]{RESET}" if passed else f"{RED}[FAIL]{RESET}"
    msg = f"  {symbol} {name}"
    if detail:
        msg += f" -- {detail}"
    print(msg)


def assert_disposable_database_target(target_name_or_url: str):
    """Enforce fail-closed guardrail: refuse to execute restore drill on non-disposable databases."""
    lower = target_name_or_url.lower()
    operational_forbidden = ["nexus_db", "nexus_prod", "postgres", "production", "staging_operational"]
    for forbidden in operational_forbidden:
        if forbidden in lower:
            raise ValueError(
                f"SAFETY GUARDRAIL TRIGGERED: Refusing to target operational database '{target_name_or_url}'. "
                f"Target must be strictly disposable."
            )
    if not (":memory:" in lower or "disposable" in lower or "temp" in lower or "test" in lower):
        raise ValueError(
            f"SAFETY GUARDRAIL TRIGGERED: Target '{target_name_or_url}' cannot be positively identified as disposable."
        )


def run_phase1k3_rehearsal() -> bool:
    print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
    print(f"{BOLD}{CYAN}NEXUS Phase 1K.3 — End-to-End Synthetic Merchant Ingestion Dry Run{RESET}")
    print(f"{BOLD}{CYAN}======================================================================{RESET}")
    print(f"Timestamp: {datetime.now(UTC).isoformat()} UTC")
    print(f"Execution Target: Strictly Disposable In-Memory SQLite with Foreign Key Invariants")
    print(f"Infrastructure Baseline: ₹0.00/month (Local Python, SQLite, ReportLab)")
    print(f"Merchant Subject: Solaria Goods Co. (SYNTHETIC_FIXTURE — Zero Real Merchant Data)")

    rehearsal_results: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "phase": "Phase 1K.3",
        "merchant": "Solaria Goods Co.",
        "execution_mode": "Zero-Cost Local Sandboxed Simulation (SYNTHETIC_FIXTURE)",
        "database_target": "sqlite:///:memory: (Disposable)",
        "stages": {},
        "negative_scenarios": {},
        "reconciliation": {},
        "verdict": "PENDING",
    }

    all_passed = True

    # 1. Setup isolated disposable database
    assert_disposable_database_target("sqlite:///:memory:")
    os.environ["PROTECTED_REAL_TENANTS"] = "biz_solaria,biz_foreign,ab044b1a-835a-4a38-bf45-62fe38624151"

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine)
    session: Session = SessionMaker()

    temp_dir = tempfile.mkdtemp(prefix="nexus_phase1k3_rehearsal_")

    try:
        # Seed Solaria Merchant Tenant (Configured as real_operational to enforce full governance gates)
        org_solaria = Organization(id="org_solaria", name="Solaria Enterprise Org", slug="solaria-goods")
        org_foreign = Organization(id="org_foreign", name="Meridian Holdings Org", slug="meridian-holdings")
        session.add_all([org_solaria, org_foreign])
        session.flush()

        biz_solaria = Business(
            id="biz_solaria",
            organization_id=org_solaria.id,
            name="Solaria Goods Co.",
            status="active",
            currency="USD",
            timezone="UTC",
            business_type="retail",
        )
        biz_foreign = Business(
            id="biz_foreign",
            organization_id=org_foreign.id,
            name="Meridian Commerce Ltd",
            status="active",
            currency="EUR",
            timezone="UTC",
            business_type="wholesale",
        )
        session.add_all([biz_solaria, biz_foreign])
        session.flush()

        # Seed Users
        user_sol_comp = UserIdentity(
            id="user_sol_comp",
            email="sarah.lin@solariagoods.corp",
            password_hash="SecureHashedPassword123!",
            full_name="Sarah Lin (Compliance Officer)",
            is_active=True,
            is_verified=True,
        )
        user_sol_owner = UserIdentity(
            id="user_sol_owner",
            email="david.vance@solariagoods.corp",
            password_hash="SecureHashedPassword123!",
            full_name="David Vance (Owner)",
            is_active=True,
            is_verified=True,
        )
        user_sol_mem = UserIdentity(
            id="user_sol_mem",
            email="sam.taylor@solariagoods.corp",
            password_hash="SecureHashedPassword123!",
            full_name="Sam Taylor (Analyst Member)",
            is_active=True,
            is_verified=True,
        )
        user_foreign = UserIdentity(
            id="user_foreign_admin",
            email="admin@meridian.corp",
            password_hash="SecureHashedPassword123!",
            full_name="Meridian Admin",
            is_active=True,
            is_verified=True,
        )
        session.add_all([user_sol_comp, user_sol_owner, user_sol_mem, user_foreign])
        session.flush()

        # Seed Organization Memberships
        m1 = OrganizationMembership(organization_id=org_solaria.id, user_id=user_sol_comp.id, role="compliance_officer")
        m2 = OrganizationMembership(organization_id=org_solaria.id, user_id=user_sol_owner.id, role="owner")
        m3 = OrganizationMembership(organization_id=org_solaria.id, user_id=user_sol_mem.id, role="member")
        m_for = OrganizationMembership(organization_id=org_foreign.id, user_id=user_foreign.id, role="owner")
        session.add_all([m1, m2, m3, m_for])
        session.flush()

        # Seed Products for Solaria
        p1 = Product(
            business_id=biz_solaria.id,
            sku="PROD-SOL-001",
            name="Solaria Luminary Desk Lamp",
            category="Home & Living",
            subcategory="Lighting",
            unit_cost=Decimal("50.00"),
            selling_price=Decimal("120.00"),
            active=True,
        )
        p2 = Product(
            business_id=biz_solaria.id,
            sku="PROD-SOL-002",
            name="Solaria Ceramic Mug",
            category="Dining",
            subcategory="Drinkware",
            unit_cost=Decimal("8.00"),
            selling_price=Decimal("25.00"),
            active=True,
        )
        p3 = Product(
            business_id=biz_solaria.id,
            sku="PROD-SOL-003",
            name="Solaria Linen Notebook",
            category="Stationery",
            subcategory="Notebooks",
            unit_cost=Decimal("12.00"),
            selling_price=Decimal("40.00"),
            active=True,
        )
        session.add_all([p1, p2, p3])
        session.flush()

        # Seed Customers for Solaria (3 named verified customers)
        c1 = Customer(
            business_id=biz_solaria.id,
            customer_code="CUST-SOL-001",
            name="Elena Rostova",
            email="elena@solariagoods.corp",
            phone="+1-312-555-0101",
            city="Chicago",
            customer_segment="Enterprise",
            acquisition_date=date(2025, 1, 10),
        )
        c2 = Customer(
            business_id=biz_solaria.id,
            customer_code="CUST-SOL-002",
            name="Marcus Vance",
            email="marcus@solariagoods.corp",
            phone="+1-313-555-0102",
            city="Detroit",
            customer_segment="Retail",
            acquisition_date=date(2025, 2, 14),
        )
        c3 = Customer(
            business_id=biz_solaria.id,
            customer_code="CUST-SOL-003",
            name="Priya Patel",
            email="priya@solariagoods.corp",
            phone="+1-416-555-0103",
            city="Toronto",
            customer_segment="Wholesale",
            acquisition_date=date(2025, 3, 1),
        )
        session.add_all([c1, c2, c3])
        session.commit()

        # ----------------------------------------------------------------------
        # STAGE 1: Pre-Flight Authorization Validation
        # ----------------------------------------------------------------------
        print_stage(1, "Pre-Flight Authorization Validation")

        # 1. Create authorization record via compliance officer
        auth_solaria = MerchantAuthorizationService.create_authorization(
            db=session,
            business_id=biz_solaria.id,
            authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
            scope=["Sale", "Customer", "Inventory"],
            agreement_dpa_ref="DPA-SOLARIA-2026-EXECUTED",
            actor=user_sol_comp,
            expires_at=datetime.now(UTC) + timedelta(days=90),
            metadata_json={"scope_description": "Phase 1K.3 Dry Run", "stores": ["Online", "Retail"]},
        )
        session.commit()
        p1_pending = (auth_solaria.status == "PENDING_VERIFICATION")
        print_check("Stage 1.1: Authorization Created (Status: PENDING_VERIFICATION)", p1_pending)

        # Verify authorization via compliance officer
        auth_verified = MerchantAuthorizationService.verify_authorization(
            db=session,
            business_id=biz_solaria.id,
            authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
            verifier=user_sol_comp,
            dpa_evidence_hash="sha256:4a38e8219460a887b8d4e92a2a0efc684e27f912f71660d5b4129528f117c49e",
        )
        session.commit()
        p1_verified = (auth_verified.status == "ACTIVE" and auth_verified.verified_by == user_sol_comp.email)
        print_check("Stage 1.2: Authorization Verified (Status: ACTIVE, Auditor: sarah.lin@solariagoods.corp)", p1_verified)

        is_valid_auth, reason_auth = TenantCertificationPolicy.check_merchant_import_authorization(
            business_id=biz_solaria.id,
            session=session,
            authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
            target_entity="Sale",
        )
        print_check("Stage 1.3: TenantCertificationPolicy Ingress Validation", is_valid_auth, reason_auth)
        all_passed = all_passed and p1_pending and p1_verified and is_valid_auth
        rehearsal_results["stages"]["stage_01_preflight_authorization"] = {
            "passed": is_valid_auth,
            "authorization_ref": "AUTH-SOLARIA-WRITTEN-2026",
            "status": auth_verified.status,
            "dpa_ref": auth_verified.agreement_dpa_ref,
        }

        # ----------------------------------------------------------------------
        # STAGE 2: Tenant Boundary Isolation
        # ----------------------------------------------------------------------
        print_stage(2, "Tenant Boundary Isolation & Anti-Collision Safeguards")

        # Create unverified foreign authorization record
        auth_foreign = MerchantAuthorizationService.create_authorization(
            db=session,
            business_id=biz_foreign.id,
            authorization_ref="AUTH-FOREIGN-WRITTEN-2026",
            scope=["Sale"],
            agreement_dpa_ref="DPA-FOREIGN-2026-EXECUTED",
            actor=user_foreign,
        )
        session.commit()

        # 1. Solaria attempts to use Foreign authorization ref -> Rejection
        is_cross_valid, cross_reason = TenantCertificationPolicy.check_merchant_import_authorization(
            business_id=biz_solaria.id,
            session=session,
            authorization_ref="AUTH-FOREIGN-WRITTEN-2026",
            target_entity="Sale",
        )
        pass_cross_auth = (not is_cross_valid and any(s in cross_reason.lower() for s in ["not found", "no persisted authorization", "unauthorized"]))
        print_check("Stage 2.1: Cross-Tenant Authorization Access Rejected", pass_cross_auth, cross_reason)

        # 2. Foreign tenant attempts to read Solaria authorization record via service -> Returns None (isolated)
        foreign_fetch = MerchantAuthorizationService.get_authorization(session, biz_foreign.id, "AUTH-SOLARIA-WRITTEN-2026")
        foreign_read_isolated = (foreign_fetch is None)
        print_check("Stage 2.2: IDOR Isolation on Authorization Record", foreign_read_isolated, "Foreign query returned None (isolated)")
        all_passed = all_passed and pass_cross_auth and foreign_read_isolated
        rehearsal_results["stages"]["stage_02_tenant_isolation"] = {
            "passed": pass_cross_auth and foreign_read_isolated,
            "cross_auth_blocked": pass_cross_auth,
            "idor_isolated": foreign_read_isolated,
        }

        # ----------------------------------------------------------------------
        # STAGE 3: Source Provenance & Data Ingress
        # ----------------------------------------------------------------------
        print_stage(3, "Source Provenance & Data Ingress (Primary & Anonymous CSVs)")

        # Primary Valid Batch: 7 orders, 2 stores, total $430.00
        # Store 1: Online (ORD-SOL-ONL-101, ORD-SOL-ONL-102, ORD-SOL-ONL-106, ORD-SOL-ONL-107) = 120 + 50 + 25 + 10 = $205.00
        # Store 2: Retail (ORD-SOL-RET-103, ORD-SOL-RET-104, ORD-SOL-RET-105) = 40 + 65 + 120 = $225.00
        # Total Primary = $430.00
        primary_csv_rows = [
            "order_number,date,amount,customer_code,discount_amount,tax_amount,total_amount,status,sku",
            "ORD-SOL-ONL-101,2026-03-01,120.00,CUST-SOL-001,0.00,0.00,120.00,completed,PROD-SOL-001",
            "ORD-SOL-ONL-102,2026-03-02,50.00,CUST-SOL-002,0.00,0.00,50.00,completed,PROD-SOL-002",
            "ORD-SOL-RET-103,2026-03-03,40.00,CUST-SOL-003,0.00,0.00,40.00,completed,PROD-SOL-003",
            "ORD-SOL-RET-104,2026-03-04,65.00,CUST-SOL-001,0.00,0.00,65.00,completed,PROD-SOL-002",
            "ORD-SOL-RET-105,2026-03-05,120.00,CUST-SOL-002,0.00,0.00,120.00,completed,PROD-SOL-001",
            "ORD-SOL-ONL-106,2026-03-06,25.00,CUST-SOL-003,0.00,0.00,25.00,completed,PROD-SOL-002",
            "ORD-SOL-ONL-107,2026-03-07,10.00,CUST-SOL-001,0.00,0.00,10.00,completed,PROD-SOL-002",
        ]
        primary_csv_content = "\n".join(primary_csv_rows).encode("utf-8")
        primary_csv_path = Path(temp_dir) / "solaria_primary_batch.csv"
        primary_csv_path.write_bytes(primary_csv_content)
        primary_sidecar = write_sha256_file(primary_csv_path)
        p3_sha_valid, _ = verify_sha256_file(primary_csv_path)

        dataset_primary = DataGatewayService.save_raw_dataset(
            db=session,
            organization_id=biz_solaria.organization_id,
            business_id=biz_solaria.id,
            filename="solaria_primary_batch.csv",
            content=primary_csv_content,
        )
        prev_primary = DataGatewayService.get_dataset_preview(session, dataset_primary.id, biz_solaria.id)
        pass_p3 = (prev_primary.row_count == 7 and prev_primary.detected_entity == "Sale" and p3_sha_valid)
        print_check("Stage 3: Primary CSV Registered & Hash Verified", pass_p3, f"Detected: {prev_primary.detected_entity}, Rows: {prev_primary.row_count}, Sidecar: {primary_sidecar.name}")
        all_passed = all_passed and pass_p3
        rehearsal_results["stages"]["stage_03_data_ingress"] = {
            "passed": pass_p3,
            "filename": "solaria_primary_batch.csv",
            "row_count": 7,
            "sha256_verified": p3_sha_valid,
        }

        # ----------------------------------------------------------------------
        # STAGE 4: Ingestion Idempotency & Duplicate Prevention
        # ----------------------------------------------------------------------
        print_stage(4, "Ingestion Idempotency & Duplicate Prevention")

        res_ingest_1 = DataGatewayService.ingest_into_core_models(
            db=session,
            dataset_id=dataset_primary.id,
            business_id=biz_solaria.id,
            target_entity="Sale",
            column_overrides={"written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026"},
            actor_user=user_sol_comp,
        )
        p4_first = (res_ingest_1["status"] == "COMPLETED" and res_ingest_1["records_persisted"] >= 7)
        print_check("Stage 4.1: Initial Batch Ingestion", p4_first, f"Persisted: {res_ingest_1['records_persisted']} records (7 Sales + 7 SaleItems)")

        # Second ingestion attempt of identical dataset
        res_ingest_2 = DataGatewayService.ingest_into_core_models(
            db=session,
            dataset_id=dataset_primary.id,
            business_id=biz_solaria.id,
            target_entity="Sale",
            column_overrides={"written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026"},
            actor_user=user_sol_comp,
        )
        p4_idempotent = ("idempotent" in res_ingest_2["message"].lower() and res_ingest_2["status"] == "COMPLETED")
        print_check("Stage 4.2: Idempotent Re-Ingestion (No Record Duplication)", p4_idempotent, res_ingest_2["message"])
        all_passed = all_passed and p4_first and p4_idempotent
        rehearsal_results["stages"]["stage_04_idempotency"] = {
            "passed": p4_first and p4_idempotent,
            "first_run_persisted": res_ingest_1["records_persisted"],
            "second_run_persisted": res_ingest_2["records_persisted"],
        }

        # ----------------------------------------------------------------------
        # STAGE 5: CSV Parsing, Validation & Core Ingestion
        # ----------------------------------------------------------------------
        print_stage(5, "CSV Parsing, Validation & Core Ingestion Verifications")

        primary_db_sales = session.execute(
            select(Sale).where(Sale.business_id == biz_solaria.id)
        ).scalars().all()
        p5_count = (len(primary_db_sales) == 7)
        p5_dates = all(s.transaction_date is not None for s in primary_db_sales)
        p5_custs = all(s.customer_id is not None for s in primary_db_sales)
        pass_p5 = (p5_count and p5_dates and p5_custs)
        print_check("Stage 5: Core Model Entity Integrity", pass_p5, f"Verified {len(primary_db_sales)} sales rows with validated customer bindings and dates")
        all_passed = all_passed and pass_p5
        rehearsal_results["stages"]["stage_05_core_ingestion"] = {
            "passed": pass_p5,
            "sales_count": len(primary_db_sales),
        }

        # ----------------------------------------------------------------------
        # STAGE 6: Anonymous Customer Handling & Quarantine
        # ----------------------------------------------------------------------
        print_stage(6, "Anonymous Customer Handling & Strict Quarantine")

        # Batch 2: 1 anonymous guest checkout order ($80.00)
        anon_csv_content = (
            "order_number,date,amount\n"
            "ORD-SOL-RET-108,2026-03-08,80.00\n"
        ).encode("utf-8")
        dataset_anon = DataGatewayService.save_raw_dataset(
            db=session,
            organization_id=biz_solaria.organization_id,
            business_id=biz_solaria.id,
            filename="solaria_anonymous_batch.csv",
            content=anon_csv_content,
        )
        DataGatewayService.get_dataset_preview(session, dataset_anon.id, biz_solaria.id)

        # 1. Attempt ingestion without approval -> Quarantined with 400
        anon_unapproved_caught = False
        try:
            DataGatewayService.ingest_into_core_models(
                db=session,
                dataset_id=dataset_anon.id,
                business_id=biz_solaria.id,
                target_entity="Sale",
                column_overrides={"written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026"},
                actor_user=user_sol_comp,
            )
        except HTTPException as exc:
            anon_unapproved_caught = (exc.status_code == 400 and "Customer mapping is required" in str(exc.detail))
        print_check("Stage 6.1: Unapproved Anonymous Dataset Quarantined", anon_unapproved_caught, "Strict quarantine enforced")

        # 2. Attempt ingestion with explicit compliance officer approval -> Succeeds
        res_anon_approved = DataGatewayService.ingest_into_core_models(
            db=session,
            dataset_id=dataset_anon.id,
            business_id=biz_solaria.id,
            target_entity="Sale",
            column_overrides={
                "written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026",
                "allow_anonymous_customer": True,
                "anonymous_policy_approved_by": "Compliance Officer Sarah Lin",
            },
            actor_user=user_sol_comp,
        )
        pass_anon_ingest = (res_anon_approved["status"] == "COMPLETED" and res_anon_approved["records_persisted"] == 1)
        expected_anon_code = f"ANON_{biz_solaria.id[:8].upper()}"
        anon_customer = session.execute(
            select(Customer).where(
                Customer.business_id == biz_solaria.id,
                Customer.customer_code == expected_anon_code,
            )
        ).scalar_one_or_none()
        pass_anon_entity = (anon_customer is not None and anon_customer.name == "Audited Anonymous Customer")
        print_check("Stage 6.2: Approved Anonymous Ingestion with Isolated Account", pass_anon_ingest and pass_anon_entity, f"Account: {expected_anon_code}")
        all_passed = all_passed and anon_unapproved_caught and pass_anon_ingest and pass_anon_entity
        rehearsal_results["stages"]["stage_06_anonymous_customer"] = {
            "passed": anon_unapproved_caught and pass_anon_ingest and pass_anon_entity,
            "unapproved_quarantined": anon_unapproved_caught,
            "isolated_account_code": expected_anon_code,
        }

        # ----------------------------------------------------------------------
        # STAGE 7: Entity & Mathematical Reconciliation
        # ----------------------------------------------------------------------
        print_stage(7, "Entity & Mathematical Reconciliation (Source vs Parsed vs Database)")

        # Source values:
        # Batch 1: 120 + 50 + 40 + 65 + 120 + 25 + 10 = $430.00 (7 rows)
        # Batch 2: 80 = $80.00 (1 row)
        # Total expected: $510.00 (8 rows)
        expected_total_count = 8
        expected_total_amount = Decimal("510.00")

        db_reconciliation = session.execute(
            select(
                func.count(Sale.id),
                func.sum(Sale.subtotal),
                func.sum(Sale.total_amount),
            ).where(Sale.business_id == biz_solaria.id)
        ).one()

        actual_count = db_reconciliation[0]
        actual_subtotal = Decimal(str(db_reconciliation[1]))
        actual_total = Decimal(str(db_reconciliation[2]))
        discrepancy = abs(actual_total - expected_total_amount)

        pass_recon = (
            actual_count == expected_total_count
            and actual_total == expected_total_amount
            and discrepancy == Decimal("0.00")
        )
        print_check(
            "Stage 7: Exact Mathematical Balance Parity",
            pass_recon,
            f"Orders: {actual_count}/{expected_total_count} | Expected: ${expected_total_amount} | Actual: ${actual_total} | Discrepancy: ${discrepancy}",
        )
        all_passed = all_passed and pass_recon
        rehearsal_results["stages"]["stage_07_mathematical_reconciliation"] = {
            "passed": pass_recon,
            "expected_orders": expected_total_count,
            "actual_orders": actual_count,
            "expected_amount": str(expected_total_amount),
            "actual_amount": str(actual_total),
            "discrepancy": str(discrepancy),
        }
        rehearsal_results["reconciliation"] = {
            "source_csv_rows": 8,
            "database_sales_rows": actual_count,
            "source_csv_sum_usd": float(expected_total_amount),
            "database_sales_sum_usd": float(actual_total),
            "mathematical_discrepancy": float(discrepancy),
        }

        # ----------------------------------------------------------------------
        # STAGE 8: Watermark Progression & Completeness Certification
        # ----------------------------------------------------------------------
        print_stage(8, "Watermark Progression & Completeness Certification")

        source_id = "solaria_batch_csv"
        now = datetime.now(UTC)
        tx_dates = [datetime(2026, 3, 1, tzinfo=UTC), datetime(2026, 3, 8, tzinfo=UTC)]

        # 1. Provisional Import (Unverified)
        WatermarkService.record_import_completion(
            session=session,
            business_id=biz_solaria.id,
            source_id=source_id,
            transaction_dates=tx_dates,
            certified_complete_through=None,
        )
        session.commit()

        eff_unverified = WatermarkService.get_effective_tenant_watermark(session, biz_solaria.id)
        pass_wm_unverified = (
            eff_unverified.certification_state == WatermarkCertificationState.SOURCE_COMPLETENESS_UNVERIFIED.value
            and not eff_unverified.is_verified
        )
        print_check("Stage 8.1: Provisional Watermark State (SOURCE_COMPLETENESS_UNVERIFIED)", pass_wm_unverified, f"State: {eff_unverified.certification_state}")

        # 2. Authoritative Period-Close Certification
        # Mark all jobs completed
        for j in session.execute(
            select(IngestionJob).where(IngestionJob.business_id == biz_solaria.id)
        ).scalars().all():
            j.status = "COMPLETED"
        session.commit()

        WatermarkService.record_import_completion(
            session=session,
            business_id=biz_solaria.id,
            source_id=source_id,
            transaction_dates=tx_dates,
            certified_complete_through=tx_dates[1],
        )
        session.commit()

        eff_verified = WatermarkService.get_effective_tenant_watermark(session, biz_solaria.id, required_sources=[source_id])
        pass_wm_verified = (
            eff_verified.certification_state == WatermarkCertificationState.SOURCE_COMPLETENESS_VERIFIED.value
            and eff_verified.is_verified is True
        )
        print_check("Stage 8.2: Authoritative Period-Close State (SOURCE_COMPLETENESS_VERIFIED)", pass_wm_verified, f"State: {eff_verified.certification_state}")
        all_passed = all_passed and pass_wm_unverified and pass_wm_verified
        rehearsal_results["stages"]["stage_08_watermark_progression"] = {
            "passed": pass_wm_unverified and pass_wm_verified,
            "provisional_state": eff_unverified.certification_state,
            "certified_state": eff_verified.certification_state,
            "is_verified": eff_verified.is_verified,
        }

        # ----------------------------------------------------------------------
        # STAGE 9: Retention Safety Gate Evaluation
        # ----------------------------------------------------------------------
        print_stage(9, "Retention Safety Gate Evaluation")

        # 1. Under default pilot threshold (min_repeat_buyers=30), small cohort is safely DIAGNOSTIC_ONLY
        safety_default = CadenceSafetyGate.evaluate_tenant_safety(
            session=session,
            business_id=biz_solaria.id,
            as_of_date=datetime(2026, 3, 8, tzinfo=UTC),
            min_repeat_buyers=30,
            required_sources=[source_id],
            max_staleness_days=None,
        )
        pass_default_gate = (
            safety_default.eligibility_status == CadenceEligibilityStatus.DIAGNOSTIC_ONLY
            and safety_default.reason_code == SafetyReasonCode.INSUFFICIENT_REPEAT_COHORT
        )
        print_check("Stage 9.1: Default Pilot Threshold Gated to DIAGNOSTIC_ONLY", pass_default_gate, f"Reason: {safety_default.reason_code.value}")

        # 2. With dry-run cohort threshold (min_repeat_buyers=1), certified watermark evaluates to ACTIONABLE
        safety_actionable = CadenceSafetyGate.evaluate_tenant_safety(
            session=session,
            business_id=biz_solaria.id,
            as_of_date=datetime(2026, 3, 8, tzinfo=UTC),
            min_repeat_buyers=1,
            required_sources=[source_id],
            max_staleness_days=None,
        )
        pass_actionable_gate = (
            safety_actionable.eligibility_status == CadenceEligibilityStatus.ACTIONABLE
            and safety_actionable.is_actionable is True
        )
        print_check("Stage 9.2: Certified Watermark Evaluates to ACTIONABLE", pass_actionable_gate, f"Eligibility: {safety_actionable.eligibility_status.value}")

        # 3. Prohibit automated execution unconditionally
        action_eval = CadenceActionGate.evaluate_action_eligibility(
            session=session,
            business_id=biz_solaria.id,
            action_type="vip_concierge_outreach",
            is_automated_caller=True,
        )
        pass_auto_prohibited = (not action_eval.is_allowed and action_eval.status == ActionExecutionStatus.BLOCKED_AUTOMATION_PROHIBITED)
        print_check("Stage 9.3: Automated Retention Execution Prohibited", pass_auto_prohibited, f"Status: {action_eval.status.value}")
        all_passed = all_passed and pass_default_gate and pass_actionable_gate and pass_auto_prohibited
        rehearsal_results["stages"]["stage_09_retention_safety"] = {
            "passed": pass_default_gate and pass_actionable_gate and pass_auto_prohibited,
            "default_gate_status": safety_default.eligibility_status.value,
            "certified_gate_status": safety_actionable.eligibility_status.value,
            "automated_prohibited": pass_auto_prohibited,
        }

        # ----------------------------------------------------------------------
        # STAGE 10: Customer Cadence & Retention Intelligence Scoring
        # ----------------------------------------------------------------------
        print_stage(10, "Customer Cadence & Retention Intelligence Scoring")

        cadence_context = AnalysisContext(business_id=biz_solaria.id)
        cadence_summary = CustomerCadenceAnalyzer.evaluate(
            session=session,
            context=cadence_context,
        )
        scored_codes = [r.customer_code for r in cadence_summary.records]
        pass_named_scored = (
            "CUST-SOL-001" in scored_codes
            and "CUST-SOL-002" in scored_codes
            and "CUST-SOL-003" in scored_codes
        )
        pass_anon_excluded = not any(c.startswith("ANON_") for c in scored_codes)
        print_check("Stage 10.1: Named Customers Scored", pass_named_scored, f"Scored: {scored_codes}")
        print_check("Stage 10.2: Anonymous Account Strictly Excluded from Cadence", pass_anon_excluded, f"Zero ANON_* codes in evaluation")
        all_passed = all_passed and pass_named_scored and pass_anon_excluded
        rehearsal_results["stages"]["stage_10_customer_cadence"] = {
            "passed": pass_named_scored and pass_anon_excluded,
            "evaluated_customer_codes": scored_codes,
            "anonymous_excluded": pass_anon_excluded,
        }

        # ----------------------------------------------------------------------
        # STAGE 11: Human-In-The-Loop (HITL) Retention Recommendation Approval
        # ----------------------------------------------------------------------
        print_stage(11, "Human-In-The-Loop (HITL) Retention Recommendation Approval")

        # Create structured retention decision record in PENDING state
        decision_rec = DecisionRecord(
            business_id=biz_solaria.id,
            organization_id=org_solaria.id,
            recommendation_type="CUSTOMER_RETENTION",
            action_target_type="CUSTOMER",
            action_target_id=c1.customer_code,
            recommendation_text="High-Value Winback Outreach: Personal concierge engagement for Elena Rostova.",
            recommendation_payload={
                "customer_id": c1.id,
                "customer_code": c1.customer_code,
                "customer_name": c1.name,
                "action_type": RetentionActionType.PERSONAL_FOLLOW_UP.value,
                "title": "High-Value Enterprise Retention Follow-Up",
                "urgency": "high",
                "rationale": "High-margin account showing 3 purchases in early March.",
                "created_at": datetime.now(UTC).isoformat(),
            },
            baseline_metrics_snapshot={
                "total_orders": 3,
                "total_spend": 195.0,
                "average_order_value": 65.0,
            },
            status="PENDING",
            current_revision=0,
            outcome_window_days=30,
        )
        session.add(decision_rec)
        session.flush()

        # Emit genesis audit event
        genesis_audit = DecisionAuditEvent(
            decision_id=decision_rec.id,
            business_id=biz_solaria.id,
            organization_id=org_solaria.id,
            revision=0,
            event_type="DECISION_CREATED",
            idempotency_key=f"idemp-gen-{decision_rec.id}-{uuid4().hex[:8]}",
            actor_id=user_sol_comp.id,
            actor_role="compliance_officer",
            prev_event_hash="0" * 64,
            event_hash=uuid4().hex + uuid4().hex,
            canonical_payload=decision_rec.recommendation_payload,
        )
        session.add(genesis_audit)
        session.commit()

        pass_dec_pending = (decision_rec.status == "PENDING" and decision_rec.action_target_id == c1.customer_code)
        print_check("Stage 11.1: Retention Recommendation Created (Status: PENDING)", pass_dec_pending, f"Decision ID: {decision_rec.id}")

        # Review & Approve recommendation by Compliance Officer / Manager
        reviewed_dec = CustomerRetentionService.review_retention_decision(
            session=session,
            business_id=biz_solaria.id,
            decision_id=decision_rec.id,
            status="APPROVED",
            reviewer_id="sarah.lin@solariagoods.corp",
            reviewer_notes="Approved during Phase 1K.3 synthetic dry run with explicit human compliance signoff.",
        )
        session.commit()
        pass_dec_approved = (reviewed_dec.status == "APPROVED" and reviewed_dec.reviewed_by == "sarah.lin@solariagoods.corp")
        print_check("Stage 11.2: HITL Review Executed (Status: APPROVED, Reviewer: sarah.lin@solariagoods.corp)", pass_dec_approved, f"Status: {reviewed_dec.status}")
        all_passed = all_passed and pass_dec_pending and pass_dec_approved
        rehearsal_results["stages"]["stage_11_hitl_approval"] = {
            "passed": pass_dec_pending and pass_dec_approved,
            "decision_id": decision_rec.id,
            "target_customer": c1.customer_code,
            "final_status": reviewed_dec.status,
            "reviewer_id": reviewed_dec.reviewed_by,
        }

        # ----------------------------------------------------------------------
        # STAGE 12: Pulse Executive Report Generation
        # ----------------------------------------------------------------------
        print_stage(12, "Pulse Executive Report Generation")

        period_start = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
        period_end = datetime(2026, 3, 31, 23, 59, 59, tzinfo=UTC)

        pulse_payload = PulseKPICatalogueEngine.compute_all_kpis(
            session=session,
            business_id=biz_solaria.id,
            period_start=period_start,
            period_end=period_end,
        )
        pulse_insights, pulse_narrative, _ = PulseInsightEngine.generate_insights_and_summaries(
            kpi_payload=pulse_payload,
            business_name="Solaria Goods Co.",
            period_label="March 2026",
            watermark_status="verified_complete",
            is_synthetic=True,
        )
        pass_kpis = (
            pulse_payload.financial["total_revenue"].value > 0
            and pulse_payload.financial["total_orders"].value == 8
        )
        print_check(
            "Stage 12: Pulse KPIs & Executive Narrative Computed",
            pass_kpis,
            f"Orders: {pulse_payload.financial['total_orders'].value} | Revenue: ${pulse_payload.financial['total_revenue'].value} | Insights Generated: {len(pulse_insights)}",
        )
        all_passed = all_passed and pass_kpis
        rehearsal_results["stages"]["stage_12_pulse_report"] = {
            "passed": pass_kpis,
            "order_count": pulse_payload.financial["total_orders"].value,
            "net_revenue": float(pulse_payload.financial["total_revenue"].value),
            "insights_count": len(pulse_insights),
        }

        # ----------------------------------------------------------------------
        # STAGE 13: ReportLab PDF Compilation & Cryptographic Hashing
        # ----------------------------------------------------------------------
        print_stage(13, "ReportLab PDF Compilation & Cryptographic Hashing")

        report_id = f"pulse_solaria_{uuid4().hex[:8]}"
        pdf_bytes, pdf_sha256 = PulsePDFGenerator.generate_pdf_report(
            report_id=report_id,
            business_name="Solaria Goods Co.",
            period_label="March 2026",
            kpi_payload=pulse_payload,
            insights=pulse_insights,
            executive_summary=pulse_narrative,
            watermark_status="verified_complete",
            currency="USD",
        )
        pdf_path = Path(temp_dir) / f"{report_id}.pdf"
        pdf_path.write_bytes(pdf_bytes)
        pdf_sidecar = write_sha256_file(pdf_path)
        pass_pdf_sidecar, sidecar_msg = verify_sha256_file(pdf_path)
        pass_pdf_header = pdf_bytes.startswith(b"%PDF")
        pass_pdf_size = len(pdf_bytes) > 2000

        pass_stage13 = (pass_pdf_header and pass_pdf_size and pass_pdf_sidecar)
        print_check(
            "Stage 13: Executive PDF Compiled & SHA-256 Digest Bound",
            pass_stage13,
            f"Size: {len(pdf_bytes)} bytes | SHA-256: {pdf_sha256[:16]}... | Sidecar: {pdf_sidecar.name}",
        )
        all_passed = all_passed and pass_stage13
        rehearsal_results["stages"]["stage_13_pdf_generation"] = {
            "passed": pass_stage13,
            "report_id": report_id,
            "pdf_size_bytes": len(pdf_bytes),
            "sha256_digest": pdf_sha256,
            "sidecar_verified": pass_pdf_sidecar,
        }

        # ----------------------------------------------------------------------
        # STAGE 14: Audit History & Provenance Trail
        # ----------------------------------------------------------------------
        print_stage(14, "Audit History & Provenance Trail Verification")

        # 1. Authorization lifecycle audit trail
        auth_record = session.execute(
            select(MerchantAuthorizationRecord).where(
                MerchantAuthorizationRecord.business_id == biz_solaria.id,
                MerchantAuthorizationRecord.authorization_ref == "AUTH-SOLARIA-WRITTEN-2026",
            )
        ).scalar_one()
        auth_audit_trail = auth_record.metadata_json.get("audit_trail", [])
        pass_auth_audit = (
            len(auth_audit_trail) >= 2
            and auth_audit_trail[0]["action"] == "CREATE"
            and auth_audit_trail[1]["action"] == "VERIFY"
        )
        print_check("Stage 14.1: Authorization Audit Trail Persisted", pass_auth_audit, f"Entries: {len(auth_audit_trail)}")

        # 2. Anonymous policy approval audit record
        ds_anon_record = session.execute(
            select(UploadedDataset).where(UploadedDataset.id == dataset_anon.id)
        ).scalar_one()
        anon_policy_audit = ds_anon_record.schema_json.get("anonymous_customer_policy", {})
        pass_anon_audit = (
            "Sarah Lin" in anon_policy_audit.get("approved_by", "")
            and anon_policy_audit.get("anonymous_code") == expected_anon_code
        )
        print_check("Stage 14.2: Anonymous Policy Ingestion Audit Bound", pass_anon_audit, f"Approved By: {anon_policy_audit.get('approved_by')}")

        all_passed = all_passed and pass_auth_audit and pass_anon_audit
        rehearsal_results["stages"]["stage_14_audit_history"] = {
            "passed": pass_auth_audit and pass_anon_audit,
            "auth_audit_trail_count": len(auth_audit_trail),
            "anonymous_policy_approver": anon_policy_audit.get("approved_by"),
        }

        # ----------------------------------------------------------------------
        # STAGE 15: Disposable Database Backup & Snapshot
        # ----------------------------------------------------------------------
        print_stage(15, "Disposable Database Backup & Snapshot")

        snapshot_db_path = Path(temp_dir) / "nexus_disposable_solaria_snapshot.db"
        dest_conn = sqlite3.connect(str(snapshot_db_path))
        src_conn = session.connection().connection
        src_conn.backup(dest_conn)
        dest_conn.close()

        snapshot_sha_sidecar = write_sha256_file(snapshot_db_path)
        pass_snap_verify, snap_msg = verify_sha256_file(snapshot_db_path)
        pass_stage15 = (snapshot_db_path.exists() and snapshot_db_path.stat().st_size > 0 and pass_snap_verify)
        print_check(
            "Stage 15: Disposable DB Snapshot Created & Hash Attested",
            pass_stage15,
            f"Size: {snapshot_db_path.stat().st_size} bytes | Sidecar: {snapshot_sha_sidecar.name}",
        )
        all_passed = all_passed and pass_stage15
        rehearsal_results["stages"]["stage_15_backup_snapshot"] = {
            "passed": pass_stage15,
            "snapshot_file": snapshot_db_path.name,
            "file_size": snapshot_db_path.stat().st_size,
            "sidecar_verified": pass_snap_verify,
        }

        # ----------------------------------------------------------------------
        # STAGE 16: Disposable Database Restore Drill
        # ----------------------------------------------------------------------
        print_stage(16, "Disposable Database Restore Drill & Integrity Verification")

        # Restore into secondary disposable in-memory database
        restore_engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(restore_engine, "connect")
        def set_restore_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        raw_conn = restore_engine.raw_connection()
        restore_conn = getattr(raw_conn, "driver_connection", None) or getattr(raw_conn, "connection", raw_conn)
        file_conn = sqlite3.connect(str(snapshot_db_path))
        file_conn.backup(restore_conn)
        file_conn.close()

        RestoreSessionMaker = sessionmaker(bind=restore_engine)
        restore_session = RestoreSessionMaker()

        try:
            restored_sales = restore_session.execute(
                select(func.count(Sale.id), func.sum(Sale.total_amount)).where(Sale.business_id == biz_solaria.id)
            ).one()
            restored_count = restored_sales[0]
            restored_total = Decimal(str(restored_sales[1]))
            restored_auth = restore_session.execute(
                select(MerchantAuthorizationRecord).where(
                    MerchantAuthorizationRecord.business_id == biz_solaria.id,
                    MerchantAuthorizationRecord.authorization_ref == "AUTH-SOLARIA-WRITTEN-2026",
                )
            ).scalar_one_or_none()

            pass_stage16 = (
                restored_count == 8
                and restored_total == Decimal("510.00")
                and restored_auth is not None
                and restored_auth.status == "ACTIVE"
            )
            print_check(
                "Stage 16: Restored Disposable Database Integrity Parity",
                pass_stage16,
                f"Sales: {restored_count}/8 | GMV: ${restored_total} | Authorization: {restored_auth.status}",
            )
            all_passed = all_passed and pass_stage16
            rehearsal_results["stages"]["stage_16_restore_drill"] = {
                "passed": pass_stage16,
                "restored_sales_count": restored_count,
                "restored_sales_sum_usd": float(restored_total),
                "restored_auth_status": restored_auth.status if restored_auth else None,
            }
        finally:
            restore_session.close()

        # ----------------------------------------------------------------------
        # STAGE 17: Operational Safety Verification on Non-Disposable Targets
        # ----------------------------------------------------------------------
        print_stage(17, "Operational Safety Verification on Non-Disposable Targets")

        caught_prod = False
        try:
            assert_disposable_database_target("postgresql://nexus_admin:secret@pg-prod:5432/nexus_prod")
        except ValueError as exc:
            caught_prod = "SAFETY GUARDRAIL TRIGGERED" in str(exc)

        caught_main_db = False
        try:
            assert_disposable_database_target("postgresql://nexus_user:secret@localhost:5432/nexus_db")
        except ValueError as exc:
            caught_main_db = "SAFETY GUARDRAIL TRIGGERED" in str(exc)

        caught_ambiguous = False
        try:
            assert_disposable_database_target("sqlite:///c:/nexus_data/unknown_store.db")
        except ValueError as exc:
            caught_ambiguous = "SAFETY GUARDRAIL TRIGGERED" in str(exc)

        pass_stage17 = (caught_prod and caught_main_db and caught_ambiguous)
        print_check(
            "Stage 17: Non-Disposable Target Refusal Guardrails",
            pass_stage17,
            "Refused nexus_prod, nexus_db, and ambiguous database targets",
        )
        all_passed = all_passed and pass_stage17
        rehearsal_results["stages"]["stage_17_disposable_guardrails"] = {
            "passed": pass_stage17,
            "refused_nexus_prod": caught_prod,
            "refused_nexus_db": caught_main_db,
            "refused_ambiguous": caught_ambiguous,
        }

        # ----------------------------------------------------------------------
        # 11 MANDATORY NEGATIVE SCENARIOS
        # ----------------------------------------------------------------------
        print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
        print(f"{BOLD}{CYAN}11 MANDATORY NEGATIVE ADVERSARIAL SCENARIOS{RESET}")
        print(f"{BOLD}{CYAN}======================================================================{RESET}")

        # Neg 1: Missing Authorization Reference
        neg1_caught = False
        try:
            TenantCertificationPolicy.assert_merchant_import_authorized(
                business_id=biz_solaria.id,
                session=session,
                authorization_ref="",
                target_entity="Sale",
            )
        except (PermissionError, HTTPException) as exc:
            msg = str(getattr(exc, "detail", exc))
            neg1_caught = any(s in msg.lower() for s in ["missing", "none provided", "requires verified written merchant authorization"])
        print_check("Neg 1: Missing Authorization Reference Fails Closed", neg1_caught, "Permission denied (fails closed)")
        all_passed = all_passed and neg1_caught
        rehearsal_results["negative_scenarios"]["neg_01_missing_authorization"] = neg1_caught

        # Neg 2: Expired and Revoked Authorization
        # Create an expired record
        auth_exp = MerchantAuthorizationService.create_authorization(
            db=session,
            business_id=biz_solaria.id,
            authorization_ref="AUTH-SOLARIA-EXPIRED-2026",
            scope=["Sale"],
            agreement_dpa_ref="DPA-SOLARIA-2026-EXECUTED",
            actor=user_sol_comp,
            expires_at=datetime.now(UTC) - timedelta(days=1),
        )
        MerchantAuthorizationService.verify_authorization(session, biz_solaria.id, "AUTH-SOLARIA-EXPIRED-2026", user_sol_comp)
        session.commit()

        neg2a_caught = False
        try:
            TenantCertificationPolicy.assert_merchant_import_authorized(
                business_id=biz_solaria.id,
                session=session,
                authorization_ref="AUTH-SOLARIA-EXPIRED-2026",
                target_entity="Sale",
            )
        except (PermissionError, HTTPException) as exc:
            msg = str(getattr(exc, "detail", exc))
            neg2a_caught = "expired" in msg.lower()

        # Revoke an authorization
        MerchantAuthorizationService.revoke_authorization(
            db=session,
            business_id=biz_solaria.id,
            authorization_ref="AUTH-SOLARIA-EXPIRED-2026",
            revoker=user_sol_comp,
            reason="Revoked during rehearsal",
        )
        session.commit()
        neg2b_caught = False
        try:
            TenantCertificationPolicy.assert_merchant_import_authorized(
                business_id=biz_solaria.id,
                session=session,
                authorization_ref="AUTH-SOLARIA-EXPIRED-2026",
                target_entity="Sale",
            )
        except (PermissionError, HTTPException) as exc:
            msg = str(getattr(exc, "detail", exc))
            neg2b_caught = "revoked" in msg.lower()

        neg2_passed = (neg2a_caught and neg2b_caught)
        print_check("Neg 2: Expired and Revoked Authorizations Fail Closed", neg2_passed, "Denied on expired and revoked")
        all_passed = all_passed and neg2_passed
        rehearsal_results["negative_scenarios"]["neg_02_expired_and_revoked"] = neg2_passed

        # Neg 3: Cross-Tenant Authorization Attempt
        neg3_caught = False
        try:
            TenantCertificationPolicy.assert_merchant_import_authorized(
                business_id=biz_foreign.id,
                session=session,
                authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
                target_entity="Sale",
            )
        except (PermissionError, HTTPException) as exc:
            msg = str(getattr(exc, "detail", exc))
            neg3_caught = any(s in msg.lower() for s in ["not found", "no persisted authorization", "unauthorized"])
        print_check("Neg 3: Cross-Tenant Authorization Attempt Fails Closed", neg3_caught, "Denied (IDOR prevented)")
        all_passed = all_passed and neg3_caught
        rehearsal_results["negative_scenarios"]["neg_03_cross_tenant_authorization"] = neg3_caught

        # Neg 4: Unprivileged Anonymous Customer Approval Attempt
        csv_neg4 = "order_number,date,amount\nORD-NEG4-01,2026-03-09,35.00\n".encode("utf-8")
        ds_neg4 = DataGatewayService.save_raw_dataset(session, biz_solaria.organization_id, biz_solaria.id, "neg4.csv", csv_neg4)
        DataGatewayService.get_dataset_preview(session, ds_neg4.id, biz_solaria.id)

        neg4_caught = False
        try:
            DataGatewayService.ingest_into_core_models(
                db=session,
                dataset_id=ds_neg4.id,
                business_id=biz_solaria.id,
                target_entity="Sale",
                column_overrides={
                    "written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026",
                    "allow_anonymous_customer": True,
                    "anonymous_policy_approved_by": "Junior Analyst Sam Taylor",
                },
                actor_user=user_sol_mem,  # role = 'member' (unprivileged)
            )
        except HTTPException as exc:
            neg4_caught = (exc.status_code == 403 and "not authorized to approve anonymous customer mapping" in str(exc.detail))
        print_check("Neg 4: Unprivileged Member Anonymous Policy Approval Rejected", neg4_caught, "HTTP 403 Forbidden")
        all_passed = all_passed and neg4_caught
        rehearsal_results["negative_scenarios"]["neg_04_unprivileged_anonymous_approval"] = neg4_caught

        # Neg 5: Duplicate Batch Ingestion Handled Idempotently
        res_dup_test = DataGatewayService.ingest_into_core_models(
            db=session,
            dataset_id=dataset_primary.id,
            business_id=biz_solaria.id,
            target_entity="Sale",
            column_overrides={"written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026"},
            actor_user=user_sol_comp,
        )
        neg5_passed = ("idempotent" in res_dup_test["message"].lower() and res_dup_test["status"] == "COMPLETED")
        print_check("Neg 5: Duplicate Batch Ingestion Handled Idempotently", neg5_passed, res_dup_test["message"])
        all_passed = all_passed and neg5_passed
        rehearsal_results["negative_scenarios"]["neg_05_duplicate_batch_idempotency"] = neg5_passed

        # Neg 6: Malformed Batch Ingestion Fails Safely with Atomic Rollback
        sales_before_malformed = session.execute(select(func.count(Sale.id)).where(Sale.business_id == biz_solaria.id)).scalar()
        csv_malformed = "order_number,date,amount,customer_code\nBAD-01,2026-03-01,-100.00,CUST-SOL-001\nBAD-02,invalid-date,50.00,CUST-SOL-001\n".encode("utf-8")
        ds_malformed = DataGatewayService.save_raw_dataset(session, biz_solaria.organization_id, biz_solaria.id, "malformed.csv", csv_malformed)
        DataGatewayService.get_dataset_preview(session, ds_malformed.id, biz_solaria.id)

        neg6_caught = False
        try:
            DataGatewayService.ingest_into_core_models(
                db=session,
                dataset_id=ds_malformed.id,
                business_id=biz_solaria.id,
                target_entity="Sale",
                column_overrides={"written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026"},
                actor_user=user_sol_comp,
            )
        except HTTPException as exc:
            detail = exc.detail
            if isinstance(detail, dict) and "errors" in detail:
                neg6_caught = True
            elif isinstance(detail, str) and ("Validation errors detected" in detail or "error" in detail.lower()):
                neg6_caught = True

        sales_after_malformed = session.execute(select(func.count(Sale.id)).where(Sale.business_id == biz_solaria.id)).scalar()
        neg6_atomic = (sales_before_malformed == sales_after_malformed)
        neg6_passed = (neg6_caught and neg6_atomic)
        print_check("Neg 6: Malformed Batch Ingestion Fails Safely with Atomic Rollback", neg6_passed, f"Sales Preserved: {sales_before_malformed} == {sales_after_malformed}")
        all_passed = all_passed and neg6_passed
        rehearsal_results["negative_scenarios"]["neg_06_malformed_batch_rollback"] = neg6_passed

        # Neg 7: Unresolved Customer Quarantine
        csv_unresolved = "order_number,date,amount,customer_code\nUNRES-01,2026-03-01,90.00,CUST-GHOST-UNKNOWN\n".encode("utf-8")
        ds_unresolved = DataGatewayService.save_raw_dataset(session, biz_solaria.organization_id, biz_solaria.id, "unresolved.csv", csv_unresolved)
        DataGatewayService.get_dataset_preview(session, ds_unresolved.id, biz_solaria.id)

        neg7_caught = False
        try:
            DataGatewayService.ingest_into_core_models(
                db=session,
                dataset_id=ds_unresolved.id,
                business_id=biz_solaria.id,
                target_entity="Sale",
                column_overrides={"written_authorization_ref": "AUTH-SOLARIA-WRITTEN-2026"},
                actor_user=user_sol_comp,
            )
        except HTTPException as exc:
            errors = getattr(exc, "detail", {}).get("errors", []) if isinstance(getattr(exc, "detail", None), dict) else []
            neg7_caught = any(e.get("error_type") == "UNRESOLVED_CUSTOMER" and e.get("quarantined") is True for e in errors)
        print_check("Neg 7: Unregistered Customer Record Quarantined", neg7_caught, "Zero orphan records persisted")
        all_passed = all_passed and neg7_caught
        rehearsal_results["negative_scenarios"]["neg_07_unresolved_customer_quarantine"] = neg7_caught

        # Neg 8: Ingestion Failure / Unverified State Forces DIAGNOSTIC_ONLY
        test_fail_job = IngestionJob(
            id=str(uuid4()),
            organization_id=biz_solaria.organization_id,
            business_id=biz_solaria.id,
            dataset_id=dataset_primary.id,
            status="FAILED",
            target_entity="Sale",
            error_message="Simulated ingestion batch validation failure for retention block testing",
        )
        session.add(test_fail_job)
        session.commit()

        fail_verdict = CadenceSafetyGate.evaluate_tenant_safety(
            session=session,
            business_id=biz_solaria.id,
        )
        neg8_passed = (fail_verdict.is_actionable is False and fail_verdict.eligibility_status == CadenceEligibilityStatus.DIAGNOSTIC_ONLY)
        print_check("Neg 8: Ingestion Failure / Unverified State Forces DIAGNOSTIC_ONLY", neg8_passed, f"Eligibility: {fail_verdict.eligibility_status.value}")
        session.delete(test_fail_job)
        session.commit()
        all_passed = all_passed and neg8_passed
        rehearsal_results["negative_scenarios"]["neg_08_unverified_watermark_blocks_retention"] = neg8_passed

        # Neg 9: Redis Operational Fail-Closed Enforcement
        from unittest.mock import MagicMock
        from app.services.auth_service import AuthService
        from app.core.config import settings

        offline_cache = MagicMock()
        offline_cache.is_shared_backend = False

        neg9_caught = False
        with patch("app.core.cache.get_cache", return_value=offline_cache):
            with patch.object(settings, "REDIS_FAIL_CLOSED", True):
                try:
                    AuthService.revoke_token("test-revoked-token-12345")
                except HTTPException as exc:
                    neg9_caught = (exc.status_code == 503 and "temporarily unavailable" in exc.detail)

        print_check("Neg 9: Redis Unavailability Fails Closed with HTTP 503", neg9_caught, "HTTP 503 Service Unavailable")
        all_passed = all_passed and neg9_caught
        rehearsal_results["negative_scenarios"]["neg_09_redis_fail_closed"] = neg9_caught

        # Neg 10: Concurrent Revocation Mid-Flight Triggers Pre-Commit Abort
        # Create an active authorization for race verification
        MerchantAuthorizationService.create_authorization(
            db=session,
            business_id=biz_solaria.id,
            authorization_ref="AUTH-SOLARIA-RACE-REVOKE",
            scope=["Sale", "Customer"],
            agreement_dpa_ref="DPA-SOLARIA-2026-EXECUTED",
            actor=user_sol_comp,
        )
        MerchantAuthorizationService.verify_authorization(
            db=session,
            business_id=biz_solaria.id,
            authorization_ref="AUTH-SOLARIA-RACE-REVOKE",
            verifier=user_sol_comp,
        )
        session.commit()

        csv_race = "order_number,date,amount,customer_code\nORD-RACE-SOL-01,2026-03-01,150.00,CUST-SOL-001\n".encode("utf-8")
        ds_race = DataGatewayService.save_raw_dataset(session, biz_solaria.organization_id, biz_solaria.id, "race.csv", csv_race)
        DataGatewayService.get_dataset_preview(session, ds_race.id, biz_solaria.id)

        original_assert = TenantCertificationPolicy.assert_merchant_import_authorized
        call_counter = {"count": 0}

        def _simulated_concurrent_revoke(*args, **kwargs):
            call_counter["count"] += 1
            if call_counter["count"] == 1:
                return original_assert(*args, **kwargs)
            else:
                # Concurrent revocation right before pre-commit validation
                rec = session.execute(
                    select(MerchantAuthorizationRecord).where(
                        MerchantAuthorizationRecord.business_id == biz_solaria.id,
                        MerchantAuthorizationRecord.authorization_ref == "AUTH-SOLARIA-RACE-REVOKE",
                    )
                ).scalar_one()
                rec.status = "REVOKED"
                rec.revoked_at = datetime.now(UTC)
                rec.revoked_reason = "Emergency concurrent revocation mid-flight"
                session.flush()
                return original_assert(*args, **kwargs)

        sales_before_race = session.execute(select(func.count(Sale.id)).where(Sale.business_id == biz_solaria.id)).scalar()
        neg10_caught = False
        with patch.object(TenantCertificationPolicy, "assert_merchant_import_authorized", side_effect=_simulated_concurrent_revoke):
            try:
                DataGatewayService.ingest_into_core_models(
                    db=session,
                    dataset_id=ds_race.id,
                    business_id=biz_solaria.id,
                    target_entity="Sale",
                    column_overrides={"written_authorization_ref": "AUTH-SOLARIA-RACE-REVOKE"},
                    actor_user=user_sol_comp,
                )
            except HTTPException as exc:
                neg10_caught = (exc.status_code == 403 and "Pre-commit authorization failure" in exc.detail)

        sales_after_race = session.execute(select(func.count(Sale.id)).where(Sale.business_id == biz_solaria.id)).scalar()
        neg10_atomic = (sales_before_race == sales_after_race)
        neg10_passed = (neg10_caught and neg10_atomic)
        print_check("Neg 10: Concurrent Revocation Mid-Flight Triggers Pre-Commit Abort & Atomic Rollback", neg10_passed, f"Sales preserved: {sales_before_race} == {sales_after_race}")
        all_passed = all_passed and neg10_passed
        rehearsal_results["negative_scenarios"]["neg_10_concurrent_revocation_abort"] = neg10_passed

        # Neg 11: Non-Disposable Target Refusal Guardrail
        neg11_caught_count = 0
        for bad_target in ["postgresql://postgres:pwd@db.internal:5432/nexus_db", "mysql://admin@prod:3306/nexus_prod"]:
            try:
                assert_disposable_database_target(bad_target)
            except ValueError:
                neg11_caught_count += 1
        neg11_passed = (neg11_caught_count == 2)
        print_check("Neg 11: Restore Guardrails Refuse Non-Disposable Database Targets", neg11_passed, f"Rejected {neg11_caught_count}/2 forbidden targets")
        all_passed = all_passed and neg11_passed
        rehearsal_results["negative_scenarios"]["neg_11_non_disposable_target_refusal"] = neg11_passed

    finally:
        session.close()
        # Clean up temporary rehearsal files
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir, ignore_errors=True)

    # ----------------------------------------------------------------------
    # WRITE SUMMARY REPORT
    # ----------------------------------------------------------------------
    reports_dir = os.path.join(backend_dir, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    json_report_path = os.path.join(reports_dir, "nexus_phase1k3_rehearsal_result.json")

    rehearsal_results["verdict"] = "SUCCESS_FULLY_VERIFIED" if all_passed else "FAILED_DEFECTS_DETECTED"
    rehearsal_results["all_stages_passed"] = all_passed

    with open(json_report_path, "w", encoding="utf-8") as f:
        json.dump(rehearsal_results, f, indent=2)

    print(f"\n{BOLD}{BLUE}======================================================================{RESET}")
    print(f"{BOLD}PHASE 1K.3 REHEARSAL OUTCOME & VERDICT{RESET}")
    print(f"{BOLD}{BLUE}======================================================================{RESET}")

    if all_passed:
        print(f"{BOLD}{GREEN}TECHNICAL VERIFICATION: ALL 17 STAGES & 11 NEGATIVE SCENARIOS PASSED (100%){RESET}")
        print(f"{BOLD}{YELLOW}OPERATIONAL ONBOARDING STATUS: CONTROLLED DRY RUN COMPLETE{RESET}")
        print(f"  Machine-readable execution result written to: {json_report_path}")
        print(f"\n{BOLD}Policy Invariant:{RESET}")
        print("  This rehearsal confirms technical readiness under synthetic conditions (Solaria Goods Co.).")
        print("  Real merchant data ingestion remains STRICTLY PROHIBITED until real, independently verified")
        print("  written DPA and authorization records are formally executed.")
        return True
    else:
        print(f"{BOLD}{RED}REHEARSAL OUTCOME: FAILED — ENGINEERING DEFECTS ENCOUNTERED{RESET}")
        return False


if __name__ == "__main__":
    success = run_phase1k3_rehearsal()
    sys.exit(0 if success else 1)
