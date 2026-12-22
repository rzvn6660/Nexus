import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Coins,
  FileSpreadsheet,
  Landmark,
  Link2,
  Plus,
  RefreshCw,
  Scale,
  Upload,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { validateBankReconAmount } from '../../utils/financeNavigation';
import { AuthService } from '../../services/auth';
import { type CoaLoadState, formatCoaStatusLabel } from '../../utils/financialTruthfulness';

export type R5AccountingTab = 'opening_balances' | 'bank_reconciliation' | 'tax_fx';

interface R5AccountingWorkspaceProps {
  businessId: string;
  activeTab: R5AccountingTab;
}

export const R5AccountingWorkspace: React.FC<R5AccountingWorkspaceProps> = ({
  businessId,
  activeTab,
}) => {
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<boolean>(false);

  // Shared COA
  const [coaAccounts, setCoaAccounts] = useState<Array<Record<string, any>>>([]);
  const [coaLoadState, setCoaLoadState] = useState<CoaLoadState>('loading');
  const [coaError, setCoaError] = useState<string | null>(null);

  // Opening Balances state
  const [legacyStatus, setLegacyStatus] = useState<Record<string, any> | null>(null);
  const [businessMeta, setBusinessMeta] = useState<{ name: string; currency: string; role: string } | null>(null);
  const [coaCutoverDate, setCoaCutoverDate] = useState<string>('2027-01-01');
  const [initCoaModalOpen, setInitCoaModalOpen] = useState<boolean>(false);
  const [initCoaBusy, setInitCoaBusy] = useState<boolean>(false);
  const [initCoaResult, setInitCoaResult] = useState<Record<string, any> | null>(null);
  const [obBatches, setObBatches] = useState<Array<Record<string, any>>>([]);
  const [obDate, setObDate] = useState<string>('2026-01-01');
  const [obCurrency, setObCurrency] = useState<string>('AED');
  const [obSourceRef, setObSourceRef] = useState<string>('');
  const [obDebitAcct, setObDebitAcct] = useState<string>('');
  const [obCreditAcct, setObCreditAcct] = useState<string>('');
  const [obAmount, setObAmount] = useState<string>('');
  const [obReconcileResult, setObReconcileResult] = useState<Record<string, any> | null>(null);

  // Bank Reconciliation state
  const [bankAccounts, setBankAccounts] = useState<Array<Record<string, any>>>([]);
  const [selectedBankId, setSelectedBankId] = useState<string>('');
  const [bankGlAcctId, setBankGlAcctId] = useState<string>('');
  const [bankName, setBankName] = useState<string>('');
  const [bankAcctName, setBankAcctName] = useState<string>('');
  const [bankCurr, setBankCurr] = useState<string>('AED');
  const [csvFileName, setCsvFileName] = useState<string>('statement.csv');
  const [csvContent, setCsvContent] = useState<string>(
    'transaction_date,description,amount,reference,currency\n'
  );
  const [bankImports, setBankImports] = useState<Array<Record<string, any>>>([]);
  const [bankTxns, setBankTxns] = useState<Array<Record<string, any>>>([]);
  const [bankSummary, setBankSummary] = useState<Record<string, any> | null>(null);
  const [bankSuggestions, setBankSuggestions] = useState<Array<Record<string, any>>>([]);

  // Tax & FX state
  const [taxPolicies, setTaxPolicies] = useState<Array<Record<string, any>>>([]);
  const [taxCode, setTaxCode] = useState<string>('AE-VAT-5');
  const [taxJurisdiction, setTaxJurisdiction] = useState<string>('AE');
  const [taxType, setTaxType] = useState<string>('VAT');
  const [taxName, setTaxName] = useState<string>('UAE Standard VAT 5%');
  const [taxRate, setTaxRate] = useState<string>('0.05');
  const [taxFrom, setTaxFrom] = useState<string>('2026-01-01');
  const [taxInclusive, setTaxInclusive] = useState<boolean>(false);
  const [taxExempt, setTaxExempt] = useState<boolean>(false);
  const [taxCalcAmt, setTaxCalcAmt] = useState<string>('1000.00');
  const [taxCalcResult, setTaxCalcResult] = useState<Record<string, any> | null>(null);

  const [fxRates, setFxRates] = useState<Array<Record<string, any>>>([]);
  const [fxFromCurr, setFxFromCurr] = useState<string>('USD');
  const [fxToCurr, setFxToCurr] = useState<string>('AED');
  const [fxRateVal, setFxRateVal] = useState<string>('3.6725');
  const [fxEffDate, setFxEffDate] = useState<string>('2026-12-01');
  const [fxSource, setFxSource] = useState<string>('Central Bank Official Fixing');
  const [fxRevals, setFxRevals] = useState<Array<Record<string, any>>>([]);
  const [revalPeriodId, setRevalPeriodId] = useState<string>('');
  const [revalDate, setRevalDate] = useState<string>('2026-12-31');

  // OD-001 Signed Tax Keys & Signed JSON Import (public keys only; activation stays disabled)
  const [taxKeys, setTaxKeys] = useState<Array<Record<string, any>>>([]);
  const [newKeyId, setNewKeyId] = useState<string>('');
  const [newPubKeyPem, setNewPubKeyPem] = useState<string>('');
  const [signedPkgJson, setSignedPkgJson] = useState<string>('');
  const [signedPkgSig, setSignedPkgSig] = useState<string>('');
  const [signedPkgKeyId, setSignedPkgKeyId] = useState<string>('');
  const [bankSessions, setBankSessions] = useState<Array<Record<string, any>>>([]);
  const [bankAudits, setBankAudits] = useState<Array<Record<string, any>>>([]);
  const [sessStart, setSessStart] = useState<string>(new Date().toISOString().slice(0, 8) + '01');
  const [sessEnd, setSessEnd] = useState<string>(new Date().toISOString().slice(0, 10));
  const [sessOpenBal, setSessOpenBal] = useState<string>('');
  const [sessCloseBal, setSessCloseBal] = useState<string>('');
  const [sessNotes, setSessNotes] = useState<string>('');

  const refreshBankDetails = useCallback(
    async (bankId: string) => {
      if (!businessId || !bankId) return;
      const [imps, txns, sum, suggs, sessions, audits] = await Promise.all([
        FinanceIntelligenceService.listBankStatementImports(businessId, bankId),
        FinanceIntelligenceService.listBankTransactions(businessId, bankId),
        FinanceIntelligenceService.getBankSummary(businessId, bankId),
        FinanceIntelligenceService.getBankSuggestions(businessId, bankId),
        FinanceIntelligenceService.listBankReconciliationSessions(businessId, bankId),
        FinanceIntelligenceService.listBankAuditEvents(businessId, bankId),
      ]);
      setBankImports(imps);
      setBankTxns(txns);
      setBankSummary(sum);
      setBankSuggestions(suggs);
      setBankSessions(sessions);
      setBankAudits(audits);
    },
    [businessId]
  );

  const loadTab = useCallback(async () => {
    if (!businessId) return;
    setError(null);
    setCoaError(null);
    setCoaLoadState('loading');
    setBusy(true);
    try {
      const coa = await FinanceIntelligenceService.listChartOfAccounts(businessId);
      setCoaAccounts(coa);
      setCoaLoadState(coa.length === 0 ? 'loaded_empty' : 'loaded');
      if (!obDebitAcct && coa.length > 0) {
        const cash = coa.find((a) => a.account_code === '1020') || coa[0];
        const eq = coa.find((a) => a.account_code === '3200') || coa[coa.length - 1];
        setObDebitAcct(cash.id);
        setObCreditAcct(eq.id);
        setBankGlAcctId(cash.id);
      }

      if (activeTab === 'opening_balances') {
        const [batches, cutover, me] = await Promise.all([
          FinanceIntelligenceService.listOpeningBalanceBatches(businessId),
          FinanceIntelligenceService.getLegacyCutoverStatus(businessId).catch(() => null),
          AuthService.getMe().catch(() => null),
        ]);
        setObBatches(batches);
        setLegacyStatus(cutover);
        if (me?.tenants) {
          const matchedTenant = me.tenants.find((t) =>
            t.businesses.some((b) => b.id === businessId)
          );
          const matchedBiz = matchedTenant?.businesses.find((b) => b.id === businessId);
          if (matchedTenant && matchedBiz) {
            setBusinessMeta({
              name: matchedBiz.name,
              currency: (matchedBiz.currency || 'AED').toUpperCase(),
              role: matchedTenant.role,
            });
          } else {
            setBusinessMeta(null);
          }
        }
      } else if (activeTab === 'bank_reconciliation') {
        const accts = await FinanceIntelligenceService.listBankAccounts(businessId);
        setBankAccounts(accts);
        const targetId = selectedBankId && accts.some((a) => a.id === selectedBankId)
          ? selectedBankId
          : accts[0]?.id || '';
        setSelectedBankId(targetId);
        if (targetId) {
          await refreshBankDetails(targetId);
        }
      } else if (activeTab === 'tax_fx') {
        const [policies, rates, revals, keys] = await Promise.all([
          FinanceIntelligenceService.listTaxPolicies(businessId),
          FinanceIntelligenceService.listFxRates(businessId),
          FinanceIntelligenceService.listFxRevaluations(businessId),
          FinanceIntelligenceService.listTaxKeys(businessId),
        ]);
        setTaxPolicies(policies);
        setFxRates(rates);
        setFxRevals(revals);
        setTaxKeys(keys);
      }
    } catch (err: any) {
      const msg = err?.data?.detail || err?.message || 'Failed to load accounting workspace data.';
      setCoaLoadState('error');
      setCoaError(msg);
      setError(msg);
    } finally {
      setBusy(false);
    }
  }, [activeTab, businessId, obDebitAcct, refreshBankDetails, selectedBankId]);

  useEffect(() => {
    loadTab();
  }, [loadTab]);

  const isOwner = businessMeta?.role === 'owner';

  const handleConfirmInitializeCoa = async () => {
    if (initCoaBusy || !isOwner || !businessId || !coaCutoverDate) return;
    setInitCoaBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await FinanceIntelligenceService.initializeLegacyCoa(businessId, {
        cutover_date: coaCutoverDate,
      });
      setInitCoaResult(res);
      setInitCoaModalOpen(false);
      setNotice(
        `Chart of Accounts initialized (${res.coa_accounts_count ?? 0} accounts) for period ${res.period_code ?? coaCutoverDate}.`
      );
      await loadTab();
    } catch (err: any) {
      setInitCoaModalOpen(false);
      setError(
        err?.data?.detail ||
          err?.message ||
          'Failed to initialize Chart of Accounts.'
      );
    } finally {
      setInitCoaBusy(false);
    }
  };

  const handleCreateObBatch = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await FinanceIntelligenceService.createOpeningBalanceBatch(businessId, {
        opening_date: obDate,
        currency: obCurrency,
        source_reference: obSourceRef || undefined,
        lines: [
          { account_id: obDebitAcct, debit_amount: obAmount, credit_amount: '0.0000' },
          { account_id: obCreditAcct, debit_amount: '0.0000', credit_amount: obAmount },
        ],
      });
      setNotice('Opening balance batch created in DRAFT.');
      await loadTab();
    } catch (err: any) {
      setError(err?.message || 'Could not create opening balance batch.');
    }
  };

  const handleCreateBankAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await FinanceIntelligenceService.createBankAccount(businessId, {
        gl_account_id: bankGlAcctId,
        account_name: bankAcctName,
        bank_name: bankName,
        currency: bankCurr,
      });
      setSelectedBankId(created.id);
      setBankAcctName('');
      setBankName('');
      setNotice(`Bank account '${created.account_name}' created.`);
      await loadTab();
    } catch (err: any) {
      setError(err?.message || 'Could not create bank account.');
    }
  };

  const handleImportCsv = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBankId) return;
    setError(null);
    setNotice(null);
    try {
      const res = await FinanceIntelligenceService.importBankStatementCsv(businessId, selectedBankId, {
        file_name: csvFileName,
        csv_content: csvContent,
      });
      setNotice(
        `Imported ${res.imported_count} transaction(s), skipped ${res.duplicate_skipped_count} duplicate(s).`
      );
      await refreshBankDetails(selectedBankId);
    } catch (err: any) {
      setError(err?.message || 'CSV import failed.');
    }
  };

  if (!businessId) {
    return (
      <div className="p-6 rounded-xl bg-surface border border-surface-elevated text-xs text-slate-400">
        No active business selected.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {(error || notice) && (
        <div
          className={`p-3 rounded-xl border text-xs flex items-center justify-between ${
            error
              ? 'bg-rose-500/10 border-rose-500/30 text-rose-300'
              : 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
          }`}
        >
          <span className="flex items-center gap-2">
            {error ? <AlertTriangle className="w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
            {error || notice}
          </span>
          <button
            type="button"
            onClick={() => {
              setError(null);
              setNotice(null);
            }}
            className="text-slate-400 hover:text-white font-mono"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* ================================================================== */}
      {/* OPENING BALANCES */}
      {/* ================================================================== */}
      {activeTab === 'opening_balances' && (
        <div className="space-y-6">
          {legacyStatus && (
            <div className="p-4 rounded-xl bg-surface border border-amber-500/30 text-xs space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-amber-300 flex items-center gap-1.5">
                  <AlertTriangle className="w-4 h-4" />
                  Legacy GL Cutover Status: {legacyStatus.cutover_status}
                </span>
                <span className="font-mono text-slate-300">
                  Reconciliation: {legacyStatus.reconciliation_status} | Quality Gate: {legacyStatus.quality_gate_status}
                </span>
              </div>
              {Array.isArray(legacyStatus.required_actions) && legacyStatus.required_actions.length > 0 && (
                <ul className="list-disc list-inside text-slate-300 space-y-0.5">
                  {legacyStatus.required_actions.map((act: string, idx: number) => (
                    <li key={idx}>{act}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Chart of Accounts Initialization */}
          <div
            data-testid="init-coa-panel"
            className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                  <Landmark className="w-4 h-4 text-cyan-400" />
                  Initialize Chart of Accounts
                </h3>
                <p className="text-xs text-slate-400 mt-1">
                  Business: <span className="text-slate-200 font-medium">{businessMeta?.name || businessId}</span>
                  {' · '}Currency: <span className="font-mono text-cyan-300">{businessMeta?.currency || 'AED'}</span>
                  {' · '}
                  <span data-testid="coa-status-label" className="font-mono text-slate-200">
                    {formatCoaStatusLabel(coaLoadState, coaAccounts.length, coaError)}
                  </span>
                </p>
              </div>
              <div className="flex items-end gap-3 text-xs">
                <div>
                  <label htmlFor="coa-cutover-date" className="block text-slate-400 mb-1">
                    Cutover Date
                  </label>
                  <input
                    id="coa-cutover-date"
                    data-testid="coa-cutover-date-input"
                    type="date"
                    value={coaCutoverDate}
                    onChange={(e) => setCoaCutoverDate(e.target.value)}
                    disabled={!isOwner || initCoaBusy}
                    className="bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100 font-mono"
                  />
                </div>
                <button
                  type="button"
                  data-testid="init-coa-btn"
                  disabled={!isOwner || initCoaBusy || !coaCutoverDate}
                  onClick={() => setInitCoaModalOpen(true)}
                  className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold flex items-center gap-2"
                >
                  <Landmark className="w-3.5 h-3.5" />
                  {initCoaBusy ? 'Initializing...' : 'Initialize Chart of Accounts'}
                </button>
              </div>
            </div>
            {!isOwner && (
              <p className="text-xs text-amber-300">
                Owner role required to initialize the Chart of Accounts.
              </p>
            )}
            {initCoaResult && (
              <div
                data-testid="init-coa-result"
                className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 font-mono"
              >
                Initialized {initCoaResult.coa_accounts_count} account(s) | Period: {initCoaResult.period_code} | Currency: {businessMeta?.currency || 'AED'}
              </div>
            )}
          </div>

          {initCoaModalOpen && (
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="init-coa-dialog-title"
              data-testid="init-coa-confirm-dialog"
              className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
            >
              <div className="w-full max-w-md rounded-2xl bg-surface border border-surface-elevated p-6 space-y-4 shadow-2xl">
                <h4 id="init-coa-dialog-title" className="text-base font-semibold text-white">
                  Confirm Chart of Accounts Initialization
                </h4>
                <div className="text-xs text-slate-300 space-y-1.5 bg-void/70 p-3 rounded-lg border border-surface-elevated">
                  <div>
                    <span className="text-slate-400">Business:</span>{' '}
                    <span className="text-white font-medium">{businessMeta?.name || businessId}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Currency:</span>{' '}
                    <span className="font-mono text-cyan-300">{businessMeta?.currency || 'AED'}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Cutover Date:</span>{' '}
                    <span className="font-mono text-white">{coaCutoverDate}</span>
                  </div>
                </div>
                <p className="text-xs text-slate-400">
                  This will seed the default Chart of Accounts and open the cutover accounting period. No opening balance batches or journal entries will be created.
                </p>
                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    data-testid="init-coa-cancel-btn"
                    disabled={initCoaBusy}
                    onClick={() => setInitCoaModalOpen(false)}
                    className="px-3.5 py-1.5 rounded-lg border border-surface-elevated text-xs text-slate-300 hover:text-white"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    data-testid="init-coa-confirm-btn"
                    disabled={initCoaBusy}
                    onClick={handleConfirmInitializeCoa}
                    className="px-4 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-xs text-white font-semibold"
                  >
                    {initCoaBusy ? 'Initializing...' : 'Confirm & Initialize'}
                  </button>
                </div>
              </div>
            </div>
          )}

          <form
            onSubmit={handleCreateObBatch}
            className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <Scale className="w-4 h-4 text-cyan-400" />
                Create Opening Balance Batch (Draft → Submit → Independent Approve & Post)
              </h3>
              <button
                type="button"
                onClick={loadTab}
                disabled={busy}
                className="text-xs text-cyan-400 hover:text-cyan-300 flex items-center gap-1"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Opening Date</label>
                <input
                  type="date"
                  value={obDate}
                  onChange={(e) => setObDate(e.target.value)}
                  required
                  className="w-full bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100 font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Currency</label>
                <input
                  type="text"
                  maxLength={3}
                  value={obCurrency}
                  onChange={(e) => setObCurrency(e.target.value.toUpperCase())}
                  required
                  className="w-full bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100 font-mono"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-slate-400 mb-1">Source / Evidence Reference</label>
                <input
                  type="text"
                  placeholder="e.g. Prior CPA Signed Trial Balance #TB-2025"
                  value={obSourceRef}
                  onChange={(e) => setObSourceRef(e.target.value)}
                  className="w-full bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Debit Account</label>
                <select
                  value={obDebitAcct}
                  onChange={(e) => setObDebitAcct(e.target.value)}
                  className="w-full bg-void border border-surface-elevated rounded-lg px-2 py-1.5 text-slate-100"
                >
                  {coaAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.account_code} — {a.account_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Credit Account</label>
                <select
                  value={obCreditAcct}
                  onChange={(e) => setObCreditAcct(e.target.value)}
                  className="w-full bg-void border border-surface-elevated rounded-lg px-2 py-1.5 text-slate-100"
                >
                  {coaAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.account_code} — {a.account_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Balanced Amount</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  value={obAmount}
                  onChange={(e) => setObAmount(e.target.value)}
                  placeholder="10000.00"
                  className="w-full bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100 font-mono"
                />
              </div>
              <div className="flex items-end">
                <button
                  type="submit"
                  className="w-full flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-medium"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Create Draft Batch
                </button>
              </div>
            </div>
          </form>

          <div className="p-5 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
              Opening Balance Batches
            </h4>
            {obBatches.length === 0 ? (
              <div className="text-xs text-slate-400 py-4">No opening balance batches recorded yet.</div>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2">Date</th>
                    <th className="py-2">Status</th>
                    <th className="py-2 text-right">Debits</th>
                    <th className="py-2 text-right">Credits</th>
                    <th className="py-2">Creator</th>
                    <th className="py-2">Source</th>
                    <th className="py-2 text-right">Workflow Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-200 font-mono">
                  {obBatches.map((b) => (
                    <tr key={b.id}>
                      <td className="py-2">{b.opening_date}</td>
                      <td className="py-2">{b.status}</td>
                      <td className="py-2 text-right">{b.currency} {b.total_debits}</td>
                      <td className="py-2 text-right">{b.currency} {b.total_credits}</td>
                      <td className="py-2 text-slate-400">{b.created_by || 'Unknown (Historical)'}</td>
                      <td className="py-2 font-sans text-slate-400">{b.source_reference || '—'}</td>
                      <td className="py-2 text-right space-x-2">
                        {b.status === 'DRAFT' && (
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await FinanceIntelligenceService.submitOpeningBalanceBatch(businessId, b.id);
                                setNotice('Batch submitted for approval.');
                                await loadTab();
                              } catch (err: any) {
                                setError(err?.message || 'Submit failed.');
                              }
                            }}
                            className="px-2 py-1 rounded bg-indigo-600 text-white text-[11px]"
                          >
                            Submit
                          </button>
                        )}
                        {b.status === 'SUBMITTED' && (
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await FinanceIntelligenceService.approvePostOpeningBalanceBatch(businessId, b.id);
                                setNotice('Batch approved & posted to General Ledger.');
                                await loadTab();
                              } catch (err: any) {
                                setError(err?.message || 'Approve & Post failed.');
                              }
                            }}
                            className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]"
                          >
                            Approve & Post
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              const rec = await FinanceIntelligenceService.reconcileOpeningBalanceBatch(
                                businessId,
                                b.id
                              );
                              setObReconcileResult(rec);
                            } catch (err: any) {
                              setError(err?.message || 'Reconcile check failed.');
                            }
                          }}
                          className="px-2 py-1 rounded bg-surface-elevated text-cyan-300 text-[11px]"
                        >
                          Reconcile TB
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {obReconcileResult && (
              <div className="mt-4 p-3 rounded-lg bg-void/60 border border-surface-elevated text-xs font-mono text-slate-300">
                Trial Balance Reconciliation ({obReconcileResult.opening_date}):{' '}
                <strong className={obReconcileResult.is_reconciled ? 'text-emerald-400' : 'text-amber-400'}>
                  {obReconcileResult.is_reconciled ? 'RECONCILED' : `UNRECONCILED (${obReconcileResult.status})`}
                </strong>{' '}
                | Journal: {obReconcileResult.journal_entry_id || 'Unposted'}
              </div>
            )}
          </div>

        </div>
      )}

      {/* ================================================================== */}
      {/* BANK ACCOUNTS, STATEMENT IMPORTS & RECONCILIATION */}
      {/* ================================================================== */}
      {activeTab === 'bank_reconciliation' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <form
              onSubmit={handleCreateBankAccount}
              className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3"
            >
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <Landmark className="w-4 h-4 text-cyan-400" />
                Register Bank Account
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <input
                  type="text"
                  required
                  placeholder="Account Label (e.g. Emirates NBD Ops)"
                  value={bankAcctName}
                  onChange={(e) => setBankAcctName(e.target.value)}
                  className="bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100"
                />
                <input
                  type="text"
                  required
                  placeholder="Bank Name"
                  value={bankName}
                  onChange={(e) => setBankName(e.target.value)}
                  className="bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100"
                />
                <select
                  value={bankGlAcctId}
                  onChange={(e) => setBankGlAcctId(e.target.value)}
                  className="bg-void border border-surface-elevated rounded-lg px-2 py-1.5 text-slate-100"
                >
                  {coaAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.account_code} — {a.account_name}
                    </option>
                  ))}
                </select>
                <div className="flex gap-2">
                  <input
                    type="text"
                    maxLength={3}
                    value={bankCurr}
                    onChange={(e) => setBankCurr(e.target.value.toUpperCase())}
                    className="w-20 bg-void border border-surface-elevated rounded-lg px-2.5 py-1.5 text-slate-100 font-mono"
                  />
                  <button
                    type="submit"
                    className="flex-1 px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-medium"
                  >
                    Add Bank Account
                  </button>
                </div>
              </div>
            </form>

            <form
              onSubmit={handleImportCsv}
              className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3"
            >
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                  <Upload className="w-4 h-4 text-emerald-400" />
                  Import Local Bank Statement CSV
                </h3>
                <select
                  value={selectedBankId}
                  onChange={(e) => {
                    setSelectedBankId(e.target.value);
                    refreshBankDetails(e.target.value);
                  }}
                  className="bg-void border border-surface-elevated rounded-lg px-2 py-1 text-xs text-slate-100"
                >
                  <option value="">Select Bank Account...</option>
                  {bankAccounts.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.account_name} ({b.currency})
                    </option>
                  ))}
                </select>
              </div>
              <input
                type="text"
                value={csvFileName}
                onChange={(e) => setCsvFileName(e.target.value)}
                placeholder="statement.csv"
                className="w-full bg-void border border-surface-elevated rounded-lg px-2.5 py-1 text-xs text-slate-100 font-mono"
              />
              <textarea
                rows={3}
                value={csvContent}
                onChange={(e) => setCsvContent(e.target.value)}
                className="w-full bg-void border border-surface-elevated rounded-lg p-2 text-[11px] font-mono text-slate-200"
              />
              <button
                type="submit"
                disabled={!selectedBankId}
                className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white text-xs font-medium"
              >
                Import & Deduplicate CSV
              </button>
            </form>
          </div>

          {bankSummary && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
              <div className="p-3 rounded-xl bg-surface border border-surface-elevated">
                <span className="text-slate-400 block">MATCHED</span>
                <span className="text-lg font-bold text-emerald-400">{bankSummary.matched_count}</span>
              </div>
              <div className="p-3 rounded-xl bg-surface border border-surface-elevated">
                <span className="text-slate-400 block">UNMATCHED</span>
                <span className="text-lg font-bold text-amber-400">{bankSummary.unmatched_count}</span>
              </div>
              <div className="p-3 rounded-xl bg-surface border border-surface-elevated">
                <span className="text-slate-400 block">ADJUSTMENTS PENDING</span>
                <span className="text-lg font-bold text-cyan-400">{bankSummary.adjustment_drafted_count}</span>
              </div>
              <div className="p-3 rounded-xl bg-surface border border-surface-elevated">
                <span className="text-slate-400 block">IMPORTS LOGGED</span>
                <span className="text-lg font-bold text-slate-200">{bankImports.length}</span>
              </div>
            </div>
          )}

          {bankSuggestions.length > 0 && (
            <div className="p-5 rounded-xl bg-surface border border-cyan-500/30 space-y-3">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-cyan-300 flex items-center gap-2">
                <Link2 className="w-4 h-4" />
                Evidence-Backed Match Suggestions (Human Confirmation Required — Never Auto-Posted)
              </h4>
              {bankSuggestions.map((s) => (
                <div
                  key={s.bank_transaction_id}
                  className="p-3 rounded-lg bg-void/60 border border-surface-elevated text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                >
                  <div>
                    <span className="font-mono text-slate-200">
                      {s.transaction_date} | {s.amount}
                    </span>{' '}
                    — <span className="text-slate-400">{s.description}</span>
                    {s.candidates[0] && (
                      <p className="text-[11px] text-cyan-300 mt-0.5">
                        Suggested: {s.candidates[0].entry_number} ({s.candidates[0].accounting_date}) •{' '}
                        {s.candidates[0].reasons.join(' · ')}
                      </p>
                    )}
                  </div>
                  {s.candidates[0] && (
                    <button
                      type="button"
                      onClick={async () => {
                        try {
                          await FinanceIntelligenceService.matchBankTransaction(
                            businessId,
                            s.bank_transaction_id,
                            {
                              journal_entry_id: s.candidates[0].journal_entry_id,
                              journal_line_id: s.candidates[0].journal_line_id,
                            }
                          );
                          setNotice('Match confirmed.');
                          await refreshBankDetails(selectedBankId);
                        } catch (err: any) {
                          setError(err?.message || 'Match failed.');
                        }
                      }}
                      className="px-3 py-1 rounded bg-emerald-600 text-white text-[11px] font-medium whitespace-nowrap"
                    >
                      Confirm Match
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="p-5 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
              Imported Statement Transactions
            </h4>
            {bankTxns.length === 0 ? (
              <div className="text-xs text-slate-400 py-4">
                No statement transactions imported for the selected bank account yet.
              </div>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2">Date</th>
                    <th className="py-2">Description</th>
                    <th className="py-2 text-right">Amount</th>
                    <th className="py-2">Status</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-200 font-mono">
                  {bankTxns.map((t) => (
                    <tr key={t.id}>
                      <td className="py-2">{t.transaction_date}</td>
                      <td className="py-2 font-sans">{t.description}</td>
                      <td className="py-2 text-right">{t.currency} {t.amount}</td>
                      <td className="py-2">{t.reconciliation_status}</td>
                      <td className="py-2 text-right space-x-2">
                        {t.reconciliation_status === 'MATCHED' && (
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await FinanceIntelligenceService.unmatchBankTransaction(
                                  businessId,
                                  t.id,
                                  'Operator unmatch'
                                );
                                await refreshBankDetails(selectedBankId);
                              } catch (err: any) {
                                setError(err?.message || 'Unmatch failed.');
                              }
                            }}
                            className="px-2 py-1 rounded bg-amber-600/80 text-white text-[11px]"
                          >
                            Unmatch
                          </button>
                        )}
                        {t.reconciliation_status === 'UNMATCHED' && (
                          <>
                            <button
                              type="button"
                              onClick={async () => {
                                try {
                                  const adjType = Number(t.amount) < 0 ? 'BANK_CHARGE' : 'BANK_INTEREST';
                                  await FinanceIntelligenceService.draftBankAdjustment(businessId, t.id, {
                                    adjustment_type: adjType,
                                  });
                                  setNotice(`Drafted ${adjType} awaiting independent approval.`);
                                  await refreshBankDetails(selectedBankId);
                                } catch (err: any) {
                                  setError(err?.message || 'Adjustment draft failed.');
                                }
                              }}
                              className="px-2 py-1 rounded bg-indigo-600 text-white text-[11px]"
                            >
                              Draft Adjustment
                            </button>
                            <button
                              type="button"
                              onClick={async () => {
                                try {
                                  await FinanceIntelligenceService.excludeBankTransaction(
                                    businessId,
                                    t.id,
                                    'Excluded non-GL item'
                                  );
                                  setNotice('Transaction excluded.');
                                  await refreshBankDetails(selectedBankId);
                                } catch (err: any) {
                                  setError(err?.message || 'Exclude failed.');
                                }
                              }}
                              className="px-2 py-1 rounded bg-slate-700 text-slate-200 text-[11px]"
                            >
                              Exclude
                            </button>
                          </>
                        )}
                        {t.reconciliation_status === 'ADJUSTMENT_DRAFTED' && (
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await FinanceIntelligenceService.approveBankAdjustment(businessId, t.id);
                                setNotice('Adjustment approved & posted.');
                                await refreshBankDetails(selectedBankId);
                              } catch (err: any) {
                                setError(err?.message || 'Approval failed.');
                              }
                            }}
                            className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]"
                          >
                            Approve Adjustment
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* Reconciliation Close & Maker/Checker Approval */}
          {selectedBankId && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-4">
                <h3 className="text-sm font-semibold text-slate-100">
                  Reconciliation Close Sessions (Maker / Checker)
                </h3>
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    setError(null);
                    setNotice(null);
                    const openingCheck = validateBankReconAmount(
                      sessOpenBal,
                      'Opening balance'
                    );
                    if (!openingCheck.valid || openingCheck.value === undefined) {
                      setError(openingCheck.error || 'Explicit opening balance is required.');
                      return;
                    }
                    const closingCheck = validateBankReconAmount(
                      sessCloseBal,
                      'Statement closing balance'
                    );
                    if (!closingCheck.valid || closingCheck.value === undefined) {
                      setError(
                        closingCheck.error || 'Explicit statement closing balance is required.'
                      );
                      return;
                    }
                    try {
                      await FinanceIntelligenceService.createBankReconciliationSession(
                        businessId,
                        selectedBankId,
                        {
                          statement_start_date: sessStart,
                          statement_end_date: sessEnd,
                          opening_balance: openingCheck.value,
                          closing_balance: closingCheck.value,
                          notes: sessNotes || undefined,
                        }
                      );
                      setNotice('Reconciliation close session created.');
                      setSessNotes('');
                      await refreshBankDetails(selectedBankId);
                    } catch (err: any) {
                      setError(err?.message || 'Failed to create reconciliation session.');
                    }
                  }}
                  className="grid grid-cols-2 gap-2 text-xs"
                >
                  <input
                    type="date"
                    value={sessStart}
                    onChange={(e) => setSessStart(e.target.value)}
                    className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-white"
                  />
                  <input
                    type="date"
                    value={sessEnd}
                    onChange={(e) => setSessEnd(e.target.value)}
                    className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-white"
                  />
                  <input
                    type="number"
                    step="0.01"
                    value={sessOpenBal}
                    onChange={(e) => setSessOpenBal(e.target.value)}
                    placeholder="Opening Balance"
                    className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-white"
                  />
                  <input
                    type="number"
                    step="0.01"
                    value={sessCloseBal}
                    onChange={(e) => setSessCloseBal(e.target.value)}
                    placeholder="Statement Closing Balance"
                    className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-white"
                  />
                  <input
                    type="text"
                    value={sessNotes}
                    onChange={(e) => setSessNotes(e.target.value)}
                    placeholder="Notes"
                    className="col-span-2 px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-white"
                  />
                  <button
                    type="submit"
                    className="col-span-2 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-medium"
                  >
                    Create Close Session
                  </button>
                </form>

                <div className="space-y-2 max-h-56 overflow-y-auto">
                  {bankSessions.map((s) => (
                    <div
                      key={s.id}
                      className="p-3 rounded-lg bg-slate-950/70 border border-slate-800 text-xs space-y-1.5"
                    >
                      <div className="flex justify-between font-medium text-white">
                        <span>
                          {s.statement_start_date} → {s.statement_end_date}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px]">{s.status}</span>
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Stmt Close: {s.closing_balance} | GL Book: {s.gl_book_balance} | Diff:{' '}
                        {s.unreconciled_difference} | Unmatched: {s.unmatched_count}
                      </div>
                      <div className="flex gap-2">
                        {s.status === 'DRAFT' && (
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await FinanceIntelligenceService.submitBankReconciliationSession(
                                  businessId,
                                  s.id
                                );
                                setNotice('Session submitted for approval.');
                                await refreshBankDetails(selectedBankId);
                              } catch (err: any) {
                                setError(err?.message || 'Submit failed.');
                              }
                            }}
                            className="px-2 py-1 rounded bg-indigo-600 text-white text-[11px]"
                          >
                            Submit
                          </button>
                        )}
                        {(s.status === 'DRAFT' || s.status === 'SUBMITTED') && (
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await FinanceIntelligenceService.approveBankReconciliationSession(
                                  businessId,
                                  s.id
                                );
                                setNotice('Reconciliation close approved.');
                                await refreshBankDetails(selectedBankId);
                              } catch (err: any) {
                                setError(err?.message || 'Approve failed.');
                              }
                            }}
                            className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]"
                          >
                            Approve Close
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3">
                <h3 className="text-sm font-semibold text-slate-100">
                  Bank Reconciliation Audit History
                </h3>
                <div className="space-y-2 max-h-72 overflow-y-auto">
                  {bankAudits.length === 0 ? (
                    <div className="text-xs text-slate-400">No reconciliation audit events yet.</div>
                  ) : (
                    bankAudits.map((a) => (
                      <div
                        key={a.id}
                        className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px]"
                      >
                        <div className="flex justify-between text-cyan-300 font-medium">
                          <span>{a.action}</span>
                          <span>{a.actor_role}</span>
                        </div>
                        <div className="text-slate-400">{a.reason || 'Recorded'}</div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ================================================================== */}
      {/* TAX POLICIES & EXPLICIT FX RATES / REVALUATION */}
      {/* ================================================================== */}
      {activeTab === 'tax_fx' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Tax Policy Management */}
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-4">
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <FileSpreadsheet className="w-4 h-4 text-cyan-400" />
                Versioned Tax Policies & Calculator (No Hardcoded Universal Rates)
              </h3>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  setError(null);
                  try {
                    await FinanceIntelligenceService.createTaxPolicy(businessId, {
                      policy_code: taxCode,
                      jurisdiction: taxJurisdiction,
                      tax_type: taxType,
                      name: taxName,
                      rate: taxExempt ? '0' : taxRate,
                      effective_from: taxFrom,
                      is_inclusive: taxInclusive,
                      is_exempt: taxExempt,
                    });
                    setNotice(`Tax policy ${taxCode} created.`);
                    await loadTab();
                  } catch (err: any) {
                    setError(err?.message || 'Tax policy creation failed.');
                  }
                }}
                className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs"
              >
                <input value={taxCode} onChange={(e) => setTaxCode(e.target.value)} placeholder="Code" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input value={taxJurisdiction} onChange={(e) => setTaxJurisdiction(e.target.value)} placeholder="Jurisdiction (AE)" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input value={taxType} onChange={(e) => setTaxType(e.target.value)} placeholder="VAT / EXEMPT" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input value={taxName} onChange={(e) => setTaxName(e.target.value)} placeholder="Name" className="col-span-2 bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100" />
                <input value={taxRate} onChange={(e) => setTaxRate(e.target.value)} placeholder="0.05" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input type="date" value={taxFrom} onChange={(e) => setTaxFrom(e.target.value)} className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <label className="flex items-center gap-1.5 text-slate-300">
                  <input type="checkbox" checked={taxInclusive} onChange={(e) => setTaxInclusive(e.target.checked)} />
                  Inclusive
                </label>
                <label className="flex items-center gap-1.5 text-slate-300">
                  <input type="checkbox" checked={taxExempt} onChange={(e) => setTaxExempt(e.target.checked)} />
                  Exempt
                </label>
                <button type="submit" className="col-span-2 sm:col-span-3 px-3 py-1.5 rounded-lg bg-cyan-600 text-white font-medium">
                  Save Versioned Tax Policy
                </button>
              </form>

              <div className="flex items-center gap-2 pt-2 border-t border-surface-elevated text-xs">
                <input
                  value={taxCalcAmt}
                  onChange={(e) => setTaxCalcAmt(e.target.value)}
                  className="w-28 bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono"
                />
                <button
                  type="button"
                  onClick={async () => {
                    const res = await FinanceIntelligenceService.calculateTaxPreview(businessId, {
                      amount: taxCalcAmt,
                      jurisdiction: taxJurisdiction,
                      tax_type: taxType,
                      as_of_date: taxFrom,
                    });
                    setTaxCalcResult(res);
                  }}
                  className="px-2.5 py-1 rounded bg-surface-elevated text-cyan-300"
                >
                  Calculate Preview
                </button>
                {taxCalcResult && (
                  <span className="font-mono text-slate-300">
                    {taxCalcResult.status === 'CALCULATED'
                      ? `Tax=${taxCalcResult.tax_amount} Total=${taxCalcResult.total_amount} (${taxCalcResult.policy_code})`
                      : `UNAVAILABLE: ${taxCalcResult.warning}`}
                  </span>
                )}
              </div>

              <div className="text-xs space-y-1 max-h-40 overflow-y-auto">
                {taxPolicies.map((p) => (
                  <div key={p.id} className="flex justify-between py-1 border-b border-surface-elevated/40 font-mono">
                    <span>{p.policy_code} v{p.version} ({p.jurisdiction}/{p.tax_type})</span>
                    <span className="text-cyan-300">{(Number(p.rate) * 100).toFixed(2)}% {p.is_inclusive ? 'INCL' : 'EXCL'}</span>
                  </div>
                ))}
              </div>
            </div>

            {/* FX Rates & Period-End Revaluation */}
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-4">
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <Coins className="w-4 h-4 text-emerald-400" />
                Dated FX Rates & Period-End Revaluation
              </h3>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  setError(null);
                  try {
                    await FinanceIntelligenceService.createFxRate(businessId, {
                      from_currency: fxFromCurr,
                      to_currency: fxToCurr,
                      rate: fxRateVal,
                      effective_date: fxEffDate,
                      source: fxSource,
                    });
                    setNotice(`FX rate ${fxFromCurr}->${fxToCurr} recorded.`);
                    await loadTab();
                  } catch (err: any) {
                    setError(err?.message || 'FX rate creation failed.');
                  }
                }}
                className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs"
              >
                <input value={fxFromCurr} maxLength={3} onChange={(e) => setFxFromCurr(e.target.value.toUpperCase())} placeholder="USD" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input value={fxToCurr} maxLength={3} onChange={(e) => setFxToCurr(e.target.value.toUpperCase())} placeholder="AED" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input value={fxRateVal} onChange={(e) => setFxRateVal(e.target.value)} placeholder="3.6725" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input type="date" value={fxEffDate} onChange={(e) => setFxEffDate(e.target.value)} className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <input value={fxSource} onChange={(e) => setFxSource(e.target.value)} placeholder="Rate Source" className="col-span-2 bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100" />
                <button type="submit" className="col-span-2 sm:col-span-3 px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-medium">
                  Record Explicit FX Rate
                </button>
              </form>

              <div className="flex items-center gap-2 pt-2 border-t border-surface-elevated text-xs">
                <input
                  value={revalPeriodId}
                  onChange={(e) => setRevalPeriodId(e.target.value)}
                  placeholder="Period ID"
                  className="flex-1 bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono"
                />
                <input
                  type="date"
                  value={revalDate}
                  onChange={(e) => setRevalDate(e.target.value)}
                  className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono"
                />
                <button
                  type="button"
                  disabled={!revalPeriodId}
                  onClick={async () => {
                    setError(null);
                    try {
                      await FinanceIntelligenceService.createFxRevaluationDraft(businessId, {
                        period_id: revalPeriodId,
                        revaluation_date: revalDate,
                      });
                      setNotice('FX revaluation draft created.');
                      await loadTab();
                    } catch (err: any) {
                      setError(err?.message || 'Revaluation draft failed.');
                    }
                  }}
                  className="px-2.5 py-1 rounded bg-indigo-600 disabled:opacity-40 text-white"
                >
                  Draft Revaluation
                </button>
              </div>

              <div className="text-xs space-y-1 max-h-40 overflow-y-auto font-mono">
                {fxRates.map((r) => (
                  <div key={r.id} className="flex justify-between py-1 border-b border-surface-elevated/40">
                    <span>{r.from_currency}/{r.to_currency} = {r.rate}</span>
                    <span className="text-slate-400">{r.effective_date} ({r.source})</span>
                  </div>
                ))}
                {fxRevals.map((run) => (
                  <div key={run.id} className="flex items-center justify-between py-1 border-b border-surface-elevated/40 text-cyan-300">
                    <span>Reval {run.revaluation_date}: {run.unrealized_gain_loss} {run.functional_currency} ({run.status}){run.reversal_date ? ` [T+1 Rev: ${run.reversal_date}]` : ''}</span>
                    {run.status === 'DRAFT' && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await FinanceIntelligenceService.approvePostFxRevaluation(businessId, run.id);
                            setNotice('FX revaluation approved & posted with T+1 auto-reversal.');
                            await loadTab();
                          } catch (err: any) {
                            setError(err?.message || 'FX approval failed.');
                          }
                        }}
                        className="px-2 py-0.5 rounded bg-emerald-600 text-white text-[11px]"
                      >
                        Approve & Post
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <h4 className="text-sm font-semibold text-white">OD-001 Signed Tax Keys &amp; Package Import (Public Keys Only; Activation Disabled)</h4>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="space-y-2">
                <div className="flex gap-2">
                  <input value={newKeyId} onChange={(e) => setNewKeyId(e.target.value)} placeholder="Key ID (e.g. uae-tax-2026)" className="flex-1 bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                  <button
                    type="button"
                    disabled={!newKeyId || !newPubKeyPem}
                    onClick={async () => {
                      setError(null);
                      try {
                        await FinanceIntelligenceService.registerTaxKey(businessId, { key_id: newKeyId, public_key_pem: newPubKeyPem });
                        setNotice(`Registered public signing key ${newKeyId}.`);
                        setNewKeyId('');
                        setNewPubKeyPem('');
                        await loadTab();
                      } catch (err: any) {
                        setError(err?.message || 'Failed to register signing key.');
                      }
                    }}
                    className="px-2.5 py-1 rounded bg-cyan-600 disabled:opacity-40 text-white"
                  >
                    Register Public Key
                  </button>
                </div>
                <textarea value={newPubKeyPem} onChange={(e) => setNewPubKeyPem(e.target.value)} rows={3} placeholder="-----BEGIN PUBLIC KEY----- (Ed25519 public PEM only)" className="w-full bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <div className="space-y-1 max-h-28 overflow-y-auto font-mono">
                  {taxKeys.map((k) => (
                    <div key={k.id} className="flex items-center justify-between py-1 border-b border-surface-elevated/40">
                      <span>{k.key_id} ({k.status})</span>
                      {k.status === 'ACTIVE' && (
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await FinanceIntelligenceService.revokeTaxKey(businessId, k.key_id, 'Owner key rotation/revocation');
                              setNotice(`Revoked key ${k.key_id}.`);
                              await loadTab();
                            } catch (err: any) {
                              setError(err?.message || 'Revocation failed.');
                            }
                          }}
                          className="px-2 py-0.5 rounded bg-rose-600 text-white text-[11px]"
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              <div className="space-y-2">
                <div className="grid grid-cols-2 gap-2">
                  <input value={signedPkgKeyId} onChange={(e) => setSignedPkgKeyId(e.target.value)} placeholder="Signing Key ID" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                  <input value={signedPkgSig} onChange={(e) => setSignedPkgSig(e.target.value)} placeholder="Ed25519 Signature (hex)" className="bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                </div>
                <textarea value={signedPkgJson} onChange={(e) => setSignedPkgJson(e.target.value)} rows={3} placeholder='{"policy_code":"AE-VAT-5","jurisdiction":"AE","tax_type":"VAT","name":"UAE VAT","rate":"0.05","effective_from":"2026-01-01"}' className="w-full bg-void border border-surface-elevated rounded px-2 py-1 text-slate-100 font-mono" />
                <button
                  type="button"
                  disabled={!signedPkgKeyId || !signedPkgSig || !signedPkgJson}
                  onClick={async () => {
                    setError(null);
                    try {
                      const parsed = JSON.parse(signedPkgJson);
                      await FinanceIntelligenceService.importSignedTaxPolicy(businessId, {
                        package_payload: parsed,
                        signature_hex: signedPkgSig,
                        key_id: signedPkgKeyId,
                      });
                      setNotice('Signed tax policy imported as INACTIVE (activation requires separate advisor/owner sign-off).');
                      await loadTab();
                    } catch (err: any) {
                      setError(err?.message || 'Signed tax package import failed.');
                    }
                  }}
                  className="px-3 py-1.5 rounded bg-indigo-600 disabled:opacity-40 text-white"
                >
                  Verify &amp; Import Signed Package (Inactive)
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
