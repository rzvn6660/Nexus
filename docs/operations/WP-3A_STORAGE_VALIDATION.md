# NEXUS WP-3A — Cloud Storage Validation & Access-Control Design

**Status:** Validation Complete (Read-Only Discovery; Implementation Not Yet Authorized)  
**Baseline:** `main` @ `855cab97677ba1bb9f9ac805d0efe86290acd418` | Companion to [WP-3_BACKUP_DR_DESIGN.md](WP-3_BACKUP_DR_DESIGN.md)

---

## 1. Corrections to Prior WP-3 Design Assumptions

Inspection of official provider documentation identified two material corrections required in [WP-3_BACKUP_DR_DESIGN.md](WP-3_BACKUP_DR_DESIGN.md) (recorded here without rewriting the historical commit):

1. **Cloudflare R2 does NOT support S3 Object Lock or S3 Bucket Versioning:** R2's S3-compatible API explicitly omits S3 Object Lock (`ObjectLockEnabled`, `PutObjectRetention`, `PutObjectLegalHold`) and S3 Bucket Versioning (`PutBucketVersioning`, `VersionId` history). R2's **Bucket Locks** are configured outside the S3 API via Cloudflare API / Wrangler (`r2 bucket lock add`).
2. **Multipart `ETag` vs SHA-256 Verification:** Standard S3 `ETag` on multipart uploads is **not** an MD5 of the full file. Integrity verification must use AWS S3's native `ChecksumSHA256` parameter on `PutObject` / `HeadObject(ChecksumMode='ENABLED')` (or explicit `x-amz-meta-sha256` metadata verified against local `ciphertext_sha256`).

---

## 2. Official Provider Capability Matrix

| Capability | AWS S3 (Object Lock) | Cloudflare R2 |
|---|---|---|
| **S3 API (`boto3`) Compatibility** | Native reference implementation | Core object/multipart APIs (`PutObject`, `GetObject`, `HeadObject`, `CreateMultipartUpload`) |
| **S3 Object Lock (WORM)** | **Supported** (requires Versioning; cannot be disabled once enabled) | **Unsupported** via S3 API (uses Cloudflare-specific Bucket Locks via Wrangler/API) |
| **S3 Versioning** | **Supported & Mandatory** for Object Lock | **Unsupported** via S3 API (flat namespace) |
| **Governance & Compliance Modes** | **Both supported:** Governance (bypassable only with `s3:BypassGovernanceRetention`) & Compliance (unbreakable until `RetainUntilDate`, even by root) | Not applicable (Bucket Locks only support duration/date/indefinite rules removable via Cloudflare API) |
| **Lifecycle & Retention** | Native S3 Lifecycle + Object Lock expiration | S3-compatible lifecycle rules + Cloudflare Bucket Locks |
| **Scoped Credentials** | Fine-grained IAM policies per bucket/prefix/action + STS | Bucket-scoped S3 API tokens (Read / Write) |
| **Checksums & Multipart** | Native `ChecksumSHA256` validated server-side on `PutObject` & multipart parts | Multipart supported; `ETag` is not full-file SHA-256 |
| **Storage & Retrieval Cost** | ~\$0.023/GB-mo Standard + ~\$0.09/GB internet egress | ~\$0.015/GB-mo Standard (10 GB free tier) + **\$0 egress** |

