import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  Lock,
  Package,
  Plus,
  Receipt,
  RefreshCw,
  ShieldCheck,
  Truck,
  Unlock,
  Warehouse,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { SearchableSelect, SearchableSelectOption } from '../common/SearchableSelect';
import { PaymentQueueAndAllocationPanel } from './PaymentQueueAndAllocationPanel';

export type OperationalTab =
  | 'receivables'
  | 'payables'
  | 'fixed_assets'
  | 'inventory'
  | 'journals'
  | 'periods'
  | 'accruals';

interface OperationalAccountingWorkspaceProps {
  businessId: string;
  activeTab: OperationalTab;
}

export const OperationalAccountingWorkspace: React.FC<OperationalAccountingWorkspaceProps> = ({
  businessId,
  activeTab,
}) => {
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<boolean>(false);
  const [loadingLookups, setLoadingLookups] = useState<boolean>(false);

  const [coaAccounts, setCoaAccounts] = useState<Array<Record<string, any>>>([]);
  const [customers, setCustomers] = useState<Array<Record<string, any>>>([]);
  const [products, setProducts] = useState<Array<Record<string, any>>>([]);
  const [invoices, setInvoices] = useState<Array<Record<string, any>>>([]);
  const [arAging, setArAging] = useState<Record<string, any> | null>(null);
  const [suppliers, setSuppliers] = useState<Array<Record<string, any>>>([]);
  const [bills, setBills] = useState<Array<Record<string, any>>>([]);
  const [apAging, setApAging] = useState<Record<string, any> | null>(null);
  const [assets, setAssets] = useState<Array<Record<string, any>>>([]);
  const [movements, setMovements] = useState<Array<Record<string, any>>>([]);
  const [journals, setJournals] = useState<Array<Record<string, any>>>([]);
  const [ledgerVerify, setLedgerVerify] = useState<Record<string, any> | null>(null);
  const [auditEvents, setAuditEvents] = useState<Array<Record<string, any>>>([]);
  const [periods, setPeriods] = useState<Array<Record<string, any>>>([]);
  const [preCloseChecks, setPreCloseChecks] = useState<Record<string, any> | null>(null);
  const [schedules, setSchedules] = useState<Array<Record<string, any>>>([]);

  // Minimal safe creation form states
  const [invCustomerId, setInvCustomerId] = useState<string>('');
  const [invNumber, setInvNumber] = useState<string>('INV-001');
  const [invDate, setInvDate] = useState<string>('2026-12-01');
  const [invDesc, setInvDesc] = useState<string>('Professional Services');
  const [invAmount, setInvAmount] = useState<string>('1000.00');

  const [supCode, setSupCode] = useState<string>('SUP-001');
  const [supName, setSupName] = useState<string>('');
  const [billSupplierId, setBillSupplierId] = useState<string>('');
  const [billNumber, setBillNumber] = useState<string>('BILL-001');
  const [billDate, setBillDate] = useState<string>('2026-12-01');
  const [billDesc, setBillDesc] = useState<string>('Supplier Expense');
  const [billAmount, setBillAmount] = useState<string>('500.00');
  const [editingBillId, setEditingBillId] = useState<string | null>(null);
  const [editBillTaxRef, setEditBillTaxRef] = useState<string>('');
  const [editBillDueDate, setEditBillDueDate] = useState<string>('');
  const [editBillDocRef, setEditBillDocRef] = useState<string>('');
  const [editBillTaxRecoverable, setEditBillTaxRecoverable] = useState<boolean>(true);

  const [assetCode, setAssetCode] = useState<string>('FA-001');
  const [assetName, setAssetName] = useState<string>('');
  const [assetCost, setAssetCost] = useState<string>('5000.00');
  const [assetLife, setAssetLife] = useState<string>('36');

  const [jeDate, setJeDate] = useState<string>('2026-12-01');
  const [jeDesc, setJeDesc] = useState<string>('');
  const [jeDebitAcct, setJeDebitAcct] = useState<string>('');
  const [jeCreditAcct, setJeCreditAcct] = useState<string>('');
  const [jeAmount, setJeAmount] = useState<string>('100.00');

  const [periodReason, setPeriodReason] = useState<string>('Month-end close verification');

  // AR/AP Payment settlement preselection state
  const [arPayInvoiceId, setArPayInvoiceId] = useState<string>('');
  const [apPayBillId, setApPayBillId] = useState<string>('');

  // Fixed Asset disposal state
  const [dispProceeds, setDispProceeds] = useState<string>('0.00');
  const [dispDate, setDispDate] = useState<string>('2026-12-31');

  // Inventory receipt & adjustment state
  const [invProdId, setInvProdId] = useState<string>('');
  const [invQty, setInvQty] = useState<string>('10');
  const [invUnitCost, setInvUnitCost] = useState<string>('25.00');
  const [invMoveDate, setInvMoveDate] = useState<string>('2026-12-01');
  const [invAdjReason, setInvAdjReason] = useState<string>('COUNT_VARIANCE');

  const [schedType, setSchedType] = useState<'ACCRUAL' | 'PREPAYMENT'>('ACCRUAL');
  const [schedDesc, setSchedDesc] = useState<string>('');
  const [schedAmount, setSchedAmount] = useState<string>('500.00');
  const [schedDate, setSchedDate] = useState<string>('2026-12-31');
  const [schedPeriods, setSchedPeriods] = useState<string>('1');
  const [schedPlAcct, setSchedPlAcct] = useState<string>('');
  const [schedBsAcct, setSchedBsAcct] = useState<string>('');
  const [schedEvidence, setSchedEvidence] = useState<string>('');

  const loadData = useCallback(async () => {
    if (!businessId) return;
    setError(null);
    setLoadingLookups(true);
    try {
      const coa = await FinanceIntelligenceService.listChartOfAccounts(businessId);
      setCoaAccounts(coa);
      if (activeTab === 'receivables') {
        const [custs, invs, aging] = await Promise.all([
          FinanceIntelligenceService.listCustomers(businessId),
          FinanceIntelligenceService.listInvoices(businessId),
          FinanceIntelligenceService.getArAging(businessId),
        ]);
        setCustomers(custs);
        setInvoices(invs);
        setArAging(aging);
      } else if (activeTab === 'payables') {
        const [sups, vbs, aging] = await Promise.all([
          FinanceIntelligenceService.listSuppliers(businessId),
          FinanceIntelligenceService.listVendorBills(businessId),
          FinanceIntelligenceService.getApAging(businessId),
        ]);
        setSuppliers(sups);
        setBills(vbs);
        setApAging(aging);
        if (sups.length > 0 && !billSupplierId) setBillSupplierId(sups[0].id);
      } else if (activeTab === 'fixed_assets') {
        setAssets(await FinanceIntelligenceService.listFixedAssets(businessId));
      } else if (activeTab === 'inventory') {
        const [prods, movs] = await Promise.all([
          FinanceIntelligenceService.listProducts(businessId),
          FinanceIntelligenceService.listInventoryMovements(businessId),
        ]);
        setProducts(prods);
        setMovements(movs);
      } else if (activeTab === 'journals') {
        const [jrn, ver, aud] = await Promise.all([
          FinanceIntelligenceService.listJournals(businessId),
          FinanceIntelligenceService.verifyLedger(businessId),
          FinanceIntelligenceService.listAuditEvents(businessId),
        ]);
        setJournals(jrn);
        setLedgerVerify(ver);
        setAuditEvents(aud.slice(0, 15));
      } else if (activeTab === 'periods') {
        setPeriods(await FinanceIntelligenceService.listPeriods(businessId));
      } else if (activeTab === 'accruals') {
        setSchedules(await FinanceIntelligenceService.listAccrualSchedules(businessId));
      }
    } catch (e: any) {
      setError(e?.message || 'Failed to load accounting workspace data.');
    } finally {
      setLoadingLookups(false);
    }
  }, [businessId, activeTab, billSupplierId]);

  const customerOptions = useMemo<SearchableSelectOption[]>(
    () =>
      customers.map((c) => ({
        value: String(c.id),
        label: `${c.customer_code} — ${c.name}`,
        sublabel: c.customer_segment ? `Segment: ${c.customer_segment}` : undefined,
      })),
    [customers]
  );

  const supplierOptions = useMemo<SearchableSelectOption[]>(
    () =>
      suppliers
        .filter((s) => s.is_active !== false)
        .map((s) => ({
          value: String(s.id),
          label: `${s.supplier_code} — ${s.name}`,
          sublabel: s.payment_terms ? `Terms: ${s.payment_terms}` : undefined,
        })),
    [suppliers]
  );

  const productOptions = useMemo<SearchableSelectOption[]>(
    () =>
      products.map((p) => ({
        value: String(p.id),
        label: `${p.sku} — ${p.name}`,
        sublabel: `${p.category} | Price: ${p.selling_price}`,
      })),
    [products]
  );

  const accountOptions = useMemo<SearchableSelectOption[]>(
    () =>
      coaAccounts.map((a) => ({
        value: String(a.id),
        label: `${a.account_code} — ${a.account_name}`,
        sublabel: a.account_type ? `Type: ${a.account_type}` : undefined,
      })),
    [coaAccounts]
  );

  useEffect(() => {
    loadData();
  }, [loadData]);

  const runAction = async (label: string, fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      setNotice(`${label} completed.`);
      await loadData();
    } catch (e: any) {
      setError(e?.message || `${label} failed.`);
    } finally {
      setBusy(false);
    }
  };

  if (!businessId) {
    return (
      <div className="p-6 bg-surface-card border border-amber-500/30 rounded-xl text-xs text-amber-300">
        Select a business workspace to access operational accounting workflows.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between bg-surface-card border border-surface-elevated/60 rounded-xl px-4 py-3">
        <div className="flex items-center gap-2 text-xs text-slate-300">
          <ShieldCheck className="w-4 h-4 text-cyan-400" />
          <span>Maker/Checker controls, period locks, and immutable audit logging enforced on all actions.</span>
        </div>
        <button
          onClick={loadData}
          disabled={busy}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface-elevated/50 text-xs text-slate-200 hover:bg-surface-elevated"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg text-xs text-rose-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {notice && (
        <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-lg text-xs text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {/* ACCOUNTS RECEIVABLE */}
      {activeTab === 'receivables' && (
        <div className="space-y-4">
          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Receipt className="w-4 h-4 text-cyan-400" /> Create Draft AR Invoice
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-2">
              <SearchableSelect
                options={customerOptions}
                value={invCustomerId}
                onChange={setInvCustomerId}
                placeholder="Select Customer"
                ariaLabel="Customer selector"
                testId="selector-customer"
                loading={loadingLookups}
                error={error}
                emptyMessage="No customers in this business"
              />
              <input value={invNumber} onChange={(e) => setInvNumber(e.target.value)} placeholder="Invoice #" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input type="date" value={invDate} onChange={(e) => setInvDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={invDesc} onChange={(e) => setInvDesc(e.target.value)} placeholder="Line description" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={invAmount} onChange={(e) => setInvAmount(e.target.value)} placeholder="Amount" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <button
              disabled={busy || !invCustomerId}
              onClick={() => runAction('Create AR Invoice', async () => {
                await FinanceIntelligenceService.createInvoice(businessId, {
                  customer_id: Number(invCustomerId),
                  invoice_number: invNumber,
                  invoice_date: invDate,
                  due_date: invDate,
                  lines: [{ description: invDesc, quantity: '1', unit_price: invAmount }],
                });
              })}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs text-white disabled:opacity-50"
            >
              <Plus className="w-3.5 h-3.5" /> Create Draft Invoice
            </button>
          </div>

          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-2">
            <div className="flex justify-between items-center">
              <h4 className="text-xs font-semibold text-slate-200 uppercase">AR Invoices ({invoices.length})</h4>
              <span className="text-xs text-slate-400">Total Open AR: {arAging?.total_outstanding ?? '0.00'}</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left text-slate-300">
                <thead className="text-slate-400 border-b border-surface-elevated">
                  <tr><th className="py-2">Invoice #</th><th>Date</th><th>Status</th><th>Total</th><th>Balance Due</th><th>Action</th></tr>
                </thead>
                <tbody>
                  {invoices.map((inv) => (
                    <tr key={inv.id} className="border-b border-surface-elevated/40">
                      <td className="py-2 font-mono">{inv.invoice_number}</td>
                      <td>{inv.invoice_date}</td>
                      <td>{inv.status}</td>
                      <td>{inv.total_amount} {inv.currency}</td>
                      <td>{inv.balance_due}</td>
                      <td className="space-x-1">
                        {inv.status === 'DRAFT' && (
                          <button disabled={busy} onClick={() => runAction('Issue Invoice', async () => { await FinanceIntelligenceService.issueInvoice(businessId, inv.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">
                            Issue & Post GL
                          </button>
                        )}
                        {(inv.status === 'ISSUED' || inv.status === 'PARTIALLY_PAID' || inv.status === 'OVERDUE') && (
                          <button disabled={busy} onClick={() => { setArPayInvoiceId(inv.id); }} className="px-2 py-1 rounded bg-cyan-600 text-white text-[11px]">
                            Select for Payment
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <PaymentQueueAndAllocationPanel
            mode="receivables"
            businessId={businessId}
            preselectedDocId={arPayInvoiceId}
            openDocuments={invoices
              .filter((inv) => inv.status === 'ISSUED' || inv.status === 'PARTIALLY_PAID' || inv.status === 'OVERDUE')
              .map((inv) => ({
                id: inv.id,
                document_number: inv.invoice_number,
                document_date: inv.invoice_date,
                status: inv.status,
                currency: inv.currency,
                total_amount: String(inv.total_amount),
                balance_due: String(inv.balance_due),
              }))}
            onActionComplete={loadData}
          />
        </div>
      )}

      {/* ACCOUNTS PAYABLE */}
      {activeTab === 'payables' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
              <h3 className="text-sm font-semibold text-white flex items-center gap-2"><Truck className="w-4 h-4 text-cyan-400" /> Register Supplier</h3>
              <div className="grid grid-cols-2 gap-2">
                <input value={supCode} onChange={(e) => setSupCode(e.target.value)} placeholder="Supplier Code" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input value={supName} onChange={(e) => setSupName(e.target.value)} placeholder="Supplier Name" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              </div>
              <button disabled={busy || !supName} onClick={() => runAction('Create Supplier', async () => { await FinanceIntelligenceService.createSupplier(businessId, { supplier_code: supCode, supplier_name: supName }); setSupName(''); })} className="px-3 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50">
                Add Supplier
              </button>
            </div>

            <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
              <h3 className="text-sm font-semibold text-white">Create Draft Vendor Bill</h3>
              <div className="grid grid-cols-2 gap-2">
                <SearchableSelect
                  options={supplierOptions}
                  value={billSupplierId}
                  onChange={setBillSupplierId}
                  placeholder="Select Supplier"
                  ariaLabel="Supplier selector"
                  testId="selector-supplier"
                  loading={loadingLookups}
                  error={error}
                  emptyMessage="No suppliers registered"
                />
                <input value={billNumber} onChange={(e) => setBillNumber(e.target.value)} placeholder="Bill #" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input type="date" value={billDate} onChange={(e) => setBillDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input value={billAmount} onChange={(e) => setBillAmount(e.target.value)} placeholder="Amount" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              </div>
              <input value={billDesc} onChange={(e) => setBillDesc(e.target.value)} placeholder="Description" className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <button disabled={busy || !billSupplierId} onClick={() => runAction('Create Vendor Bill', async () => { await FinanceIntelligenceService.createVendorBill(businessId, { supplier_id: billSupplierId, bill_number: billNumber, bill_date: billDate, due_date: billDate, lines: [{ description: billDesc, quantity: '1', unit_cost: billAmount }] }); })} className="px-3 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50">
                Create Draft Bill
              </button>
            </div>
          </div>

          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-2">
            <div className="flex justify-between items-center">
              <h4 className="text-xs font-semibold text-slate-200 uppercase">Vendor Bills ({bills.length})</h4>
              <span className="text-xs text-slate-400">Total Open AP: {apAging?.total_outstanding ?? '0.00'}</span>
            </div>
            <table className="w-full text-xs text-left text-slate-300">
              <thead className="text-slate-400 border-b border-surface-elevated">
                <tr><th className="py-2">Bill #</th><th>Date</th><th>Status</th><th>Total</th><th>Balance Due</th><th>Action</th></tr>
              </thead>
              <tbody>
                {bills.map((b) => (
                  <tr key={b.id} className="border-b border-surface-elevated/40">
                    <td className="py-2 font-mono">{b.bill_number}</td>
                    <td>{b.bill_date}</td>
                    <td>{b.status}</td>
                    <td>{b.total_amount} {b.currency}</td>
                    <td>{b.balance_due}</td>
                    <td className="space-x-1">
                      {b.status === 'DRAFT' && (
                        <>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              setEditingBillId(b.id);
                              setEditBillTaxRef(b.tax_policy_reference || '');
                              setEditBillDueDate(b.due_date || b.bill_date || '');
                              setEditBillDocRef(b.document_reference || '');
                              setEditBillTaxRecoverable(b.is_tax_recoverable !== false);
                            }}
                            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 text-white text-[11px]"
                          >
                            Edit Tax / Evidence
                          </button>
                          <button disabled={busy} onClick={() => runAction('Approve Vendor Bill', async () => { await FinanceIntelligenceService.approveVendorBill(businessId, b.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">
                            Approve & Post GL
                          </button>
                        </>
                      )}
                      {(b.status === 'APPROVED' || b.status === 'PARTIALLY_PAID') && (
                        <button disabled={busy} onClick={() => { setApPayBillId(b.id); }} className="px-2 py-1 rounded bg-cyan-600 text-white text-[11px]">
                          Select for Payment
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {editingBillId && (
              <div
                data-testid="draft-bill-edit-panel"
                className="mt-3 p-3 rounded-lg bg-surface-primary/80 border border-cyan-500/40 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-cyan-300">
                    Update Draft Vendor Bill Metadata &amp; VAT Policy Evidence
                  </span>
                  <button
                    type="button"
                    onClick={() => setEditingBillId(null)}
                    className="text-[11px] text-slate-400 hover:text-slate-200"
                  >
                    Cancel
                  </button>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                  <input
                    value={editBillTaxRef}
                    onChange={(e) => setEditBillTaxRef(e.target.value)}
                    placeholder="Tax Policy Reference (e.g. UAE-VAT-5)"
                    className="px-2.5 py-1.5 bg-surface-card border border-surface-elevated rounded text-xs text-white"
                  />
                  <input
                    type="date"
                    value={editBillDueDate}
                    onChange={(e) => setEditBillDueDate(e.target.value)}
                    aria-label="Draft bill due date"
                    className="px-2.5 py-1.5 bg-surface-card border border-surface-elevated rounded text-xs text-white"
                  />
                  <input
                    value={editBillDocRef}
                    onChange={(e) => setEditBillDocRef(e.target.value)}
                    placeholder="Document Reference"
                    className="px-2.5 py-1.5 bg-surface-card border border-surface-elevated rounded text-xs text-white"
                  />
                  <label className="inline-flex items-center gap-2 text-xs text-slate-300 px-2">
                    <input
                      type="checkbox"
                      checked={editBillTaxRecoverable}
                      onChange={(e) => setEditBillTaxRecoverable(e.target.checked)}
                    />
                    Tax recoverable
                  </label>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    runAction('Update Draft Vendor Bill', async () => {
                      await FinanceIntelligenceService.updateDraftVendorBill(businessId, editingBillId, {
                        tax_policy_reference: editBillTaxRef.trim(),
                        due_date: editBillDueDate || undefined,
                        document_reference: editBillDocRef.trim() || undefined,
                        is_tax_recoverable: editBillTaxRecoverable,
                      });
                      setEditingBillId(null);
                    })
                  }
                  className="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs text-white disabled:opacity-50"
                >
                  Save Draft Metadata
                </button>
              </div>
            )}
          </div>

          <PaymentQueueAndAllocationPanel
            mode="payables"
            businessId={businessId}
            preselectedDocId={apPayBillId}
            openDocuments={bills
              .filter((b) => b.status === 'APPROVED' || b.status === 'PARTIALLY_PAID')
              .map((b) => ({
                id: b.id,
                document_number: b.bill_number,
                document_date: b.bill_date,
                status: b.status,
                currency: b.currency,
                total_amount: String(b.total_amount),
                balance_due: String(b.balance_due),
              }))}
            onActionComplete={loadData}
          />
        </div>
      )}

      {/* FIXED ASSETS */}
      {activeTab === 'fixed_assets' && (
        <div className="space-y-4">
          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2"><Package className="w-4 h-4 text-cyan-400" /> Register Fixed Asset</h3>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
              <input value={assetCode} onChange={(e) => setAssetCode(e.target.value)} placeholder="Asset Code" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={assetName} onChange={(e) => setAssetName(e.target.value)} placeholder="Asset Name" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={assetCost} onChange={(e) => setAssetCost(e.target.value)} placeholder="Acquisition Cost" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={assetLife} onChange={(e) => setAssetLife(e.target.value)} placeholder="Useful Life (months)" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <button disabled={busy || !assetName} onClick={() => runAction('Register Fixed Asset', async () => { await FinanceIntelligenceService.createFixedAsset(businessId, { asset_code: assetCode, name: assetName, category: 'EQUIPMENT', acquisition_date: '2026-12-01', acquisition_cost: assetCost, salvage_value: '0.00', useful_life_months: Number(assetLife), depreciation_method: 'STRAIGHT_LINE' }); setAssetName(''); })} className="px-3 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50">
              Register Asset
            </button>
          </div>
          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap justify-between items-center gap-2">
              <h4 className="text-xs font-semibold text-slate-200 uppercase">Fixed Assets ({assets.length})</h4>
              <div className="flex items-center gap-2 text-xs">
                <input type="date" value={dispDate} onChange={(e) => setDispDate(e.target.value)} className="px-2 py-1 bg-surface-primary border border-surface-elevated rounded text-white" />
                <input value={dispProceeds} onChange={(e) => setDispProceeds(e.target.value)} placeholder="Disposal Proceeds" className="px-2 py-1 bg-surface-primary border border-surface-elevated rounded text-white w-28" />
              </div>
            </div>
            <table className="w-full text-xs text-left text-slate-300">
              <thead className="text-slate-400 border-b border-surface-elevated">
                <tr><th className="py-2">Code</th><th>Name</th><th>Status</th><th>Cost</th><th>NBV</th><th>Action</th></tr>
              </thead>
              <tbody>
                {assets.map((a) => (
                  <tr key={a.id} className="border-b border-surface-elevated/40">
                    <td className="py-2 font-mono">{a.asset_code}</td>
                    <td>{a.name}</td>
                    <td>{a.status}</td>
                    <td>{a.acquisition_cost}</td>
                    <td>{a.net_book_value}</td>
                    <td className="space-x-1">
                      {a.status === 'REGISTERED' && (
                        <button disabled={busy} onClick={() => runAction('Capitalize Asset', async () => { await FinanceIntelligenceService.capitalizeFixedAsset(businessId, a.id, { capitalization_date: a.acquisition_date }); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">Capitalize</button>
                      )}
                      {a.status === 'ACTIVE' && (
                        <>
                          <button disabled={busy} onClick={() => runAction('Depreciate Period 1', async () => { await FinanceIntelligenceService.depreciateFixedAsset(businessId, a.id, 1); })} className="px-2 py-1 rounded bg-indigo-600 text-white text-[11px]">Run P1 Depr.</button>
                          <button disabled={busy} onClick={() => runAction('Dispose Asset', async () => { await FinanceIntelligenceService.disposeFixedAsset(businessId, a.id, { disposal_date: dispDate, disposal_proceeds: dispProceeds }); })} className="px-2 py-1 rounded bg-rose-600 text-white text-[11px]">Dispose</button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* INVENTORY */}
      {activeTab === 'inventory' && (
        <div className="space-y-4">
          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2"><Warehouse className="w-4 h-4 text-cyan-400" /> Record Inventory Receipt or Adjustment Draft</h3>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-2">
              <SearchableSelect
                options={productOptions}
                value={invProdId}
                onChange={setInvProdId}
                placeholder="Select Product"
                ariaLabel="Product selector"
                testId="selector-product"
                loading={loadingLookups}
                error={error}
                emptyMessage="No active products in this business"
              />
              <input value={invQty} onChange={(e) => setInvQty(e.target.value)} placeholder="Quantity" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={invUnitCost} onChange={(e) => setInvUnitCost(e.target.value)} placeholder="Unit Cost" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input type="date" value={invMoveDate} onChange={(e) => setInvMoveDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={invAdjReason} onChange={(e) => setInvAdjReason(e.target.value)} placeholder="Reason Code" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <div className="flex gap-2">
              <button disabled={busy || !invProdId} onClick={() => runAction('Record Stock Receipt', async () => { await FinanceIntelligenceService.recordInventoryReceipt(businessId, { product_id: Number(invProdId), quantity: invQty, unit_cost: invUnitCost, movement_date: invMoveDate }); })} className="px-3 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50">Post Stock Receipt</button>
              <button disabled={busy || !invProdId} onClick={() => runAction('Create Adjustment Draft', async () => { await FinanceIntelligenceService.createInventoryAdjustment(businessId, { product_id: Number(invProdId), quantity: invQty, reason_code: invAdjReason, movement_date: invMoveDate }); })} className="px-3 py-1.5 rounded bg-indigo-600 text-xs text-white disabled:opacity-50">Draft Adjustment (Maker)</button>
            </div>
          </div>

          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-2">
            <h4 className="text-xs font-semibold text-slate-200 uppercase">Inventory Movements & Adjustments ({movements.length})</h4>
            <table className="w-full text-xs text-left text-slate-300">
              <thead className="text-slate-400 border-b border-surface-elevated">
                <tr><th className="py-2">Date</th><th>Type</th><th>Reason</th><th>Qty</th><th>Total Cost</th><th>Status</th><th>Action</th></tr>
              </thead>
              <tbody>
                {movements.map((m) => (
                  <tr key={m.id} className="border-b border-surface-elevated/40">
                    <td className="py-2">{m.movement_date}</td>
                    <td>{m.movement_type}</td>
                    <td>{m.reason_code}</td>
                    <td>{m.quantity}</td>
                    <td>{m.total_cost ?? 'UNCOSTED'}</td>
                    <td>{m.status}</td>
                    <td>
                      {m.status === 'DRAFT' && (
                        <button disabled={busy} onClick={() => runAction('Approve Adjustment', async () => { await FinanceIntelligenceService.approveInventoryAdjustment(businessId, m.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">Approve (Checker)</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* MANUAL JOURNALS */}
      {activeTab === 'journals' && (
        <div className="space-y-4">
          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <div className="flex justify-between items-center">
              <h3 className="text-sm font-semibold text-white flex items-center gap-2"><BookOpen className="w-4 h-4 text-cyan-400" /> Create Balanced Manual Journal Draft</h3>
              <span className="text-xs text-slate-400">Ledger Chain: {ledgerVerify?.status ?? 'UNKNOWN'} ({ledgerVerify?.posted_entries_count ?? 0} posted)</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-2">
              <input type="date" value={jeDate} onChange={(e) => setJeDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <SearchableSelect
                options={accountOptions}
                value={jeDebitAcct}
                onChange={setJeDebitAcct}
                placeholder="Debit Account"
                ariaLabel="Debit account selector"
                testId="selector-je-debit-account"
                loading={loadingLookups}
                error={error}
                emptyMessage="No COA accounts"
              />
              <SearchableSelect
                options={accountOptions}
                value={jeCreditAcct}
                onChange={setJeCreditAcct}
                placeholder="Credit Account"
                ariaLabel="Credit account selector"
                testId="selector-je-credit-account"
                loading={loadingLookups}
                error={error}
                emptyMessage="No COA accounts"
              />
              <input value={jeAmount} onChange={(e) => setJeAmount(e.target.value)} placeholder="Amount" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={jeDesc} onChange={(e) => setJeDesc(e.target.value)} placeholder="Description / Rationale" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <button disabled={busy || !jeDebitAcct || !jeCreditAcct || !jeDesc} onClick={() => runAction('Create Journal Draft', async () => { await FinanceIntelligenceService.createJournal(businessId, { entry_date: jeDate, accounting_date: jeDate, description: jeDesc, lines: [{ account_id: jeDebitAcct, debit_amount: jeAmount, credit_amount: '0.0000' }, { account_id: jeCreditAcct, debit_amount: '0.0000', credit_amount: jeAmount }] }); setJeDesc(''); })} className="px-3 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50">
              Save Draft Journal
            </button>
          </div>

          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-2">
            <h4 className="text-xs font-semibold text-slate-200 uppercase">General Ledger Journals ({journals.length}) | Recent Audit Events ({auditEvents.length})</h4>
            <table className="w-full text-xs text-left text-slate-300">
              <thead className="text-slate-400 border-b border-surface-elevated">
                <tr><th className="py-2">Entry #</th><th>Date</th><th>Description</th><th>Status</th><th>Action</th></tr>
              </thead>
              <tbody>
                {journals.map((j) => (
                  <tr key={j.id} className="border-b border-surface-elevated/40">
                    <td className="py-2 font-mono">{j.entry_number}</td>
                    <td>{j.accounting_date}</td>
                    <td>{j.description}</td>
                    <td>{j.status}</td>
                    <td className="space-x-1">
                      {j.status === 'DRAFT' && (
                        <button disabled={busy} onClick={() => runAction('Post Journal', async () => { await FinanceIntelligenceService.postJournal(businessId, j.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">Post (Checker)</button>
                      )}
                      {j.status === 'POSTED' && (
                        <button disabled={busy} onClick={() => runAction('Reverse Journal', async () => { await FinanceIntelligenceService.reverseJournal(businessId, j.id, 'Owner-authorized reversal'); })} className="px-2 py-1 rounded bg-amber-600 text-white text-[11px]">Reverse</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* PERIOD CLOSE */}
      {activeTab === 'periods' && (
        <div className="space-y-4">
          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white">Accounting Periods ({periods.length})</h3>
            <input value={periodReason} onChange={(e) => setPeriodReason(e.target.value)} placeholder="Close / Reopen Audit Rationale" className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            <table className="w-full text-xs text-left text-slate-300">
              <thead className="text-slate-400 border-b border-surface-elevated">
                <tr><th className="py-2">Period</th><th>Start</th><th>End</th><th>Status</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {periods.map((p) => (
                  <tr key={p.id} className="border-b border-surface-elevated/40">
                    <td className="py-2 font-mono">{p.period_code}</td>
                    <td>{p.start_date}</td>
                    <td>{p.end_date}</td>
                    <td>{p.is_closed ? 'CLOSED' : 'OPEN'}</td>
                    <td className="space-x-1">
                      <button disabled={busy} onClick={() => runAction('Run Pre-Close Checks', async () => { setPreCloseChecks(await FinanceIntelligenceService.getPreCloseChecks(businessId, p.id)); })} className="px-2 py-1 rounded bg-slate-700 text-white text-[11px]">Pre-Close Checks</button>
                      {!p.is_closed ? (
                        <button disabled={busy} onClick={() => runAction('Close Period', async () => { await FinanceIntelligenceService.closePeriod(businessId, p.id, periodReason); })} className="inline-flex items-center gap-1 px-2 py-1 rounded bg-rose-600 text-white text-[11px]"><Lock className="w-3 h-3" /> Close</button>
                      ) : (
                        <button disabled={busy} onClick={() => runAction('Reopen Period', async () => { await FinanceIntelligenceService.reopenPeriod(businessId, p.id, periodReason); })} className="inline-flex items-center gap-1 px-2 py-1 rounded bg-amber-600 text-white text-[11px]"><Unlock className="w-3 h-3" /> Reopen</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {preCloseChecks && (
              <div className="p-3 bg-surface-primary border border-surface-elevated rounded space-y-2 text-xs">
                <div className="font-semibold text-slate-200">Pre-Close Readiness Checks</div>
                {Array.isArray((preCloseChecks as Record<string, unknown>).checks) ? (
                  <table className="w-full text-xs text-start">
                    <thead className="text-slate-400 border-b border-surface-elevated">
                      <tr>
                        <th className="py-1.5 font-medium">Check</th>
                        <th className="py-1.5 font-medium">Status</th>
                        <th className="py-1.5 font-medium">Detail</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-surface-elevated text-slate-300">
                      {((preCloseChecks as Record<string, unknown>).checks as Array<Record<string, unknown>>).map((chk, idx) => (
                        <tr key={idx}>
                          <td className="py-1.5 font-mono text-[11px]">{String(chk.name || chk.check || chk.code || `Check ${idx + 1}`)}</td>
                          <td className="py-1.5 font-mono text-[11px]">{String(chk.status || (chk.passed ? 'PASS' : 'WARNING'))}</td>
                          <td className="py-1.5 text-slate-400">{String(chk.message || chk.detail || '—')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {Object.entries(preCloseChecks as Record<string, unknown>).map(([k, v]) => (
                      <div key={k} className="p-2 rounded bg-void border border-surface-elevated">
                        <dt className="font-mono text-[10px] uppercase text-slate-400">{k.replace(/_/g, ' ')}</dt>
                        <dd className="text-slate-200 mt-0.5 tabular-nums">{v === null || v === undefined ? '—' : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : Array.isArray(v) ? `${v.length} item(s)` : String(v)}</dd>
                      </div>
                    ))}
                  </dl>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ACCRUALS & PREPAYMENTS */}
      {activeTab === 'accruals' && (
        <div className="space-y-4">
          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2"><CalendarClock className="w-4 h-4 text-cyan-400" /> Create Accrual or Prepayment Schedule</h3>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
              <select value={schedType} onChange={(e) => setSchedType(e.target.value as 'ACCRUAL' | 'PREPAYMENT')} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white">
                <option value="ACCRUAL">ACCRUAL (with T+1 Reversal)</option>
                <option value="PREPAYMENT">PREPAYMENT (Multi-Period Amortization)</option>
              </select>
              <input value={schedDesc} onChange={(e) => setSchedDesc(e.target.value)} placeholder="Description" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={schedAmount} onChange={(e) => setSchedAmount(e.target.value)} placeholder="Total Amount" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={schedEvidence} onChange={(e) => setSchedEvidence(e.target.value)} placeholder="Evidence Ref (mandatory)" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input type="date" value={schedDate} onChange={(e) => setSchedDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={schedPeriods} onChange={(e) => setSchedPeriods(e.target.value)} placeholder="Periods" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <SearchableSelect
                options={accountOptions}
                value={schedPlAcct}
                onChange={setSchedPlAcct}
                placeholder="P&L Account"
                ariaLabel="P&L account selector"
                testId="selector-accrual-pl-account"
                loading={loadingLookups}
                error={error}
                emptyMessage="No COA accounts"
              />
              <SearchableSelect
                options={accountOptions}
                value={schedBsAcct}
                onChange={setSchedBsAcct}
                placeholder="Balance Sheet Account"
                ariaLabel="Balance sheet account selector"
                testId="selector-accrual-bs-account"
                loading={loadingLookups}
                error={error}
                emptyMessage="No COA accounts"
              />
            </div>
            <button disabled={busy || !schedDesc || !schedEvidence || !schedPlAcct || !schedBsAcct} onClick={() => runAction('Create Schedule', async () => { await FinanceIntelligenceService.createAccrualSchedule(businessId, { schedule_type: schedType, description: schedDesc, total_amount: schedAmount, start_date: schedDate, periods_count: Number(schedPeriods), pl_account_id: schedPlAcct, bs_account_id: schedBsAcct, evidence_reference: schedEvidence }); setSchedDesc(''); })} className="px-3 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50">
              Create Schedule Draft
            </button>
          </div>

          <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
            <h4 className="text-xs font-semibold text-slate-200 uppercase">Accrual & Prepayment Schedules ({schedules.length})</h4>
            {schedules.map((s) => (
              <div key={s.id} className="p-3 bg-surface-primary border border-surface-elevated rounded-lg space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-semibold text-white">{s.schedule_type}: {s.description} ({s.total_amount} {s.currency})</span>
                  <div className="flex items-center gap-2">
                    <span className="text-slate-400">{s.status}</span>
                    {s.status === 'DRAFT' && (
                      <button disabled={busy} onClick={() => runAction('Approve Schedule', async () => { await FinanceIntelligenceService.approveAccrualSchedule(businessId, s.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">Approve (Checker)</button>
                    )}
                  </div>
                </div>
                <div className="space-y-1">
                  {(s.lines || []).map((ln: any) => (
                    <div key={ln.id} className="flex justify-between items-center text-[11px] text-slate-300 border-t border-surface-elevated/40 pt-1">
                      <span>P{ln.period_number} ({ln.recognition_date}) — {ln.amount} — {ln.status}</span>
                      <div className="space-x-1">
                        {ln.status === 'PENDING' && s.status === 'ACTIVE' && (
                          <button disabled={busy} onClick={() => runAction('Post Line', async () => { await FinanceIntelligenceService.postAccrualLine(businessId, ln.id); })} className="px-2 py-0.5 rounded bg-cyan-600 text-white">Post GL</button>
                        )}
                        {ln.status === 'POSTED' && s.schedule_type === 'ACCRUAL' && (
                          <button disabled={busy} onClick={() => runAction('T+1 Reverse Accrual', async () => { await FinanceIntelligenceService.reverseAccrualLine(businessId, ln.id); })} className="px-2 py-0.5 rounded bg-amber-600 text-white">Reverse (T+1)</button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
