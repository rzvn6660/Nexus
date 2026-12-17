import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileText,
  RefreshCw,
  Search,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { SearchableSelect, SearchableSelectOption } from '../common/SearchableSelect';

interface InvoiceManagementWorkspaceProps {
  businessId: string;
}

const STATUS_OPTIONS = ['ALL', 'DRAFT', 'ISSUED', 'PARTIALLY_PAID', 'PAID', 'OVERDUE', 'VOIDED'];
const PAGE_SIZE = 20;

export const InvoiceManagementWorkspace: React.FC<InvoiceManagementWorkspaceProps> = ({
  businessId,
}) => {
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [customers, setCustomers] = useState<Array<Record<string, any>>>([]);
  const [invoices, setInvoices] = useState<Array<Record<string, any>>>([]);
  const [selectedInvoice, setSelectedInvoice] = useState<Record<string, any> | null>(null);
  const [statement, setStatement] = useState<Record<string, any> | null>(null);

  // Filters & pagination
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [sortBy, setSortBy] = useState('invoice_date');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [offset, setOffset] = useState(0);

  // Create invoice form
  const [cCustomerId, setCCustomerId] = useState('');
  const [cDate, setCDate] = useState('2027-01-15');
  const [cDueDate, setCDueDate] = useState('2027-02-14');
  const [cTerms, setCTerms] = useState('NET_30');
  const [cDesc, setCDesc] = useState('');
  const [cQty, setCQty] = useState('1');
  const [cPrice, setCPrice] = useState('100.00');
  const [cTaxRate, setCTaxRate] = useState('0.05');

  // Edit DRAFT invoice form
  const [editingId, setEditingId] = useState<string | null>(null);
  const [eDueDate, setEDueDate] = useState('');
  const [eNotes, setENotes] = useState('');
  const [eDesc, setEDesc] = useState('');
  const [eQty, setEQty] = useState('');
  const [ePrice, setEPrice] = useState('');
  const [eTaxRate, setETaxRate] = useState('0.05');

  // Payment staging form
  const [payAmount, setPayAmount] = useState('');
  const [payDate, setPayDate] = useState('2027-01-20');
  const [payMethod, setPayMethod] = useState('BANK_TRANSFER');

  // Cancel / reverse reason
  const [actionReason, setActionReason] = useState('');

  const loadData = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [custs, invs] = await Promise.all([
        FinanceIntelligenceService.listCustomers(businessId),
        FinanceIntelligenceService.listInvoicesFiltered(businessId, {
          search: search.trim() || undefined,
          status: statusFilter,
          sort_by: sortBy,
          sort_dir: sortDir,
          offset,
          limit: PAGE_SIZE,
        }),
      ]);
      setCustomers(custs);
      setInvoices(invs);
    } catch (err: any) {
      setError(err?.message || 'Failed to load invoices.');
    } finally {
      setLoading(false);
    }
  }, [businessId, search, statusFilter, sortBy, sortDir, offset]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const customerOptions = useMemo<SearchableSelectOption[]>(
    () =>
      customers.map((c) => ({
        value: String(c.id),
        label: `${c.customer_code} — ${c.name}`,
      })),
    [customers]
  );

  if (!businessId) {
    return (
      <div
        data-testid="invoice-business-required"
        className="p-6 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 flex items-start gap-3"
      >
        <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <h3 className="text-sm font-semibold text-amber-100">Active Business Selection Required</h3>
          <p className="text-xs text-amber-200/80 mt-1">
            Select or onboard a business workspace before managing invoices and customer statements.
          </p>
        </div>
      </div>
    );
  }

  const runAction = async (label: string, fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      setNotice(`${label} completed.`);
      await loadData();
    } catch (err: any) {
      setError(err?.message || `${label} failed.`);
    } finally {
      setBusy(false);
    }
  };

  const openDetail = async (invoiceId: string) => {
    setBusy(true);
    setError(null);
    try {
      const detail = await FinanceIntelligenceService.getInvoice(businessId, invoiceId);
      setSelectedInvoice(detail);
      setPayAmount(detail.balance_due || '');
      if (detail.customer_id) {
        const stmt = await FinanceIntelligenceService.getCustomerStatement(
          businessId,
          Number(detail.customer_id)
        );
        setStatement(stmt);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to load invoice details.');
    } finally {
      setBusy(false);
    }
  };

  const startEdit = (inv: Record<string, any>) => {
    if (inv.status !== 'DRAFT') return;
    const first = Array.isArray(inv.lines) && inv.lines.length > 0 ? inv.lines[0] : {};
    setEditingId(inv.id);
    setEDueDate(String(inv.due_date || ''));
    setENotes(String(inv.notes || ''));
    setEDesc(String(first.description || ''));
    setEQty(String(first.quantity || '1'));
    setEPrice(String(first.unit_price || '0.00'));
    setETaxRate(String(first.tax_rate || '0.05'));
  };

  return (
    <div data-testid="invoice-workspace" className="space-y-5">
      <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
            <FileText className="w-4 h-4 text-cyan-400" />
            Invoice Lifecycle &amp; Receivables
          </h2>
          <p className="text-xs text-slate-400">
            Create, edit, issue (Maker/Checker), cancel/reverse, allocate payments, and inspect customer statements.
          </p>
        </div>
        <button
          type="button"
          onClick={() => loadData()}
          disabled={loading || busy}
          className="px-3 py-1.5 rounded bg-surface-elevated text-xs text-slate-200 inline-flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {notice && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Create Standalone Draft Invoice */}
      <div className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-3">
        <h3 className="text-sm font-semibold text-white">Create Draft Invoice</h3>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
          <SearchableSelect
            options={customerOptions}
            value={cCustomerId}
            onChange={setCCustomerId}
            placeholder="Select Customer"
            ariaLabel="Invoice customer selector"
            testId="inv-customer-select"
          />
          <input type="date" aria-label="Invoice date" value={cDate} onChange={(e) => setCDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
          <input type="date" aria-label="Due date" value={cDueDate} onChange={(e) => setCDueDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
          <select aria-label="Payment terms" value={cTerms} onChange={(e) => setCTerms(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white">
            <option value="DUE_ON_RECEIPT">DUE_ON_RECEIPT</option>
            <option value="NET_15">NET_15</option>
            <option value="NET_30">NET_30</option>
            <option value="NET_60">NET_60</option>
          </select>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
          <input aria-label="Invoice line description" value={cDesc} onChange={(e) => setCDesc(e.target.value)} placeholder="Line Description" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
          <input aria-label="Invoice quantity" value={cQty} onChange={(e) => setCQty(e.target.value)} placeholder="Qty" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
          <input aria-label="Invoice unit price" value={cPrice} onChange={(e) => setCPrice(e.target.value)} placeholder="Unit Price" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
          <input aria-label="Invoice tax rate" value={cTaxRate} onChange={(e) => setCTaxRate(e.target.value)} placeholder="Tax Rate (e.g. 0.05)" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
        </div>
        <button
          type="button"
          disabled={busy || !cCustomerId || !cDesc.trim()}
          data-testid="create-invoice-btn"
          onClick={() =>
            runAction('Create Draft Invoice', async () => {
              await FinanceIntelligenceService.createInvoice(businessId, {
                customer_id: Number(cCustomerId),
                invoice_date: cDate,
                due_date: cDueDate,
                payment_terms: cTerms,
                lines: [{ description: cDesc.trim(), quantity: cQty, unit_price: cPrice, tax_rate: cTaxRate }],
              });
              setCDesc('');
            })
          }
          className="px-3.5 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50"
        >
          Create Draft Invoice
        </button>
      </div>

      {/* Filters & Invoice List */}
      <div className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-3 overflow-x-auto">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2" />
              <input
                aria-label="Search invoices"
                value={search}
                onChange={(e) => {
                  setOffset(0);
                  setSearch(e.target.value);
                }}
                placeholder="Search invoice # or customer"
                className="pl-8 pr-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
            </div>
            <select
              aria-label="Filter invoice status"
              value={statusFilter}
              onChange={(e) => {
                setOffset(0);
                setStatusFilter(e.target.value);
              }}
              className="px-2.5 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            >
              {STATUS_OPTIONS.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <select
              aria-label="Sort invoices"
              value={`${sortBy}:${sortDir}`}
              onChange={(e) => {
                const [col, dir] = e.target.value.split(':');
                setSortBy(col);
                setSortDir((dir as 'asc' | 'desc') || 'desc');
              }}
              className="px-2.5 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            >
              <option value="invoice_date:desc">Newest Date</option>
              <option value="invoice_date:asc">Oldest Date</option>
              <option value="due_date:asc">Due Date (Earliest)</option>
              <option value="total_amount:desc">Highest Total</option>
            </select>
          </div>
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <button
              type="button"
              disabled={offset === 0 || loading}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              className="px-2.5 py-1 rounded bg-surface-elevated text-slate-200 disabled:opacity-40"
            >
              Prev
            </button>
            <span>Offset {offset}</span>
            <button
              type="button"
              disabled={invoices.length < PAGE_SIZE || loading}
              onClick={() => setOffset(offset + PAGE_SIZE)}
              className="px-2.5 py-1 rounded bg-surface-elevated text-slate-200 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>

        {loading ? (
          <p className="text-xs text-slate-400">Loading invoices...</p>
        ) : invoices.length === 0 ? (
          <p data-testid="invoices-empty" className="text-xs text-slate-400">
            No invoices match the current filter.
          </p>
        ) : (
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="border-b border-surface-elevated text-slate-400">
              <tr>
                <th className="py-2">Invoice #</th>
                <th>Customer</th>
                <th>Date</th>
                <th>Due</th>
                <th>Status</th>
                <th>Total</th>
                <th>Balance Due</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {invoices.map((inv) => (
                <tr key={inv.id} className="border-b border-surface-elevated/40">
                  <td className="py-2 font-mono">{inv.invoice_number}</td>
                  <td>{inv.customer_name || inv.customer_id}</td>
                  <td>{inv.invoice_date}</td>
                  <td>{inv.due_date}</td>
                  <td>{inv.status}</td>
                  <td>{inv.total_amount} {inv.currency}</td>
                  <td>{inv.balance_due} {inv.currency}</td>
                  <td className="space-x-1">
                    <button
                      type="button"
                      data-testid={`view-invoice-${inv.id}`}
                      onClick={() => openDetail(inv.id)}
                      className="px-2 py-1 rounded bg-surface-elevated text-slate-200 text-[11px] inline-flex items-center gap-1"
                    >
                      <Eye className="w-3 h-3" /> Detail
                    </button>
                    {inv.status === 'DRAFT' && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          runAction('Issue Invoice', async () => {
                            await FinanceIntelligenceService.issueInvoice(businessId, inv.id);
                          })
                        }
                        className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]"
                      >
                        Issue
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Selected Invoice Detail & Edit / Cancel / Reverse / Payment */}
      {selectedInvoice && (
        <div data-testid="invoice-detail-panel" className="p-4 rounded-xl bg-surface border border-cyan-500/40 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h4 className="text-sm font-semibold text-white">
                {selectedInvoice.invoice_number} ({selectedInvoice.status})
              </h4>
              <p className="text-xs text-slate-400">
                Customer: {selectedInvoice.customer_name || selectedInvoice.customer_id} · Total: {selectedInvoice.total_amount} {selectedInvoice.currency} · Balance Due: {selectedInvoice.balance_due} {selectedInvoice.currency}
              </p>
            </div>
            <div className="flex gap-2">
              {selectedInvoice.status === 'DRAFT' && (
                <button
                  type="button"
                  data-testid="edit-draft-invoice-btn"
                  onClick={() => startEdit(selectedInvoice)}
                  className="px-2.5 py-1 rounded bg-slate-700 text-xs text-white"
                >
                  Edit Draft
                </button>
              )}
              <button
                type="button"
                onClick={() => setSelectedInvoice(null)}
                className="px-2.5 py-1 rounded bg-surface-elevated text-xs text-slate-300"
              >
                Close
              </button>
            </div>
          </div>

          {editingId === selectedInvoice.id && selectedInvoice.status === 'DRAFT' && (
            <div data-testid="edit-draft-invoice-form" className="p-3 rounded-lg bg-surface-primary border border-surface-elevated space-y-2">
              <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                <input type="date" aria-label="Edit due date" value={eDueDate} onChange={(e) => setEDueDate(e.target.value)} className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit line description" value={eDesc} onChange={(e) => setEDesc(e.target.value)} placeholder="Description" className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit quantity" value={eQty} onChange={(e) => setEQty(e.target.value)} placeholder="Qty" className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit unit price" value={ePrice} onChange={(e) => setEPrice(e.target.value)} placeholder="Unit Price" className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                <input aria-label="Edit tax rate" value={eTaxRate} onChange={(e) => setETaxRate(e.target.value)} placeholder="Tax Rate" className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit notes" value={eNotes} onChange={(e) => setENotes(e.target.value)} placeholder="Notes" className="md:col-span-2 px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  runAction('Update Draft Invoice', async () => {
                    const updated = await FinanceIntelligenceService.updateDraftInvoice(businessId, selectedInvoice.id, {
                      due_date: eDueDate,
                      notes: eNotes,
                      lines: [{ description: eDesc.trim(), quantity: eQty, unit_price: ePrice, tax_rate: eTaxRate }],
                    });
                    setEditingId(null);
                    await openDetail(updated.id);
                  })
                }
                className="px-3 py-1.5 rounded bg-cyan-600 text-xs text-white"
              >
                Save Draft Changes
              </button>
            </div>
          )}

          {(selectedInvoice.status === 'DRAFT' || selectedInvoice.status === 'ISSUED' || selectedInvoice.status === 'OVERDUE') && (
            <div className="flex flex-wrap items-center gap-2">
              <input
                aria-label="Cancellation or reversal reason"
                value={actionReason}
                onChange={(e) => setActionReason(e.target.value)}
                placeholder="Reason for cancel/reverse (min 3 chars)"
                className="px-2.5 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white min-w-[240px]"
              />
              {selectedInvoice.status === 'DRAFT' ? (
                <button
                  type="button"
                  disabled={busy || actionReason.trim().length < 3}
                  onClick={() =>
                    runAction('Cancel Draft Invoice', async () => {
                      await FinanceIntelligenceService.cancelDraftInvoice(businessId, selectedInvoice.id, actionReason.trim());
                      setActionReason('');
                      await openDetail(selectedInvoice.id);
                    })
                  }
                  className="px-3 py-1.5 rounded bg-rose-600 text-xs text-white disabled:opacity-40"
                >
                  Cancel Draft
                </button>
              ) : (
                <button
                  type="button"
                  disabled={busy || actionReason.trim().length < 3}
                  onClick={() =>
                    runAction('Reverse Issued Invoice', async () => {
                      await FinanceIntelligenceService.reverseIssuedInvoice(businessId, selectedInvoice.id, actionReason.trim());
                      setActionReason('');
                      await openDetail(selectedInvoice.id);
                    })
                  }
                  className="px-3 py-1.5 rounded bg-amber-600 text-xs text-white disabled:opacity-40"
                >
                  Reverse (GL Reversal)
                </button>
              )}
            </div>
          )}

          {(selectedInvoice.status === 'ISSUED' || selectedInvoice.status === 'PARTIALLY_PAID' || selectedInvoice.status === 'OVERDUE') && (
            <div className="p-3 rounded-lg bg-surface-primary border border-surface-elevated space-y-2">
              <h5 className="text-xs font-semibold text-slate-200">Stage Customer Payment</h5>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                <input aria-label="Payment amount" value={payAmount} onChange={(e) => setPayAmount(e.target.value)} placeholder="Amount" className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
                <input type="date" aria-label="Payment date" value={payDate} onChange={(e) => setPayDate(e.target.value)} className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white" />
                <select aria-label="Payment method" value={payMethod} onChange={(e) => setPayMethod(e.target.value)} className="px-2.5 py-1.5 bg-surface border border-surface-elevated rounded text-xs text-white">
                  <option value="BANK_TRANSFER">BANK_TRANSFER</option>
                  <option value="CASH">CASH</option>
                  <option value="CREDIT_CARD">CREDIT_CARD</option>
                  <option value="CHEQUE">CHEQUE</option>
                </select>
                <button
                  type="button"
                  disabled={busy || !payAmount}
                  onClick={() =>
                    runAction('Stage Customer Payment', async () => {
                      await FinanceIntelligenceService.draftInvoicePayment(businessId, selectedInvoice.id, {
                        payment_date: payDate,
                        amount: payAmount,
                        payment_method: payMethod,
                      });
                      await openDetail(selectedInvoice.id);
                    })
                  }
                  className="px-3 py-1.5 rounded bg-indigo-600 text-xs text-white disabled:opacity-40"
                >
                  Stage Payment Draft
                </button>
              </div>
            </div>
          )}

          {statement && (
            <div data-testid="customer-statement-panel" className="p-3 rounded-lg bg-surface-primary border border-surface-elevated text-xs text-slate-300 space-y-1">
              <div className="font-semibold text-white">Customer Account Statement</div>
              <div>
                Total Billed: {statement.total_invoiced ?? statement.total_billed ?? '0.0000'} · Total Paid: {statement.total_paid ?? '0.0000'} · Outstanding: {statement.outstanding_balance ?? statement.balance_due ?? '0.0000'}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
