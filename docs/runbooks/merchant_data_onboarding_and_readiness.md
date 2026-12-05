# NEXUS — Merchant Data Onboarding & Operational Readiness Runbook (Phase 6)

**Document Version:** `1.0.0`  
**Classification:** Internal Operating Procedure & Governance Manual  
**Target Audience:** Local Business Owner, Technical Operations, Quality Engineering  
**Prerequisites:** NEXUS Phase 5 Unified Business Intelligence (Accepted)

---

## 1. Operational Readiness Gate — Read Before Ingesting Data

> [!IMPORTANT]
> **OPERATIONAL STATUS:**
> - **Synthetic Merchant Data:** **AUTHORIZED & FULLY VERIFIED**
> - **Real Merchant Data:** **NOT YET AUTHORIZED UNTIL HUMAN OWNER COMMISSIONING SIGN-OFF**
> 
> All development, validation, testing, and rehearsal MUST use strictly synthetic test fixtures. Never represent synthetic trial outputs as real commercial performance.

---

## 2. System Architecture & Zero-Cost Policy

1. **Local-First Processing:**
   - All files are parsed, validated, quarantined, and committed directly on the owner's workstation (`127.0.0.1`).
   - Zero outbound HTTP network requests for processing or analytics.
   - Zero external public AI endpoints, third-party APIs, or cloud SaaS infrastructure.
   - Monthly operating expenditure: **₹0.00 / month**.

2. **Strict Non-Autonomous Operational Boundary:**
   - NEXUS will **NEVER** autonomously import, mutate, or execute financial entries or customer records without an explicit human owner sign-off.
   - The backend API unconditionally rejects any import request unless:
     - `authorized: true` is explicitly provided.
     - `confirmed_business_id` matches the authenticated tenant workspace.
     - `owner_signature` contains an explicit human sign-off identifier.

---

## 3. Supported File Formats & Security Defenses

### 3.1 Supported File Types
- **CSV (`.csv`):** Delimited text with automatic delimiter sniffing (comma `,`, tab `\t`, semicolon `;`). Supports UTF-8, UTF-8 with BOM (`utf-8-sig`), and Latin-1 (`iso-8859-1`) fallbacks.
- **TSV / TXT (`.tsv`, `.txt`):** Tab or delimiter-separated values.
- **Excel (`.xlsx`):** Direct multi-row parsing via local `openpyxl` engine.

### 3.2 Security Defenses
- **MIME & Executable Magic Byte Sniffing:**
  - Files starting with `MZ` (Windows PE executable / DLL), `\x7fELF` (Linux executable), `#!` (Unix shell scripts), or legacy compound binary headers are rejected at intake.
