import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CreditCard,
  FileCheck,
  FileText,
  History,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Wallet,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';

export type FinanceOpsTab = 'credit_notes' | 'customer_advances' | 'vendor_prepayments';

interface FinanceOperationsWorkspaceProps {
  businessId: string;
  activeTab: FinanceOpsTab;
}

export const FinanceOperationsWorkspace: React.FC<FinanceOperationsWorkspaceProps> = ({
  businessId,
  activeTab,
}) => {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(0);
  const pageSize = 20;

  const [customers, setCustomers] = useState<Array<Record<string, any>>>([]);
  const [suppliers, setSuppliers] = useState<Array<Record<string, any>>>([]);
  const [invoices, setInvoices] = useState<Array<Record<string, any>>>([]);
  const [bills, setBills] = useState<Array<Record<string, any>>>([]);

  const [creditNotes, setCreditNotes] = useState<Array<Record<string, any>>>([]);
  const [creditNotesTotal, setCreditNotesTotal] = useState(0);
  const [advances, setAdvances] = useState<Array<Record<string, any>>>([]);
  const [advancesTotal, setAdvancesTotal] = useState(0);
  const [prepayments, setPrepayments] = useState<Array<Record<string, any>>>([]);
  const [prepaymentsTotal, setPrepaymentsTotal] = useState(0);

  const [selectedDetail, setSelectedDetail] = useState<Record<string, any> | null>(null);
  const [statementData, setStatementData] = useState<Record<string, any> | null>(null);

  // Credit Note Form State
  const [editingCnId, setEditingCnId] = useState<string | null>(null);
  const [cnCustomerId, setCnCustomerId] = useState('');
  const [cnInvoiceId, setCnInvoiceId] = useState('');
  const [cnDate, setCnDate] = useState(new Date().toISOString().slice(0, 10));
  const [cnCurrency, setCnCurrency] = useState('AED');
  const [cnReason, setCnReason] = useState('');
  const [cnLineDesc, setCnLineDesc] = useState('');
  const [cnLineQty, setCnLineQty] = useState('1');
  const [cnLinePrice, setCnLinePrice] = useState('');
  const [cnLineTaxRate, setCnLineTaxRate] = useState('0.05');

  // Advance / Prepayment Form State
  const [partyId, setPartyId] = useState('');
  const [docDate, setDocDate] = useState(new Date().toISOString().slice(0, 10));
  const [docAmount, setDocAmount] = useState('');
  const [docCurrency, setDocCurrency] = useState('AED');
  const [docMethod, setDocMethod] = useState('BANK_TRANSFER');
  const [docReference, setDocReference] = useState('');
  const [docNotes, setDocNotes] = useState('');

  // Apply / Refund Modal State
  const [applyTargetId, setApplyTargetId] = useState<string | null>(null);
  const [applyDocId, setApplyDocId] = useState('');
  const [applyAmount, setApplyAmount] = useState('');
  const [applyDate, setApplyDate] = useState(new Date().toISOString().slice(0, 10));
  const [refundTargetId, setRefundTargetId] = useState<string | null>(null);
  const [refundAmount, setRefundAmount] = useState('');
  const [refundReason, setRefundReason] = useState('');

  const loadReferenceData = useCallback(async () => {
    if (!businessId) return;
    try {
      const [custs, sups, invRes, billRes] = await Promise.all([
        FinanceIntelligenceService.listCustomers(businessId),
        FinanceIntelligenceService.listSuppliers(businessId),
        FinanceIntelligenceService.listInvoices(businessId),
        FinanceIntelligenceService.listVendorBills(businessId),
      ]);
      setCustomers(Array.isArray(custs) ? custs : []);
      setSuppliers(Array.isArray(sups) ? sups : []);
      setInvoices(Array.isArray(invRes) ? invRes : []);
      setBills(Array.isArray(billRes) ? billRes : []);
    } catch {
      // Non-fatal; primary tab load surfaces explicit errors
    }
  }, [businessId]);

  const loadTabData = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      if (activeTab === 'credit_notes') {
        const res = await FinanceIntelligenceService.listCreditNotes(businessId, {
          search: search || undefined,
          status: statusFilter || undefined,
          skip: page * pageSize,
          limit: pageSize,
        });
        setCreditNotes(res.credit_notes || []);
        setCreditNotesTotal(res.total || 0);
      } else if (activeTab === 'customer_advances') {
        const res = await FinanceIntelligenceService.listCustomerAdvances(businessId, {
          search: search || undefined,
          status: statusFilter || undefined,
          skip: page * pageSize,
          limit: pageSize,
        });
        setAdvances(res.customer_advances || []);
        setAdvancesTotal(res.total || 0);
      } else {
        const res = await FinanceIntelligenceService.listVendorPrepayments(businessId, {
          search: search || undefined,
          status: statusFilter || undefined,
          skip: page * pageSize,
          limit: pageSize,
        });
        setPrepayments(res.vendor_prepayments || []);
        setPrepaymentsTotal(res.total || 0);
      }
    } catch (err: any) {
      setError(err?.message || 'Unable to load finance operations data.');
    } finally {
      setLoading(false);
    }
  }, [businessId, activeTab, search, statusFilter, page]);

  useEffect(() => {
    setPage(0);
    setSelectedDetail(null);
    setStatementData(null);
    setApplyTargetId(null);
    setRefundTargetId(null);
  }, [activeTab]);

  useEffect(() => {
    loadReferenceData();
  }, [loadReferenceData]);

  useEffect(() => {
    loadTabData();
  }, [loadTabData]);

  const runAction = async (fn: () => Promise<any>, message: string) => {
    setError(null);
    setSuccessMsg(null);
    try {
      await fn();
      setSuccessMsg(message);
      await loadTabData();
      await loadReferenceData();
    } catch (err: any) {
      setError(err?.message || 'Operation failed.');
    }
  };

  const handleSaveCreditNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cnCustomerId || !cnReason.trim() || !cnLineDesc.trim() || !cnLinePrice) {
      setError('Customer, reason, line description, and unit price are required.');
      return;
    }
    const payload = {
      customer_id: Number(cnCustomerId),
      credit_note_date: cnDate,
      reason: cnReason.trim(),
      currency: cnCurrency.trim().toUpperCase(),
      invoice_id: cnInvoiceId || null,
      lines: [
        {
          description: cnLineDesc.trim(),
          quantity: Number(cnLineQty || 1),
          unit_price: Number(cnLinePrice),
          tax_rate: Number(cnLineTaxRate || 0),
        },
      ],
    };
    await runAction(async () => {
      if (editingCnId) {
        await FinanceIntelligenceService.updateCreditNote(businessId, editingCnId, payload);
        setEditingCnId(null);
      } else {
        await FinanceIntelligenceService.createCreditNote(businessId, payload);
      }
      setCnReason('');
      setCnLineDesc('');
      setCnLinePrice('');
      setCnInvoiceId('');
    }, editingCnId ? 'Draft credit note updated.' : 'Draft credit note created.');
  };

  const handleCreateAdvanceOrPrepayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!partyId || !docAmount || Number(docAmount) <= 0) {
      setError('Counterparty and a positive amount are required.');
      return;
    }
    if (activeTab === 'customer_advances') {
      await runAction(async () => {
        await FinanceIntelligenceService.createCustomerAdvance(businessId, {
          customer_id: Number(partyId),
          receipt_date: docDate,
          amount: Number(docAmount),
          currency: docCurrency.trim().toUpperCase(),
          payment_method: docMethod,
          reference: docReference || null,
          notes: docNotes || null,
        });
        setDocAmount('');
        setDocReference('');
        setDocNotes('');
      }, 'Draft customer advance created.');
    } else {
      await runAction(async () => {
        await FinanceIntelligenceService.createVendorPrepayment(businessId, {
          supplier_id: partyId,
          payment_date: docDate,
          amount: Number(docAmount),
          currency: docCurrency.trim().toUpperCase(),
          payment_method: docMethod,
          reference: docReference || null,
          notes: docNotes || null,
        });
        setDocAmount('');
        setDocReference('');
        setDocNotes('');
      }, 'Draft vendor prepayment created.');
    }
  };

  const handleApply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!applyTargetId || !applyDocId || !applyAmount || Number(applyAmount) <= 0) {
      setError('Select target document and positive allocation amount.');
      return;
    }
    await runAction(async () => {
      if (activeTab === 'credit_notes') {
        await FinanceIntelligenceService.applyCreditNote(businessId, applyTargetId, {
          allocation_date: applyDate,
          allocations: [{ invoice_id: applyDocId, amount: Number(applyAmount) }],
        });
      } else if (activeTab === 'customer_advances') {
        await FinanceIntelligenceService.applyCustomerAdvance(businessId, applyTargetId, {
          allocation_date: applyDate,
          allocations: [{ invoice_id: applyDocId, amount: Number(applyAmount) }],
        });
      } else {
        await FinanceIntelligenceService.applyVendorPrepayment(businessId, applyTargetId, {
          allocation_date: applyDate,
          allocations: [{ bill_id: applyDocId, amount: Number(applyAmount) }],
        });
      }
      setApplyTargetId(null);
      setApplyDocId('');
      setApplyAmount('');
    }, 'Allocation posted.');
  };

  const handleRefund = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!refundTargetId || !refundAmount || Number(refundAmount) <= 0 || !refundReason.trim()) {
      setError('Refund amount and reason are required.');
      return;
    }
    await runAction(async () => {
      const payload = {
        refund_amount: Number(refundAmount),
        refund_date: new Date().toISOString().slice(0, 10),
        reason: refundReason.trim(),
      };
      if (activeTab === 'customer_advances') {
        await FinanceIntelligenceService.refundCustomerAdvance(businessId, refundTargetId, payload);
      } else {
        await FinanceIntelligenceService.refundVendorPrepayment(businessId, refundTargetId, payload);
      }
      setRefundTargetId(null);
      setRefundAmount('');
      setRefundReason('');
    }, 'Refund posted.');
  };

  const totalCount =
    activeTab === 'credit_notes'
      ? creditNotesTotal
      : activeTab === 'customer_advances'
        ? advancesTotal
        : prepaymentsTotal;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white flex items-center gap-2">
            {activeTab === 'credit_notes' && <FileText className="w-5 h-5 text-cyan-400" />}
            {activeTab === 'customer_advances' && <Wallet className="w-5 h-5 text-emerald-400" />}
            {activeTab === 'vendor_prepayments' && <CreditCard className="w-5 h-5 text-amber-400" />}
            {activeTab === 'credit_notes'
              ? 'Customer Credit Notes'
              : activeTab === 'customer_advances'
                ? 'Customer Advances (Liability)'
                : 'Vendor Prepayments (Asset)'}
          </h2>
          <p className="text-xs text-slate-400">
            Maker/Checker approval, period locks, balanced GL posting, and immutable audit trail enforced.
          </p>
        </div>
        <button
          type="button"
          onClick={loadTabData}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-500/40 text-rose-200 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {successMsg && (
        <div className="p-3 rounded-lg bg-emerald-950/60 border border-emerald-500/40 text-emerald-200 text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* Search & Status Filters */}
      <div className="flex flex-wrap items-center gap-3 bg-slate-900/60 border border-slate-800 p-3 rounded-xl">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setPage(0);
              setSearch(e.target.value);
            }}
            placeholder="Search number, reason, or reference..."
            className="w-full pl-9 pr-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setPage(0);
            setStatusFilter(e.target.value);
          }}
          className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
        >
          <option value="">All Statuses</option>
          <option value="DRAFT">DRAFT</option>
          {activeTab === 'credit_notes' ? (
            <>
              <option value="ISSUED">ISSUED</option>
              <option value="APPLIED">APPLIED</option>
              <option value="VOIDED">VOIDED</option>
            </>
          ) : (
            <>
              <option value="POSTED">POSTED</option>
              <option value="PARTIALLY_APPLIED">PARTIALLY_APPLIED</option>
              <option value="APPLIED">APPLIED</option>
              <option value="REFUNDED">REFUNDED</option>
              <option value="VOIDED">VOIDED</option>
            </>
          )}
        </select>
      </div>

      {/* Creation / Draft Form */}
      {activeTab === 'credit_notes' ? (
        <form
          onSubmit={handleSaveCreditNote}
          className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 space-y-3"
        >
          <div className="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
            <Plus className="w-3.5 h-3.5 text-cyan-400" />
            {editingCnId ? 'Edit Draft Credit Note' : 'New Draft Credit Note'}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <select
              value={cnCustomerId}
              onChange={(e) => setCnCustomerId(e.target.value)}
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            >
              <option value="">Select Customer...</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.customer_code})
                </option>
              ))}
            </select>
            <select
              value={cnInvoiceId}
              onChange={(e) => setCnInvoiceId(e.target.value)}
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            >
              <option value="">Standalone (No Linked Invoice)</option>
              {invoices
                .filter((inv) => !cnCustomerId || String(inv.customer_id) === cnCustomerId)
                .map((inv) => (
                  <option key={inv.id} value={inv.id}>
                    {inv.invoice_number} (Bal: {inv.balance_due} {inv.currency})
                  </option>
                ))}
            </select>
            <input
              type="date"
              value={cnDate}
              onChange={(e) => setCnDate(e.target.value)}
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <input
              type="text"
              value={cnCurrency}
              maxLength={3}
              onChange={(e) => setCnCurrency(e.target.value.toUpperCase())}
              placeholder="Currency (AED)"
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
          </div>
          <div className="grid grid-cols-1 md:grid-cols-5 gap-3">
            <input
              type="text"
              value={cnReason}
              onChange={(e) => setCnReason(e.target.value)}
              placeholder="Reason for credit note"
              className="md:col-span-2 px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <input
              type="text"
              value={cnLineDesc}
              onChange={(e) => setCnLineDesc(e.target.value)}
              placeholder="Line description"
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <div className="flex gap-2">
              <input
                type="number"
                step="0.01"
                value={cnLineQty}
                onChange={(e) => setCnLineQty(e.target.value)}
                placeholder="Qty"
                className="w-20 px-2 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
              />
              <input
                type="number"
                step="0.01"
                value={cnLinePrice}
                onChange={(e) => setCnLinePrice(e.target.value)}
                placeholder="Unit Price"
                className="flex-1 px-2 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
              />
            </div>
            <div className="flex gap-2">
              <input
                type="number"
                step="0.01"
                value={cnLineTaxRate}
                onChange={(e) => setCnLineTaxRate(e.target.value)}
                placeholder="Tax (0.05)"
                className="w-24 px-2 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
              />
              <button
                type="submit"
                className="flex-1 px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-medium text-white"
              >
                {editingCnId ? 'Update Draft' : 'Create Draft'}
              </button>
            </div>
          </div>
        </form>
      ) : (
        <form
          onSubmit={handleCreateAdvanceOrPrepayment}
          className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 space-y-3"
        >
          <div className="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
            <Plus className="w-3.5 h-3.5 text-emerald-400" />
            {activeTab === 'customer_advances'
              ? 'Record Customer Advance Receipt (Draft)'
              : 'Record Vendor Prepayment (Draft)'}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-6 gap-3">
            <select
              value={partyId}
              onChange={(e) => setPartyId(e.target.value)}
              className="md:col-span-2 px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            >
              <option value="">
                {activeTab === 'customer_advances' ? 'Select Customer...' : 'Select Supplier...'}
              </option>
              {(activeTab === 'customer_advances' ? customers : suppliers).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name || p.supplier_name} ({p.customer_code || p.supplier_code})
                </option>
              ))}
            </select>
            <input
              type="date"
              value={docDate}
              onChange={(e) => setDocDate(e.target.value)}
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <input
              type="number"
              step="0.01"
              value={docAmount}
              onChange={(e) => setDocAmount(e.target.value)}
              placeholder="Amount"
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <input
              type="text"
              maxLength={3}
              value={docCurrency}
              onChange={(e) => setDocCurrency(e.target.value.toUpperCase())}
              placeholder="AED"
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <select
              value={docMethod}
              onChange={(e) => setDocMethod(e.target.value)}
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            >
              <option value="BANK_TRANSFER">BANK_TRANSFER</option>
              <option value="CASH">CASH</option>
              <option value="CHEQUE">CHEQUE</option>
              <option value="CREDIT_CARD">CREDIT_CARD</option>
            </select>
          </div>
          <div className="flex flex-wrap gap-3">
            <input
              type="text"
              value={docReference}
              onChange={(e) => setDocReference(e.target.value)}
              placeholder="Bank / Payment Reference"
              className="flex-1 min-w-[180px] px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <input
              type="text"
              value={docNotes}
              onChange={(e) => setDocNotes(e.target.value)}
              placeholder="Notes"
              className="flex-1 min-w-[180px] px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <button
              type="submit"
              className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-medium text-white"
            >
              Save Draft
            </button>
          </div>
        </form>
      )}

      {/* Apply / Allocation Panel */}
      {applyTargetId && (
        <form
          onSubmit={handleApply}
          className="bg-slate-900/80 border border-cyan-500/40 rounded-xl p-4 space-y-3"
        >
          <div className="text-xs font-semibold text-cyan-300">
            Allocate Balance to {activeTab === 'vendor_prepayments' ? 'Vendor Bill' : 'Customer Invoice'}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <select
              value={applyDocId}
              onChange={(e) => setApplyDocId(e.target.value)}
              className="md:col-span-2 px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            >
              <option value="">
                Select {activeTab === 'vendor_prepayments' ? 'Approved Bill...' : 'Issued Invoice...'}
              </option>
              {(activeTab === 'vendor_prepayments' ? bills : invoices).map((d) => (
                <option key={d.id} value={d.id}>
                  {d.bill_number || d.invoice_number} — Bal: {d.balance_due} {d.currency}
                </option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              value={applyAmount}
              onChange={(e) => setApplyAmount(e.target.value)}
              placeholder="Amount"
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <input
              type="date"
              value={applyDate}
              onChange={(e) => setApplyDate(e.target.value)}
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              className="px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-medium text-white"
            >
              Post Allocation
            </button>
            <button
              type="button"
              onClick={() => setApplyTargetId(null)}
              className="px-3 py-1.5 rounded-lg bg-slate-800 text-xs text-slate-300"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {/* Refund Panel */}
      {refundTargetId && (
        <form
          onSubmit={handleRefund}
          className="bg-slate-900/80 border border-amber-500/40 rounded-xl p-4 space-y-3"
        >
          <div className="text-xs font-semibold text-amber-300">Post Unapplied Balance Refund</div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input
              type="number"
              step="0.01"
              value={refundAmount}
              onChange={(e) => setRefundAmount(e.target.value)}
              placeholder="Refund Amount"
              className="px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
            <input
              type="text"
              value={refundReason}
              onChange={(e) => setRefundReason(e.target.value)}
              placeholder="Refund Reason"
              className="md:col-span-2 px-3 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-xs font-medium text-white"
            >
              Confirm Refund
            </button>
            <button
              type="button"
              onClick={() => setRefundTargetId(null)}
              className="px-3 py-1.5 rounded-lg bg-slate-800 text-xs text-slate-300"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {/* Table */}
      <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
        {loading ? (
          <div className="p-6 text-center text-xs text-slate-400">Loading records...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left text-slate-300">
              <thead className="bg-slate-950/70 text-slate-400 uppercase text-[10px]">
                <tr>
                  <th className="px-4 py-2.5">Number</th>
                  <th className="px-4 py-2.5">Date</th>
                  <th className="px-4 py-2.5">Counterparty</th>
                  <th className="px-4 py-2.5">Total</th>
                  <th className="px-4 py-2.5">Remaining</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {activeTab === 'credit_notes' &&
                  creditNotes.map((cn) => (
                    <tr key={cn.id} className="hover:bg-slate-800/40">
                      <td className="px-4 py-2.5 font-mono text-white">{cn.credit_note_number}</td>
                      <td className="px-4 py-2.5">{cn.credit_note_date}</td>
                      <td className="px-4 py-2.5">Customer #{cn.customer_id}</td>
                      <td className="px-4 py-2.5 font-mono">
                        {cn.currency} {cn.total_amount}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-cyan-300">
                        {cn.currency} {cn.remaining_credit}
                      </td>
                      <td className="px-4 py-2.5">
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] font-semibold">
                          {cn.status}
                        </span>
                      </td>
                      <td className="px-4 py-2.5 text-right space-x-1.5 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={async () => {
                            const det = await FinanceIntelligenceService.getCreditNoteDetail(
                              businessId,
                              cn.id
                            );
                            setSelectedDetail(det);
                          }}
                          className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px]"
                        >
                          Detail
                        </button>
                        {cn.status === 'DRAFT' && (
                          <>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingCnId(cn.id);
                                setCnCustomerId(String(cn.customer_id));
                                setCnInvoiceId(cn.invoice_id || '');
                                setCnDate(cn.credit_note_date);
                                setCnCurrency(cn.currency);
                                setCnReason(cn.reason);
                              }}
                              className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 text-[11px]"
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                runAction(
                                  () => FinanceIntelligenceService.issueCreditNote(businessId, cn.id),
                                  `Issued ${cn.credit_note_number}.`
                                )
                              }
                              className="px-2 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-[11px] text-white"
                            >
                              Approve & Issue
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                runAction(
                                  () =>
                                    FinanceIntelligenceService.cancelCreditNote(
                                      businessId,
                                      cn.id,
                                      'Cancelled draft'
                                    ),
                                  `Cancelled ${cn.credit_note_number}.`
                                )
                              }
                              className="px-2 py-1 rounded bg-rose-800 hover:bg-rose-700 text-[11px] text-white"
                            >
                              Cancel
                            </button>
                          </>
                        )}
                        {cn.status === 'ISSUED' && Number(cn.remaining_credit) > 0 && (
                          <button
                            type="button"
                            onClick={() => setApplyTargetId(cn.id)}
                            className="px-2 py-1 rounded bg-cyan-700 hover:bg-cyan-600 text-[11px] text-white"
                          >
                            Apply
                          </button>
                        )}
                        {cn.status === 'ISSUED' && Number(cn.allocated_amount) === 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              runAction(
                                () =>
                                  FinanceIntelligenceService.reverseCreditNote(
                                    businessId,
                                    cn.id,
                                    'Reversed unapplied credit note'
                                  ),
                                `Reversed ${cn.credit_note_number}.`
                              )
                            }
                            className="px-2 py-1 rounded bg-amber-700 hover:bg-amber-600 text-[11px] text-white inline-flex items-center gap-1"
                          >
                            <RotateCcw className="w-3 h-3" /> Reverse
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}

                {activeTab !== 'credit_notes' &&
                  (activeTab === 'customer_advances' ? advances : prepayments).map((item) => {
                    const isAdv = activeTab === 'customer_advances';
                    const num = isAdv ? item.advance_number : item.prepayment_number;
                    const dt = isAdv ? item.receipt_date : item.payment_date;
                    return (
                      <tr key={item.id} className="hover:bg-slate-800/40">
                        <td className="px-4 py-2.5 font-mono text-white">{num}</td>
                        <td className="px-4 py-2.5">{dt}</td>
                        <td className="px-4 py-2.5">
                          {isAdv ? `Customer #${item.customer_id}` : `Supplier ${item.supplier_id}`}
                        </td>
                        <td className="px-4 py-2.5 font-mono">
                          {item.currency} {item.amount}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-emerald-300">
                          {item.currency} {item.unapplied_balance}
                        </td>
                        <td className="px-4 py-2.5">
                          <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] font-semibold">
                            {item.status}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-right space-x-1.5 whitespace-nowrap">
                          <button
                            type="button"
                            onClick={async () => {
                              const det = isAdv
                                ? await FinanceIntelligenceService.getCustomerAdvanceDetail(
                                    businessId,
                                    item.id
                                  )
                                : await FinanceIntelligenceService.getVendorPrepaymentDetail(
                                    businessId,
                                    item.id
                                  );
                              setSelectedDetail(det);
                              const stmt = isAdv
                                ? await FinanceIntelligenceService.getCustomerStatement(
                                    businessId,
                                    item.customer_id
                                  )
                                : await FinanceIntelligenceService.getSupplierStatement(
                                    businessId,
                                    item.supplier_id
                                  );
                              setStatementData(stmt);
                            }}
                            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px]"
                          >
                            Detail & Statement
                          </button>
                          {item.status === 'DRAFT' && (
                            <>
                              <button
                                type="button"
                                onClick={() =>
                                  runAction(
                                    () =>
                                      isAdv
                                        ? FinanceIntelligenceService.approveCustomerAdvance(
                                            businessId,
                                            item.id
                                          )
                                        : FinanceIntelligenceService.approveVendorPrepayment(
                                            businessId,
                                            item.id
                                          ),
                                    `Approved ${num}.`
                                  )
                                }
                                className="px-2 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-[11px] text-white"
                              >
                                Approve & Post
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  runAction(
                                    () =>
                                      isAdv
                                        ? FinanceIntelligenceService.cancelCustomerAdvance(
                                            businessId,
                                            item.id,
                                            'Cancelled draft'
                                          )
                                        : FinanceIntelligenceService.cancelVendorPrepayment(
                                            businessId,
                                            item.id,
                                            'Cancelled draft'
                                          ),
                                    `Cancelled ${num}.`
                                  )
                                }
                                className="px-2 py-1 rounded bg-rose-800 hover:bg-rose-700 text-[11px] text-white"
                              >
                                Cancel
                              </button>
                            </>
                          )}
                          {(item.status === 'POSTED' || item.status === 'PARTIALLY_APPLIED') && (
                            <>
                              <button
                                type="button"
                                onClick={() => setApplyTargetId(item.id)}
                                className="px-2 py-1 rounded bg-cyan-700 hover:bg-cyan-600 text-[11px] text-white"
                              >
                                Apply
                              </button>
                              <button
                                type="button"
                                onClick={() => setRefundTargetId(item.id)}
                                className="px-2 py-1 rounded bg-amber-700 hover:bg-amber-600 text-[11px] text-white"
                              >
                                Refund
                              </button>
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex items-center justify-between px-4 py-2.5 bg-slate-950/60 border-t border-slate-800 text-xs text-slate-400">
          <span>Total: {totalCount}</span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="px-2.5 py-1 rounded bg-slate-800 disabled:opacity-40"
            >
              Prev
            </button>
            <button
              type="button"
              disabled={(page + 1) * pageSize >= totalCount}
              onClick={() => setPage((p) => p + 1)}
              className="px-2.5 py-1 rounded bg-slate-800 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {/* Audit & Statement Drawer */}
      {(selectedDetail || statementData) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {selectedDetail && (
            <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 space-y-2">
              <div className="text-xs font-semibold text-white flex items-center gap-1.5">
                <History className="w-4 h-4 text-cyan-400" />
                Audit History & Allocations
              </div>
              <div className="text-[11px] text-slate-400">
                Allocations: {(selectedDetail.allocations || []).length}
              </div>
              <div className="space-y-1.5 max-h-48 overflow-y-auto">
                {(selectedDetail.audit_events || []).map((ev: any) => (
                  <div key={ev.id} className="p-2 rounded bg-slate-950/80 border border-slate-800 text-[11px]">
                    <div className="flex justify-between text-cyan-300 font-medium">
                      <span>{ev.event_category}</span>
                      <span>{ev.actor_role}</span>
                    </div>
                    <div className="text-slate-400">{ev.rationale || 'Recorded'}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
          {statementData && (
            <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 space-y-2">
              <div className="text-xs font-semibold text-white flex items-center gap-1.5">
                <FileCheck className="w-4 h-4 text-emerald-400" />
                Counterparty Statement Summary
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2 rounded bg-slate-950/70">
                  <div className="text-[10px] text-slate-400">Counterparty</div>
                  <div className="text-white font-medium">
                    {statementData.customer_name || statementData.supplier_name}
                  </div>
                </div>
                <div className="p-2 rounded bg-slate-950/70">
                  <div className="text-[10px] text-slate-400">Net Balance</div>
                  <div className="text-emerald-300 font-mono">
                    {statementData.currency}{' '}
                    {statementData.net_receivable_balance || statementData.net_payable_balance}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
