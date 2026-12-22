import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  PackageCheck,
  RefreshCw,
  ShoppingCart,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import {
  buildConvertPoToBillPayload,
  clearRowTaxPolicyRef,
  setRowTaxPolicyRef,
} from '../../utils/financeNavigation';
import { SearchableSelect, SearchableSelectOption } from '../common/SearchableSelect';

type CommercialTab = 'sales' | 'purchasing' | 'three_way_match';

interface CommercialPurchasingWorkspaceProps {
  businessId: string;
}

export const CommercialPurchasingWorkspace: React.FC<CommercialPurchasingWorkspaceProps> = ({
  businessId,
}) => {
  const [section, setSection] = useState<CommercialTab>('sales');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [customers, setCustomers] = useState<Array<Record<string, any>>>([]);
  const [suppliers, setSuppliers] = useState<Array<Record<string, any>>>([]);
  const [quotations, setQuotations] = useState<Array<Record<string, any>>>([]);
  const [salesOrders, setSalesOrders] = useState<Array<Record<string, any>>>([]);
  const [purchaseOrders, setPurchaseOrders] = useState<Array<Record<string, any>>>([]);
  const [grns, setGrns] = useState<Array<Record<string, any>>>([]);
  const [bills, setBills] = useState<Array<Record<string, any>>>([]);

  // Quotation form
  const [qCustomerId, setQCustomerId] = useState('');
  const [qNumber, setQNumber] = useState('QT-001');
  const [qDate, setQDate] = useState('2026-12-01');
  const [qValidUntil, setQValidUntil] = useState('2026-12-31');
  const [qDesc, setQDesc] = useState('Trading Goods');
  const [qQty, setQQty] = useState('10');
  const [qPrice, setQPrice] = useState('100.00');
  const [qTaxRate, setQTaxRate] = useState('0.00');

  // Quotation edit form (DRAFT only)
  const [editingQuotationId, setEditingQuotationId] = useState<string | null>(null);
  const [editQCustomerId, setEditQCustomerId] = useState('');
  const [editQDate, setEditQDate] = useState('');
  const [editQValidUntil, setEditQValidUntil] = useState('');
  const [editQCurrency, setEditQCurrency] = useState('AED');
  const [editQNotes, setEditQNotes] = useState('');
  const [editQDesc, setEditQDesc] = useState('');
  const [editQQty, setEditQQty] = useState('');
  const [editQPrice, setEditQPrice] = useState('');
  const [editQTaxRate, setEditQTaxRate] = useState('0.00');

  // PO form
  const [poSupplierId, setPoSupplierId] = useState('');
  const [poNumber, setPoNumber] = useState('PO-001');
  const [poTaxPolicyRefs, setPoTaxPolicyRefs] = useState<Record<string, string>>({});
  const [poDate, setPoDate] = useState('2026-12-01');
  const [poDesc, setPoDesc] = useState('Inventory Purchase');
  const [poQty, setPoQty] = useState('10');
  const [poPrice, setPoPrice] = useState('50.00');
  const [poTaxRate, setPoTaxRate] = useState('0.00');

  // 3-way match
  const [matchPoId, setMatchPoId] = useState('');
  const [matchBillId, setMatchBillId] = useState('');
  const [matchResult, setMatchResult] = useState<Record<string, any> | null>(null);

  const loadAll = useCallback(async () => {
    if (!businessId) return;
    setError(null);
    try {
      const [custs, sups, qs, sos, pos, grnList, billList] = await Promise.all([
        FinanceIntelligenceService.listCustomers(businessId),
        FinanceIntelligenceService.listSuppliers(businessId),
        FinanceIntelligenceService.listQuotations(businessId),
        FinanceIntelligenceService.listSalesOrders(businessId),
        FinanceIntelligenceService.listPurchaseOrders(businessId),
        FinanceIntelligenceService.listGoodsReceipts(businessId),
        FinanceIntelligenceService.listVendorBills(businessId),
      ]);
      setCustomers(custs);
      setSuppliers(sups);
      setQuotations(qs);
      setSalesOrders(sos);
      setPurchaseOrders(pos);
      setGrns(grnList);
      setBills(billList);
    } catch (err: any) {
      setError(err?.message || 'Failed to load commercial data.');
    }
  }, [businessId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const customerOptions = useMemo<SearchableSelectOption[]>(
    () =>
      customers.map((c) => ({
        value: String(c.id),
        label: `${c.customer_code} — ${c.name}`,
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
        })),
    [suppliers]
  );

  if (!businessId) {
    return (
      <div
        data-testid="commercial-business-required"
        className="p-6 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 flex items-start gap-3"
      >
        <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <h3 className="text-sm font-semibold text-amber-100">Active Business Selection Required</h3>
          <p className="text-xs text-amber-200/80 mt-1">
            Select or onboard a business workspace before managing quotations, orders, or three-way matching.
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
      await loadAll();
    } catch (err: any) {
      setError(err?.message || `${label} failed.`);
    } finally {
      setBusy(false);
    }
  };

  const startEditQuotation = (q: Record<string, any>) => {
    if (q.status !== 'DRAFT') return;
    const firstLine = Array.isArray(q.lines) && q.lines.length > 0 ? q.lines[0] : {};
    setEditingQuotationId(q.id);
    setEditQCustomerId(String(q.customer_id ?? ''));
    setEditQDate(String(q.quotation_date ?? ''));
    setEditQValidUntil(String(q.valid_until ?? ''));
    setEditQCurrency(String(q.currency ?? 'AED'));
    setEditQNotes(String(q.notes ?? ''));
    setEditQDesc(String(firstLine.description ?? ''));
    setEditQQty(String(firstLine.quantity ?? '1'));
    setEditQPrice(String(firstLine.unit_price ?? '0.00'));
    setEditQTaxRate(String(firstLine.tax_rate ?? '0.00'));
    setError(null);
    setNotice(null);
  };

  const handleSaveEditQuotation = async () => {
    if (!editingQuotationId) return;
    const qtyNum = Number(editQQty);
    const priceNum = Number(editQPrice);
    const taxNum = Number(editQTaxRate || '0');
    if (!editQCustomerId) {
      setError('Customer is required.');
      return;
    }
    if (!editQDate || !editQValidUntil || editQValidUntil < editQDate) {
      setError('Valid until date cannot precede quotation date.');
      return;
    }
    if (!editQDesc.trim() || !Number.isFinite(qtyNum) || qtyNum <= 0 || !Number.isFinite(priceNum) || priceNum < 0 || !Number.isFinite(taxNum) || taxNum < 0) {
      setError('Line description, positive quantity, and non-negative price/tax are required.');
      return;
    }
    await runAction('Update Quotation', async () => {
      await FinanceIntelligenceService.updateQuotation(businessId, editingQuotationId, {
        customer_id: Number(editQCustomerId),
        quotation_date: editQDate,
        valid_until: editQValidUntil,
        currency: editQCurrency.trim().toUpperCase(),
        notes: editQNotes,
        lines: [
          {
            description: editQDesc.trim(),
            quantity: editQQty,
            unit_price: editQPrice,
            tax_rate: editQTaxRate || '0',
          },
        ],
      });
      setEditingQuotationId(null);
    });
  };

  return (
    <div className="space-y-5" data-testid="commercial-workspace">
      <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            Commercial &amp; Purchasing Operations
          </h2>
          <p className="text-xs text-slate-400">
            Quote-to-Cash (Quotation → Sales Order → AR Invoice) and Procure-to-Pay (PO → GRN → 3-Way Match → Vendor Bill).
          </p>
        </div>
        <button
          type="button"
          onClick={() => loadAll()}
          className="px-3 py-1.5 rounded bg-surface-elevated text-xs text-slate-200 inline-flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      <div className="flex flex-wrap gap-2">
        {[
          { id: 'sales' as CommercialTab, label: 'Sales (Quotes & Orders)', icon: ShoppingCart },
          { id: 'purchasing' as CommercialTab, label: 'Purchasing (PO & GRN)', icon: PackageCheck },
          { id: 'three_way_match' as CommercialTab, label: 'Three-Way Match', icon: ClipboardCheck },
        ].map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              type="button"
              data-testid={`commercial-tab-${t.id}`}
              onClick={() => setSection(t.id)}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium border ${
                section === t.id
                  ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40'
                  : 'bg-surface border-surface-elevated text-slate-400 hover:text-slate-200'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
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

      {section === 'sales' && (
        <div className="space-y-4">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-3">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <FileText className="w-4 h-4 text-cyan-400" /> Create Customer Quotation
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
              <SearchableSelect
                options={customerOptions}
                value={qCustomerId}
                onChange={setQCustomerId}
                placeholder="Select Customer"
                ariaLabel="Quotation customer selector"
                testId="qt-customer-select"
              />
              <input value={qNumber} onChange={(e) => setQNumber(e.target.value)} placeholder="Quotation #" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input type="date" value={qDate} onChange={(e) => setQDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input type="date" value={qValidUntil} onChange={(e) => setQValidUntil(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
              <input value={qDesc} onChange={(e) => setQDesc(e.target.value)} placeholder="Line Description" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={qQty} onChange={(e) => setQQty(e.target.value)} placeholder="Qty" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={qPrice} onChange={(e) => setQPrice(e.target.value)} placeholder="Unit Price" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={qTaxRate} onChange={(e) => setQTaxRate(e.target.value)} placeholder="Tax Rate (e.g. 0.05)" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <button
              type="button"
              disabled={busy || !qCustomerId}
              onClick={() =>
                runAction('Create Quotation', async () => {
                  await FinanceIntelligenceService.createQuotation(businessId, {
                    customer_id: Number(qCustomerId),
                    quotation_number: qNumber,
                    quotation_date: qDate,
                    valid_until: qValidUntil,
                    lines: [{ description: qDesc, quantity: qQty, unit_price: qPrice, tax_rate: qTaxRate }],
                  });
                })
              }
              className="px-3.5 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50"
            >
              Create Quotation
            </button>
          </div>

          <div className="p-4 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            <h4 className="text-xs font-semibold text-slate-200 uppercase mb-2">Quotations ({quotations.length})</h4>
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Quotation #</th><th>Date</th><th>Status</th><th>Total</th><th>Action</th></tr>
              </thead>
              <tbody>
                {quotations.map((q) => (
                  <tr key={q.id} className="border-b border-surface-elevated/40">
                    <td className="py-2 font-mono">{q.quotation_number}</td>
                    <td>{q.quotation_date}</td>
                    <td>{q.status}</td>
                    <td>{q.total_amount} {q.currency}</td>
                    <td className="space-x-1">
                      {q.status === 'DRAFT' && (
                        <>
                          <button
                            type="button"
                            disabled={busy}
                            data-testid={`edit-quotation-${q.id}`}
                            onClick={() => startEditQuotation(q)}
                            className="px-2 py-1 rounded bg-slate-700 text-white text-[11px]"
                          >
                            Edit
                          </button>
                          <button type="button" disabled={busy} onClick={() => runAction('Approve Quotation', async () => { await FinanceIntelligenceService.approveQuotation(businessId, q.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">Approve</button>
                        </>
                      )}
                      {q.status === 'APPROVED' && (
                        <button type="button" disabled={busy} onClick={() => runAction('Accept Quotation', async () => { await FinanceIntelligenceService.acceptQuotation(businessId, q.id); })} className="px-2 py-1 rounded bg-indigo-600 text-white text-[11px]">Accept</button>
                      )}
                      {q.status === 'ACCEPTED' && (
                        <button type="button" disabled={busy} onClick={() => runAction('Convert to Sales Order', async () => { await FinanceIntelligenceService.convertQuotationToSO(businessId, q.id, { order_number: `SO-${q.quotation_number}`, order_date: q.quotation_date }); })} className="px-2 py-1 rounded bg-cyan-600 text-white text-[11px]">Convert to SO</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {editingQuotationId && (
            <div data-testid="edit-quotation-form" className="p-4 rounded-xl bg-surface border border-cyan-500/40 space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold text-white">Edit Draft Quotation</h4>
                <button
                  type="button"
                  data-testid="cancel-quotation-edit"
                  onClick={() => setEditingQuotationId(null)}
                  className="px-2.5 py-1 rounded bg-surface-elevated text-xs text-slate-300"
                >
                  Cancel
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                <SearchableSelect
                  options={customerOptions}
                  value={editQCustomerId}
                  onChange={setEditQCustomerId}
                  placeholder="Select Customer"
                  ariaLabel="Edit quotation customer selector"
                  testId="edit-qt-customer-select"
                />
                <input type="date" aria-label="Edit quotation date" value={editQDate} onChange={(e) => setEditQDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input type="date" aria-label="Edit valid until date" value={editQValidUntil} onChange={(e) => setEditQValidUntil(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit quotation currency" value={editQCurrency} onChange={(e) => setEditQCurrency(e.target.value)} placeholder="Currency" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              </div>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                <input aria-label="Edit line description" value={editQDesc} onChange={(e) => setEditQDesc(e.target.value)} placeholder="Line Description" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit quantity" value={editQQty} onChange={(e) => setEditQQty(e.target.value)} placeholder="Qty" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit unit price" value={editQPrice} onChange={(e) => setEditQPrice(e.target.value)} placeholder="Unit Price" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
                <input aria-label="Edit tax rate" value={editQTaxRate} onChange={(e) => setEditQTaxRate(e.target.value)} placeholder="Tax Rate" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              </div>
              <input aria-label="Edit quotation notes" value={editQNotes} onChange={(e) => setEditQNotes(e.target.value)} placeholder="Notes" className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={busy}
                  data-testid="save-quotation-edit"
                  onClick={handleSaveEditQuotation}
                  className="px-3.5 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50"
                >
                  Save Changes
                </button>
              </div>
            </div>
          )}

          <div className="p-4 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            <h4 className="text-xs font-semibold text-slate-200 uppercase mb-2">Sales Orders ({salesOrders.length})</h4>
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Order #</th><th>Date</th><th>Status</th><th>Total</th><th>Action</th></tr>
              </thead>
              <tbody>
                {salesOrders.map((so) => (
                  <tr key={so.id} className="border-b border-surface-elevated/40">
                    <td className="py-2 font-mono">{so.order_number}</td>
                    <td>{so.order_date}</td>
                    <td>{so.status}</td>
                    <td>{so.total_amount} {so.currency}</td>
                    <td className="space-x-1">
                      {so.status === 'DRAFT' && (
                        <button type="button" disabled={busy} onClick={() => runAction('Approve Sales Order', async () => { await FinanceIntelligenceService.approveSalesOrder(businessId, so.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">Approve</button>
                      )}
                      {so.status === 'APPROVED' && (
                        <button type="button" disabled={busy} onClick={() => runAction('Convert to AR Invoice', async () => { await FinanceIntelligenceService.convertSOToInvoice(businessId, so.id, { invoice_number: `INV-${so.order_number}`, invoice_date: so.order_date, due_date: so.order_date }); })} className="px-2 py-1 rounded bg-cyan-600 text-white text-[11px]">Convert to Invoice</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {section === 'purchasing' && (
        <div className="space-y-4">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-3">
            <h3 className="text-sm font-semibold text-white">Create Purchase Order</h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
              <SearchableSelect
                options={supplierOptions}
                value={poSupplierId}
                onChange={setPoSupplierId}
                placeholder="Select Supplier"
                ariaLabel="PO supplier selector"
                testId="po-supplier-select"
              />
              <input value={poNumber} onChange={(e) => setPoNumber(e.target.value)} placeholder="PO #" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input type="date" value={poDate} onChange={(e) => setPoDate(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
              <input value={poDesc} onChange={(e) => setPoDesc(e.target.value)} placeholder="Line Description" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={poQty} onChange={(e) => setPoQty(e.target.value)} placeholder="Qty" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={poPrice} onChange={(e) => setPoPrice(e.target.value)} placeholder="Unit Price" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
              <input value={poTaxRate} onChange={(e) => setPoTaxRate(e.target.value)} placeholder="Tax Rate" className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white" />
            </div>
            <button
              type="button"
              disabled={busy || !poSupplierId}
              onClick={() =>
                runAction('Create Purchase Order', async () => {
                  await FinanceIntelligenceService.createPurchaseOrder(businessId, {
                    supplier_id: poSupplierId,
                    po_number: poNumber,
                    order_date: poDate,
                    lines: [{ description: poDesc, quantity: poQty, unit_price: poPrice, tax_rate: poTaxRate }],
                  });
                })
              }
              className="px-3.5 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50"
            >
              Create Purchase Order
            </button>
          </div>

          <div className="p-4 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            <h4 className="text-xs font-semibold text-slate-200 uppercase mb-2">Purchase Orders ({purchaseOrders.length}) · GRNs ({grns.length})</h4>
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">PO #</th><th>Date</th><th>Status</th><th>Total</th><th>Action</th></tr>
              </thead>
              <tbody>
                {purchaseOrders.map((po) => (
                  <tr key={po.id} className="border-b border-surface-elevated/40">
                    <td className="py-2 font-mono">{po.po_number}</td>
                    <td>{po.order_date}</td>
                    <td>{po.status}</td>
                    <td>{po.total_amount} {po.currency}</td>
                    <td className="space-x-1">
                      {po.status === 'DRAFT' && (
                        <button type="button" disabled={busy} onClick={() => runAction('Approve PO', async () => { await FinanceIntelligenceService.approvePurchaseOrder(businessId, po.id); })} className="px-2 py-1 rounded bg-emerald-600 text-white text-[11px]">Approve</button>
                      )}
                      {(po.status === 'APPROVED' || po.status === 'PARTIALLY_RECEIVED') && po.lines?.length > 0 && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            runAction('Record Full GRN', async () => {
                              await FinanceIntelligenceService.createGoodsReceipt(businessId, po.id, {
                                grn_number: `GRN-${po.po_number}-${grns.length + 1}`,
                                receipt_date: po.order_date,
                                lines: po.lines
                                  .filter((l: any) => Number(l.quantity_ordered) > Number(l.quantity_received))
                                  .map((l: any) => ({
                                    po_line_id: l.id,
                                    quantity_received: String(Number(l.quantity_ordered) - Number(l.quantity_received)),
                                  })),
                              });
                            })
                          }
                          className="px-2 py-1 rounded bg-indigo-600 text-white text-[11px]"
                        >
                          Receive Balance (GRN)
                        </button>
                      )}
                      {(po.status === 'RECEIVED' || po.status === 'PARTIALLY_RECEIVED') && !po.converted_bill_id && (
                        <div className="inline-flex items-center gap-1">
                          <input
                            value={poTaxPolicyRefs[po.id] || ''}
                            onChange={(e) =>
                              setPoTaxPolicyRefs((prev) =>
                                setRowTaxPolicyRef(prev, po.id, e.target.value)
                              )
                            }
                            placeholder="VAT policy ref (e.g. UAE-VAT-5)"
                            aria-label={`Tax policy reference for PO ${po.po_number}`}
                            className="w-40 px-2 py-1 rounded bg-surface-primary border border-surface-elevated text-[11px] text-white"
                          />
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              runAction('Convert PO to Vendor Bill', async () => {
                                const payload = buildConvertPoToBillPayload(
                                  {
                                    id: String(po.id),
                                    po_number: String(po.po_number),
                                    order_date: String(po.order_date),
                                  },
                                  poTaxPolicyRefs
                                );
                                await FinanceIntelligenceService.convertPOToBill(businessId, po.id, payload);
                                setPoTaxPolicyRefs((prev) => clearRowTaxPolicyRef(prev, po.id));
                              })
                            }
                            className="px-2 py-1 rounded bg-cyan-600 text-white text-[11px]"
                          >
                            Convert to Bill
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {section === 'three_way_match' && (
        <div className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-4">
          <h3 className="text-sm font-semibold text-white">Three-Way Match Verification (PO ↔ GRN ↔ Vendor Bill)</h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
            <select value={matchPoId} onChange={(e) => setMatchPoId(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white">
              <option value="">Select Purchase Order</option>
              {purchaseOrders.map((po) => (
                <option key={po.id} value={po.id}>{po.po_number} ({po.status})</option>
              ))}
            </select>
            <select value={matchBillId} onChange={(e) => setMatchBillId(e.target.value)} className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white">
              <option value="">Select Vendor Bill</option>
              {bills.map((b) => (
                <option key={b.id} value={b.id}>{b.bill_number} ({b.status})</option>
              ))}
            </select>
            <button
              type="button"
              disabled={busy || !matchPoId || !matchBillId}
              onClick={() =>
                runAction('Evaluate 3-Way Match', async () => {
                  const res = await FinanceIntelligenceService.evaluateThreeWayMatch(businessId, matchPoId, matchBillId);
                  setMatchResult(res);
                })
              }
              className="px-3.5 py-1.5 rounded bg-cyan-600 text-xs text-white disabled:opacity-50"
            >
              Run Three-Way Match
            </button>
          </div>

          {matchResult && (
            <div data-testid="three-way-match-result" className="p-4 rounded-lg bg-surface-primary border border-surface-elevated space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white">
                  PO {matchResult.po_number} ↔ Bill {matchResult.bill_number}
                </span>
                <span className="font-mono px-2 py-0.5 rounded bg-surface-elevated text-cyan-300">
                  {matchResult.match_status} (Auto-Approved: {String(matchResult.auto_approved)})
                </span>
              </div>
              {matchResult.exceptions?.map((ex: any, i: number) => (
                <p key={i} className="text-rose-300">[{ex.code}] {ex.message}</p>
              ))}
              {matchResult.warnings?.map((w: any, i: number) => (
                <p key={i} className="text-amber-300">[{w.code}] {w.message}</p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