### Official Source References
- AWS S3 Object Lock & Versioning: [Amazon S3 User Guide — Locking objects with Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html)
- AWS S3 Object Integrity (`ChecksumSHA256`): [Amazon S3 User Guide — Checking object integrity](https://docs.aws.amazon.com/AmazonS3/latest/userguide/checking-object-integrity.html)
- Cloudflare R2 S3 API Compatibility & Data Retention: [Cloudflare R2 Docs — S3 API Compatibility](https://developers.cloudflare.com/r2/api/s3/api/) & [Data Retention / Bucket Locks](https://developers.cloudflare.com/r2/buckets/data-retention/)
- Cloudflare R2 Pricing: [Cloudflare R2 Pricing](https://developers.cloudflare.com/r2/pricing/)

---

## 3. NEXUS Backup Coverage Inspection (`scripts/` & `backend/app/core/`)

1. **PostgreSQL Transactional Consistency:** `pg_dump -F c` (`scripts/backup_encrypted_pilot.py`) runs in a single repeatable-read snapshot transaction, producing a transactionally consistent DB dump.
2. **Tenant Uploaded Files (`/app/data/tenants`):** `scripts/backup_nexus_coordinated.sh` archives `/data` unencrypted (`nexus_files_<ts>.tar.gz`), whereas `backup_encrypted_pilot.py` backs up **only** PostgreSQL and omits `/app/data/tenants`. Both must be encrypted and replicated together in WP-3B.
3. **Cross-Store Consistency (DB vs Files):** Sequential `pg_dump` + `tar -czf` on live containers is not atomic across stores; running `pg_dump` before `tar` avoids dangling DB references, and `reconcile_tenant_storage()` (`backend/app/core/backup.py`) detects missing/orphan files post-restore.
4. **Manifest Completeness:** `backup_encrypted_pilot.py` records `backup_id`, `created_at_utc`, `encryption` (`database_name`, `algorithm`, `encrypted_size_bytes`, `ciphertext_sha256`, `plaintext_size_bytes`, `plaintext_sha256`), `audit_checkpoints`, and `offsite_worm_status`, but **lacks** `alembic_version`, `git_commit`, and `tenant_files` archive metadata.
5. **Pre-Upload Encryption:** `encrypt_backup_file()` (`backend/app/core/backup_crypto.py`) encrypts locally with `NXBKENC1` AES-256-GCM before any network transfer (note: currently uses `read_bytes()`, so streaming chunked encryption should be evaluated if dumps exceed ~500 MB).
6. **Separate-Machine Portability:** Verified possible without the original Windows DPAPI profile using the `age v1.4.0` escrow (`staging_backup_key.age` in `NEXUS-Disaster-Recovery`, `RECOVERY_MATCH` confirmed).

---

## 4. Revised Architecture Recommendation (Option A vs. Option B)

- **Option A — AWS S3 Object Lock as Primary Immutable Backup Storage (RECOMMENDED):**
  - Native WORM immutability (`GOVERNANCE` mode for staging/internal testing; `COMPLIANCE` mode for regulated/SaaS production), mandatory Versioning, native `ChecksumSHA256` upload validation, and strict IAM role separation.
  - At current internal NEXUS scale (`< 10 GB` retained), AWS S3 storage + weekly restore-drill egress costs **< \$1/month**, making R2's zero-egress advantage negligible compared to true S3 Object Lock WORM and native SHA-256 verification.
- **Option B — Cloudflare R2 as Secondary/Optional Cost-Optimized Replica:**
  - Viable only if multi-terabyte restore egress becomes significant *and* Bucket Locks are provisioned separately via Cloudflare API/Wrangler (accepting absence of S3 Object Lock/Versioning).

---

## 5. Credential & Least-Privilege Access-Control Design (AWS S3)

| Identity | Allowed Actions | Explicitly Denied / Omitted | Scope |
|---|---|---|---|
| **Backup Uploader (`nexus-backup-uploader`)** | `s3:PutObject`, `s3:PutObjectRetention`, `s3:AbortMultipartUpload`, `s3:ListBucket` (prefix-scoped) | **No** `s3:DeleteObject`, `s3:DeleteObjectVersion`, `s3:BypassGovernanceRetention`, `s3:PutBucketPolicy` | `arn:aws:s3:::<bucket>/<env>/*` |
| **Restore / Drill Reader (`nexus-backup-reader`)** | `s3:GetObject`, `s3:GetObjectVersion`, `s3:HeadObject`, `s3:ListBucket` | **No** `s3:PutObject`, `s3:DeleteObject`, `s3:BypassGovernanceRetention` | `arn:aws:s3:::<bucket>/<env>/*` |
| **Encryption Key Custodian** | Holds `staging_backup_key.age` + passphrase (separate from AWS IAM credentials) | **No** AWS S3 write/delete access | Off-machine (`NEXUS-Disaster-Recovery`) |

All uploads enforce `TLS`, `SSE-S3` (or `SSE-KMS`) on top of client-side `NXBKENC1` AES-256-GCM, `ChecksumSHA256`, and `ObjectLockMode` (`GOVERNANCE` in staging, `COMPLIANCE` in production).

---

## 6. Cost Assumptions

- **Current Staging Baseline:** Compressed `.dump.enc` is `~2.0 MB` (`2,035,089` bytes).
- **Year-1 Internal Estimate (`10 GB` total retained across 30 versions + weekly `~10 MB` restore drills):**
  - AWS S3 Standard: `10 GB * $0.023 = $0.23/mo` + egress `< $0.01/mo` + API requests `< $0.01/mo` (**total `< $0.30/mo`**).
- **Future Multi-Tenant SaaS Estimate (`100 GB` retained + `20 GB/mo` restore-drill egress):**
  - AWS S3 Standard: `100 GB * $0.023 = $2.30/mo` + `20 GB * $0.09 = $1.80/mo` (**total `~$4.10/mo`**).

---

## 7. Unresolved Decisions & Acceptance Criteria

### Unresolved Decisions Requiring Owner Approval
1. Approve **Option A (AWS S3 Object Lock)** and addition of `boto3` to `backend/requirements.txt`.
2. Confirm staging retention mode (`GOVERNANCE` for 14 days) vs production (`COMPLIANCE` for 30+ days).
3. Confirm whether `/app/data/tenants` encrypted archival is included in WP-3B implementation.

### Implementation Acceptance Criteria (For Future WP-3B)
- `backup_encrypted_pilot.py` uploads `.dump.enc` + `.manifest.json` (including `alembic_version` and `git_commit`) with `ChecksumSHA256` and `ObjectLockMode`.
- `nexus-backup-uploader` IAM policy fails closed on `DeleteObject` / `BypassGovernanceRetention` attempts.
- Clean-machine recovery drill downloads from S3 via `nexus-backup-reader`, unwraps `NEXUS_BACKUP_ENCRYPTION_KEY` from `staging_backup_key.age`, verifies `plaintext_sha256`, and restores into `nexus_disposable_restore_*`.
