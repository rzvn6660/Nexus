import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  History,
  RefreshCw,
  Search,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { BatchAllocationResult, PaymentQueueItem } from '../../types/financeIntelligence';

export interface OpenDocumentItem {
  id: string;
  document_number: string;
  document_date: string;
  status: string;
  currency: string;
  total_amount: string;
  balance_due: string;
}

interface PaymentQueueAndAllocationPanelProps {
  mode: 'receivables' | 'payables';
  businessId: string;
  openDocuments: OpenDocumentItem[];
  preselectedDocId?: string;
  onActionComplete?: () => Promise<void> | void;
}

export const PaymentQueueAndAllocationPanel: React.FC<PaymentQueueAndAllocationPanelProps> = ({
  mode,
  businessId,
  openDocuments,
  preselectedDocId,
  onActionComplete,
}) => {
  const isAR = mode === 'receivables';
  const docLabel = isAR ? 'Invoice' : 'Vendor Bill';
  const partyLabel = isAR ? 'Customer' : 'Supplier';

  const [queue, setQueue] = useState<PaymentQueueItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>('AWAITING_REVIEW');
  const [search, setSearch] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [expandedAuditId, setExpandedAuditId] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState<string>('Rejected during checker review');

  // Allocation form state
  const [totalAmount, setTotalAmount] = useState<string>('100.00');
  const [paymentDate, setPaymentDate] = useState<string>('2026-12-01');
  const [paymentMethod, setPaymentMethod] = useState<string>('BANK_TRANSFER');
  const [reference, setReference] = useState<string>('');
  const [allocMap, setAllocMap] = useState<Record<string, string>>({});
  const [lastBatchResult, setLastBatchResult] = useState<BatchAllocationResult | null>(null);

  useEffect(() => {
    if (!preselectedDocId) return;
    const found = openDocuments.find((d) => d.id === preselectedDocId);
    if (found) {
      setAllocMap((prev) => ({ ...prev, [found.id]: String(found.balance_due) }));
      setTotalAmount(String(found.balance_due));
    }
  }, [preselectedDocId, openDocuments]);

  const loadQueue = useCallback(async () => {
    if (!businessId) {
      setQueue([]);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const params = {
        status: statusFilter === 'ALL' ? undefined : statusFilter,
        search: search.trim() || undefined,
      };
      const rows = isAR
        ? await FinanceIntelligenceService.listInvoicePayments(businessId, params)
        : await FinanceIntelligenceService.listBillPayments(businessId, params);
      setQueue(rows as PaymentQueueItem[]);
    } catch (err: any) {
      setError(err?.message || 'Failed to load payment queue.');
    } finally {
      setLoading(false);
    }
  }, [businessId, isAR, statusFilter, search]);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  const activeAllocations = useMemo(() => {
    return openDocuments
      .map((doc) => {
        const raw = allocMap[doc.id] || '';
        const amt = Number(raw);
        return { doc, raw, amt: Number.isFinite(amt) ? amt : 0 };
      })
      .filter((x) => x.amt > 0);
  }, [openDocuments, allocMap]);

  const allocatedTotal = useMemo(
    () => activeAllocations.reduce((sum, x) => sum + x.amt, 0),
    [activeAllocations]
  );
  const receiptTotalNum = Number(totalAmount) || 0;
  const unappliedBalance = Math.max(0, receiptTotalNum - allocatedTotal);
  const distinctCurrencies = useMemo(
    () => Array.from(new Set(activeAllocations.map((x) => x.doc.currency))),
    [activeAllocations]
  );
  const hasCurrencyMismatch = distinctCurrencies.length > 1;
  const hasDocOverAllocation = activeAllocations.some(
    (x) => x.amt > Number(x.doc.balance_due)
  );
  const hasTotalOverAllocation = allocatedTotal > receiptTotalNum;

  const handleStageAllocations = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!businessId || activeAllocations.length === 0) return;
    if (hasCurrencyMismatch || hasDocOverAllocation || hasTotalOverAllocation) return;

    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const payload = {
        total_amount: totalAmount,
        payment_date: paymentDate,
        payment_method: paymentMethod,
        reference: reference.trim() || null,
        allocations: activeAllocations.map((x) =>
          isAR
            ? { invoice_id: x.doc.id, amount: x.raw }
            : { bill_id: x.doc.id, amount: x.raw }
        ),
      };
      const res = (isAR
        ? await FinanceIntelligenceService.allocateInvoicePayments(businessId, payload)
        : await FinanceIntelligenceService.allocateBillPayments(
            businessId,
            payload
          )) as BatchAllocationResult;
      setLastBatchResult(res);
      setAllocMap({});
      setNotice(
        `Staged ${res.payments.length} ${isAR ? 'receipt' : 'payment'} draft(s) (${res.reconciliation_status}).`
      );
      await loadQueue();
      if (onActionComplete) await onActionComplete();
    } catch (err: any) {
      setError(err?.message || 'Failed to stage payment allocations.');
    } finally {
      setBusy(false);
    }
  };

  const runQueueAction = async (label: string, fn: () => Promise<any>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      setNotice(`${label} completed.`);
      await loadQueue();
      if (onActionComplete) await onActionComplete();
    } catch (err: any) {
      setError(err?.message || `${label} failed.`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4" data-testid={`payment-queue-panel-${mode}`}>
      {/* MULTI-DOCUMENT ALLOCATION STAGING */}
      <form
        onSubmit={handleStageAllocations}
        className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white">
            {isAR
              ? 'Stage AR Receipt & Multi-Invoice Allocation (Maker)'
              : 'Stage AP Bill Payment & Multi-Bill Allocation (Maker)'}
          </h3>
          <span className="text-[11px] font-mono text-slate-400">
            Allocated: {allocatedTotal.toFixed(2)} · Unapplied: {unappliedBalance.toFixed(2)}
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
          <input
            required
            type="number"
            step="0.01"
            min="0.01"
            value={totalAmount}
            onChange={(e) => setTotalAmount(e.target.value)}
            placeholder="Total Payment Amount"
            data-testid={`alloc-total-${mode}`}
            className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
          />
          <input
            required
            type="date"
            value={paymentDate}
            onChange={(e) => setPaymentDate(e.target.value)}
            className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
          />
          <select
            value={paymentMethod}
            onChange={(e) => setPaymentMethod(e.target.value)}
            className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
          >
            <option value="BANK_TRANSFER">Bank Transfer</option>
            <option value="CASH">Cash</option>
            <option value="CHEQUE">Cheque</option>
            <option value="CREDIT_CARD">Credit Card</option>
          </select>
          <input
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            placeholder="Bank / Remittance Reference"
            className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
          />
        </div>

        {openDocuments.length === 0 ? (
          <p className="text-xs text-slate-400">
            No open {docLabel.toLowerCase()}s available for allocation.
          </p>
        ) : (
          <div className="overflow-x-auto border border-surface-elevated/60 rounded-lg">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="bg-surface-elevated/30 text-slate-400">
                <tr>
                  <th className="py-2 px-3">{docLabel} #</th>
                  <th className="px-3">Date</th>
                  <th className="px-3">Status</th>
                  <th className="px-3 text-right">Balance Due</th>
                  <th className="px-3 text-right">Allocate Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/40">
                {openDocuments.map((doc) => (
                  <tr key={doc.id}>
                    <td className="py-2 px-3 font-mono text-cyan-300">{doc.document_number}</td>
                    <td className="px-3">{doc.document_date}</td>
                    <td className="px-3">{doc.status}</td>
                    <td className="px-3 text-right font-mono">
                      {doc.balance_due} {doc.currency}
                    </td>
                    <td className="px-3 text-right">
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        max={doc.balance_due}
                        value={allocMap[doc.id] || ''}
                        onChange={(e) =>
                          setAllocMap((prev) => ({ ...prev, [doc.id]: e.target.value }))
                        }
                        placeholder="0.00"
                        data-testid={`alloc-input-${doc.document_number}`}
                        className="w-28 px-2 py-1 bg-surface-primary border border-surface-elevated rounded text-right text-xs text-white font-mono"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {(hasCurrencyMismatch || hasDocOverAllocation || hasTotalOverAllocation) && (
          <div className="p-2.5 rounded bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {hasCurrencyMismatch && 'Selected documents must share the same currency. '}
            {hasDocOverAllocation && `Allocation cannot exceed a ${docLabel.toLowerCase()} balance due. `}
            {hasTotalOverAllocation && 'Allocated total cannot exceed the total payment amount.'}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="submit"
            disabled={
              busy ||
              activeAllocations.length === 0 ||
              hasCurrencyMismatch ||
              hasDocOverAllocation ||
              hasTotalOverAllocation
            }
            data-testid={`stage-allocation-btn-${mode}`}
            className="px-3.5 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-xs text-white font-medium"
          >
            Stage Draft Allocation ({activeAllocations.length})
          </button>

          {lastBatchResult && (
            <span className="text-xs text-emerald-300 font-mono">
              {lastBatchResult.reconciliation_status}: {lastBatchResult.allocated_total} /{' '}
              {lastBatchResult.total_payment_amount} {lastBatchResult.currency}
            </span>
          )}
        </div>
      </form>

      {/* PERSISTENT PENDING PAYMENT QUEUE */}
      <div className="bg-surface-card border border-surface-elevated/60 rounded-xl p-4 space-y-3">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Clock className="w-4 h-4 text-cyan-400" />
              {isAR ? 'Customer Receipts Review Queue' : 'Supplier Payments Review Queue'}
            </h3>
            <p className="text-xs text-slate-400">
              Persistent Maker/Checker queue across reloads with RBAC &amp; Segregation of Duties enforcement.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 bg-surface-primary border border-surface-elevated rounded px-2.5 py-1 text-xs">
              <Search className="w-3.5 h-3.5 text-slate-400" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search payment #, doc #, party"
                data-testid={`queue-search-${mode}`}
                className="bg-transparent text-white focus:outline-none text-xs w-44"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              data-testid={`queue-status-filter-${mode}`}
              className="px-2.5 py-1 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            >
              <option value="AWAITING_REVIEW">Awaiting Review (Draft + Pending)</option>
              <option value="PENDING_APPROVAL">Pending Approval</option>
              <option value="DRAFT">Draft Only</option>
              <option value="POSTED">Posted</option>
              <option value="REJECTED">Rejected</option>
              <option value="ALL">All Statuses</option>
            </select>
            <button
              type="button"
              onClick={() => loadQueue()}
              disabled={loading}
              className="px-2.5 py-1 rounded bg-surface-elevated text-xs text-slate-200 inline-flex items-center gap-1"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span className="text-slate-400">Rejection rationale:</span>
          <input
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="Reason for rejection"
            className="flex-1 max-w-sm px-2.5 py-1 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
          />
        </div>

        {notice && (
          <div className="p-2.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{notice}</span>
          </div>
        )}
        {error && (
          <div className="p-2.5 rounded bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-slate-300 min-w-[780px]">
            <thead className="border-b border-surface-elevated text-slate-400">
              <tr>
                <th className="py-2">Payment #</th>
                <th>{partyLabel}</th>
                <th>{docLabel} #</th>
                <th>Date</th>
                <th className="text-right">Amount</th>
                <th>Status</th>
                <th>Maker / Checker</th>
                <th className="text-right">Review Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-elevated/40">
              {queue.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-6 text-center text-slate-400">
                    No {isAR ? 'customer receipts' : 'supplier payments'} match the current filter.
                  </td>
                </tr>
              ) : (
                queue.map((item) => {
                  const docNum = isAR ? item.invoice_number : item.bill_number;
                  const party = isAR ? item.customer_name : item.supplier_name;
                  const checker = isAR ? item.verified_by : item.authorized_by;
                  const canApprove = item.status === 'DRAFT' || item.status === 'PENDING_APPROVAL';
                  return (
                    <React.Fragment key={item.id}>
                      <tr data-testid={`queue-row-${item.payment_number}`}>
                        <td className="py-2 font-mono text-cyan-300">{item.payment_number}</td>
                        <td>{party}</td>
                        <td className="font-mono">{docNum}</td>
                        <td>{item.payment_date}</td>
                        <td className="text-right font-mono">
                          {item.amount} {item.currency}
                        </td>
                        <td>{item.status}</td>
                        <td className="text-[11px] text-slate-400">
                          M: {item.created_by || '—'}
                          {checker ? ` · C: ${checker}` : ''}
                        </td>
                        <td className="text-right space-x-1">
                          {item.status === 'DRAFT' && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                runQueueAction('Submit Payment', () =>
                                  isAR
                                    ? FinanceIntelligenceService.submitInvoicePayment(businessId, item.id)
                                    : FinanceIntelligenceService.submitBillPayment(businessId, item.id)
                                )
                              }
                              className="px-2 py-1 rounded bg-indigo-600 text-white text-[11px]"
                            >
                              Submit
                            </button>
                          )}
                          {canApprove && (
                            <>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  runQueueAction('Approve & Post GL', () =>
                                    isAR
                                      ? FinanceIntelligenceService.verifyInvoicePayment(businessId, item.id)
                                      : FinanceIntelligenceService.authorizeBillPayment(businessId, item.id)
                                  )
                                }
                                className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px] inline-flex items-center gap-1"
                              >
                                <ShieldCheck className="w-3 h-3" /> Approve &amp; Post
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  runQueueAction('Reject Payment', () =>
                                    isAR
                                      ? FinanceIntelligenceService.rejectInvoicePayment(
                                          businessId,
                                          item.id,
                                          rejectReason || 'Rejected'
                                        )
                                      : FinanceIntelligenceService.rejectBillPayment(
                                          businessId,
                                          item.id,
                                          rejectReason || 'Rejected'
                                        )
                                  )
                                }
                                className="px-2 py-1 rounded bg-rose-600 text-white text-[11px] inline-flex items-center gap-1"
                              >
                                <XCircle className="w-3 h-3" /> Reject
                              </button>
                            </>
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedAuditId(expandedAuditId === item.id ? null : item.id)
                            }
                            className="px-2 py-1 rounded bg-surface-elevated text-slate-200 text-[11px] inline-flex items-center gap-1"
                          >
                            <History className="w-3 h-3" /> Audit ({item.audit_history?.length || 0})
                          </button>
                        </td>
                      </tr>
                      {expandedAuditId === item.id && (
                        <tr>
                          <td colSpan={8} className="p-3 bg-surface-primary/60 text-[11px] text-slate-300">
                            {item.audit_history?.length ? (
                              <ul className="space-y-1">
                                {item.audit_history.map((ev) => (
                                  <li key={ev.id} className="flex flex-wrap gap-2 font-mono">
                                    <span className="text-cyan-300">{ev.event_category}</span>
                                    <span>by {ev.actor_id} ({ev.actor_role})</span>
                                    <span className="text-slate-400">{ev.event_timestamp}</span>
                                    {ev.rationale && <span className="text-amber-300">— {ev.rationale}</span>}
                                  </li>
                                ))}
                              </ul>
                            ) : (
                              <span className="text-slate-400">No audit events recorded yet.</span>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