- **Path Traversal Sanitization:**
  - Directory navigation characters (`..`, `/`, `\`) and null bytes (`\x00`) are stripped to prevent filesystem manipulation.
- **Formula Injection (CSV/Excel Injection) Protection:**
  - Spreadsheets often execute arbitrary commands if a cell starts with `=`, `+`, `-`, `@`, `\t`, or `\r`.
  - All incoming cell values starting with these triggers are sanitized with a leading single quote (`'`), rendering them inert plain text when exported or viewed.
- **Cryptographic Fingerprinting:**
  - Every staged file is fingerprinted with SHA-256 for idempotent deduplication and tamper auditability.

---

## 4. Supported Domain Schemas & Field Requirements

| Target Domain | Required Fields | Optional Fields | Migration / Special Policies |
| :--- | :--- | :--- | :--- |
| **`customers`** | `customer_code`, `name`, `email` | `phone`, `city`, `customer_segment`, `acquisition_date` | Multi-tenant customer identity isolation. |
| **`products`** | `sku`, `name`, `selling_price` | `category`, `subcategory`, `unit_cost`, `active` | **Migration 027 Invariant:** `unit_cost` is strictly nullable. If empty, preserved as `NULL`. Never zero-filled or estimated from price. |
| **`sales`** | `transaction_number`, `customer_code`, `transaction_date`, `total_amount` | `subtotal`, `discount_amount`, `tax_amount`, `status` | Auto-associates or creates stub customers. One-time buyers safeguarded from churn alarms. |
| **`sale_items`** | `transaction_number`, `sku`, `quantity`, `unit_price`, `line_total` | `discount_amount` | Reconciles line items to parent sales and catalog SKUs. |

---

## 5. Row Validation & Quarantine Engine

Incoming rows undergo field-level type checking and sanity bounds:

### 5.1 Error Classifications

| Error Code | Severity | Description | Action Taken |
| :--- | :--- | :--- | :--- |
| `MISSING_IDENTIFIER` | `BLOCKING` | Missing primary external key (`sku`, `customer_code`, `transaction_number`). | Quarantined; excluded from import. |
| `MALFORMED_DATE` | `BLOCKING` | Date string could not be parsed into valid calendar date. | Quarantined; excluded from import. |
| `INVALID_TOTAL_AMOUNT` | `BLOCKING` | Negative or non-numeric monetary value. | Quarantined; excluded from import. |
| `INVALID_QUANTITY` | `BLOCKING` | Zero or negative item quantity (`qty <= 0`). | Quarantined; excluded from import. |
| `DUPLICATE_KEY_INTRA_FILE` | `BLOCKING` | Identical primary key occurs multiple times within file. | Quarantined; excluded from import. |
| `MIGRATION_027_UNCOSTED_INVENTORY` | `WARNING` | Product SKU has no defined unit cost. | Preserved as `unit_cost = NULL`; imported with advisory. |
| `EXISTING_RECORD_DB` | `WARNING` | Record key already exists in tenant database. | Handled according to duplicate resolution strategy (`skip`). |

---

## 6. Financial Reconciliation & Special Safeguards

1. **Migration 027 Invariant — Preserving Nullable Unit Cost:**
   - Uncosted products are preserved as `unit_cost = NULL`.
   - NEXUS does **NOT** invent a 30% gross margin or zero-fill cost as ₹0.00.
   - Profitability calculations classify uncosted sales as `UNCERTIFIED_COST` to maintain fiduciary transparency.

2. **One-Time Buyer Churn Quarantine:**
   - Customers with exactly 1 purchase are flagged in the reconciliation preview.
   - Churn predictive modeling requires \(\ge 2\) orders to establish purchase cadence.
   - One-time buyers are quarantined from churn risk metrics so false alarms are avoided.

---

## 7. Step-by-Step Operator Import Walkthrough

```mermaid
flowchart TD
    A["1. Workspace Selection & Configuration"] --> B["2. Secure File Intake (CSV/XLSX)"]
    B --> C["3. Intelligent Schema Mapping"]
    C --> D["4. Validation & Quarantine Processing"]
    D --> E["5. Financial Reconciliation Preview"]
    E --> F["6. Explicit Owner Authorization Gate"]
    F --> G["7. Atomic Transactional Commit"]
    G --> H["8. Audit Lineage Recording (SHA-256)"]
    G -.-> I["9. Optional Batch Rollback Drill"]
```

1. **Step 1 — Workspace Configuration:**
   - Confirm active workspace name, country (e.g. `US`), currency (e.g. `USD`), and valid IANA timezone (e.g. `America/New_York`).
2. **Step 2 — File Intake:**
   - Upload file via drag-and-drop or file picker.
   - Verify SHA-256 fingerprint and row count.
3. **Step 3 — Field Mapping:**
   - Select target domain (`sales`, `customers`, `products`, `sale_items`).
   - Review auto-suggested mappings; map custom headers if needed.
   - Save mapping template if file structure will repeat.
4. **Step 4 — Validation & Quarantine Review:**
   - Inspect counts of Valid vs Quarantined rows.
   - Review Quarantine sample table for any blocking errors.
5. **Step 5 — Reconciliation Preview:**
   - Check expected gross sales, discounts, tax, and net revenue.
   - Review uncosted inventory notices.
6. **Step 6 — Explicit Owner Authorization:**
   - Check the confirmation box: *"I explicitly authorize the transactional import of these validated records into this business workspace."*
   - Type owner signature / role identifier.
   - Click **"Confirm & Commit Import"**.
7. **Step 7 — Post-Import Verification & Rollback Drill:**
   - Review verified imported rows and Lineage Provenance ID.
   - To rehearse disaster recovery, click **"Test Rollback Drill"** to safely remove imported rows and verify atomic rollback.

---

## 8. Incident Response & Troubleshooting

- **File Rejected as Executable:** Ensure the file does not have `.exe`, `.bat`, or `.sh` extensions, and was not saved as a Windows executable or script.
- **Encoding Issues:** Save CSV from Excel as `CSV UTF-8 (Comma delimited) (*.csv)`.
- **Accidental Import:** Navigate to **Import Batch Audit Trail & History** on the Onboarding Page, locate the batch, and click **Rollback**. Enter the rollback reason to atomically reverse the batch.
