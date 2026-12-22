# WP-30H — Frontend Test Runner Isolation Report

Date: 2026-12-22
Branch / Baseline: `main` at `b3629aa` + uncommitted WP-30A..G working tree
Status: **CLOSED — VERIFIED LOCALLY** (`WP30G-01` resolved; bare `npm test` exits `0` with `8/8` Vitest files, `54/54` tests)

## 1. Root Cause

Without a Vitest configuration file, `vitest run` discovered all `18` `*.test.ts`/`*.test.tsx` files under `frontend/src/`. Ten pre-existing files import `node:test` instead of `vitest`; while every assertion inside those files executed and passed (`✔`), Vitest exited `1` with `Error: No test suite found in file` because they do not register Vitest suites.

## 2. Classification of Frontend Test Files

**Intended Vitest suites (`8` files, `54` tests — discovered & run by `npm test`):**
1. `src/components/common/EvidencePanel.test.tsx` (`9`)
2. `src/components/intelligence/InvestigationPath.test.tsx` (`6`)
3. `src/pages/KnowledgePage.test.tsx` (`10`)
4. `src/utils/accountingReadiness.test.ts` (`6`)
5. `src/utils/financePermissions.test.ts` (`4`)
6. `src/utils/wp30c.test.ts` (`7`)
7. `src/utils/wp30d.test.ts` (`3`)
8. `src/utils/wp30f.test.ts` (`9`)

**Pre-existing `node:test` suites (`10` files — preserved untouched, isolated in `vitest.config.ts`):**
1. `src/components/finance/CommercialPurchasingWorkspace.test.ts`
2. `src/components/finance/GLFinancialStatementsWorkspace.test.ts`
3. `src/components/finance/InvoiceManagementWorkspace.test.ts`
4. `src/components/finance/MasterDataWorkspace.test.ts`
5. `src/components/finance/PaymentQueueAndAllocationPanel.test.ts`
6. `src/components/settings/TeamMembersPanel.test.ts`
7. `src/utils/activeBusiness.test.ts`
8. `src/utils/financialTruthfulness.test.ts`
9. `src/utils/tenantSelection.test.ts`
10. `src/utils/wp16FinanceOperations.test.ts`

## 3. Configuration Implemented

Created **`frontend/vitest.config.ts`** (keeping `frontend/vite.config.ts`, `frontend/package.json`, `frontend/package-lock.json`, and pinned `vitest@2.1.9` untouched):
- Extends `configDefaults.exclude` with the exact 10 `LEGACY_NODE_TEST_FILES` paths.
- Does **not** broadly exclude any directory — any future Vitest `*.test.ts` or `*.test.tsx` file anywhere under `frontend/src/` is automatically discovered by `npm test`.
- No existing test files were deleted, renamed, modified, skipped, or weakened.
- No separate `test:node` script was added because the existing `node:test` files rely on a TypeScript loader not declared as a project script.

## 4. Verification Results (Exact Commands & Exit Codes)

| Command | Result | Exit Code |
|---|---|---:|
| `npm ci --dry-run` (in `frontend/`) | `up to date in 10s` (`esbuild@0.21.5` install-script warning only) | `0` |
| `npm test` (bare `vitest run` in `frontend/`) | **PASS** — `Test Files 8 passed (8)`, `Tests 54 passed (54)` (`10.69s`) | `0` |
| `npm run type-check` (`tsc --noEmit`) | **PASS** | `0` |
| `npm run build` (`tsc && vite build`) | **PASS** — `2360` modules (`14.36s`) | `0` |
| `git diff --check` | **PASS** (CRLF/LF warnings only) | `0` |

## 5. Files Changed (WP-30H)

**New files (2):**
- `frontend/vitest.config.ts`
- `docs/operations/WP-30H_TEST_RUNNER_ISOLATION.md`

**Modified files (2):**
- `docs/operations/WP-30G_FINAL_REVIEW.md`
- `CHANGELOG.md`

*(Combined WP-30A..H proposed selective commit inventory is now **27** files: `9` modified tracked + `18` new WP-30A..H files. All unrelated pre-existing untracked files remain untouched and excluded.)*

## 6. Boundaries Confirmed

- Zero commits, pushes, deployments, migrations, database edits, financial postings, scheduler/LLM changes, or dependency/lockfile changes.
- `P3-02` authenticated desktop/mobile browser acceptance and `WP24-01..03` real pilot activation remain pending externally.
