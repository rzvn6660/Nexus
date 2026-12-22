import { configDefaults, defineConfig } from 'vitest/config';

/**
 * Narrow Vitest configuration isolating the 10 pre-existing Node.js `node:test`
 * suites so `npm test` executes only Vitest suites without broadly excluding
 * any test directory. Any new Vitest `*.test.ts` / `*.test.tsx` file placed
 * anywhere under `src/` is automatically discovered.
 */
const LEGACY_NODE_TEST_FILES = [
  'src/components/finance/CommercialPurchasingWorkspace.test.ts',
  'src/components/finance/GLFinancialStatementsWorkspace.test.ts',
  'src/components/finance/InvoiceManagementWorkspace.test.ts',
  'src/components/finance/MasterDataWorkspace.test.ts',
  'src/components/finance/PaymentQueueAndAllocationPanel.test.ts',
  'src/components/settings/TeamMembersPanel.test.ts',
  'src/utils/activeBusiness.test.ts',
  'src/utils/financialTruthfulness.test.ts',
  'src/utils/tenantSelection.test.ts',
  'src/utils/wp16FinanceOperations.test.ts',
];

export default defineConfig({
  test: {
    exclude: [...configDefaults.exclude, ...LEGACY_NODE_TEST_FILES],
  },
});
