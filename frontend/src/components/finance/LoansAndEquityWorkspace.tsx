import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Eye,
  Landmark,
  Plus,
  RefreshCw,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react';
import {
  CapitalStructureSummary,
  CoaAccountOption,
  EquityStakeholder,
  EquityTransaction,
  JournalPreview,
  LoanFacility,
  LoanFacilityDetail,
  LoansAndEquityService,
  formatMoneyWithCurrency,
  formatRatePercent,
  validateEquityTxInput,
  validateLoanFormInput,
} from '../../services/loansAndEquity';
import { getFinanceOverviewCapabilities } from '../../utils/financePermissions';

interface LoansAndEquityWorkspaceProps {
  businessId: string;
  activeRole?: string | null;
}

type SubTab = 'summary' | 'loans' | 'equity';

export const LoansAndEquityWorkspace: React.FC<LoansAndEquityWorkspaceProps> = ({
  businessId,
  activeRole,
}) => {
  const caps = getFinanceOverviewCapabilities(activeRole);
  const canOperate = caps.canOperateFinance;

  const [subTab, setSubTab] = useState<SubTab>('summary');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [summary, setSummary] = useState<CapitalStructureSummary | null>(null);
  const [loans, setLoans] = useState<LoanFacility[]>([]);
  const [selectedLoan, setSelectedLoan] = useState<LoanFacilityDetail | null>(null);
  const [stakeholders, setStakeholders] = useState<EquityStakeholder[]>([]);
  const [equityTxs, setEquityTxs] = useState<EquityTransaction[]>([]);
  const [accounts, setAccounts] = useState<CoaAccountOption[]>([]);
  const [preview, setPreview] = useState<JournalPreview | null>(null);
  const [reasonModal, setReasonModal] = useState<{
    kind: 'cancel_loan' | 'reject_loan' | 'reject_loan_tx' | 'reject_equity_tx';
    id: string;
    label: string;
    reason: string;
  } | null>(null);

  // Loan create form
  const [loanForm, setLoanForm] = useState({
    facilityCode: '',
    lenderName: '',
    loanType: 'TERM_LOAN',
    currency: 'AED',
    principal: '',
    annualRatePercent: '6.5',
    termMonths: '12',
    startDate: new Date().toISOString().slice(0, 10),
    repaymentFrequency: 'MONTHLY',
    amortizationMethod: 'EQUAL_PAYMENT',
    liabilityAccountId: '',
    interestExpenseAccountId: '',
    cashAccountId: '',
  });

  // Loan tx form
  const [loanTxForm, setLoanTxForm] = useState({
    txType: 'DISBURSEMENT',
    txDate: new Date().toISOString().slice(0, 10),
    scheduleLineId: '',
    principal: '',
    interest: '0',
    reference: '',
  });

  // Stakeholder form
  const [shForm, setShForm] = useState({
    code: '',
    name: '',
    type: 'FOUNDER',
    email: '',
    shareClass: 'ORDINARY',
    currency: 'AED',
  });

  // Equity tx form
  const [eqTxForm, setEqTxForm] = useState({
    stakeholderId: '',
    counterpartyId: '',
    txType: 'CAPITAL_CONTRIBUTION',
    txDate: new Date().toISOString().slice(0, 10),
    shareCount: '0',
    amount: '',
    equityAccountId: '',
    cashAccountId: '',
    reference: '',
  });

  const loadAll = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [sumRes, loanRes, shRes, eqTxRes, coaRes] = await Promise.all([
        LoansAndEquityService.getSummary(businessId),
        LoansAndEquityService.listLoans(businessId),
        LoansAndEquityService.listStakeholders(businessId),
        LoansAndEquityService.listEquityTxs(businessId),
        LoansAndEquityService.listActiveAccounts(businessId).catch(() => [] as CoaAccountOption[]),
      ]);
      setSummary(sumRes);
      setLoans(loanRes);
      setStakeholders(shRes);
      setEquityTxs(eqTxRes);
      setAccounts(coaRes);
      if (shRes.length > 0 && !eqTxForm.stakeholderId) {
        setEqTxForm((prev) => ({ ...prev, stakeholderId: shRes[0].id }));
      }
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Unable to load Loans & Equity data.');
    } finally {
      setLoading(false);
    }
  }, [businessId, eqTxForm.stakeholderId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const openLoanDetail = async (loanId: string) => {
    setError(null);
    try {
      const detail = await LoansAndEquityService.getLoanDetail(businessId, loanId);
      setSelectedLoan(detail);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Unable to load loan details.');
    }
  };

  const handleCreateLoan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const errMsg = validateLoanFormInput(loanForm);
    if (errMsg) {
      setError(errMsg);
      return;
    }
    try {
      const detail = await LoansAndEquityService.createLoan(businessId, {
        facility_code: loanForm.facilityCode.trim(),
        lender_name: loanForm.lenderName.trim(),
        loan_type: loanForm.loanType,
        currency: loanForm.currency.trim().toUpperCase(),
        principal_amount: loanForm.principal,
        annual_interest_rate: (Number(loanForm.annualRatePercent) / 100).toFixed(6),
        term_months: Number(loanForm.termMonths),
        start_date: loanForm.startDate,
        repayment_frequency: loanForm.repaymentFrequency,
        amortization_method: loanForm.amortizationMethod,
        liability_account_id: loanForm.liabilityAccountId || null,
        interest_expense_account_id: loanForm.interestExpenseAccountId || null,
        cash_account_id: loanForm.cashAccountId || null,
      });
      setNotice(`Created draft loan facility ${detail.facility_code}.`);
      setLoanForm((prev) => ({ ...prev, facilityCode: '', lenderName: '', principal: '' }));
      setSelectedLoan(detail);
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to create loan facility.');
    }
  };

  const handleLoanAction = async (action: 'submit' | 'approve', loanId: string) => {
    setError(null);
    setNotice(null);
    try {
      if (action === 'submit') {
        await LoansAndEquityService.submitLoan(businessId, loanId);
        setNotice('Loan facility submitted for independent Checker approval.');
      } else {
        await LoansAndEquityService.approveLoan(businessId, loanId);
        setNotice('Loan facility approved and activated.');
      }
      await loadAll();
      await openLoanDetail(loanId);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || `Loan ${action} failed.`);
    }
  };

  const handleCreateLoanTx = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedLoan) return;
    setError(null);
    setNotice(null);
    try {
      await LoansAndEquityService.createLoanTx(businessId, selectedLoan.id, {
        tx_type: loanTxForm.txType,
        tx_date: loanTxForm.txDate,
        schedule_line_id: loanTxForm.scheduleLineId || null,
        principal_amount: loanTxForm.txType === 'INTEREST_ACCRUAL' ? '0' : loanTxForm.principal || '0',
        interest_amount: loanTxForm.txType === 'DISBURSEMENT' ? '0' : loanTxForm.interest || '0',
        reference: loanTxForm.reference || null,
      });
      setNotice('Loan transaction submitted for Maker/Checker approval (no GL auto-posting).');
      setLoanTxForm((prev) => ({ ...prev, scheduleLineId: '', principal: '', interest: '0', reference: '' }));
      await loadAll();
      await openLoanDetail(selectedLoan.id);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to submit loan transaction.');
    }
  };

  const handleCreateStakeholder = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (!shForm.code.trim() || !shForm.name.trim()) {
      setError('Stakeholder code and name are required.');
      return;
    }
    try {
      await LoansAndEquityService.createStakeholder(businessId, {
        stakeholder_code: shForm.code.trim(),
        name: shForm.name.trim(),
        stakeholder_type: shForm.type,
        email: shForm.email.trim() || null,
        share_class: shForm.shareClass.trim().toUpperCase(),
        currency: shForm.currency.trim().toUpperCase(),
      });
      setNotice(`Added stakeholder ${shForm.name.trim()}.`);
      setShForm((prev) => ({ ...prev, code: '', name: '', email: '' }));
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to create stakeholder.');
    }
  };

  const handleCreateEquityTx = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const errMsg = validateEquityTxInput(eqTxForm);
    if (errMsg) {
      setError(errMsg);
      return;
    }
    const sh = stakeholders.find((s) => s.id === eqTxForm.stakeholderId);
    try {
      await LoansAndEquityService.createEquityTx(businessId, {
        stakeholder_id: eqTxForm.stakeholderId,
        counterparty_stakeholder_id:
          eqTxForm.txType === 'SHARE_TRANSFER' ? eqTxForm.counterpartyId : null,
        tx_type: eqTxForm.txType,
        tx_date: eqTxForm.txDate,
        share_count: eqTxForm.shareCount || '0',
        amount: eqTxForm.amount || '0',
        currency: sh?.currency || 'AED',
        equity_account_id: eqTxForm.equityAccountId || null,
        cash_account_id: eqTxForm.cashAccountId || null,
        reference: eqTxForm.reference || null,
      });
      setNotice('Equity transaction submitted for independent approval (preview-only GL).');
      setEqTxForm((prev) => ({ ...prev, shareCount: '0', amount: '', reference: '' }));
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to submit equity transaction.');
    }
  };

  const openJournalPreview = async (kind: 'loan' | 'equity', txId: string) => {
    setError(null);
    try {
      const p =
        kind === 'loan'
          ? await LoansAndEquityService.previewLoanTxJournal(businessId, txId)
          : await LoansAndEquityService.previewEquityTxJournal(businessId, txId);
      setPreview(p);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Unable to generate journal preview.');
    }
  };

  const handleConfirmReason = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reasonModal) return;
    if (reasonModal.reason.trim().length < 3) {
      setError('Please enter a reason of at least 3 characters.');
      return;
    }
    setError(null);
    setNotice(null);
    try {
      if (reasonModal.kind === 'cancel_loan') {
        await LoansAndEquityService.cancelLoan(businessId, reasonModal.id, reasonModal.reason.trim());
        setNotice(`Cancelled loan facility ${reasonModal.label}.`);
      } else if (reasonModal.kind === 'reject_loan') {
        await LoansAndEquityService.rejectLoan(businessId, reasonModal.id, reasonModal.reason.trim());
        setNotice(`Rejected loan facility ${reasonModal.label}.`);
      } else if (reasonModal.kind === 'reject_loan_tx') {
        await LoansAndEquityService.rejectLoanTx(businessId, reasonModal.id, reasonModal.reason.trim());
        setNotice(`Rejected loan transaction (${reasonModal.label}).`);
        if (selectedLoan) await openLoanDetail(selectedLoan.id);
      } else {
        await LoansAndEquityService.rejectEquityTx(businessId, reasonModal.id, reasonModal.reason.trim());
        setNotice(`Rejected equity transaction (${reasonModal.label}).`);
      }
      setReasonModal(null);
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Action failed.');
    }
  };

  const handleCsvExport = async (kind: 'loans' | 'cap_table' | 'schedule') => {
    setError(null);
    try {
      if (kind === 'loans') {
        await LoansAndEquityService.exportLoansCsv(businessId);
      } else if (kind === 'cap_table') {
        await LoansAndEquityService.exportCapTableCsv(businessId);
      } else if (selectedLoan) {
        await LoansAndEquityService.exportLoanScheduleCsv(
          businessId,
          selectedLoan.id,
          selectedLoan.facility_code
        );
      }
    } catch (err: any) {
      setError(err?.message || 'CSV export failed.');
    }
  };

  const assetAccounts = accounts.filter((a) => a.account_type === 'ASSET');
  const liabilityAccounts = accounts.filter((a) => a.account_type === 'LIABILITY');
  const equityAccounts = accounts.filter((a) => a.account_type === 'EQUITY');
  const expenseAccounts = accounts.filter((a) => a.account_type === 'EXPENSE');

  return (
    <div data-testid="loans-equity-workspace" className="space-y-5">
      {/* Header & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-surface-elevated bg-surface p-4">
        <div className="flex items-center gap-3">
          <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-2 text-cyan-400">
            <Landmark className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-100">Loans & Equity Ledger</h2>
            <p className="text-xs text-slate-400">
              Debt facilities, amortization schedules, cap table, and Maker/Checker approvals (GL preview-safe).
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(['summary', 'loans', 'equity'] as SubTab[]).map((tab) => (
            <button
              key={tab}
              type="button"
              data-testid={`loans-equity-subtab-${tab}`}
              onClick={() => setSubTab(tab)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium capitalize transition-colors ${
                subTab === tab
                  ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-200'
                  : 'border-surface-elevated text-slate-300 hover:bg-surface-elevated/40'
              }`}
            >
              {tab === 'summary' ? 'Capital BI Summary' : tab === 'loans' ? 'Loans & Debt' : 'Equity & Cap Table'}
            </button>
          ))}
          <button
            type="button"
            onClick={() => loadAll()}
            disabled={loading}
            className="inline-flex items-center gap-1 rounded-lg border border-surface-elevated px-2.5 py-1.5 text-xs text-slate-300 hover:bg-surface-elevated/40"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {!canOperate && (
        <div className="flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-2 text-xs text-cyan-200">
          <ShieldCheck className="h-4 w-4 shrink-0" />
          Read-only access: creating, submitting, and approving loans or equity events requires Owner or Admin permissions.
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2 text-xs text-rose-200"
        >
          <span className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" /> {error}
          </span>
          <button type="button" onClick={() => setError(null)} className="text-rose-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {notice && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3.5 py-2 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" /> {notice}
        </div>
      )}

      {/* SUMMARY TAB */}
      {subTab === 'summary' && summary && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="text-xs text-slate-400">Pending Loan Facilities</div>
              <div className="mt-1 text-2xl font-bold text-slate-100">{summary.pending_loan_facilities}</div>
            </div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="text-xs text-slate-400">Pending Loan Transactions</div>
              <div className="mt-1 text-2xl font-bold text-slate-100">{summary.pending_loan_transactions}</div>
            </div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="text-xs text-slate-400">Pending Equity Transactions</div>
              <div className="mt-1 text-2xl font-bold text-slate-100">{summary.pending_equity_transactions}</div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <h3 className="text-sm font-semibold text-slate-100">Active Debt by Currency</h3>
              <p className="mt-0.5 text-[11px] text-slate-400">{summary.note}</p>
              {summary.debt_by_currency.length === 0 ? (
                <p className="mt-4 text-xs text-slate-400">No active loan facilities recorded yet.</p>
              ) : (
                <div className="mt-3 space-y-4">
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-surface-elevated text-slate-400">
                        <tr>
                          <th className="py-2">Currency</th>
                          <th className="py-2 text-right">Outstanding</th>
                          <th className="py-2 text-right">WAvg Rate</th>
                          <th className="py-2 text-right">Due 12M</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-surface-elevated/60 text-slate-200">
                        {summary.debt_by_currency.map((d) => (
                          <tr key={d.currency}>
                            <td className="py-2 font-mono">{d.currency}</td>
                            <td className="py-2 text-right">{formatMoneyWithCurrency(d.total_outstanding_principal, d.currency)}</td>
                            <td className="py-2 text-right">{formatRatePercent(d.weighted_avg_interest_rate)}</td>
                            <td className="py-2 text-right">{formatMoneyWithCurrency(d.due_next_12m_total, d.currency)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="overflow-x-auto">
                    <div className="mb-1 text-[11px] font-semibold text-slate-300">Maturity Profile</div>
                    <table className="w-full text-left text-[11px]">
                      <thead className="border-b border-surface-elevated text-slate-400">
                        <tr>
                          <th className="py-1.5">Currency</th>
                          <th className="py-1.5 text-right">0–3M</th>
                          <th className="py-1.5 text-right">3–6M</th>
                          <th className="py-1.5 text-right">6–12M</th>
                          <th className="py-1.5 text-right">&gt;12M</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                        {summary.debt_by_currency.map((d) => (
                          <tr key={`mat-${d.currency}`}>
                            <td className="py-1.5 font-mono">{d.currency}</td>
                            <td className="py-1.5 text-right">{formatMoneyWithCurrency(d.maturity_buckets?.due_0_3m ?? '0', d.currency)}</td>
                            <td className="py-1.5 text-right">{formatMoneyWithCurrency(d.maturity_buckets?.due_3_6m ?? '0', d.currency)}</td>
                            <td className="py-1.5 text-right">{formatMoneyWithCurrency(d.maturity_buckets?.due_6_12m ?? '0', d.currency)}</td>
                            <td className="py-1.5 text-right">{formatMoneyWithCurrency(d.maturity_buckets?.due_beyond_12m ?? '0', d.currency)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>

            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <h3 className="text-sm font-semibold text-slate-100">Equity by Currency</h3>
              <p className="mt-0.5 text-[11px] text-slate-400">Grouped strictly per currency.</p>
              {summary.equity_by_currency.length === 0 ? (
                <p className="mt-4 text-xs text-slate-400">No equity stakeholders recorded yet.</p>
              ) : (
                <div className="mt-3 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-surface-elevated text-slate-400">
                      <tr>
                        <th className="py-2">Currency</th>
                        <th className="py-2 text-right">Shares</th>
                        <th className="py-2 text-right">Capital</th>
                        <th className="py-2 text-right">Dividends</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-surface-elevated/60 text-slate-200">
                      {summary.equity_by_currency.map((eq) => (
                        <tr key={eq.currency}>
                          <td className="py-2 font-mono">{eq.currency}</td>
                          <td className="py-2 text-right">{Number(eq.total_shares).toLocaleString()}</td>
                          <td className="py-2 text-right">{formatMoneyWithCurrency(eq.total_capital_contributed, eq.currency)}</td>
                          <td className="py-2 text-right">{formatMoneyWithCurrency(eq.total_dividends_paid, eq.currency)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* LOANS TAB */}
      {subTab === 'loans' && (
        <div className="space-y-4">
          {canOperate && (
            <form
              onSubmit={handleCreateLoan}
              className="grid grid-cols-1 gap-3 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-2 lg:grid-cols-5"
            >
              <div className="lg:col-span-5 text-xs font-semibold text-slate-200">
                New Loan Facility (Draft)
              </div>
              <input
                placeholder="Code (e.g. LN-2026-01)"
                value={loanForm.facilityCode}
                onChange={(e) => setLoanForm({ ...loanForm, facilityCode: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <input
                placeholder="Lender name"
                value={loanForm.lenderName}
                onChange={(e) => setLoanForm({ ...loanForm, lenderName: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <input
                type="number"
                step="0.01"
                placeholder="Principal"
                value={loanForm.principal}
                onChange={(e) => setLoanForm({ ...loanForm, principal: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <input
                type="number"
                step="0.01"
                placeholder="Annual rate %"
                value={loanForm.annualRatePercent}
                onChange={(e) => setLoanForm({ ...loanForm, annualRatePercent: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <input
                type="number"
                placeholder="Term months"
                value={loanForm.termMonths}
                onChange={(e) => setLoanForm({ ...loanForm, termMonths: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <input
                type="date"
                value={loanForm.startDate}
                onChange={(e) => setLoanForm({ ...loanForm, startDate: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              />
              <select
                value={loanForm.repaymentFrequency}
                onChange={(e) => setLoanForm({ ...loanForm, repaymentFrequency: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              >
                <option value="MONTHLY">Monthly</option>
                <option value="QUARTERLY">Quarterly</option>
                <option value="ANNUAL">Annual</option>
                <option value="BULLET">Bullet</option>
              </select>
              <select
                value={loanForm.amortizationMethod}
                onChange={(e) => setLoanForm({ ...loanForm, amortizationMethod: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
              >
                <option value="EQUAL_PAYMENT">Equal Payment (Annuity)</option>
                <option value="EQUAL_PRINCIPAL">Equal Principal</option>
                <option value="INTEREST_ONLY">Interest Only</option>
              </select>
              <input
                maxLength={3}
                value={loanForm.currency}
                onChange={(e) => setLoanForm({ ...loanForm, currency: e.target.value.toUpperCase() })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs font-mono text-slate-100"
              />
              <select
                value={loanForm.liabilityAccountId}
                onChange={(e) => setLoanForm({ ...loanForm, liabilityAccountId: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="">Liability GL (optional)</option>
                {liabilityAccounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.account_code} — {a.account_name}
                  </option>
                ))}
              </select>
              <select
                value={loanForm.interestExpenseAccountId}
                onChange={(e) => setLoanForm({ ...loanForm, interestExpenseAccountId: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="">Interest Expense GL (optional)</option>
                {expenseAccounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.account_code} — {a.account_name}
                  </option>
                ))}
              </select>
              <select
                value={loanForm.cashAccountId}
                onChange={(e) => setLoanForm({ ...loanForm, cashAccountId: e.target.value })}
                className="rounded-lg border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="">Cash/Bank GL (optional)</option>
                {assetAccounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.account_code} — {a.account_name}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1 rounded-lg bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 sm:col-span-2 lg:col-span-2"
              >
                <Plus className="h-3.5 w-3.5" /> Create Facility
              </button>
            </form>
          )}

          <div className="rounded-xl border border-surface-elevated bg-surface p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-100">Loan Facilities</h3>
              <button
                type="button"
                onClick={() => handleCsvExport('loans')}
                className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2.5 py-1 text-[11px] text-slate-200 hover:bg-surface-elevated/40"
              >
                <Download className="h-3 w-3" /> Export CSV
              </button>
            </div>
            {loans.length === 0 ? (
              <p className="mt-3 text-xs text-slate-400">No loan facilities registered yet.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr>
                      <th className="py-2">Code</th>
                      <th className="py-2">Lender</th>
                      <th className="py-2 text-right">Principal</th>
                      <th className="py-2 text-right">Outstanding</th>
                      <th className="py-2 text-right">Rate</th>
                      <th className="py-2">Status</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/60 text-slate-200">
                    {loans.map((ln) => (
                      <tr key={ln.id}>
                        <td className="py-2 font-mono">{ln.facility_code}</td>
                        <td className="py-2">{ln.lender_name}</td>
                        <td className="py-2 text-right">{formatMoneyWithCurrency(ln.principal_amount, ln.currency)}</td>
                        <td className="py-2 text-right">{formatMoneyWithCurrency(ln.outstanding_principal, ln.currency)}</td>
                        <td className="py-2 text-right">{formatRatePercent(ln.annual_interest_rate)}</td>
                        <td
                          className={`py-2 font-mono text-[11px] ${
                            ln.status === 'REJECTED'
                              ? 'text-rose-300'
                              : ln.status === 'CANCELLED'
                                ? 'text-slate-400'
                                : ln.status === 'ACTIVE'
                                  ? 'text-emerald-300'
                                  : ''
                          }`}
                        >
                          {ln.status}
                        </td>
                        <td className="py-2 text-right space-x-1">
                          <button
                            type="button"
                            onClick={() => openLoanDetail(ln.id)}
                            className="rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-slate-200 hover:bg-surface-elevated/50"
                          >
                            Schedule
                          </button>
                          {canOperate && ln.status === 'DRAFT' && (
                            <button
                              type="button"
                              onClick={() => handleLoanAction('submit', ln.id)}
                              className="rounded bg-amber-600/80 px-2 py-0.5 text-[11px] text-white hover:bg-amber-500"
                            >
                              Submit
                            </button>
                          )}
                          {canOperate && ln.status === 'PENDING_APPROVAL' && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleLoanAction('approve', ln.id)}
                                className="rounded bg-emerald-600/80 px-2 py-0.5 text-[11px] text-white hover:bg-emerald-500"
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  setReasonModal({
                                    kind: 'reject_loan',
                                    id: ln.id,
                                    label: ln.facility_code,
                                    reason: '',
                                  })
                                }
                                className="rounded bg-amber-700/80 px-2 py-0.5 text-[11px] text-white hover:bg-amber-600"
                              >
                                Reject
                              </button>
                            </>
                          )}
                          {canOperate && (ln.status === 'DRAFT' || ln.status === 'PENDING_APPROVAL') && (
                            <button
                              type="button"
                              onClick={() =>
                                setReasonModal({
                                  kind: 'cancel_loan',
                                  id: ln.id,
                                  label: ln.facility_code,
                                  reason: '',
                                })
                              }
                              className="rounded bg-rose-700/80 px-2 py-0.5 text-[11px] text-white hover:bg-rose-600"
                            >
                              Cancel
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {selectedLoan && (
            <div className="space-y-4 rounded-xl border border-cyan-500/30 bg-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="text-sm font-bold text-slate-100">
                    {selectedLoan.facility_code} — {selectedLoan.lender_name}
                  </h4>
                  <p className="text-xs text-slate-400">
                    {selectedLoan.amortization_method} · {selectedLoan.repayment_frequency} · Maturity {selectedLoan.maturity_date}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleCsvExport('schedule')}
                    className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2 py-1 text-[11px] text-slate-200 hover:bg-surface-elevated/40"
                  >
                    <Download className="h-3 w-3" /> Export Schedule CSV
                  </button>
                  <button type="button" onClick={() => setSelectedLoan(null)} className="text-xs text-slate-400 hover:text-white">
                    Close
                  </button>
                </div>
              </div>

              {canOperate && selectedLoan.status === 'ACTIVE' && (
                <form onSubmit={handleCreateLoanTx} className="grid grid-cols-1 gap-2 rounded-lg border border-surface-elevated p-3 sm:grid-cols-6">
                  <select
                    value={loanTxForm.txType}
                    onChange={(e) => setLoanTxForm({ ...loanTxForm, txType: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100"
                  >
                    <option value="DISBURSEMENT">Disbursement</option>
                    <option value="REPAYMENT">Repayment</option>
                    <option value="PREPAYMENT">Prepayment</option>
                    <option value="INTEREST_ACCRUAL">Interest Accrual</option>
                  </select>
                  <input
                    type="date"
                    value={loanTxForm.txDate}
                    onChange={(e) => setLoanTxForm({ ...loanTxForm, txDate: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100"
                  />
                  <select
                    disabled={loanTxForm.txType === 'DISBURSEMENT'}
                    value={loanTxForm.scheduleLineId}
                    onChange={(e) => {
                      const lineId = e.target.value;
                      const match = selectedLoan.schedule_lines.find((l) => l.id === lineId);
                      setLoanTxForm((prev) => ({
                        ...prev,
                        scheduleLineId: lineId,
                        principal:
                          match && prev.txType !== 'INTEREST_ACCRUAL'
                            ? String(Math.max(0, Number(match.principal_due) - Number(match.paid_principal)).toFixed(2))
                            : prev.principal,
                        interest:
                          match
                            ? String(Math.max(0, Number(match.interest_due) - Number(match.paid_interest)).toFixed(2))
                            : prev.interest,
                      }));
                    }}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100 disabled:opacity-40"
                  >
                    <option value="">Installment (optional)</option>
                    {selectedLoan.schedule_lines
                      .filter((l) => l.status !== 'PAID' && l.status !== 'WAIVED')
                      .map((l) => (
                        <option key={l.id} value={l.id}>
                          #{l.installment_number} ({l.due_date})
                        </option>
                      ))}
                  </select>
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Principal"
                    disabled={loanTxForm.txType === 'INTEREST_ACCRUAL'}
                    value={loanTxForm.principal}
                    onChange={(e) => setLoanTxForm({ ...loanTxForm, principal: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100 disabled:opacity-40"
                  />
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Interest"
                    disabled={loanTxForm.txType === 'DISBURSEMENT'}
                    value={loanTxForm.interest}
                    onChange={(e) => setLoanTxForm({ ...loanTxForm, interest: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100 disabled:opacity-40"
                  />
                  <button
                    type="submit"
                    className="rounded bg-cyan-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-cyan-500"
                  >
                    Submit Tx
                  </button>
                </form>
              )}

              <div className="overflow-x-auto">
                <div className="mb-1 text-xs font-semibold text-slate-300">Amortization Schedule</div>
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr>
                      <th className="py-1.5">#</th>
                      <th className="py-1.5">Due Date</th>
                      <th className="py-1.5 text-right">Opening</th>
                      <th className="py-1.5 text-right">Principal</th>
                      <th className="py-1.5 text-right">Interest</th>
                      <th className="py-1.5 text-right">Total Due</th>
                      <th className="py-1.5 text-right">Closing</th>
                      <th className="py-1.5">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/40 text-slate-200">
                    {selectedLoan.schedule_lines.map((row) => (
                      <tr key={row.id}>
                        <td className="py-1.5 font-mono">{row.installment_number}</td>
                        <td className="py-1.5">{row.due_date}</td>
                        <td className="py-1.5 text-right">{Number(row.opening_balance).toFixed(2)}</td>
                        <td className="py-1.5 text-right">{Number(row.principal_due).toFixed(2)}</td>
                        <td className="py-1.5 text-right">{Number(row.interest_due).toFixed(2)}</td>
                        <td className="py-1.5 text-right font-medium">{Number(row.total_due).toFixed(2)}</td>
                        <td className="py-1.5 text-right">{Number(row.closing_balance).toFixed(2)}</td>
                        <td className="py-1.5 font-mono text-[11px]">{row.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {selectedLoan.transactions.length > 0 && (
                <div className="overflow-x-auto">
                  <div className="mb-1 text-xs font-semibold text-slate-300">Transactions</div>
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-surface-elevated text-slate-400">
                      <tr>
                        <th className="py-1.5">Date</th>
                        <th className="py-1.5">Type</th>
                        <th className="py-1.5 text-right">Principal</th>
                        <th className="py-1.5 text-right">Interest</th>
                        <th className="py-1.5">Status</th>
                        <th className="py-1.5 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-surface-elevated/40 text-slate-200">
                      {selectedLoan.transactions.map((tx) => (
                        <tr key={tx.id}>
                          <td className="py-1.5">{tx.tx_date}</td>
                          <td className="py-1.5">{tx.tx_type}</td>
                          <td className="py-1.5 text-right">{formatMoneyWithCurrency(tx.principal_amount, tx.currency)}</td>
                          <td className="py-1.5 text-right">{formatMoneyWithCurrency(tx.interest_amount, tx.currency)}</td>
                          <td className="py-1.5 font-mono text-[11px]">{tx.status}</td>
                          <td className="py-1.5 text-right space-x-1">
                            <button
                              type="button"
                              onClick={() => openJournalPreview('loan', tx.id)}
                              className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-cyan-300 hover:bg-surface-elevated/50"
                            >
                              <Eye className="h-3 w-3" /> GL Preview
                            </button>
                            {canOperate && tx.status === 'SUBMITTED' && (
                              <>
                                <button
                                  type="button"
                                  onClick={async () => {
                                    setError(null);
                                    try {
                                      await LoansAndEquityService.approveLoanTx(businessId, tx.id);
                                      setNotice('Loan transaction approved (subledger updated; no auto GL posting).');
                                      await loadAll();
                                      await openLoanDetail(selectedLoan.id);
                                    } catch (err: any) {
                                      setError(err?.data?.detail || err?.message || 'Approval denied.');
                                    }
                                  }}
                                  className="rounded bg-emerald-600/80 px-2 py-0.5 text-[11px] text-white hover:bg-emerald-500"
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setReasonModal({
                                      kind: 'reject_loan_tx',
                                      id: tx.id,
                                      label: `${tx.tx_type} ${tx.tx_date}`,
                                      reason: '',
                                    })
                                  }
                                  className="rounded bg-rose-700/80 px-2 py-0.5 text-[11px] text-white hover:bg-rose-600"
                                >
                                  Reject
                                </button>
                              </>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* EQUITY TAB */}
      {subTab === 'equity' && (
        <div className="space-y-4">
          {canOperate && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <form
                onSubmit={handleCreateStakeholder}
                className="space-y-2 rounded-xl border border-surface-elevated bg-surface p-4"
              >
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                  <Users className="h-3.5 w-3.5 text-cyan-400" /> Add Stakeholder
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    placeholder="Code (e.g. SH-01)"
                    value={shForm.code}
                    onChange={(e) => setShForm({ ...shForm, code: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  />
                  <input
                    placeholder="Full name / entity"
                    value={shForm.name}
                    onChange={(e) => setShForm({ ...shForm, name: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  />
                  <select
                    value={shForm.type}
                    onChange={(e) => setShForm({ ...shForm, type: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  >
                    <option value="FOUNDER">Founder</option>
                    <option value="INVESTOR">Investor</option>
                    <option value="EMPLOYEE_POOL">Employee Pool</option>
                    <option value="ENTITY">Entity</option>
                  </select>
                  <input
                    maxLength={3}
                    value={shForm.currency}
                    onChange={(e) => setShForm({ ...shForm, currency: e.target.value.toUpperCase() })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs font-mono text-slate-100"
                  />
                </div>
                <button
                  type="submit"
                  className="inline-flex items-center gap-1 rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500"
                >
                  <Plus className="h-3.5 w-3.5" /> Add Stakeholder
                </button>
              </form>

              <form
                onSubmit={handleCreateEquityTx}
                className="space-y-2 rounded-xl border border-surface-elevated bg-surface p-4"
              >
                <div className="text-xs font-semibold text-slate-200">Record Equity Event (Maker)</div>
                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={eqTxForm.stakeholderId}
                    onChange={(e) => setEqTxForm({ ...eqTxForm, stakeholderId: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  >
                    <option value="">Select stakeholder...</option>
                    {stakeholders.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.stakeholder_code} — {s.name}
                      </option>
                    ))}
                  </select>
                  <select
                    value={eqTxForm.txType}
                    onChange={(e) => setEqTxForm({ ...eqTxForm, txType: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  >
                    <option value="CAPITAL_CONTRIBUTION">Capital Contribution</option>
                    <option value="SHARE_ISSUANCE">Share Issuance</option>
                    <option value="SHARE_TRANSFER">Share Transfer</option>
                    <option value="DIVIDEND_DECLARED">Dividend Declared</option>
                    <option value="DIVIDEND_PAID">Dividend Paid</option>
                    <option value="CAPITAL_WITHDRAWAL">Capital Withdrawal</option>
                  </select>
                  {eqTxForm.txType === 'SHARE_TRANSFER' && (
                    <select
                      value={eqTxForm.counterpartyId}
                      onChange={(e) => setEqTxForm({ ...eqTxForm, counterpartyId: e.target.value })}
                      className="col-span-2 rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                    >
                      <option value="">Select receiving stakeholder...</option>
                      {stakeholders
                        .filter((s) => s.id !== eqTxForm.stakeholderId)
                        .map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.stakeholder_code} — {s.name}
                          </option>
                        ))}
                    </select>
                  )}
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Shares"
                    value={eqTxForm.shareCount}
                    onChange={(e) => setEqTxForm({ ...eqTxForm, shareCount: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  />
                  <input
                    type="number"
                    step="0.01"
                    placeholder="Amount"
                    value={eqTxForm.amount}
                    onChange={(e) => setEqTxForm({ ...eqTxForm, amount: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  />
                  <select
                    value={eqTxForm.equityAccountId}
                    onChange={(e) => setEqTxForm({ ...eqTxForm, equityAccountId: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  >
                    <option value="">Equity GL (optional)</option>
                    {equityAccounts.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.account_code} — {a.account_name}
                      </option>
                    ))}
                  </select>
                  <select
                    value={eqTxForm.cashAccountId}
                    onChange={(e) => setEqTxForm({ ...eqTxForm, cashAccountId: e.target.value })}
                    className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
                  >
                    <option value="">Cash/Bank GL (optional)</option>
                    {assetAccounts.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.account_code} — {a.account_name}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="submit"
                  className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500"
                >
                  Submit Equity Event
                </button>
              </form>
            </div>
          )}

          <div className="rounded-xl border border-surface-elevated bg-surface p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-100">Cap Table</h3>
              <button
                type="button"
                onClick={() => handleCsvExport('cap_table')}
                className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2.5 py-1 text-[11px] text-slate-200 hover:bg-surface-elevated/40"
              >
                <Download className="h-3 w-3" /> Export CSV
              </button>
            </div>
            {stakeholders.length === 0 ? (
              <p className="mt-3 text-xs text-slate-400">No stakeholders registered yet.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr>
                      <th className="py-2">Code</th>
                      <th className="py-2">Name</th>
                      <th className="py-2">Type</th>
                      <th className="py-2">Class</th>
                      <th className="py-2 text-right">Shares</th>
                      <th className="py-2 text-right">Ownership %</th>
                      <th className="py-2 text-right">Contributed</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/60 text-slate-200">
                    {stakeholders.map((s) => (
                      <tr key={s.id}>
                        <td className="py-2 font-mono">{s.stakeholder_code}</td>
                        <td className="py-2">{s.name}</td>
                        <td className="py-2">{s.stakeholder_type}</td>
                        <td className="py-2 font-mono text-[11px]">{s.share_class}</td>
                        <td className="py-2 text-right">{Number(s.shares_held).toLocaleString()}</td>
                        <td className="py-2 text-right">{Number(s.ownership_percent).toFixed(2)}%</td>
                        <td className="py-2 text-right">{formatMoneyWithCurrency(s.capital_contributed, s.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-surface-elevated bg-surface p-4">
            <h3 className="text-sm font-semibold text-slate-100">Equity Transactions</h3>
            {equityTxs.length === 0 ? (
              <p className="mt-3 text-xs text-slate-400">No equity transactions recorded yet.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr>
                      <th className="py-2">Date</th>
                      <th className="py-2">Type</th>
                      <th className="py-2 text-right">Shares</th>
                      <th className="py-2 text-right">Amount</th>
                      <th className="py-2">Status</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/60 text-slate-200">
                    {equityTxs.map((tx) => (
                      <tr key={tx.id}>
                        <td className="py-2">{tx.tx_date}</td>
                        <td className="py-2">{tx.tx_type}</td>
                        <td className="py-2 text-right">{Number(tx.share_count).toLocaleString()}</td>
                        <td className="py-2 text-right">{formatMoneyWithCurrency(tx.amount, tx.currency)}</td>
                        <td className="py-2 font-mono text-[11px]">{tx.status}</td>
                        <td className="py-2 text-right space-x-1">
                          <button
                            type="button"
                            onClick={() => openJournalPreview('equity', tx.id)}
                            className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-cyan-300 hover:bg-surface-elevated/50"
                          >
                            <Eye className="h-3 w-3" /> GL Preview
                          </button>
                          {canOperate && tx.status === 'SUBMITTED' && (
                            <>
                              <button
                                type="button"
                                onClick={async () => {
                                  setError(null);
                                  try {
                                    await LoansAndEquityService.approveEquityTx(businessId, tx.id);
                                    setNotice('Equity transaction approved (cap table updated; no auto GL posting).');
                                    await loadAll();
                                  } catch (err: any) {
                                    setError(err?.data?.detail || err?.message || 'Approval denied.');
                                  }
                                }}
                                className="rounded bg-emerald-600/80 px-2 py-0.5 text-[11px] text-white hover:bg-emerald-500"
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  setReasonModal({
                                    kind: 'reject_equity_tx',
                                    id: tx.id,
                                    label: `${tx.tx_type} ${tx.tx_date}`,
                                    reason: '',
                                  })
                                }
                                className="rounded bg-rose-700/80 px-2 py-0.5 text-[11px] text-white hover:bg-rose-600"
                              >
                                Reject
                              </button>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* JOURNAL PREVIEW MODAL */}
      {preview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-2xl rounded-xl border border-surface-elevated bg-surface p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-bold text-slate-100">
                GL Journal Preview ({preview.source_type})
              </h4>
              <button type="button" onClick={() => setPreview(null)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs text-slate-400">
              Preview only — no journal entry has been posted. Balanced:{' '}
              <span className={preview.is_balanced ? 'text-emerald-400' : 'text-rose-400'}>
                {preview.is_balanced ? 'YES' : 'NO'}
              </span>{' '}
              · Posting Ready: {preview.posting_ready ? 'YES' : 'NO'}
            </p>
            {preview.missing_accounts.length > 0 && (
              <div className="rounded border border-amber-500/40 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
                Missing linked GL accounts: {preview.missing_accounts.join(', ')}
              </div>
            )}
            {preview.lines.length === 0 ? (
              <div className="rounded border border-surface-elevated bg-slate-900/40 px-3 py-2 text-xs text-slate-300">
                No cash/GL journal lines generated for this event (memo / cap-table update only, such as a share transfer or dividend declaration prior to settlement).
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr>
                      <th className="py-1.5">Role / Account</th>
                      <th className="py-1.5">Description</th>
                      <th className="py-1.5 text-right">Debit</th>
                      <th className="py-1.5 text-right">Credit</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                    {preview.lines.map((line, idx) => (
                      <tr key={`${line.role}-${idx}`}>
                        <td className="py-1.5 font-mono">
                          {line.account_code ? `${line.account_code} ${line.account_name}` : `${line.role} (unlinked)`}
                        </td>
                        <td className="py-1.5">{line.description}</td>
                        <td className="py-1.5 text-right">{formatMoneyWithCurrency(line.debit_amount, preview.currency)}</td>
                        <td className="py-1.5 text-right">{formatMoneyWithCurrency(line.credit_amount, preview.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* CANCEL / REJECT REASON MODAL */}
      {reasonModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={handleConfirmReason}
            className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5"
          >
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-bold text-slate-100">
                {reasonModal.kind === 'cancel_loan'
                  ? 'Cancel Loan Facility'
                  : reasonModal.kind === 'reject_loan'
                    ? 'Reject Loan Facility'
                    : 'Reject Transaction'}
              </h4>
              <button type="button" onClick={() => setReasonModal(null)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs text-slate-400">
              Provide an audit rationale for <span className="font-mono text-slate-200">{reasonModal.label}</span>.
            </p>
            {error && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-2.5 py-1.5 text-xs text-rose-200"
              >
                {error}
              </div>
            )}
            <textarea
              rows={3}
              required
              minLength={3}
              value={reasonModal.reason}
              onChange={(e) => setReasonModal({ ...reasonModal, reason: e.target.value })}
              placeholder="Enter reason (min 3 characters)..."
              className="w-full rounded-lg border border-surface-elevated bg-slate-900/60 px-3 py-2 text-xs text-slate-100"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setReasonModal(null)}
                className="rounded border border-surface-elevated px-3 py-1.5 text-xs text-slate-300 hover:bg-surface-elevated/40"
              >
                Close
              </button>
              <button
                type="submit"
                className="rounded bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500"
              >
                Confirm
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
