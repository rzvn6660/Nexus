import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  Download,
  PackageCheck,
  RefreshCw,
  Scale,
  ShieldCheck,
  ShoppingCart,
  Truck,
  X,
} from 'lucide-react';
import {
  ProcApi,
  ProcBiSummary,
  ProcPo,
  ProcPurchaseRequest,
  ProcQuotation,
  ProcSupplier,
  formatProcMoney,
  getProcurementCapabilities,
  maskBankDisplay,
  resolveSelectedProduct,
  validatePoDates,
  validateReceiptQty,
} from '../services/procurement';
import { InventoryOpsApi, InvProduct, InvWarehouse } from '../services/inventoryOps';
import { getActiveBusinessId } from '../utils/activeBusiness';
import { AuthService } from '../services/auth';
import { useEffectivePermissions } from '../hooks/useEffectivePermissions';

interface ProcurementPageProps {
  businessId?: string;
  activeRole?: string | null;
}

type ProcTab = 'dashboard' | 'suppliers' | 'requests' | 'quotations' | 'orders';

export const ProcurementPage: React.FC<ProcurementPageProps> = ({ businessId: bizProp, activeRole: _activeRole }) => {
  const businessId = getActiveBusinessId(bizProp);
  const { permissions, loading: permsLoading, error: permsError } = useEffectivePermissions(AuthService.getActiveOrgId());
  const {
    canCreatePr,
    canSubmitPr,
    canManageOrders,
    canReceiveGoods,
    canApprove,
    canReject,
    isReadOnly,
  } = getProcurementCapabilities(permissions, { loading: permsLoading, error: permsError });

  const [tab, setTab] = useState<ProcTab>('dashboard');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [bi, setBi] = useState<ProcBiSummary | null>(null);
  const [suppliers, setSuppliers] = useState<ProcSupplier[]>([]);
  const [supSearch, setSupSearch] = useState('');
  const [prs, setPrs] = useState<ProcPurchaseRequest[]>([]);
  const [quotes, setQuotes] = useState<ProcQuotation[]>([]);
  const [pos, setPos] = useState<ProcPo[]>([]);
  const [bills, setBills] = useState<Array<{ id: string; bill_number: string; supplier_id: string; currency: string; status: string; total_amount: string }>>([]);
  const [warehouses, setWarehouses] = useState<InvWarehouse[]>([]);
  const [products, setProducts] = useState<InvProduct[]>([]);
  const [productsError, setProductsError] = useState<string | null>(null);
  const [selectedPo, setSelectedPo] = useState<ProcPo | null>(null);
  const [comparePrId, setComparePrId] = useState('');
  const [comparison, setComparison] = useState<{ lowest_price_quotation_id: string | null; fastest_lead_time_quotation_id: string | null; quotations: ProcQuotation[] } | null>(null);

  const today = new Date().toISOString().slice(0, 10);
  const [supForm, setSupForm] = useState({ code: '', name: '', category: 'MATERIALS', currency: 'AED', email: '', taxId: '', bankName: '', bankAcct: '' });
  const [prForm, setPrForm] = useState({ num: '', dept: 'Operations', reqDate: today, needDate: today, just: '', productId: '', desc: '', qty: '1', unitCost: '', currency: 'AED' });
  const [qtForm, setQtForm] = useState({ num: '', prId: '', supplierId: '', leadDays: '7', desc: '', qty: '1', price: '', validUntil: new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10) });
  const [poForm, setPoForm] = useState({ num: '', supplierId: '', prId: '', quoteId: '', productId: '', desc: '', qty: '1', price: '', currency: 'AED', expectedDate: '' });
  const [grnForm, setGrnForm] = useState({ num: '', poLineId: '', qty: '', warehouse: 'Main Warehouse', warehouseId: '' });
  const [reasonModal, setReasonModal] = useState<{ kind: 'pr_reject' | 'pr_return' | 'pr_cancel' | 'po_reject' | 'po_return' | 'po_cancel' | 'qt_select'; id: string; label: string; reason: string } | null>(null);
  const [convertModal, setConvertModal] = useState<{ prId: string; prNum: string; poNum: string; supplierId: string; expectedDate: string } | null>(null);

  const loadAll = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [biRes, supRes, prRes, qRes, poRes, billRes, whRes, prodResult] = await Promise.all([
        ProcApi.getBiSummary(businessId),
        ProcApi.listSuppliers(businessId, supSearch || undefined),
        ProcApi.listPrs(businessId),
        ProcApi.listQuotations(businessId),
        ProcApi.listPos(businessId),
        ProcApi.listVendorBills(businessId).catch(() => []),
        InventoryOpsApi.listWarehouses(businessId, false).catch(() => []),
        InventoryOpsApi.listProducts(businessId)
          .then((items) => ({ items, err: null as string | null }))
          .catch((e: any) => ({ items: [] as InvProduct[], err: e?.data?.detail || e?.message || 'Unable to load products.' })),
      ]);
      setBi(biRes);
      setSuppliers(supRes.items);
      setPrs(prRes);
      setQuotes(qRes);
      setPos(poRes);
      setBills(billRes);
      setWarehouses(whRes);
      setProducts(prodResult.items.filter((p) => p.active));
      setProductsError(prodResult.err);
      if (supRes.items.length > 0 && !poForm.supplierId) {
        setPoForm((p) => ({ ...p, supplierId: supRes.items[0].id }));
        setQtForm((p) => ({ ...p, supplierId: supRes.items[0].id }));
      }
      if (selectedPo) {
        const refreshed = poRes.find((p) => p.id === selectedPo.id);
        if (refreshed) setSelectedPo(refreshed);
      }
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Unable to load procurement data.');
    } finally {
      setLoading(false);
    }
  }, [businessId, supSearch, poForm.supplierId, selectedPo?.id]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleReasonSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reasonModal) return;
    setError(null);
    try {
      if (reasonModal.kind === 'pr_reject' || reasonModal.kind === 'pr_return' || reasonModal.kind === 'po_reject') {
        if (!canReject) {
          setError("Missing required permission: 'approvals.reject'.");
          return;
        }
      } else if (!canManageOrders) {
        setError("Missing required permission: 'procurement.orders.manage'.");
        return;
      }
      if (reasonModal.kind === 'pr_reject') await ProcApi.prAction(businessId, reasonModal.id, 'reject', { reason: reasonModal.reason });
      else if (reasonModal.kind === 'pr_return') await ProcApi.prAction(businessId, reasonModal.id, 'return', { reason: reasonModal.reason });
      else if (reasonModal.kind === 'pr_cancel') await ProcApi.prAction(businessId, reasonModal.id, 'cancel', { reason: reasonModal.reason });
      else if (reasonModal.kind === 'po_reject') await ProcApi.poAction(businessId, reasonModal.id, 'reject', { reason: reasonModal.reason });
      else if (reasonModal.kind === 'po_return') await ProcApi.poAction(businessId, reasonModal.id, 'return', { reason: reasonModal.reason });
      else if (reasonModal.kind === 'po_cancel') await ProcApi.poAction(businessId, reasonModal.id, 'cancel', { reason: reasonModal.reason });
      else if (reasonModal.kind === 'qt_select') await ProcApi.selectQuotation(businessId, reasonModal.id, reasonModal.reason);
      setNotice('Action recorded in audit log.');
      setReasonModal(null);
      await loadAll();
      if (comparePrId) setComparison(await ProcApi.compareQuotations(businessId, comparePrId));
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Action failed.');
    }
  };

  return (
    <div data-testid="procurement-page" className="space-y-6 pb-12">
      <div className="flex flex-col gap-3 border-b border-surface-elevated pb-4 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-3">
          <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/10 p-2.5 text-cyan-400">
            <ShoppingCart className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-slate-100">Procurement & Purchase Requests</h1>
            <p className="text-xs text-slate-400">
              Suppliers, PR lifecycle, RFQ comparisons, versioned POs, goods receipts (inventory sync), and 3-way bill matching.
            </p>
          </div>
        </div>
        <button type="button" onClick={() => loadAll()} disabled={loading} className="inline-flex items-center gap-1.5 self-start rounded-lg border border-surface-elevated px-3 py-1.5 text-xs text-slate-200 hover:bg-surface-elevated/50">
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>

      <div className="flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-950/25 px-3.5 py-2 text-xs text-amber-200">
        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
        Draft purchase requests are NOT committed spend. No automatic GL postings, payable postings, or supplier payments occur. Finance activation remains NO-GO pending WP24-01..03.
      </div>

      {permsError && (
        <div role="alert" className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2 text-xs text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0" /> {permsError}
        </div>
      )}

      {!permsLoading && !permsError && isReadOnly && (
        <div className="flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-2 text-xs text-cyan-200">
          <ShieldCheck className="h-4 w-4 shrink-0" /> Read-only access: mutations require procurement permissions and decisions require approval permissions.
        </div>
      )}

      {error && <div role="alert" className="flex items-center justify-between rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2 text-xs text-rose-200"><span>{error}</span><button type="button" onClick={() => setError(null)}><X className="h-3.5 w-3.5" /></button></div>}
      {notice && <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3.5 py-2 text-xs text-emerald-200"><CheckCircle2 className="h-4 w-4 shrink-0" /> {notice}</div>}

      <nav aria-label="Procurement Sections" className="flex flex-wrap gap-1.5 border-b border-surface-elevated pb-2.5">
        {[
          { id: 'dashboard', label: 'BI Dashboard', icon: Scale },
          { id: 'suppliers', label: 'Suppliers', icon: Truck },
          { id: 'requests', label: 'Purchase Requests', icon: ClipboardList },
          { id: 'quotations', label: 'RFQ & Quotations', icon: Scale },
          { id: 'orders', label: 'POs, GRN & Bills', icon: PackageCheck },
        ].map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button key={item.id} type="button" data-testid={`proc-tab-${item.id}`} onClick={() => setTab(item.id as ProcTab)} className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${active ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-200' : 'border-surface-elevated text-slate-300 hover:bg-surface-elevated/40'}`}>
              <Icon className="h-3.5 w-3.5" /> {item.label}
            </button>
          );
        })}
      </nav>

      {/* DASHBOARD */}
      {tab === 'dashboard' && bi && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><div className="text-xs text-slate-400">Avg PR Approval (hrs)</div><div className="mt-1 text-2xl font-bold text-slate-100">{bi.avg_pr_approval_hours ?? '—'}</div></div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><div className="text-xs text-slate-400">Overdue POs</div><div className="mt-1 text-2xl font-bold text-rose-300">{bi.overdue_po_count}</div></div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><div className="text-xs text-slate-400">Partial Deliveries</div><div className="mt-1 text-2xl font-bold text-amber-300">{bi.partial_delivery_po_count}</div></div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><div className="text-xs text-slate-400">Active Suppliers</div><div className="mt-1 text-2xl font-bold text-cyan-300">{suppliers.length}</div></div>
          </div>

          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-sm font-semibold text-slate-100">Spend Funnel by Currency (Distinct Stages)</h3>
              <button type="button" onClick={() => ProcApi.exportCsv(businessId, 'purchase-orders')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-slate-200"><Download className="h-3 w-3" /> Export POs CSV</button>
            </div>
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-1.5">Cur</th><th className="py-1.5 text-right">Draft/Req</th><th className="py-1.5 text-right">Approved PR</th><th className="py-1.5 text-right">Ordered PO</th><th className="py-1.5 text-right">Received GRN</th><th className="py-1.5 text-right">Invoiced</th><th className="py-1.5 text-right">Paid</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {bi.spend_by_currency.map((s) => (
                  <tr key={s.currency}>
                    <td className="py-1.5 font-mono">{s.currency}</td>
                    <td className="py-1.5 text-right">{formatProcMoney(s.requested_draft_total, s.currency)}</td>
                    <td className="py-1.5 text-right">{formatProcMoney(s.approved_pr_total, s.currency)}</td>
                    <td className="py-1.5 text-right text-cyan-300">{formatProcMoney(s.ordered_po_total, s.currency)}</td>
                    <td className="py-1.5 text-right">{formatProcMoney(s.received_grn_total, s.currency)}</td>
                    <td className="py-1.5 text-right">{formatProcMoney(s.linked_invoiced_total, s.currency)}</td>
                    <td className="py-1.5 text-right text-emerald-300">{formatProcMoney(s.paid_total, s.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* SUPPLIERS */}
      {tab === 'suppliers' && (
        <div className="space-y-4">
          {canManageOrders && (
            <form onSubmit={async (e) => {
              e.preventDefault(); setError(null);
              try {
                await ProcApi.createSupplier(businessId, {
                  supplier_code: supForm.code, supplier_name: supForm.name, category: supForm.category,
                  currency: supForm.currency, email: supForm.email || null, tax_id: supForm.taxId || null,
                  bank_name: supForm.bankName || null, bank_account_number: supForm.bankAcct || null,
                });
                setNotice(`Created supplier ${supForm.name} (banking reference masked to last 4).`);
                setSupForm({ code: '', name: '', category: 'MATERIALS', currency: 'AED', email: '', taxId: '', bankName: '', bankAcct: '' });
                await loadAll();
              } catch (err: any) { setError(err?.data?.detail || err?.message); }
            }} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-6">
              <input required placeholder="Code (SUP-01)" value={supForm.code} onChange={(e) => setSupForm({ ...supForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Legal supplier name" value={supForm.name} onChange={(e) => setSupForm({ ...supForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Category" value={supForm.category} onChange={(e) => setSupForm({ ...supForm, category: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Tax ID / TRN" value={supForm.taxId} onChange={(e) => setSupForm({ ...supForm, taxId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Bank account (masked)" value={supForm.bankAcct} onChange={(e) => setSupForm({ ...supForm, bankAcct: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Supplier</button>
            </form>
          )}
          <div className="flex justify-between gap-2">
            <input placeholder="Search suppliers..." value={supSearch} onChange={(e) => setSupSearch(e.target.value)} className="w-64 rounded-lg border border-surface-elevated bg-slate-900/60 px-3 py-1.5 text-xs text-slate-100" />
            <button type="button" onClick={() => ProcApi.exportCsv(businessId, 'suppliers')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2.5 py-1 text-xs text-slate-200"><Download className="h-3 w-3" /> Export CSV</button>
          </div>
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">Code</th><th className="py-2">Name</th><th className="py-2">Category</th><th className="py-2">Bank Ref</th><th className="py-2">Status</th><th className="py-2 text-right">Actions</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {suppliers.map((s) => (
                  <tr key={s.id}>
                    <td className="py-2 font-mono">{s.supplier_code}</td>
                    <td className="py-2">{s.supplier_name}</td>
                    <td className="py-2">{s.category}</td>
                    <td className="py-2 font-mono">{maskBankDisplay(s.bank_account_last4)}</td>
                    <td className="py-2 font-mono text-[11px]">{s.lifecycle_status}</td>
                    <td className="py-2 text-right">{canManageOrders && !s.is_archived && <button type="button" onClick={async () => { setError(null); try { await ProcApi.archiveSupplier(businessId, s.id); setNotice(`Archived ${s.supplier_code}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to archive supplier.'); } }} className="rounded bg-rose-700/80 px-2 py-0.5 text-[11px] text-white">Archive</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* PURCHASE REQUESTS */}
      {tab === 'requests' && (
        <div className="space-y-4">
          {canCreatePr && (
            <form onSubmit={async (e) => {
              e.preventDefault(); setError(null);
              const prodCheck = resolveSelectedProduct(prForm.productId, products, productsError);
              if (prodCheck.error) { setError(prodCheck.error); return; }
              try {
                await ProcApi.createPr(businessId, {
                  request_number: prForm.num, department: prForm.dept, request_date: prForm.reqDate,
                  required_by_date: prForm.needDate, business_justification: prForm.just, currency: prForm.currency,
                  lines: [{
                    product_id: prodCheck.productId,
                    description: prForm.desc,
                    quantity: prForm.qty,
                    unit_of_measure: 'EA',
                    estimated_unit_cost: prForm.unitCost,
                  }],
                });
                setNotice(`Created PR ${prForm.num} (Draft — not committed spend).`);
                setPrForm((p) => ({ ...p, num: '', just: '', productId: '', desc: '', unitCost: '' }));
                await loadAll();
              } catch (err: any) { setError(err?.data?.detail || err?.message); }
            }} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-7">
              <input required placeholder="PR # (PR-01)" value={prForm.num} onChange={(e) => setPrForm({ ...prForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Justification" value={prForm.just} onChange={(e) => setPrForm({ ...prForm, just: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select
                aria-label="Product (optional)"
                value={prForm.productId}
                onChange={(e) => {
                  const val = e.target.value;
                  const picked = products.find((p) => String(p.id) === val);
                  setPrForm((prev) => ({
                    ...prev,
                    productId: val,
                    desc: picked && !prev.desc.trim() ? `${picked.sku} — ${picked.name}` : prev.desc,
                  }));
                }}
                className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="">{productsError ? 'Products unavailable' : products.length === 0 ? 'No catalog products' : 'Link product (optional)...'}</option>
                {products.map((prod) => (
                  <option key={prod.id} value={String(prod.id)}>
                    {prod.sku} — {prod.name}
                  </option>
                ))}
              </select>
              <input required placeholder="Item description" value={prForm.desc} onChange={(e) => setPrForm({ ...prForm, desc: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required type="number" step="1" min="1" placeholder="Qty" value={prForm.qty} onChange={(e) => setPrForm({ ...prForm, qty: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required type="number" step="0.01" placeholder="Est. unit cost" value={prForm.unitCost} onChange={(e) => setPrForm({ ...prForm, unitCost: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Create PR</button>
              {productsError && <p className="col-span-full text-[11px] text-amber-300">Product catalog could not be loaded: {productsError}</p>}
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <div className="flex justify-between mb-2"><h3 className="text-sm font-semibold text-slate-100">Purchase Requests</h3><button type="button" onClick={() => ProcApi.exportCsv(businessId, 'purchase-requests')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-slate-200"><Download className="h-3 w-3" /> Export CSV</button></div>
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">#</th><th className="py-2">Dept</th><th className="py-2">Justification</th><th className="py-2 text-right">Est. Total</th><th className="py-2">Status</th><th className="py-2 text-right">Actions</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {prs.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2 font-mono">{p.request_number}</td>
                    <td className="py-2">{p.department}</td>
                    <td className="py-2">{p.business_justification}</td>
                    <td className="py-2 text-right">{formatProcMoney(p.estimated_total, p.currency)}</td>
                    <td className="py-2 font-mono text-[11px]">{p.status}</td>
                    <td className="py-2 text-right space-x-1">
                      {canSubmitPr && (p.status === 'DRAFT' || p.status === 'RETURNED') && <button type="button" onClick={async () => { setError(null); try { await ProcApi.prAction(businessId, p.id, 'submit'); setNotice(`Submitted ${p.request_number}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to submit PR.'); } }} className="rounded bg-amber-600/80 px-2 py-0.5 text-[11px] text-white">Submit</button>}
                      {canManageOrders && p.status === 'APPROVED' && (
                        <button
                          type="button"
                          onClick={() => setConvertModal({ prId: p.id, prNum: p.request_number, poNum: `PO-${p.request_number}`, supplierId: p.suggested_supplier_id || suppliers[0]?.id || '', expectedDate: '' })}
                          className="rounded bg-cyan-600 px-2 py-0.5 text-[11px] text-white"
                        >
                          Convert to PO
                        </button>
                      )}
                      {(p.status === 'SUBMITTED' || p.status === 'UNDER_REVIEW') && (
                        <>
                          {canApprove && <button type="button" onClick={async () => { setError(null); try { await ProcApi.prAction(businessId, p.id, 'approve', {}); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Approve</button>}
                          {canReject && (
                            <>
                              <button type="button" onClick={() => setReasonModal({ kind: 'pr_return', id: p.id, label: p.request_number, reason: '' })} className="rounded border border-amber-500/40 px-2 py-0.5 text-[11px] text-amber-200">Return</button>
                              <button type="button" onClick={() => setReasonModal({ kind: 'pr_reject', id: p.id, label: p.request_number, reason: '' })} className="rounded bg-rose-700 px-2 py-0.5 text-[11px] text-white">Reject</button>
                            </>
                          )}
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

      {/* QUOTATIONS */}
      {tab === 'quotations' && (
        <div className="space-y-4">
          {canManageOrders && (
            <form onSubmit={async (e) => {
              e.preventDefault(); setError(null);
              try {
                await ProcApi.createQuotation(businessId, {
                  quotation_number: qtForm.num, purchase_request_id: qtForm.prId || null, supplier_id: qtForm.supplierId,
                  quote_date: today, valid_until: qtForm.validUntil, delivery_lead_days: Number(qtForm.leadDays),
                  lines: [{ description: qtForm.desc, quantity: qtForm.qty, unit_price: qtForm.price }],
                });
                setNotice(`Added quotation ${qtForm.num}.`);
                setQtForm((p) => ({ ...p, num: '', desc: '', price: '' }));
                await loadAll();
              } catch (err: any) { setError(err?.data?.detail || err?.message); }
            }} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-6">
              <input required placeholder="Quote # (QT-01)" value={qtForm.num} onChange={(e) => setQtForm({ ...qtForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select value={qtForm.prId} onChange={(e) => setQtForm({ ...qtForm, prId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">PR (optional)</option>{prs.map((p) => <option key={p.id} value={p.id}>{p.request_number}</option>)}</select>
              <select required value={qtForm.supplierId} onChange={(e) => setQtForm({ ...qtForm, supplierId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">{suppliers.map((s) => <option key={s.id} value={s.id}>{s.supplier_code}</option>)}</select>
              <input required placeholder="Description" value={qtForm.desc} onChange={(e) => setQtForm({ ...qtForm, desc: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required type="number" step="0.01" placeholder="Unit price" value={qtForm.price} onChange={(e) => setQtForm({ ...qtForm, price: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Quote</button>
            </form>
          )}
          <div className="flex items-center gap-2">
            <select value={comparePrId} onChange={async (e) => { setComparePrId(e.target.value); if (e.target.value) setComparison(await ProcApi.compareQuotations(businessId, e.target.value)); else setComparison(null); }} className="rounded border border-surface-elevated bg-slate-900/60 px-3 py-1.5 text-xs text-slate-100">
              <option value="">Compare quotations for PR...</option>
              {prs.map((p) => <option key={p.id} value={p.id}>{p.request_number}</option>)}
            </select>
          </div>
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">Quote #</th><th className="py-2">Supplier</th><th className="py-2 text-right">Total</th><th className="py-2 text-right">Lead (d)</th><th className="py-2">Status</th><th className="py-2 text-right">Actions</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {(comparison?.quotations ?? quotes).map((q) => (
                  <tr key={q.id}>
                    <td className="py-2 font-mono">{q.quotation_number}{comparison?.lowest_price_quotation_id === q.id ? ' ★ Lowest' : ''}</td>
                    <td className="py-2">{q.supplier_name || q.supplier_id}</td>
                    <td className="py-2 text-right">{formatProcMoney(q.total_amount, q.currency)}</td>
                    <td className="py-2 text-right">{q.delivery_lead_days}</td>
                    <td className="py-2 font-mono text-[11px]">{q.status}</td>
                    <td className="py-2 text-right">{canManageOrders && !q.is_selected && <button type="button" onClick={() => setReasonModal({ kind: 'qt_select', id: q.id, label: q.quotation_number, reason: '' })} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Select</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* PURCHASE ORDERS, GRN & BILL MATCHING */}
      {tab === 'orders' && (
        <div className="space-y-4">
          {canManageOrders && (
            <form onSubmit={async (e) => {
              e.preventDefault(); setError(null);
              const dateErr = validatePoDates(today, poForm.expectedDate || null);
              if (dateErr) { setError(dateErr); return; }
              const prodCheck = poForm.prId || poForm.quoteId
                ? { productId: null, product: null, error: null }
                : resolveSelectedProduct(poForm.productId, products, productsError);
              if (prodCheck.error) { setError(prodCheck.error); return; }
              try {
                await ProcApi.createPo(businessId, {
                  po_number: poForm.num, supplier_id: poForm.supplierId, purchase_request_id: poForm.prId || null,
                  quotation_id: poForm.quoteId || null, order_date: today, expected_date: poForm.expectedDate || null, currency: poForm.currency,
                  lines: poForm.prId || poForm.quoteId ? undefined : [{ product_id: prodCheck.productId, description: poForm.desc, quantity: poForm.qty, unit_price: poForm.price }],
                });
                setNotice(`Created draft PO ${poForm.num}.`);
                setPoForm((p) => ({ ...p, num: '', prId: '', quoteId: '', productId: '', desc: '', price: '', expectedDate: '' }));
                await loadAll();
              } catch (err: any) { setError(err?.data?.detail || err?.message); }
            }} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-8">
              <input required placeholder="PO # (PO-01)" value={poForm.num} onChange={(e) => setPoForm({ ...poForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select required value={poForm.supplierId} onChange={(e) => setPoForm({ ...poForm, supplierId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">{suppliers.map((s) => <option key={s.id} value={s.id}>{s.supplier_code}</option>)}</select>
              <select value={poForm.prId} onChange={(e) => setPoForm({ ...poForm, prId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">From approved PR...</option>{prs.filter((p) => p.status === 'APPROVED').map((p) => <option key={p.id} value={p.id}>{p.request_number}</option>)}</select>
              <select
                aria-label="PO Product (optional)"
                disabled={Boolean(poForm.prId)}
                value={poForm.productId}
                onChange={(e) => {
                  const val = e.target.value;
                  const picked = products.find((p) => String(p.id) === val);
                  setPoForm((prev) => ({
                    ...prev,
                    productId: val,
                    desc: picked && !prev.desc.trim() ? `${picked.sku} — ${picked.name}` : prev.desc,
                  }));
                }}
                className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                <option value="">{productsError ? 'Products unavailable' : products.length === 0 ? 'No catalog products' : 'Link product...'}</option>
                {products.map((prod) => (
                  <option key={prod.id} value={String(prod.id)}>
                    {prod.sku} — {prod.name}
                  </option>
                ))}
              </select>
              <input disabled={Boolean(poForm.prId)} placeholder="Manual item" value={poForm.desc} onChange={(e) => setPoForm({ ...poForm, desc: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40" />
              <input disabled={Boolean(poForm.prId)} type="number" step="0.01" placeholder="Unit price" value={poForm.price} onChange={(e) => setPoForm({ ...poForm, price: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40" />
              <input type="date" aria-label="Expected delivery date" title="Expected delivery date (optional)" min={today} value={poForm.expectedDate} onChange={(e) => setPoForm({ ...poForm, expectedDate: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Create PO</button>
              {productsError && <p className="col-span-full text-[11px] text-amber-300">Product catalog could not be loaded: {productsError}</p>}
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">PO #</th><th className="py-2 text-right">Total</th><th className="py-2">Ver</th><th className="py-2">Workflow Status</th><th className="py-2 text-right">Actions</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {pos.map((po) => (
                  <tr key={po.id}>
                    <td className="py-2 font-mono">{po.po_number}</td>
                    <td className="py-2 text-right">{formatProcMoney(po.total_amount, po.currency)}</td>
                    <td className="py-2 font-mono">v{po.current_version_number}</td>
                    <td className="py-2 font-mono text-[11px]">{po.workflow_status}</td>
                    <td className="py-2 text-right space-x-1">
                      <button type="button" onClick={() => setSelectedPo(po)} className="rounded border border-surface-elevated px-2 py-0.5 text-[11px]">Manage</button>
                      {canManageOrders && po.workflow_status === 'DRAFT' && <button type="button" onClick={async () => { setError(null); try { await ProcApi.poAction(businessId, po.id, 'submit'); setNotice(`Submitted ${po.po_number}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to submit PO.'); } }} className="rounded bg-amber-600/80 px-2 py-0.5 text-[11px] text-white">Submit</button>}
                      {canApprove && po.workflow_status === 'PENDING_APPROVAL' && <button type="button" onClick={async () => { setError(null); try { await ProcApi.poAction(businessId, po.id, 'approve', {}); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Approve</button>}
                      {canReject && po.workflow_status === 'PENDING_APPROVAL' && (
                        <>
                          <button type="button" onClick={() => setReasonModal({ kind: 'po_return', id: po.id, label: po.po_number, reason: '' })} className="rounded border border-amber-500/40 px-2 py-0.5 text-[11px] text-amber-200">Return</button>
                          <button type="button" onClick={() => setReasonModal({ kind: 'po_reject', id: po.id, label: po.po_number, reason: '' })} className="rounded bg-rose-700 px-2 py-0.5 text-[11px] text-white">Reject</button>
                        </>
                      )}
                      {canManageOrders && po.workflow_status === 'APPROVED' && <button type="button" onClick={async () => { setError(null); try { await ProcApi.poAction(businessId, po.id, 'issue'); setNotice(`Issued ${po.po_number}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to issue PO.'); } }} className="rounded bg-cyan-600 px-2 py-0.5 text-[11px] text-white">Issue</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selectedPo && (
            <div className="space-y-3 rounded-xl border border-cyan-500/30 bg-surface p-4 text-xs">
              <div className="flex items-center justify-between"><h4 className="text-sm font-bold text-slate-100">{selectedPo.po_number} — {selectedPo.workflow_status}</h4><button type="button" onClick={() => setSelectedPo(null)} className="text-slate-400">Close</button></div>
              {canReceiveGoods && ['ISSUED', 'PARTIALLY_RECEIVED'].includes(selectedPo.workflow_status) && (
                <form onSubmit={async (e) => {
                  e.preventDefault(); setError(null);
                  const ln = selectedPo.lines.find((l) => l.id === grnForm.poLineId);
                  if (!ln) { setError('Select a PO line.'); return; }
                  const err = validateReceiptQty(grnForm.qty, String(Number(ln.quantity_ordered) - Number(ln.quantity_received)));
                  if (err) { setError(err); return; }
                  try {
                    await ProcApi.receiveGoods(businessId, selectedPo.id, {
                      grn_number: grnForm.num,
                      receipt_date: today,
                      warehouse_location: grnForm.warehouseId
                        ? warehouses.find((w) => w.id === grnForm.warehouseId)?.name || grnForm.warehouse
                        : grnForm.warehouse,
                      warehouse_id: grnForm.warehouseId || null,
                      sync_inventory: true,
                      lines: [{ po_line_id: ln.id, quantity_received: grnForm.qty }],
                    });
                    setNotice(`Recorded GRN ${grnForm.num} (zero GL auto-postings).`);
                    setGrnForm({ num: '', poLineId: '', qty: '', warehouse: 'Main Warehouse', warehouseId: '' });
                    await loadAll();
                  } catch (errObj: any) { setError(errObj?.data?.detail || errObj?.message); }
                }} className="grid grid-cols-1 gap-2 rounded border border-surface-elevated p-3 sm:grid-cols-5">
                  <input required placeholder="GRN #" value={grnForm.num} onChange={(e) => setGrnForm({ ...grnForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" />
                  <select required value={grnForm.poLineId} onChange={(e) => setGrnForm({ ...grnForm, poLineId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100"><option value="">PO line...</option>{selectedPo.lines.map((l) => <option key={l.id} value={l.id}>{l.description} (rem {Number(l.quantity_ordered) - Number(l.quantity_received)})</option>)}</select>
                  <input required type="number" step="0.0001" placeholder="Qty received" value={grnForm.qty} onChange={(e) => setGrnForm({ ...grnForm, qty: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" />
                  {warehouses.length > 0 ? (
                    <select value={grnForm.warehouseId} onChange={(e) => setGrnForm({ ...grnForm, warehouseId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100">
                      <option value="">Warehouse (default label)...</option>
                      {warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
                    </select>
                  ) : (
                    <input placeholder="Warehouse" value={grnForm.warehouse} onChange={(e) => setGrnForm({ ...grnForm, warehouse: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" />
                  )}
                  <button type="submit" className="rounded bg-cyan-600 px-2 py-1 text-white">Receive Goods</button>
                </form>
              )}
              {canManageOrders && bills.length > 0 && (
                <div className="flex items-center gap-2">
                  <select defaultValue="" onChange={async (e) => {
                    if (!e.target.value) return; setError(null);
                    try { const res = await ProcApi.linkBill(businessId, selectedPo.id, e.target.value); setNotice(`Linked bill. 3-way match: ${res.match.match_status}.`); await loadAll(); }
                    catch (errObj: any) { setError(errObj?.data?.detail || errObj?.message); }
                  }} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100">
                    <option value="">Link existing vendor bill for 3-way match...</option>
                    {bills.filter((b) => b.supplier_id === selectedPo.supplier_id).map((b) => <option key={b.id} value={b.id}>{b.bill_number} ({b.total_amount} {b.currency})</option>)}
                  </select>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {convertModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setError(null);
              const dateErr = validatePoDates(today, convertModal.expectedDate || null);
              if (dateErr) { setError(dateErr); return; }
              try {
                const po = await ProcApi.convertPrToPo(businessId, convertModal.prId, {
                  po_number: convertModal.poNum,
                  supplier_id: convertModal.supplierId || null,
                  order_date: today,
                  expected_date: convertModal.expectedDate || null,
                });
                setNotice(`Converted ${convertModal.prNum} to draft PO ${po.po_number} (zero GL postings).`);
                setConvertModal(null);
                setTab('orders');
                await loadAll();
              } catch (err: any) {
                setError(err?.data?.detail || err?.message || 'Failed to convert PR to PO.');
              }
            }}
            className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5 text-xs"
          >
            <h4 className="text-sm font-bold text-slate-100">Convert {convertModal.prNum} to Purchase Order</h4>
            {error && (
              <div role="alert" className="rounded border border-rose-500/40 bg-rose-950/50 px-2.5 py-1.5 text-xs text-rose-200">
                {error}
              </div>
            )}
            <label className="block text-slate-300">
              PO Number
              <input required value={convertModal.poNum} onChange={(e) => setConvertModal({ ...convertModal, poNum: e.target.value })} className="mt-1 w-full rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 font-mono text-slate-100" />
            </label>
            <label className="block text-slate-300">
              Supplier
              <select required value={convertModal.supplierId} onChange={(e) => setConvertModal({ ...convertModal, supplierId: e.target.value })} className="mt-1 w-full rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-slate-100">
                <option value="">Select supplier...</option>
                {suppliers.filter((s) => !s.is_archived).map((s) => <option key={s.id} value={s.id}>{s.supplier_code} — {s.supplier_name}</option>)}
              </select>
            </label>
            <label className="block text-slate-300">
              Expected Delivery Date (optional)
              <input type="date" min={today} value={convertModal.expectedDate} onChange={(e) => setConvertModal({ ...convertModal, expectedDate: e.target.value })} className="mt-1 w-full rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-slate-100" />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setConvertModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-slate-300">Cancel</button>
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white">Create Draft PO</button>
            </div>
          </form>
        </div>
      )}

      {reasonModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={handleReasonSubmit} className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5">
            <h4 className="text-sm font-bold text-slate-100">Documented Reason — {reasonModal.label}</h4>
            <textarea required minLength={3} rows={3} value={reasonModal.reason} onChange={(e) => setReasonModal({ ...reasonModal, reason: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-3 py-2 text-xs text-slate-100" />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setReasonModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-xs text-slate-300">Cancel</button>
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1 text-xs font-semibold text-white">Confirm</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
