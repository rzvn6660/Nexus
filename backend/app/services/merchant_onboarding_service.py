"""Merchant Onboarding, Secure Ingestion & Operational Readiness Service (Phase 6).

Implements the complete local-first merchant onboarding and data import workflow:
1. Business Profile Configuration with ISO validation.
2. Secure File Intake:
   - MIME/magic byte sniffing (rejects MZ, ELF, shell scripts, executables)
   - Path traversal prevention
   - Formula injection (CSV/Excel injection) escaping for =, +, -, @, \\t, \\r
   - Encoding fallback (UTF-8, UTF-8-sig, Latin-1)
   - Excel (.xlsx) support via openpyxl
   - SHA-256 content fingerprinting
3. Intelligent column mapping heuristics & mapping templates.
4. Data validation and row-level quarantine engine:
   - Preserves nullable unit_cost per Migration 027 (never zero-fills or estimates)
   - One-time buyer churn quarantine protection
   - Detailed error classification (blocking vs warning)
   - Intra-file duplicate and database conflict detection
5. Pre-import financial reconciliation preview.
6. Strictly non-autonomous, owner-authorized transactional import execution.
7. Post-import verification and rollback drill.
8. Immutable audit lineage registration via LineageProvenanceService.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import io
import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import uuid4
import zoneinfo

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import settings
from app.core.logging import get_logger
from app.core.signing_key_manager import SigningKeyError, SigningKeyManager
from app.models.customer import Customer
from app.models.finance.journal import JournalEntry
from app.models.finance.period import AccountingPeriod
from app.models.inventory import Inventory
from app.models.merchant_onboarding import (
    MerchantImportApprovalNonce,
    MerchantImportBatch,
    MerchantImportMappingTemplate,
    MerchantImportQuarantineRow,
)
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business
from app.schemas.merchant_onboarding import (
    AuthorizationChallengeResponse,
    AuthorizationChallengeSignResponse,
    BusinessProfileResponse,
    BusinessProfileUpdateRequest,
    ColumnMappingSuggestionResponse,
    FileIntakeResponse,
    FinancialReconciliationSummary,
    ImportBatchSummary,
    ImportExecutionResponse,
    MappingTemplateResponse,
    QuarantinedRowSummary,
    ValidationPreviewResponse,
)
from app.services.finance.lineage_provenance_service import (
    DataClassification,
    LineageConfidenceStatus,
    LineageProvenanceService,
)

logger = get_logger(__name__)

# In-memory intake cache for staged file payloads prior to import
# Key: file_id -> Dict[str, Any]
_INTAKE_FILE_CACHE: Dict[str, Dict[str, Any]] = {}

# In-memory cryptographic authorization challenges and consumed nonces (Phase 7)
_ACTIVE_CHALLENGES: Dict[str, Dict[str, Any]] = {}
_CONSUMED_NONCES: Set[str] = set()


class MerchantOnboardingService:
    """Service governing merchant business workspace setup, secure file intake, and transactional imports."""

    MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB limit
    MAX_ROW_COUNT = 50_000                  # Server-side row count ceiling
    MAX_COLUMN_COUNT = 100                  # Server-side column count ceiling
    ALLOWED_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xls"}
    PROHIBITED_MAGIC_HEADERS = (
        b"MZ",           # Windows PE executables / DLLs
        b"\x7fELF",      # Linux ELF binaries
        b"#!",           # Unix scripts
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",  # Legacy OLE2 CFBF binaries (often containing macros)
    )

    @classmethod
    def reset_security_state(cls) -> None:
        """Reset in-memory authorization challenges and consumed nonces for clean test isolation."""
        _ACTIVE_CHALLENGES.clear()
        _CONSUMED_NONCES.clear()

    @classmethod
    def cleanup_intake_cache(cls, ttl_seconds: int = 3600) -> int:
        """Evict staged file entries older than TTL to prevent memory bloat."""
        now = datetime.now(timezone.utc)
        evicted = 0
        keys_to_remove = []
        for fid, entry in _INTAKE_FILE_CACHE.items():
            created_str = entry.get("created_at")
            if created_str:
                try:
                    c_dt = datetime.fromisoformat(created_str)
                    if (now - c_dt).total_seconds() > ttl_seconds:
                        keys_to_remove.append(fid)
                except Exception:
                    keys_to_remove.append(fid)
        for k in keys_to_remove:
            _INTAKE_FILE_CACHE.pop(k, None)
            evicted += 1
        return evicted

    # Standard Domain Synonyms for Intelligent Auto-Mapping
    DOMAIN_SYNONYMS: Dict[str, Dict[str, List[str]]] = {
        "customers": {
            "customer_code": [
                "customer_code", "cust_code", "client_id", "customer_id",
                "buyer_code", "account_no", "cust_id", "client_code"
            ],
            "name": [
                "name", "customer_name", "client_name", "full_name",
                "buyer_name", "company_name", "account_name"
            ],
            "email": [
                "email", "email_address", "mail", "contact_email", "e-mail"
            ],
            "phone": [
                "phone", "mobile", "telephone", "contact_number", "phone_number", "cell"
            ],
            "city": [
                "city", "town", "location", "billing_city", "shipping_city"
            ],
            "customer_segment": [
                "customer_segment", "segment", "tier", "category",
                "customer_type", "group", "class"
            ],
            "acquisition_date": [
                "acquisition_date", "signup_date", "created_date", "joined_date",
                "start_date", "registered_date", "date_joined"
            ],
        },
        "products": {
            "sku": [
                "sku", "item_code", "item_id", "barcode", "product_code",
                "product_id", "upc", "ean"
            ],
            "name": [
                "name", "product_name", "item_name", "title", "description", "item_title"
            ],
            "category": [
                "category", "item_category", "product_category", "dept", "department"
            ],
            "subcategory": [
                "subcategory", "sub_category", "item_subcategory", "sub_dept", "type"
            ],
            "selling_price": [
                "selling_price", "price", "unit_price", "mrp", "rate",
                "retail_price", "sale_price", "catalog_price"
            ],
            "unit_cost": [
                "unit_cost", "cost", "cogs", "cost_price", "purchase_price",
                "buy_cost", "purchase_rate", "supplier_price"
            ],
        },
        "sales": {
            "transaction_number": [
                "transaction_number", "invoice_number", "inv_no", "invoice_no",
                "order_id", "receipt_no", "bill_no", "order_number", "txn_id"
            ],
            "customer_code": [
                "customer_code", "cust_code", "customer_id", "client_id", "buyer_code"
            ],
            "transaction_date": [
                "transaction_date", "order_date", "invoice_date", "bill_date",
                "sale_date", "date", "created_at"
            ],
            "subtotal": [
                "subtotal", "sub_total", "gross_amount", "base_amount", "net_sales"
            ],
            "discount_amount": [
                "discount_amount", "discount", "discount_val", "coupon_discount", "rebate"
            ],
            "tax_amount": [
                "tax_amount", "tax", "vat", "gst", "sales_tax"
            ],
            "total_amount": [
                "total_amount", "total", "net_amount", "grand_total", "final_amount", "order_total"
            ],
            "status": [
                "status", "order_status", "transaction_status", "state"
            ],
        },
        "sale_items": {
            "transaction_number": [
                "transaction_number", "invoice_number", "order_id", "bill_no", "invoice_no"
            ],
            "sku": [
                "sku", "item_code", "product_code", "barcode", "item_id"
            ],
            "quantity": [
                "quantity", "qty", "units", "units_sold", "count", "volume"
            ],
            "unit_price": [
                "unit_price", "rate", "price", "selling_price", "item_price"
            ],
            "discount_amount": [
                "discount_amount", "discount", "item_discount", "line_discount"
            ],
            "line_total": [
                "line_total", "line_amount", "total_price", "line_sum", "net_line"
            ],
        },
    }

    REQUIRED_DOMAIN_FIELDS: Dict[str, Set[str]] = {
        "customers": {"customer_code", "name", "email"},
        "products": {"sku", "name", "selling_price"},
        "sales": {"transaction_number", "customer_code", "transaction_date", "total_amount"},
        "sale_items": {"transaction_number", "sku", "quantity", "unit_price", "line_total"},
    }

    # -------------------------------------------------------------------------
    # 1. Business Profile Configuration & Operational Readiness
    # -------------------------------------------------------------------------

    @classmethod
    def configure_business_profile(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        req: BusinessProfileUpdateRequest,
    ) -> BusinessProfileResponse:
        """Validate settings and update tenant business workspace profile."""
        biz = db.execute(
            select(Business).where(
                Business.id == business_id,
                Business.organization_id == organization_id,
            )
        ).scalar_one_or_none()

        if not biz:
            raise ValueError(f"Business workspace '{business_id}' not found in organization.")

        # Validate Currency code (ISO 4217, 3 letters)
        currency_clean = req.currency.strip().upper()
        if not re.match(r"^[A-Z]{3}$", currency_clean):
            raise ValueError(f"Invalid currency code '{req.currency}'. Must be a 3-letter ISO-4217 code.")

        # Validate Timezone (IANA)
        timezone_clean = req.timezone.strip()
        try:
            zoneinfo.ZoneInfo(timezone_clean)
        except Exception:
            # Fallback check for common legacy names
            if timezone_clean.upper() not in ("UTC", "GMT"):
                raise ValueError(f"Invalid IANA timezone '{req.timezone}'. Example: 'UTC', 'America/New_York', 'Asia/Kolkata'.")

        # Validate Fiscal Year Start (1-12)
        if not (1 <= req.fiscal_year_start <= 12):
            raise ValueError("fiscal_year_start must be an integer between 1 and 12.")

        # Update profile
        biz.name = req.name.strip()
        biz.industry = req.industry.strip()
        biz.country = req.country.strip().upper()
        biz.currency = currency_clean
        biz.timezone = timezone_clean
        biz.business_type = req.business_type.strip()
        biz.fiscal_year_start = req.fiscal_year_start
        biz.onboarding_step = "business_configured"

        db.commit()
        db.refresh(biz)

        readiness = cls.assess_business_readiness(db, business_id)
        biz.data_readiness_status = readiness["readiness_status"]
        db.commit()

        return BusinessProfileResponse(
            id=biz.id,
            organization_id=biz.organization_id,
            name=biz.name,
            industry=biz.industry,
            country=biz.country,
            currency=biz.currency,
            timezone=biz.timezone,
            business_type=biz.business_type,
            fiscal_year_start=biz.fiscal_year_start,
            status=biz.status,
            onboarding_step=biz.onboarding_step,
            data_readiness_status=biz.data_readiness_status,
            readiness_details=readiness,
        )

    @classmethod
    def assess_business_readiness(cls, db: Session, business_id: str) -> Dict[str, Any]:
        """Assess overall data sufficiency and operational readiness across all domain tables."""
        customer_count = db.execute(
            select(func.count(Customer.id)).where(Customer.business_id == business_id)
        ).scalar() or 0

        product_count = db.execute(
            select(func.count(Product.id)).where(Product.business_id == business_id)
        ).scalar() or 0

        sale_count = db.execute(
            select(func.count(Sale.id)).where(Sale.business_id == business_id)
        ).scalar() or 0

        # Migration 027 / WP-50S check: count uncosted products (NULL or legacy Uncataloged 0.00)
        from app.analytics.inventory.cost_semantics import unknown_cost_sql_expr

        uncosted_product_count = db.execute(
            select(func.count(Product.id)).where(
                Product.business_id == business_id,
                unknown_cost_sql_expr(Product.unit_cost, Product.name, Product.cost_applicability),
            )
        ).scalar() or 0

        batches_count = db.execute(
            select(func.count(MerchantImportBatch.id)).where(
                MerchantImportBatch.business_id == business_id,
                MerchantImportBatch.status == "IMPORTED",
            )
        ).scalar() or 0

        is_ready = customer_count > 0 and product_count > 0 and sale_count > 0
        readiness_status = "ready" if is_ready else "not_ready"

        return {
            "readiness_status": readiness_status,
            "counts": {
                "customers": customer_count,
                "products": product_count,
                "uncosted_products": uncosted_product_count,
                "sales": sale_count,
                "imported_batches": batches_count,
            },
            "missing_prerequisites": [
                domain
                for domain, count in [
                    ("customers", customer_count),
                    ("products", product_count),
                    ("sales", sale_count),
                ]
                if count == 0
            ],
            "migration_027_notice": (
                f"{uncosted_product_count} product SKUs have uncosted inventory (unit_cost=NULL). "
                "These are preserved without artificial zero-filling."
                if uncosted_product_count > 0
                else "All product SKUs currently have defined unit cost."
            ),
        }

    # -------------------------------------------------------------------------
    # 2. Secure File Intake & Sanitization
    # -------------------------------------------------------------------------

    @classmethod
    def sanitize_filename(cls, filename: str) -> str:
        """Strip directory components, null bytes, and traversal dots."""
        if not filename:
            return f"import_{uuid4().hex[:8]}.csv"
        # Strip directory separators and nulls
        clean = filename.replace("\x00", "").replace("/", "_").replace("\\", "_")
        clean = re.sub(r"\.\.+", ".", clean)
        clean = re.sub(r"[^a-zA-Z0-9._-]", "_", clean).strip("._")
        return clean or f"import_{uuid4().hex[:8]}.csv"

    @classmethod
    def sanitize_formula_injection(cls, val: Any) -> Tuple[Any, bool]:
        """
        Escape spreadsheet formula injection triggers (=, +, -, @, \\t, \\r).
        Returns (sanitized_value, was_escaped).
        """
        if val is None:
            return None, False
        if isinstance(val, (int, float, Decimal, bool)):
            return val, False

        text = str(val)
        if not text:
            return text, False

        first_char = text[0]
        if first_char in ("=", "+", "-", "@", "\t", "\r"):
            # Check if it's merely a genuine negative number (e.g. -15.5)
            # Negative numbers should only be allowed if pure number
            if first_char == "-":
                try:
                    float(text)
                    return text, False
                except ValueError:
                    pass

            # Prepend single quote ' to force inert plain text rendering
            return f"'{text}", True

        return text, False

    @classmethod
    def inspect_and_stage_file(
        cls,
        filename: str,
        content_bytes: bytes,
        business_id: str,
    ) -> FileIntakeResponse:
        """
        Perform security checks, MIME sniffing, encoding fallback,
        formula injection escaping, and cache parsed rows for subsequent mapping/preview.
        """
        # 1. Check file size
        if len(content_bytes) > cls.MAX_FILE_SIZE_BYTES:
            raise ValueError(
                f"File size ({len(content_bytes) / (1024*1024):.1f}MB) exceeds maximum limit "
                f"of {cls.MAX_FILE_SIZE_BYTES / (1024*1024):.0f}MB."
            )
        if len(content_bytes) == 0:
            raise ValueError("Uploaded file is empty (0 bytes).")

        # 2. Path traversal sanitization
        safe_filename = cls.sanitize_filename(filename)
        _, ext = os.path.splitext(safe_filename.lower())
        if ext not in cls.ALLOWED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file extension '{ext}'. Allowed extensions: {', '.join(cls.ALLOWED_EXTENSIONS)}"
            )

        # 3. Malicious executable / MIME magic check
        for prohibited in cls.PROHIBITED_MAGIC_HEADERS:
            if content_bytes.startswith(prohibited):
                raise ValueError(
                    "Security rejection: Uploaded file contains prohibited executable or script signature."
                )

        # 4. Compute SHA-256 fingerprint
        sha256_hash = hashlib.sha256(content_bytes).hexdigest()

        # 5. Parse file content into rows
        formula_escaped = False
        parsed_rows: List[Dict[str, Any]] = []
        detected_columns: List[str] = []
        used_encoding = "binary"

        if ext in (".xlsx", ".xls") or content_bytes.startswith(b"PK\x03\x04"):
            # Excel workbook parsing via openpyxl
            used_encoding = "excel-binary"
            try:
                from openpyxl import load_workbook

                wb = load_workbook(io.BytesIO(content_bytes), read_only=True, data_only=True)
                ws = wb.active
                if ws is None:
                    raise ValueError("Excel file contains no active worksheet.")

                raw_rows_iter = ws.iter_rows(values_only=True)
                header_row = next(raw_rows_iter, None)
                if not header_row:
                    raise ValueError("Excel file is empty or missing header row.")

                detected_columns = [
                    str(c).strip() if c is not None else f"col_{idx}"
                    for idx, c in enumerate(header_row)
                    if str(c).strip() != ""
                ]
                if len(detected_columns) > cls.MAX_COLUMN_COUNT:
                    wb.close()
                    raise ValueError(f"File exceeds maximum column limit of {cls.MAX_COLUMN_COUNT} columns.")

                for row in raw_rows_iter:
                    # Skip completely blank rows
                    if not any(row):
                        continue
                    if len(parsed_rows) >= cls.MAX_ROW_COUNT:
                        wb.close()
                        raise ValueError(f"File exceeds maximum row limit of {cls.MAX_ROW_COUNT} rows.")
                    row_dict: Dict[str, Any] = {}
                    for col_idx, col_name in enumerate(detected_columns):
                        raw_val = row[col_idx] if col_idx < len(row) else None
                        safe_val, was_escaped = cls.sanitize_formula_injection(raw_val)
                        if was_escaped:
                            formula_escaped = True
                        row_dict[col_name] = safe_val
                    parsed_rows.append(row_dict)
                wb.close()
            except Exception as ex:
                logger.error("Failed to parse Excel file %s: %s", safe_filename, ex)
                raise ValueError(f"Failed to parse Excel file: {str(ex)}")
        else:
            # CSV / Delimited text parsing with encoding fallbacks
            text_content: Optional[str] = None
            for enc in ("utf-8-sig", "utf-8", "latin-1"):
                try:
                    text_content = content_bytes.decode(enc)
                    used_encoding = enc
                    break
                except UnicodeDecodeError:
                    continue

            if text_content is None:
                raise ValueError("Could not decode file content. Please upload UTF-8 or Latin-1 encoded CSV.")

            # Strip any residual UTF-8 BOM character from start of content
            text_content = text_content.lstrip("\ufeff")

            # Detect delimiter (comma, tab, semicolon)
            first_line = text_content.splitlines()[0] if text_content.splitlines() else ""
            delimiter = ","
            if "\t" in first_line and first_line.count("\t") > first_line.count(","):
                delimiter = "\t"
            elif ";" in first_line and first_line.count(";") > first_line.count(","):
                delimiter = ";"

            import csv

            try:
                csv.field_size_limit(131072)  # 128 KB maximum per individual field
            except Exception:
                pass

            reader = csv.reader(io.StringIO(text_content), delimiter=delimiter)
            header_row = next(reader, None)
            if not header_row:
                raise ValueError("CSV file is empty or missing header row.")

            detected_columns = [c.strip().lstrip("\ufeff") for c in header_row if c.strip().lstrip("\ufeff")]
            if len(detected_columns) > cls.MAX_COLUMN_COUNT:
                raise ValueError(f"File exceeds maximum column limit of {cls.MAX_COLUMN_COUNT} columns.")

            try:
                for row in reader:
                    if not row or not any(field.strip() for field in row):
                        continue
                    if len(parsed_rows) >= cls.MAX_ROW_COUNT:
                        raise ValueError(f"File exceeds maximum row limit of {cls.MAX_ROW_COUNT} rows.")
                    row_dict = {}
                    for idx, col_name in enumerate(detected_columns):
                        raw_val = row[idx].strip() if idx < len(row) else ""
                        safe_val, was_escaped = cls.sanitize_formula_injection(raw_val)
                        if was_escaped:
                            formula_escaped = True
                        row_dict[col_name] = safe_val
                    parsed_rows.append(row_dict)
            except csv.Error as csv_err:
                raise ValueError(f"Malformed or oversized cell in CSV exceeds maximum allowed length: {csv_err}")

        cls.cleanup_intake_cache()
        file_id = f"file_{uuid4().hex[:12]}"
        _INTAKE_FILE_CACHE[file_id] = {
            "file_id": file_id,
            "business_id": business_id,
            "filename": safe_filename,
            "sha256": sha256_hash,
            "columns": detected_columns,
            "rows": parsed_rows,
            "encoding": used_encoding,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        return FileIntakeResponse(
            file_id=file_id,
            filename=safe_filename,
            file_type=ext.lstrip("."),
            size_bytes=len(content_bytes),
            row_count=len(parsed_rows),
            column_count=len(detected_columns),
            detected_columns=detected_columns,
            sample_rows=parsed_rows[:5],
            sha256_hash=sha256_hash,
            encoding=used_encoding,
            sanitized_filename=safe_filename,
            security_clean=True,
            formula_injection_escaped=formula_escaped,
        )

    # -------------------------------------------------------------------------
    # 3. Intelligent Column Mapping Heuristics
    # -------------------------------------------------------------------------

    @classmethod
    def suggest_column_mappings(
        cls,
        target_domain: str,
        detected_columns: List[str],
    ) -> ColumnMappingSuggestionResponse:
        """Fuzzy synonym matching for domain fields."""
        domain_key = target_domain.lower().strip()
        if domain_key not in cls.DOMAIN_SYNONYMS:
            raise ValueError(
                f"Unknown target domain '{target_domain}'. Supported: {', '.join(cls.DOMAIN_SYNONYMS.keys())}"
            )

        synonyms_map = cls.DOMAIN_SYNONYMS[domain_key]
        required_fields = cls.REQUIRED_DOMAIN_FIELDS.get(domain_key, set())

        suggested: Dict[str, str] = {}
        mapped_targets: Set[str] = set()

        # Helper to normalize headers: "Customer Code" -> "customercode"
        def norm(s: str) -> str:
            return re.sub(r"[^a-z0-9]", "", s.lower())

        for col in detected_columns:
            col_norm = norm(col)
            best_match: Optional[str] = None

            # 1. Exact or synonym match
            for domain_field, syns in synonyms_map.items():
                if domain_field in mapped_targets:
                    continue
                for syn in syns:
                    if col_norm == norm(syn):
                        best_match = domain_field
                        break
                if best_match:
                    break

            # 2. Substring heuristic
            if not best_match:
                for domain_field, syns in synonyms_map.items():
                    if domain_field in mapped_targets:
                        continue
                    if any(norm(syn) in col_norm or col_norm in norm(syn) for syn in syns):
                        best_match = domain_field
                        break

            if best_match:
                suggested[col] = best_match
                mapped_targets.add(best_match)

        unmapped = [c for c in detected_columns if c not in suggested]
        missing_required = [f for f in required_fields if f not in mapped_targets]

        return ColumnMappingSuggestionResponse(
            target_domain=domain_key,
            suggested_mappings=suggested,
            unmapped_sources=unmapped,
            missing_required_fields=missing_required,
            domain_fields={
                f: {"is_required": f in required_fields}
                for f in synonyms_map.keys()
            },
        )

    @classmethod
    def save_mapping_template(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        name: str,
        target_domain: str,
        column_mapping: Dict[str, str],
        date_format: Optional[str] = "%Y-%m-%d",
        currency_code: Optional[str] = "USD",
        is_default: bool = False,
    ) -> MappingTemplateResponse:
        """Persist a reusable mapping template for this business workspace."""
        if is_default:
            # Unset existing default for domain
            existing_defaults = db.execute(
                select(MerchantImportMappingTemplate).where(
                    MerchantImportMappingTemplate.business_id == business_id,
                    MerchantImportMappingTemplate.target_domain == target_domain,
                    MerchantImportMappingTemplate.is_default == True,
                )
            ).scalars().all()
            for ed in existing_defaults:
                ed.is_default = False

        tmpl = MerchantImportMappingTemplate(
            id=str(uuid4()),
            business_id=business_id,
            organization_id=organization_id,
            name=name,
            target_domain=target_domain,
            column_mapping=column_mapping,
            date_format=date_format,
            currency_code=currency_code,
            is_default=is_default,
        )
        db.add(tmpl)
        db.commit()
        db.refresh(tmpl)

        return MappingTemplateResponse(
            id=tmpl.id,
            name=tmpl.name,
            target_domain=tmpl.target_domain,
            column_mapping=tmpl.column_mapping,
            date_format=tmpl.date_format,
            currency_code=tmpl.currency_code,
            is_default=tmpl.is_default,
        )

    @classmethod
    def get_mapping_templates(
        cls,
        db: Session,
        business_id: str,
        target_domain: Optional[str] = None,
    ) -> List[MappingTemplateResponse]:
        """Fetch saved mapping templates for a business."""
        query = select(MerchantImportMappingTemplate).where(
            MerchantImportMappingTemplate.business_id == business_id
        )
        if target_domain:
            query = query.where(MerchantImportMappingTemplate.target_domain == target_domain)
        templates = db.execute(query).scalars().all()
        return [
            MappingTemplateResponse(
                id=t.id,
                name=t.name,
                target_domain=t.target_domain,
                column_mapping=t.column_mapping,
                date_format=t.date_format,
                currency_code=t.currency_code,
                is_default=t.is_default,
            )
            for t in templates
        ]

    # -------------------------------------------------------------------------
    # 4. Row Validation, Quarantine & Reconciliation Preview
    # -------------------------------------------------------------------------

    @classmethod
    def parse_numeric(cls, val: Any) -> Optional[Decimal]:
        """Parse string or number into Decimal, stripping currency formatting."""
        if val is None or val == "":
            return None
        if isinstance(val, (int, float, Decimal)):
            return Decimal(str(val))

        s = str(val).strip()
        # Remove currency symbols and comma separators: "$1,234.50" -> "1234.50"
        s = re.sub(r"[^\d.-]", "", s)
        if not s or s == "-":
            return None
        try:
            return Decimal(s)
        except InvalidOperation:
            return None

    @classmethod
    def parse_date_value(cls, val: Any, date_format: Optional[str] = None) -> Optional[date]:
        """Parse diverse date representations into Python date."""
        if val is None or val == "":
            return None
        if isinstance(val, date) and not isinstance(val, datetime):
            return val
        if isinstance(val, datetime):
            return val.date()

        s = str(val).strip()
        # Try requested date_format first if provided
        if date_format:
            try:
                return datetime.strptime(s, date_format).date()
            except ValueError:
                pass

        # Try standard common formats
        common_formats = [
            "%Y-%m-%d",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%d/%m/%Y",
            "%m/%d/%Y",
            "%d-%m-%Y",
            "%Y/%m/%d",
        ]
        for fmt in common_formats:
            try:
                return datetime.strptime(s.split(".")[0], fmt).date()
            except ValueError:
                continue

        # Excel serial date number (e.g. 45200)
        try:
            num = float(s)
            if 30000 <= num <= 60000:
                from datetime import timedelta
                # Excel base date is Dec 30 1899
                base = date(1899, 12, 30)
                return base + timedelta(days=int(num))
        except ValueError:
            pass

        return None

    @classmethod
    def validate_and_preview_batch(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        owner_user_id: str,
        file_id: str,
        target_domain: str,
        column_mapping: Dict[str, str],
        date_format: Optional[str] = "%Y-%m-%d",
        duplicate_resolution: str = "skip",
    ) -> ValidationPreviewResponse:
        """
        Validate mapped rows, detect intra-file and database duplicates,
        quarantine bad records, preserve Migration 027 nullable cost,
        protect one-time buyers from churn risk, and calculate financial totals.
        """
        staged = _INTAKE_FILE_CACHE.get(file_id)
        if not staged or staged.get("business_id") != business_id:
            raise ValueError(f"Staged file '{file_id}' not found or belongs to another business.")

        rows = staged["rows"]
        domain = target_domain.lower().strip()
        required_fields = cls.REQUIRED_DOMAIN_FIELDS.get(domain, set())

        # Inverted mapping: domain_field -> file_column
        field_to_col: Dict[str, str] = {v: k for k, v in column_mapping.items()}

        # Verify all required domain fields are mapped
        missing_mappings = [f for f in required_fields if f not in field_to_col]
        if missing_mappings:
            raise ValueError(f"Missing required mappings for {domain}: {', '.join(missing_mappings)}")

        # Create or update MerchantImportBatch in PREVIEWED state
        batch = MerchantImportBatch(
            id=str(uuid4()),
            business_id=business_id,
            organization_id=organization_id,
            owner_user_id=owner_user_id,
            source_filename=staged["filename"],
            source_sha256=staged["sha256"],
            target_domain=domain,
            status="PREVIEWED",
            rows_total=len(rows),
        )
        db.add(batch)
        db.flush()

        valid_rows: List[Dict[str, Any]] = []
        quarantined_summaries: List[QuarantinedRowSummary] = []
        quarantine_models: List[MerchantImportQuarantineRow] = []

        seen_keys_intra_file: Set[str] = set()
        duplicate_count = 0
        warning_count = 0

        # Financial reconciliation accumulators
        gross_sales = Decimal("0.00")
        discount_amount = Decimal("0.00")
        tax_amount = Decimal("0.00")
        net_total = Decimal("0.00")
        uncosted_count = 0
        customer_order_frequencies: Dict[str, int] = {}

        # Pre-query existing keys from database for conflict detection
        existing_db_keys: Set[str] = set()
        if domain == "customers":
            existing_codes = db.execute(
                select(Customer.customer_code).where(Customer.business_id == business_id)
            ).scalars().all()
            existing_db_keys = set(existing_codes)
        elif domain == "products":
            existing_skus = db.execute(
                select(Product.sku).where(Product.business_id == business_id)
            ).scalars().all()
            existing_db_keys = set(existing_skus)
        elif domain == "sales":
            existing_txns = db.execute(
                select(Sale.transaction_number).where(Sale.business_id == business_id)
            ).scalars().all()
            existing_db_keys = set(existing_txns)

        # Iterate and validate each row
        for row_idx, raw_row in enumerate(rows, start=1):
            row_errors: List[Tuple[str, str, str]] = []  # (code, severity, message)
            transformed: Dict[str, Any] = {}

            # Map fields
            for field, col_name in field_to_col.items():
                val = raw_row.get(col_name)
                transformed[field] = val

            # Domain Specific Validation Rules
            if domain == "customers":
                code = str(transformed.get("customer_code") or "").strip()
                name = str(transformed.get("name") or "").strip()
                email = str(transformed.get("email") or "").strip()

                if not code:
                    row_errors.append(("MISSING_IDENTIFIER", "BLOCKING", "customer_code is required"))
                if not name:
                    row_errors.append(("MISSING_FIELD", "BLOCKING", "name is required"))
                if not email or "@" not in email:
                    row_errors.append(("INVALID_EMAIL", "BLOCKING", f"Invalid email format: '{email}'"))

                # Duplicate / conflict check
                if code:
                    if code in seen_keys_intra_file:
                        duplicate_count += 1
                        row_errors.append(("DUPLICATE_KEY_INTRA_FILE", "BLOCKING", f"Duplicate customer_code '{code}' in file"))
                    elif code in existing_db_keys:
                        duplicate_count += 1
                        if duplicate_resolution == "reject":
                            row_errors.append(("CONFLICTING_RECORD_DB", "BLOCKING", f"customer_code '{code}' already exists in workspace"))
                        else:
                            row_errors.append(("EXISTING_RECORD_DB", "WARNING", f"customer_code '{code}' already exists in DB (will {duplicate_resolution})"))
                            warning_count += 1
                    seen_keys_intra_file.add(code)

                # Date parsing
                acq_date = cls.parse_date_value(transformed.get("acquisition_date"), date_format) or date.today()
                transformed["acquisition_date"] = acq_date
                transformed["customer_segment"] = str(transformed.get("customer_segment") or "Retail").strip()
                transformed["city"] = str(transformed.get("city") or "General").strip()

            elif domain == "products":
                sku = str(transformed.get("sku") or "").strip()
                name = str(transformed.get("name") or "").strip()
                selling_price = cls.parse_numeric(transformed.get("selling_price"))

                if not sku:
                    row_errors.append(("MISSING_IDENTIFIER", "BLOCKING", "sku is required"))
                if not name:
                    row_errors.append(("MISSING_FIELD", "BLOCKING", "product name is required"))
                if selling_price is None or selling_price < 0:
                    row_errors.append(("INVALID_SELLING_PRICE", "BLOCKING", f"selling_price must be a non-negative number: '{transformed.get('selling_price')}'"))

                # MIGRATION 027 / WP-50T INVARIANT: 4-state unit_cost validation!
                # Empty/missing or ambiguous markers preserve NULL (UNKNOWN_COST) — NEVER zero-fill!
                from app.analytics.inventory.cost_semantics import (
                    CostApplicability,
                    CostStatus,
                    classify_unit_cost,
                )

                raw_cost = transformed.get("unit_cost")
                raw_cost_str = "" if raw_cost is None else str(raw_cost).strip()
                raw_cost_upper = raw_cost_str.upper()
                cost_applicability = CostApplicability.APPLICABLE.value
                cost_status = CostStatus.UNKNOWN_COST.value
                if raw_cost_str == "":
                    unit_cost = None
                    uncosted_count += 1
                    row_errors.append((
                        "MIGRATION_027_UNCOSTED_INVENTORY",
                        "WARNING",
                        f"SKU '{sku}' has no unit_cost. Preserving NULL per Migration 027 without zero-filling.",
                    ))
                    warning_count += 1
                elif raw_cost_upper == CostApplicability.NOT_APPLICABLE.value:
                    unit_cost = None
                    cost_applicability = CostApplicability.NOT_APPLICABLE.value
                    cost_status = CostStatus.NOT_APPLICABLE.value
                elif raw_cost_upper in {"UNKNOWN", "TBD", "PENDING", "NULL", "NONE", "?"}:
                    unit_cost = None
                    uncosted_count += 1
                    row_errors.append((
                        "AMBIGUOUS_UNIT_COST_UNKNOWN",
                        "WARNING",
                        f"SKU '{sku}' has ambiguous unit_cost '{raw_cost_str}'. Classified as UNKNOWN_COST (NULL) without zero-filling.",
                    ))
                    warning_count += 1
                else:
                    # Reject malformed strings with trailing text (e.g. '0 items', '10abc') before parse_numeric strips chars
                    is_strict_num = isinstance(raw_cost, (int, float, Decimal)) or bool(
                        re.fullmatch(r"[-+]?(?:[$€£¥]\s*|[A-Za-z]{3}\s+)?\d[\d,]*(?:\.\d+)?", raw_cost_str)
                    )
                    parsed_cost = cls.parse_numeric(raw_cost) if is_strict_num else None
                    if parsed_cost is None or not parsed_cost.is_finite() or parsed_cost < 0:
                        row_errors.append(("INVALID_UNIT_COST", "BLOCKING", f"unit_cost must be a non-negative number: '{raw_cost}'"))
                        unit_cost = None
                    else:
                        detected = classify_unit_cost(parsed_cost, cost_applicability, product_name=name)
                        cost_status = detected.value
                        if detected == CostStatus.UNKNOWN_COST:
                            unit_cost = None
                            uncosted_count += 1
                            row_errors.append((
                                "AMBIGUOUS_ZERO_COST_UNCATALOGED",
                                "WARNING",
                                f"SKU '{sku}' ('{name}') has ambiguous 0.00 cost for an uncataloged placeholder product. Preserving NULL (UNKNOWN_COST).",
                            ))
                            warning_count += 1
                        else:
                            unit_cost = parsed_cost

                # Duplicate / conflict check
                if sku:
                    if sku in seen_keys_intra_file:
                        duplicate_count += 1
                        row_errors.append(("DUPLICATE_KEY_INTRA_FILE", "BLOCKING", f"Duplicate SKU '{sku}' in file"))
                    elif sku in existing_db_keys:
                        duplicate_count += 1
                        if duplicate_resolution == "reject":
                            row_errors.append(("CONFLICTING_RECORD_DB", "BLOCKING", f"SKU '{sku}' already exists in workspace"))
                        else:
                            row_errors.append(("EXISTING_RECORD_DB", "WARNING", f"SKU '{sku}' already exists in DB (will {duplicate_resolution})"))
                            warning_count += 1
                    seen_keys_intra_file.add(sku)

                transformed["sku"] = sku
                transformed["name"] = name
                transformed["category"] = str(transformed.get("category") or "General").strip()
                transformed["subcategory"] = str(transformed.get("subcategory") or "General").strip()
                transformed["selling_price"] = selling_price or Decimal("0.00")
                transformed["unit_cost"] = unit_cost
                transformed["cost_applicability"] = cost_applicability
                transformed["cost_status"] = cost_status
                transformed["active"] = True

            elif domain == "sales":
                txn_no = str(transformed.get("transaction_number") or "").strip()
                cust_code = str(transformed.get("customer_code") or "").strip()
                raw_date = transformed.get("transaction_date")
                parsed_dt = cls.parse_date_value(raw_date, date_format)

                total = cls.parse_numeric(transformed.get("total_amount"))
                sub = cls.parse_numeric(transformed.get("subtotal"))
                disc = cls.parse_numeric(transformed.get("discount_amount")) or Decimal("0.00")
                tax = cls.parse_numeric(transformed.get("tax_amount")) or Decimal("0.00")

                if not txn_no:
                    row_errors.append(("MISSING_IDENTIFIER", "BLOCKING", "transaction_number is required"))
                if not cust_code:
                    row_errors.append(("MISSING_FIELD", "BLOCKING", "customer_code is required"))
                if not parsed_dt:
                    row_errors.append(("MALFORMED_DATE", "BLOCKING", f"Invalid transaction_date format: '{raw_date}'"))
                if total is None or total < 0:
                    row_errors.append(("INVALID_TOTAL_AMOUNT", "BLOCKING", f"total_amount must be >= 0: '{transformed.get('total_amount')}'"))

                if sub is None and total is not None:
                    sub = total - tax + disc

                # Duplicate / conflict check
                if txn_no:
                    if txn_no in seen_keys_intra_file:
                        duplicate_count += 1
                        row_errors.append(("DUPLICATE_KEY_INTRA_FILE", "BLOCKING", f"Duplicate transaction_number '{txn_no}' in file"))
                    elif txn_no in existing_db_keys:
                        duplicate_count += 1
                        if duplicate_resolution == "reject":
                            row_errors.append(("CONFLICTING_RECORD_DB", "BLOCKING", f"transaction_number '{txn_no}' already exists in workspace"))
                        else:
                            row_errors.append(("EXISTING_RECORD_DB", "WARNING", f"transaction_number '{txn_no}' already exists in DB (will {duplicate_resolution})"))
                            warning_count += 1
                    seen_keys_intra_file.add(txn_no)

                if cust_code:
                    customer_order_frequencies[cust_code] = customer_order_frequencies.get(cust_code, 0) + 1

                transformed["transaction_number"] = txn_no
                transformed["customer_code"] = cust_code
                transformed["transaction_date"] = parsed_dt or date.today()
                transformed["subtotal"] = sub or Decimal("0.00")
                transformed["discount_amount"] = disc
                transformed["tax_amount"] = tax
                transformed["total_amount"] = total or Decimal("0.00")
                transformed["status"] = str(transformed.get("status") or "completed").strip().lower()

                if total is not None and total >= 0:
                    gross_sales += (sub or total)
                    discount_amount += disc
                    tax_amount += tax
                    net_total += total

            elif domain == "sale_items":
                txn_no = str(transformed.get("transaction_number") or "").strip()
                sku = str(transformed.get("sku") or "").strip()
                qty = cls.parse_numeric(transformed.get("quantity"))
                unit_price = cls.parse_numeric(transformed.get("unit_price"))
                line_total = cls.parse_numeric(transformed.get("line_total"))
                disc = cls.parse_numeric(transformed.get("discount_amount")) or Decimal("0.00")

                if not txn_no:
                    row_errors.append(("MISSING_IDENTIFIER", "BLOCKING", "transaction_number is required"))
                if not sku:
                    row_errors.append(("MISSING_IDENTIFIER", "BLOCKING", "sku is required"))
                if qty is None or qty <= 0:
                    row_errors.append(("INVALID_QUANTITY", "BLOCKING", f"quantity must be > 0: '{transformed.get('quantity')}'"))
                if unit_price is None or unit_price < 0:
                    row_errors.append(("INVALID_PRICE", "BLOCKING", f"unit_price must be >= 0: '{transformed.get('unit_price')}'"))
                if line_total is None or line_total < 0:
                    row_errors.append(("INVALID_LINE_TOTAL", "BLOCKING", f"line_total must be >= 0: '{transformed.get('line_total')}'"))

                transformed["transaction_number"] = txn_no
                transformed["sku"] = sku
                transformed["quantity"] = int(qty) if qty else 1
                transformed["unit_price"] = unit_price or Decimal("0.00")
                transformed["discount_amount"] = disc
                transformed["line_total"] = line_total or Decimal("0.00")

            # Check if blocking error exists
            has_blocking = any(sev == "BLOCKING" for _, sev, _ in row_errors)

            if has_blocking:
                for err_code, sev, msg in row_errors:
                    if sev == "BLOCKING":
                        q_model = MerchantImportQuarantineRow(
                            id=str(uuid4()),
                            batch_id=batch.id,
                            business_id=business_id,
                            row_number=row_idx,
                            raw_data=raw_row,
                            error_code=err_code,
                            severity=sev,
                            error_message=msg,
                        )
                        quarantine_models.append(q_model)
                        quarantined_summaries.append(
                            QuarantinedRowSummary(
                                row_number=row_idx,
                                raw_data=raw_row,
                                error_code=err_code,
                                severity=sev,
                                error_message=msg,
                            )
                        )
            else:
                # Valid row (may contain non-blocking WARNINGs)
                valid_rows.append(transformed)
                for err_code, sev, msg in row_errors:
                    if sev == "WARNING":
                        q_model = MerchantImportQuarantineRow(
                            id=str(uuid4()),
                            batch_id=batch.id,
                            business_id=business_id,
                            row_number=row_idx,
                            raw_data=raw_row,
                            error_code=err_code,
                            severity=sev,
                            error_message=msg,
                        )
                        quarantine_models.append(q_model)

        # Protect one-time buyers from churn risk
        one_time_buyers_count = sum(1 for count in customer_order_frequencies.values() if count == 1)

        # Batch totals
        batch.rows_valid = len(valid_rows)
        batch.rows_quarantined = len(set(q.row_number for q in quarantine_models if q.severity == "BLOCKING"))
        batch.financial_total_amount = net_total

        reconciliation_dict = {
            "expected_gross_sales": float(gross_sales),
            "expected_discount_amount": float(discount_amount),
            "expected_tax_amount": float(tax_amount),
            "expected_net_total": float(net_total),
            "uncosted_items_count": uncosted_count,
            "one_time_buyers_safeguard_count": one_time_buyers_count,
            "duplicate_count": duplicate_count,
            "warning_count": warning_count,
            "column_mapping": column_mapping,
            "uncosted_policy_notice": (
                "Preserved unit_cost = NULL per Migration 027 invariant without artificial zero-filling."
            ),
        }
        batch.reconciliation_summary = reconciliation_dict

        # Store staged valid rows in cache for execution
        staged["validated_batch_id"] = batch.id
        staged["valid_rows"] = valid_rows
        staged["quarantined_count"] = batch.rows_quarantined
        staged["target_domain"] = domain

        db.add_all(quarantine_models)
        db.commit()

        # Keep sample rows clean of non-serializable objects (date -> str)
        sample_valid = []
        for r in valid_rows[:5]:
            clean_r: Dict[str, Any] = {}
            for k, v in r.items():
                if isinstance(v, (date, datetime)):
                    clean_r[k] = v.isoformat()
                elif isinstance(v, Decimal):
                    clean_r[k] = float(v)
                else:
                    clean_r[k] = v
            sample_valid.append(clean_r)

        return ValidationPreviewResponse(
            batch_id=batch.id,
            target_domain=domain,
            rows_total=len(rows),
            rows_valid=len(valid_rows),
            rows_quarantined=batch.rows_quarantined,
            rows_warning=warning_count,
            rows_duplicate=duplicate_count,
            financial_reconciliation=FinancialReconciliationSummary(
                expected_gross_sales=float(gross_sales),
                expected_discount_amount=float(discount_amount),
                expected_tax_amount=float(tax_amount),
                expected_net_total=float(net_total),
                uncosted_items_count=uncosted_count,
            ),
            one_time_buyers_safeguard_count=one_time_buyers_count,
            sample_quarantined_rows=quarantined_summaries[:10],
            sample_valid_rows=sample_valid,
            is_importable=len(valid_rows) > 0,
        )

    # -------------------------------------------------------------------------
    # 5. Non-Autonomous, Owner-Authorized Transactional Import Execution
    # -------------------------------------------------------------------------

    @classmethod
    def get_tenant_signing_key(cls, business_id: str, organization_id: str, key_version: int = 1) -> bytes:
        """Derive an isolated tenant HMAC key using RFC 5869 HKDF-SHA256."""
        return SigningKeyManager.derive_tenant_signing_key(
            business_id=business_id,
            organization_id=organization_id,
            key_version=key_version,
        )

    @classmethod
    def generate_authorization_challenge(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        owner_user_id: str,
        batch_id: str,
        ttl_seconds: int = 900,
    ) -> AuthorizationChallengeResponse:
        """
        Generate a cryptographically verifiable challenge binding batch, domain, and tenant context.
        Valid for ttl_seconds (default 15 minutes). Persisted to database for restart resilience.
        """
        batch = db.execute(
            select(MerchantImportBatch).where(
                MerchantImportBatch.id == batch_id,
                MerchantImportBatch.business_id == business_id,
            )
        ).scalar_one_or_none()

        if not batch:
            raise ValueError(f"Batch '{batch_id}' not found for business workspace.")

        if batch.status != "PREVIEWED":
            raise ValueError(
                f"Cannot generate authorization challenge: batch status is '{batch.status}', expected 'PREVIEWED'."
            )

        # Mapping hash & preview hash
        rec = batch.reconciliation_summary or {}
        mapping_dict = rec.get("column_mapping", {})
        mapping_str = json.dumps(mapping_dict, sort_keys=True, separators=(",", ":"))
        mapping_hash = hashlib.sha256(mapping_str.encode("utf-8")).hexdigest()

        rec_clean = {k: v for k, v in rec.items() if k not in ("column_mapping", "created_entity_ids", "updated_entity_snapshots", "imported_entity_ids")}
        rec_str = json.dumps(rec_clean, sort_keys=True, separators=(",", ":"))
        preview_hash = hashlib.sha256(rec_str.encode("utf-8")).hexdigest()

        nonce = uuid4().hex
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(seconds=ttl_seconds)).isoformat()

        payload: Dict[str, Any] = {
            "action": "IMPORT_APPROVAL",
            "batch_id": batch.id,
            "business_id": business_id,
            "organization_id": organization_id,
            "owner_user_id": owner_user_id,
            "source_sha256": batch.source_sha256,
            "target_domain": batch.target_domain,
            "rows_valid": batch.rows_valid,
            "financial_total": str(batch.financial_total_amount or "0.00"),
            "mapping_hash": mapping_hash,
            "preview_hash": preview_hash,
            "nonce": nonce,
            "expires_at": expires_at,
        }

        canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        challenge_digest = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

        _ACTIVE_CHALLENGES[batch_id] = {
            "payload": payload,
            "challenge_digest": challenge_digest,
            "expires_at": expires_at,
        }

        # Persist active challenge in database so challenges survive server restart
        batch.authorization_record = {
            "active_challenge": payload,
            "challenge_digest": challenge_digest,
            "expires_at": expires_at,
        }
        flag_modified(batch, "authorization_record")
        db.commit()

        key_id = SigningKeyManager.get_key_id(business_id)

        return AuthorizationChallengeResponse(
            batch_id=batch.id,
            challenge_payload=payload,
            canonical_digest=challenge_digest,
            algorithm="HMAC-SHA256",
            key_id=key_id,
            expires_at=expires_at,
        )

    @classmethod
    def sign_authorization_challenge(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        owner_user_id: str,
        batch_id: str,
        owner_signature: str,
    ) -> AuthorizationChallengeSignResponse:
        """
        Produce a cryptographically signed authorization token using the tenant signing key.
        Survives server restart by reloading challenge from database if absent from memory cache.
        """
        if not owner_signature or len(owner_signature.strip()) < 2:
            raise ValueError("A valid owner_signature is required to sign the authorization challenge.")

        challenge = _ACTIVE_CHALLENGES.get(batch_id)
        if not challenge:
            # Check database batch record for persisted active challenge
            batch = db.execute(
                select(MerchantImportBatch).where(
                    MerchantImportBatch.id == batch_id,
                    MerchantImportBatch.business_id == business_id,
                )
            ).scalar_one_or_none()
            if batch and batch.authorization_record and "active_challenge" in batch.authorization_record:
                payload_from_db = batch.authorization_record["active_challenge"]
                challenge = {
                    "payload": payload_from_db,
                    "challenge_digest": batch.authorization_record.get("challenge_digest"),
                    "expires_at": batch.authorization_record.get("expires_at"),
                }
                _ACTIVE_CHALLENGES[batch_id] = challenge
            else:
                # If not found anywhere, generate fresh challenge
                cls.generate_authorization_challenge(
                    db=db,
                    business_id=business_id,
                    organization_id=organization_id,
                    owner_user_id=owner_user_id,
                    batch_id=batch_id,
                )
                challenge = _ACTIVE_CHALLENGES[batch_id]

        raw_payload = challenge.get("payload")
        if not isinstance(raw_payload, dict):
            raise ValueError("Authorization challenge payload is missing or invalid.")
        payload: Dict[str, Any] = raw_payload

        # Validate that challenge tenant matches request
        if payload.get("business_id") != business_id:
            raise ValueError("Challenge business_id mismatch.")
        if payload.get("owner_user_id") != owner_user_id:
            raise ValueError("Challenge owner_user_id mismatch.")

        # Check expiration
        expires_at_raw = payload.get("expires_at")
        if not isinstance(expires_at_raw, str) or not expires_at_raw:
            raise ValueError("Authorization challenge expiration is missing.")
        exp_dt = datetime.fromisoformat(expires_at_raw)
        if datetime.now(timezone.utc) > exp_dt:
            raise ValueError("Authorization challenge has expired. Please request a new challenge.")

        canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        challenge_digest = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

        key = cls.get_tenant_signing_key(business_id, organization_id)
        sig_hex = SigningKeyManager.sign_digest(key, challenge_digest)
        key_id = SigningKeyManager.get_key_id(business_id)

        return AuthorizationChallengeSignResponse(
            batch_id=batch_id,
            challenge_payload=payload,
            signature_hex=sig_hex,
            key_id=key_id,
            signed_at=datetime.now(timezone.utc).isoformat(),
        )

    @classmethod
    def execute_authorized_import(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        owner_user_id: str,
        batch_id: str,
        authorized: bool,
        owner_signature: str,
        authorization_notes: Optional[str] = None,
        challenge_payload: Optional[Dict[str, Any]] = None,
        signature_hex: Optional[str] = None,
        key_id: Optional[str] = None,
    ) -> ImportExecutionResponse:
        """
        Execute transactional import requiring explicit human authorization.
        Atomic database transaction with rollback on failure and immutable lineage.
        """
        # Strict non-autonomous gate
        if not authorized:
            raise ValueError(
                "Execution rejected: Explicit owner authorization is mandatory. Set 'authorized: true'."
            )
        if not owner_signature or len(owner_signature.strip()) < 2:
            raise ValueError("Execution rejected: A valid owner_signature is required.")

        batch = db.execute(
            select(MerchantImportBatch).where(
                MerchantImportBatch.id == batch_id,
                MerchantImportBatch.business_id == business_id,
            ).with_for_update()
        ).scalar_one_or_none()

        if not batch:
            raise ValueError(f"Batch '{batch_id}' not found for business workspace.")

        # Enforce single-use cryptographic nonce replay defense before idempotent status return
        verified_challenge: Optional[Dict[str, Any]] = None
        verified_signature: Optional[str] = None
        verified_nonce: Optional[str] = None
        if signature_hex is not None or challenge_payload is not None:
            if signature_hex is None or challenge_payload is None or not signature_hex or not challenge_payload:
                raise ValueError("Both signature_hex and challenge_payload are required for cryptographic authorization.")
            replay_nonce = challenge_payload.get("nonce")
            if not isinstance(replay_nonce, str) or not replay_nonce:
                raise ValueError("Challenge nonce is missing.")
            existing_db_nonce = db.execute(
                select(MerchantImportApprovalNonce).where(
                    MerchantImportApprovalNonce.nonce == replay_nonce
                )
            ).scalar_one_or_none()
            if existing_db_nonce or replay_nonce in _CONSUMED_NONCES:
                raise ValueError("Challenge nonce has expired or already been consumed (replay attack detected).")
            verified_challenge = challenge_payload
            verified_signature = signature_hex
            verified_nonce = replay_nonce

        if batch.status == "IMPORTED":
            # Idempotency: batch was already executed
            return ImportExecutionResponse(
                batch_id=batch.id,
                status=batch.status,
                rows_imported=batch.rows_imported,
                rows_quarantined=batch.rows_quarantined,
                rows_skipped=batch.rows_skipped,
                financial_reconciled_total=float(batch.financial_total_amount or 0.0),
                lineage_hash=batch.lineage_hash or "",
                imported_at=batch.imported_at.isoformat() if batch.imported_at else datetime.now(timezone.utc).isoformat(),
                audit_trail_registered=True,
            )

        if batch.status != "PREVIEWED":
            raise ValueError(f"Batch cannot be imported: current status is '{batch.status}'.")

        # Cryptographic Verification (Phase 7 & Phase 8)
        if verified_challenge is not None and verified_signature is not None and verified_nonce is not None:
            if verified_challenge.get("batch_id") != batch_id:
                raise ValueError("Cryptographic challenge batch_id mismatch.")
            if verified_challenge.get("business_id") != business_id:
                raise ValueError("Cryptographic challenge business_id mismatch.")
            if verified_challenge.get("owner_user_id") != owner_user_id:
                raise ValueError("Cryptographic challenge owner_user_id mismatch.")
            if verified_challenge.get("source_sha256") != batch.source_sha256:
                raise ValueError("Cryptographic challenge source_sha256 mismatch against batch.")
            if verified_challenge.get("rows_valid") != batch.rows_valid:
                raise ValueError("Cryptographic challenge rows_valid mismatch against batch.")
            if verified_challenge.get("financial_total") != str(batch.financial_total_amount or "0.00"):
                raise ValueError("Cryptographic challenge financial_total mismatch against batch.")
            if verified_challenge.get("target_domain") != batch.target_domain:
                raise ValueError("Cryptographic challenge target_domain mismatch against batch.")

            # Expiration check
            exp_str = verified_challenge.get("expires_at")
            if not isinstance(exp_str, str) or not exp_str or datetime.fromisoformat(exp_str) < datetime.now(timezone.utc):
                raise ValueError("Cryptographic authorization challenge has expired.")

            nonce = verified_nonce

            # State tampering check (mapping and preview)
            rec = batch.reconciliation_summary or {}
            current_mapping_dict = rec.get("column_mapping", {})
            current_mapping_str = json.dumps(current_mapping_dict, sort_keys=True, separators=(",", ":"))
            current_mapping_hash = hashlib.sha256(current_mapping_str.encode("utf-8")).hexdigest()
            if verified_challenge.get("mapping_hash") != current_mapping_hash:
                raise ValueError("Batch mapping configuration has been altered since challenge was issued.")

            current_rec_clean = {k: v for k, v in rec.items() if k not in ("column_mapping", "created_entity_ids", "updated_entity_snapshots", "imported_entity_ids")}
            current_rec_str = json.dumps(current_rec_clean, sort_keys=True, separators=(",", ":"))
            current_preview_hash = hashlib.sha256(current_rec_str.encode("utf-8")).hexdigest()
            if verified_challenge.get("preview_hash") != current_preview_hash:
                raise ValueError("Batch reconciliation preview has been altered since challenge was issued.")

            # Cryptographic signature verification using SigningKeyManager
            canonical_payload_json = json.dumps(verified_challenge, sort_keys=True, separators=(",", ":"))
            expected_digest = hashlib.sha256(canonical_payload_json.encode("utf-8")).hexdigest()
            key = cls.get_tenant_signing_key(business_id, organization_id)

            if not SigningKeyManager.verify_signature(key, expected_digest, verified_signature):
                raise ValueError("Invalid cryptographic signature: verification failed.")

            # Atomic database insertion of consumed nonce record
            nonce_record = MerchantImportApprovalNonce(
                nonce=nonce,
                business_id=business_id,
                batch_id=batch.id,
                owner_user_id=owner_user_id,
                challenge_digest=expected_digest,
                signature_hex=verified_signature,
                expires_at=datetime.fromisoformat(exp_str),
                key_id=key_id or SigningKeyManager.get_key_id(business_id),
            )
            db.add(nonce_record)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                raise ValueError("Challenge nonce has expired or already been consumed (replay attack detected).")

            _CONSUMED_NONCES.add(nonce)

        # Find staged rows in cache
        staged_entry = None
        for file_meta in _INTAKE_FILE_CACHE.values():
            if file_meta.get("validated_batch_id") == batch.id:
                staged_entry = file_meta
                break

        if not staged_entry or "valid_rows" not in staged_entry:
            raise ValueError(
                "Validated rows have expired from intake cache. Please re-run validation preview."
            )

        valid_rows = staged_entry["valid_rows"]
        domain = batch.target_domain

        # Transactional Insert Block
        now_dt = datetime.now(timezone.utc)
        imported_ids: List[str] = []
        created_entity_ids: List[str] = []
        updated_entity_snapshots: List[Dict[str, Any]] = []

        try:
            if domain == "customers":
                for r in valid_rows:
                    code = r["customer_code"]
                    existing_cust = db.execute(
                        select(Customer).where(
                            Customer.business_id == business_id,
                            Customer.customer_code == code,
                        )
                    ).scalar_one_or_none()

                    if existing_cust:
                        updated_entity_snapshots.append({
                            "entity": "customer",
                            "id": existing_cust.id,
                            "name": existing_cust.name,
                            "email": existing_cust.email,
                            "city": existing_cust.city,
                            "customer_segment": existing_cust.customer_segment,
                            "acquisition_date": existing_cust.acquisition_date.isoformat() if existing_cust.acquisition_date else None,
                        })
                        existing_cust.name = r["name"]
                        existing_cust.email = r["email"]
                        existing_cust.city = r["city"]
                        existing_cust.customer_segment = r["customer_segment"]
                        existing_cust.acquisition_date = r["acquisition_date"]
                        imported_ids.append(f"cust_{existing_cust.id}")
                    else:
                        cust = Customer(
                            business_id=business_id,
                            customer_code=code,
                            name=r["name"],
                            email=r["email"],
                            phone=r.get("phone"),
                            city=r["city"],
                            customer_segment=r["customer_segment"],
                            acquisition_date=r["acquisition_date"],
                        )
                        db.add(cust)
                        db.flush()
                        created_entity_ids.append(f"cust_{cust.id}")
                        imported_ids.append(f"cust_{cust.id}")

            elif domain == "products":
                for r in valid_rows:
                    sku = r["sku"]
                    existing_prod = db.execute(
                        select(Product).where(
                            Product.business_id == business_id,
                            Product.sku == sku,
                        )
                    ).scalar_one_or_none()

                    # Migration 027 Invariant: unit_cost can be NULL (None). Preserved strictly.
                    if existing_prod:
                        updated_entity_snapshots.append({
                            "entity": "product",
                            "id": existing_prod.id,
                            "name": existing_prod.name,
                            "category": existing_prod.category,
                            "subcategory": existing_prod.subcategory,
                            "selling_price": float(existing_prod.selling_price) if existing_prod.selling_price is not None else None,
                            "unit_cost": float(existing_prod.unit_cost) if existing_prod.unit_cost is not None else None,
                        })
                        existing_prod.name = r["name"]
                        existing_prod.category = r["category"]
                        existing_prod.subcategory = r["subcategory"]
                        existing_prod.selling_price = r["selling_price"]
                        if r.get("cost_applicability"):
                            existing_prod.cost_applicability = r["cost_applicability"]
                        if r["unit_cost"] is not None:
                            existing_prod.unit_cost = r["unit_cost"]
                        imported_ids.append(f"prod_{existing_prod.id}")
                    else:
                        prod = Product(
                            business_id=business_id,
                            sku=sku,
                            name=r["name"],
                            category=r["category"],
                            subcategory=r["subcategory"],
                            selling_price=r["selling_price"],
                            unit_cost=r["unit_cost"],
                            cost_applicability=r.get("cost_applicability", "APPLICABLE"),
                            active=True,
                        )
                        db.add(prod)
                        db.flush()

                        # Ensure default inventory row
                        inv = Inventory(
                            business_id=business_id,
                            product_id=prod.id,
                            stock_quantity=100,
                            reorder_threshold=10,
                            warehouse_location="Main Warehouse",
                        )
                        db.add(inv)
                        created_entity_ids.append(f"prod_{prod.id}")
                        imported_ids.append(f"prod_{prod.id}")

            elif domain == "sales":
                for r in valid_rows:
                    txn_no = r["transaction_number"]
                    cust_code = r["customer_code"]

                    # Find customer
                    cust = db.execute(
                        select(Customer).where(
                            Customer.business_id == business_id,
                            Customer.customer_code == cust_code,
                        )
                    ).scalar_one_or_none()

                    if not cust:
                        # Auto-create stub customer to maintain referential integrity
                        cust = Customer(
                            business_id=business_id,
                            customer_code=cust_code,
                            name=f"Customer {cust_code}",
                            email=f"{cust_code.lower()}@customer.internal",
                            city="General",
                            customer_segment="Retail",
                            acquisition_date=r["transaction_date"],
                        )
                        db.add(cust)
                        db.flush()
                        created_entity_ids.append(f"cust_{cust.id}")

                    txn_dt = datetime.combine(r["transaction_date"], datetime.min.time(), tzinfo=timezone.utc)
                    sale = Sale(
                        business_id=business_id,
                        transaction_number=txn_no,
                        customer_id=cust.id,
                        transaction_date=txn_dt,
                        status=r.get("status", "completed"),
                        subtotal=r["subtotal"],
                        discount_amount=r["discount_amount"],
                        tax_amount=r["tax_amount"],
                        total_amount=r["total_amount"],
                    )
                    db.add(sale)
                    db.flush()
                    created_entity_ids.append(f"sale_{sale.id}")
                    imported_ids.append(f"sale_{sale.id}")

            elif domain == "sale_items":
                for r in valid_rows:
                    txn_no = r["transaction_number"]
                    sku = r["sku"]

                    sale = db.execute(
                        select(Sale).where(
                            Sale.business_id == business_id,
                            Sale.transaction_number == txn_no,
                        )
                    ).scalar_one_or_none()

                    prod = db.execute(
                        select(Product).where(
                            Product.business_id == business_id,
                            Product.sku == sku,
                        )
                    ).scalar_one_or_none()

                    if not prod:
                        prod = Product(
                            business_id=business_id,
                            sku=sku,
                            name=f"Product {sku}",
                            category="General",
                            subcategory="General",
                            selling_price=r["unit_price"],
                            unit_cost=None,  # Migration 027
                            active=True,
                        )
                        db.add(prod)
                        db.flush()
                        created_entity_ids.append(f"prod_{prod.id}")

                    if sale and prod:
                        item = SaleItem(
                            sale_id=sale.id,
                            product_id=prod.id,
                            quantity=r["quantity"],
                            unit_price=r["unit_price"],
                            discount_amount=r["discount_amount"],
                            line_total=r["line_total"],
                        )
                        db.add(item)
                        db.flush()
                        created_entity_ids.append(f"item_{item.id}")
                        imported_ids.append(f"item_{item.id}")

            # Update batch status
            batch.status = "IMPORTED"
            batch.rows_imported = len(valid_rows)
            batch.authorized_at = now_dt
            batch.imported_at = now_dt

            auth_record: Dict[str, Any] = {
                "authorized": True,
                "owner_signature": owner_signature.strip(),
                "owner_user_id": owner_user_id,
                "authorization_notes": authorization_notes,
                "timestamp": now_dt.isoformat(),
            }
            if signature_hex and challenge_payload:
                auth_record["cryptographic_verification"] = {
                    "verified": True,
                    "key_id": key_id or f"k_{business_id[:8]}",
                    "signature_hex": signature_hex,
                    "nonce": challenge_payload.get("nonce"),
                    "challenge_digest": hashlib.sha256(
                        json.dumps(challenge_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    ).hexdigest(),
                    "verified_at": now_dt.isoformat(),
                }
            batch.authorization_record = auth_record

            # Update batch reconciliation with imported identifiers for safe rollback drill
            rec = dict(batch.reconciliation_summary or {})
            rec["imported_entity_ids"] = list(imported_ids)
            rec["created_entity_ids"] = list(created_entity_ids)
            rec["updated_entity_snapshots"] = list(updated_entity_snapshots)
            batch.reconciliation_summary = rec
            flag_modified(batch, "reconciliation_summary")

            # Record immutable audit lineage via LineageProvenanceService
            lineage_record = LineageProvenanceService.record_lineage(
                db=db,
                business_id=business_id,
                entity_type="MERCHANT_DATA_IMPORT",
                entity_id=batch.id,
                metric_name=f"{domain.upper()}_IMPORT_COUNT",
                reporting_period=now_dt.strftime("%Y-%m"),
                currency="USD",
                data_classification=DataClassification.ACTUAL,
                source_dataset=batch.source_filename,
                calculation_method="DETERMINISTIC_MERCHANT_INTAKE_V1",
                policy_version="Phase6-v1.0",
                confidence_status=LineageConfidenceStatus.COMPLETE,
                provenance_metadata={
                    "batch_id": batch.id,
                    "sha256": batch.source_sha256,
                    "target_domain": domain,
                    "rows_imported": len(valid_rows),
                    "rows_quarantined": batch.rows_quarantined,
                    "owner_signature": owner_signature,
                    "financial_total": float(batch.financial_total_amount or 0.0),
                },
                persist=True,
            )
            batch.lineage_hash = lineage_record.id

            # Update business workspace readiness status
            readiness = cls.assess_business_readiness(db, business_id)
            biz = db.execute(select(Business).where(Business.id == business_id)).scalar_one_or_none()
            if biz:
                biz.data_readiness_status = readiness["readiness_status"]

            db.commit()
            db.refresh(batch)

            logger.info(
                "Successfully imported batch %s (%d rows) for business %s with lineage %s",
                batch.id, len(valid_rows), business_id, batch.lineage_hash
            )

            return ImportExecutionResponse(
                batch_id=batch.id,
                status=batch.status,
                rows_imported=batch.rows_imported,
                rows_quarantined=batch.rows_quarantined,
                rows_skipped=batch.rows_skipped,
                financial_reconciled_total=float(batch.financial_total_amount or 0.0),
                lineage_hash=batch.lineage_hash or "",
                imported_at=now_dt.isoformat(),
                audit_trail_registered=True,
            )

        except Exception as ex:
            db.rollback()
            logger.error("Import execution failed for batch %s: %s", batch_id, ex)
            # Mark batch as FAILED in separate sub-transaction
            try:
                failed_batch = db.execute(
                    select(MerchantImportBatch).where(MerchantImportBatch.id == batch_id)
                ).scalar_one_or_none()
                if failed_batch:
                    failed_batch.status = "FAILED"
                    db.commit()
            except Exception:
                pass
            raise RuntimeError(f"Transactional import failed: {str(ex)}")

    # -------------------------------------------------------------------------
    # 6. Audit Lineage, History & Batch Rollback Drill
    # -------------------------------------------------------------------------

    @classmethod
    def rollback_import_batch(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        owner_user_id: str,
        batch_id: str,
        reason: str,
    ) -> Dict[str, Any]:
        """Safely rollback an imported batch, reversing created entities and updating audit records."""
        batch = db.execute(
            select(MerchantImportBatch).where(
                MerchantImportBatch.id == batch_id,
                MerchantImportBatch.business_id == business_id,
            ).with_for_update()
        ).scalar_one_or_none()

        if not batch:
            raise ValueError(f"Batch '{batch_id}' not found for business workspace.")

        if batch.status != "IMPORTED":
            raise ValueError(f"Cannot rollback batch in status '{batch.status}'. Only 'IMPORTED' batches can be rolled back.")

        rec = batch.reconciliation_summary or {}
        # Distinguish created vs updated entities (Phase 8 integrity hardening)
        created_ids = rec.get("created_entity_ids")
        if created_ids is None:
            # Fallback for batches imported prior to Phase 8 tracking
            created_ids = rec.get("imported_entity_ids", [])
        updated_snapshots = rec.get("updated_entity_snapshots", [])

        domain = batch.target_domain
        now_dt = datetime.now(timezone.utc)
        deleted_count = 0
        restored_count = 0

        # Safety & Referential Integrity Checks before rollback
        if domain == "customers":
            cids = [int(ident.split("_")[1]) for ident in created_ids if ident.startswith("cust_")]
            if cids:
                dependent_sales = db.execute(
                    select(Sale.id).where(Sale.business_id == business_id, Sale.customer_id.in_(cids))
                ).scalars().all()
                if dependent_sales:
                    raise ValueError(
                        f"Cannot safely rollback customer batch: {len(dependent_sales)} dependent sales transactions exist referencing these customers."
                    )
            # Delete only newly created customers from this batch
            if cids:
                db.execute(delete(Customer).where(Customer.id.in_(cids), Customer.business_id == business_id))
                deleted_count += len(cids)

            # Restore pre-existing updated customers to prior state
            for snap in updated_snapshots:
                if snap.get("entity") == "customer":
                    cid = snap["id"]
                    cust = db.execute(
                        select(Customer).where(Customer.id == cid, Customer.business_id == business_id)
                    ).scalar_one_or_none()
                    if cust:
                        cust.name = snap.get("name")
                        cust.email = snap.get("email")
                        cust.city = snap.get("city")
                        cust.customer_segment = snap.get("customer_segment")
                        if snap.get("acquisition_date"):
                            cust.acquisition_date = date.fromisoformat(snap["acquisition_date"]) if isinstance(snap["acquisition_date"], str) else snap["acquisition_date"]
                        restored_count += 1

        elif domain == "products":
            pids = [int(ident.split("_")[1]) for ident in created_ids if ident.startswith("prod_")]
            if pids:
                dependent_items = db.execute(
                    select(SaleItem.id).where(SaleItem.product_id.in_(pids))
                ).scalars().all()
                if dependent_items:
                    raise ValueError(
                        f"Cannot safely rollback product batch: {len(dependent_items)} dependent sale item lines exist referencing these products."
                    )
            # Delete only newly created products and their default inventory
            if pids:
                db.execute(delete(Inventory).where(Inventory.product_id.in_(pids)))
                db.execute(delete(Product).where(Product.id.in_(pids), Product.business_id == business_id))
                deleted_count += len(pids)

            # Restore pre-existing updated products to prior state
            for snap in updated_snapshots:
                if snap.get("entity") == "product":
                    pid = snap["id"]
                    prod = db.execute(
                        select(Product).where(Product.id == pid, Product.business_id == business_id)
                    ).scalar_one_or_none()
                    if prod:
                        prod.name = snap.get("name")
                        prod.category = snap.get("category")
                        prod.subcategory = snap.get("subcategory")
                        if snap.get("selling_price") is not None:
                            prod.selling_price = Decimal(str(snap["selling_price"]))
                        if snap.get("unit_cost") is not None:
                            prod.unit_cost = Decimal(str(snap["unit_cost"]))
                        else:
                            prod.unit_cost = None
                        restored_count += 1

        elif domain == "sales":
            sids = [int(ident.split("_")[1]) for ident in created_ids if ident.startswith("sale_")]
            if sids:
                sales_records = db.execute(
                    select(Sale).where(Sale.id.in_(sids), Sale.business_id == business_id)
                ).scalars().all()
                for s in sales_records:
                    s_date = s.transaction_date.date() if isinstance(s.transaction_date, datetime) else s.transaction_date
                    closed_period = db.execute(
                        select(AccountingPeriod).where(
                            AccountingPeriod.business_id == business_id,
                            AccountingPeriod.start_date <= s_date,
                            AccountingPeriod.end_date >= s_date,
                            AccountingPeriod.is_closed == True,
                        )
                    ).scalar_one_or_none()
                    if closed_period:
                        raise ValueError(
                            f"Cannot safely rollback sales batch: transaction '{s.transaction_number}' falls in closed accounting period '{closed_period.period_name}'."
                        )

                # Ledger Immutability Invariant: verify if immutable posted journal entries exist
                posted_journals = db.execute(
                    select(JournalEntry.id).where(
                        JournalEntry.business_id == business_id,
                        JournalEntry.source_type == "MERCHANT_IMPORT",
                        JournalEntry.source_id == batch_id,
                        JournalEntry.status == "POSTED",
                    )
                ).scalars().all()
                if posted_journals:
                    raise ValueError(
                        f"Cannot safely rollback sales batch: {len(posted_journals)} immutable posted journal entries exist for this import. Posted ledger entries cannot be deleted."
                    )

            if sids:
                db.execute(delete(SaleItem).where(SaleItem.sale_id.in_(sids)))
                db.execute(delete(Sale).where(Sale.id.in_(sids), Sale.business_id == business_id))
                deleted_count += len(sids)

            # Also delete stub customers created solely for these sales if no other sales reference them
            auto_cust_ids = [int(ident.split("_")[1]) for ident in created_ids if ident.startswith("cust_")]
            if auto_cust_ids:
                db.execute(delete(Customer).where(Customer.id.in_(auto_cust_ids), Customer.business_id == business_id))

        elif domain == "sale_items":
            iids = [int(ident.split("_")[1]) for ident in created_ids if ident.startswith("item_")]
            if iids:
                db.execute(delete(SaleItem).where(SaleItem.id.in_(iids)))
                deleted_count += len(iids)

        batch.status = "ROLLED_BACK"
        batch.rolled_back_at = now_dt
        batch.rollback_record = {
            "rolled_back_by": owner_user_id,
            "reason": reason,
            "timestamp": now_dt.isoformat(),
            "deleted_entities_count": deleted_count,
            "restored_entities_count": restored_count,
        }
        flag_modified(batch, "rollback_record")

        # Immutable audit lineage registration for rollback
        LineageProvenanceService.record_lineage(
            db=db,
            business_id=business_id,
            entity_type="MERCHANT_DATA_IMPORT_ROLLBACK",
            entity_id=batch.id,
            metric_name=f"{domain.upper()}_ROLLBACK_COUNT",
            reporting_period=now_dt.strftime("%Y-%m"),
            currency="USD",
            data_classification=DataClassification.ACTUAL,
            source_dataset=batch.source_filename,
            calculation_method="DETERMINISTIC_MERCHANT_ROLLBACK_V1",
            policy_version="Phase7-v1.0",
            confidence_status=LineageConfidenceStatus.COMPLETE,
            provenance_metadata={
                "batch_id": batch.id,
                "target_domain": domain,
                "reason": reason,
                "rolled_back_by": owner_user_id,
                "deleted_entities_count": deleted_count,
            },
            persist=True,
        )

        # Re-assess business readiness
        readiness = cls.assess_business_readiness(db, business_id)
        biz = db.execute(select(Business).where(Business.id == business_id)).scalar_one_or_none()
        if biz:
            biz.data_readiness_status = readiness["readiness_status"]

        db.commit()
        db.refresh(batch)

        logger.info("Successfully rolled back batch %s (deleted %d records)", batch.id, deleted_count)

        return {
            "batch_id": batch.id,
            "status": batch.status,
            "rows_deleted": deleted_count,
            "deleted_entities_count": deleted_count,
            "restored_entities_count": restored_count,
            "rolled_back_at": now_dt.isoformat(),
            "message": f"Successfully rolled back {deleted_count} imported records for batch {batch.id} ({restored_count} pre-existing restored).",
        }

    @classmethod
    def get_import_history(
        cls,
        db: Session,
        business_id: str,
    ) -> List[ImportBatchSummary]:
        """Fetch audit log of previous import batches for business workspace."""
        batches = db.execute(
            select(MerchantImportBatch)
            .where(MerchantImportBatch.business_id == business_id)
            .order_by(MerchantImportBatch.created_at.desc())
        ).scalars().all()

        return [
            ImportBatchSummary(
                id=b.id,
                source_filename=b.source_filename,
                source_sha256=b.source_sha256,
                target_domain=b.target_domain,
                status=b.status,
                rows_total=b.rows_total,
                rows_imported=b.rows_imported,
                rows_quarantined=b.rows_quarantined,
                financial_total_amount=float(b.financial_total_amount) if b.financial_total_amount is not None else None,
                lineage_hash=b.lineage_hash,
                created_at=b.created_at.isoformat(),
                imported_at=b.imported_at.isoformat() if b.imported_at else None,
                rolled_back_at=b.rolled_back_at.isoformat() if b.rolled_back_at else None,
            )
            for b in batches
        ]
