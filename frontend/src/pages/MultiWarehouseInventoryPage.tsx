import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeftRight,
  ClipboardCheck,
  Download,
  Lock,
  Package,
  RefreshCw,
  ScrollText,
  Warehouse,
} from 'lucide-react';
import {
  InvBalance,
  InvBiSummary,
  InvMovement,
  InvProduct,
  InvReservation,
  InvStockCount,
  InvTransfer,
  InvUom,
  InvWarehouse,
  InventoryOpsApi,
  formatQty,
  validateTransferReceipt,
  validateUomQty,
} from '../services/inventoryOps';
import { getActiveBusinessId } from '../utils/activeBusiness';
import { AuthService } from '../services/auth';
import { useEffectivePermissions } from '../hooks/useEffectivePermissions';

interface Props {
  businessId?: string;
  activeRole?: string | null;
}

type TabKey = 'bi' | 'warehouses' | 'balances' | 'transfers' | 'reservations' | 'counts' | 'ledger';

export const MultiWarehouseInventoryPage: React.FC<Props> = ({ businessId: bizProp, activeRole: _activeRole }) => {
  const businessId = getActiveBusinessId(bizProp);
  const [tab, setTab] = useState<TabKey>('bi');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [bi, setBi] = useState<InvBiSummary | null>(null);
  const [warehouses, setWarehouses] = useState<InvWarehouse[]>([]);
  const [uoms, setUoms] = useState<InvUom[]>([]);
  const [products, setProducts] = useState<InvProduct[]>([]);
  const [balances, setBalances] = useState<InvBalance[]>([]);
  const [transfers, setTransfers] = useState<InvTransfer[]>([]);
  const [reservations, setReservations] = useState<InvReservation[]>([]);
  const [counts, setCounts] = useState<InvStockCount[]>([]);
  const [movements, setMovements] = useState<InvMovement[]>([]);

  const [whForm, setWhForm] = useState({ code: '', name: '', type: 'STANDARD', allowNeg: false });
  const [locForm, setLocForm] = useState({ whId: '', code: '', name: '', zone: '', aisle: '', rack: '', bin: '', isQuarantine: false });
  const [uomForm, setUomForm] = useState({ code: '', name: '', allowFrac: true, precision: 3 });
  const [opForm, setOpForm] = useState({ whId: '', locId: '', productId: '', uomId: '', type: 'OPENING_STOCK', qty: '', unitCost: '', currency: 'AED', ref: '' });
  const [prodForm, setProdForm] = useState({ sku: '', name: '', category: '', subcategory: '', unitCost: '', sellingPrice: '0', costApplicability: 'APPLICABLE' });
  const [trForm, setTrForm] = useState({ num: '', srcWh: '', dstWh: '', productId: '', qty: '' });
  const [recvModal, setRecvModal] = useState<{ transfer: InvTransfer; lineId: string; outstanding: string; ref: string; recv: string; dmg: string; miss: string } | null>(null);
  const [resForm, setResForm] = useState({ num: '', whId: '', productId: '', qty: '', sourceRef: '' });
  const [cntForm, setCntForm] = useState({ num: '', whId: '', productId: '', countedQty: '', type: 'CYCLE' });
  const [reasonModal, setReasonModal] = useState<{ label: string; reason: string; onConfirm: (r: string) => Promise<void> } | null>(null);

  const { hasAnyPermission } = useEffectivePermissions(AuthService.getActiveOrgId());
  const canOperate = hasAnyPermission('inventory.products.create', 'inventory.products.update', 'inventory.stock.manage');
  const today = new Date().toISOString().slice(0, 10);

  const loadAll = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [biRes, whRes, uRes, pRes, bRes, trRes, rRes, cRes, mRes] = await Promise.all([
        InventoryOpsApi.getBiSummary(businessId),
        InventoryOpsApi.listWarehouses(businessId, true),
        InventoryOpsApi.listUoms(businessId),
        InventoryOpsApi.listProducts(businessId),
        InventoryOpsApi.listBalances(businessId),
        InventoryOpsApi.listTransfers(businessId),
        InventoryOpsApi.listReservations(businessId),
        InventoryOpsApi.listCounts(businessId),
        InventoryOpsApi.listMovements(businessId),
      ]);
      setBi(biRes);
      setWarehouses(whRes);
      setUoms(uRes);
      setProducts(pRes);
      setBalances(bRes.items);
      setTransfers(trRes);
      setReservations(rRes);
      setCounts(cRes);
      setMovements(mRes);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to load inventory workspace.');
    } finally {
      setLoading(false);
    }
  }, [businessId]);

  useEffect(() => { loadAll(); }, [loadAll]);

  if (!businessId) {
    return (
      <div className="rounded-xl border border-surface-elevated bg-surface p-6 text-sm text-slate-300">
        Select an active business workspace to manage multi-warehouse inventory.
      </div>
    );
  }

  const whName = (id: string) => warehouses.find((w) => w.id === id)?.code || id.slice(0, 8);
  const prodSku = (id: number) => products.find((p) => p.id === id)?.sku || String(id);
  const activeWhs = warehouses.filter((w) => w.status === 'ACTIVE');

  const tabs: Array<{ id: TabKey; label: string; icon: React.ElementType }> = [
    { id: 'bi', label: 'BI & Valuation', icon: Package },
    { id: 'warehouses', label: 'Warehouses & Bins', icon: Warehouse },
    { id: 'balances', label: 'Stock & Operations', icon: Package },
    { id: 'transfers', label: 'Transfers', icon: ArrowLeftRight },
    { id: 'reservations', label: 'Reservations', icon: Lock },
    { id: 'counts', label: 'Stock Counts', icon: ClipboardCheck },
    { id: 'ledger', label: 'Movement Ledger', icon: ScrollText },
  ];

  const handleReasonSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reasonModal) return;
    setError(null);
    try {
      await reasonModal.onConfirm(reasonModal.reason);
      setReasonModal(null);
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Action failed.');
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-surface-elevated bg-surface p-5">
        <div>
          <h1 className="text-xl font-bold text-slate-100">Multi-Warehouse & Inventory Operations</h1>
          <p className="text-xs text-slate-400">
            Operational stock ledger, decimal UoM precision, transfers, reservations & FIFO valuation (zero automatic GL postings).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => InventoryOpsApi.exportCsv(businessId, 'balances')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-surface-elevated px-3 py-1.5 text-xs text-slate-200 hover:bg-surface-elevated"
          >
            <Download className="h-3.5 w-3.5" /> Export Balances
          </button>
          <button
            type="button"
            onClick={loadAll}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 px-4 py-2 text-xs text-amber-200">
        Operational valuation is strictly separated from accounting-confirmed GL balances. All movements in this module record <code className="font-mono">gl_posted=false</code>. Missing unit costs stay uncosted (Migration 027).
      </div>

      {error && <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-2 text-xs text-rose-200">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/30 px-4 py-2 text-xs text-emerald-200">{notice}</div>}

      <div className="flex flex-wrap gap-1.5 rounded-xl border border-surface-elevated bg-surface p-1.5">
        {tabs.map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                active ? 'bg-cyan-950/60 text-cyan-300 border border-cyan-500/30' : 'text-slate-400 hover:text-white'
              }`}
            >
              <Icon className="h-3.5 w-3.5" /> {t.label}
            </button>
          );
        })}
      </div>

      {tab === 'bi' && bi && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
            {[
              ['Warehouses', String(bi.active_warehouse_count)],
              ['On-Hand Qty', formatQty(bi.total_on_hand_qty)],
              ['Available Qty', formatQty(bi.total_available_qty)],
              ['Reserved Qty', formatQty(bi.total_reserved_qty)],
              ['In-Transit Qty', formatQty(bi.total_in_transit_qty)],
              ['Low Stock Alerts', String(bi.low_stock_alert_count)],
            ].map(([label, val]) => (
              <div key={label} className="rounded-xl border border-surface-elevated bg-surface p-3">
                <div className="text-[11px] text-slate-400">{label}</div>
                <div className="mt-1 text-lg font-bold text-slate-100">{val}</div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <h3 className="mb-2 text-sm font-semibold text-slate-100">Operational Valuation (By Currency — Non-GL)</h3>
              {bi.valuation_by_currency.length === 0 ? (
                <p className="text-xs text-slate-400">No active valuation layers recorded yet.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr><th className="py-1.5">Currency</th><th className="py-1.5 text-right">Costed Qty</th><th className="py-1.5 text-right">Value</th><th className="py-1.5 text-right">Avg Cost</th><th className="py-1.5 text-right">Uncosted</th></tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                    {bi.valuation_by_currency.map((v) => (
                      <tr key={v.currency}>
                        <td className="py-1.5 font-mono">{v.currency}</td>
                        <td className="py-1.5 text-right">{formatQty(v.costed_qty)}</td>
                        <td className="py-1.5 text-right font-semibold">
                          {v.total_value === null || v.total_value === undefined ? (
                            <span className="text-amber-300">UNCOSTED</span>
                          ) : (
                            <span>
                              {Number(v.total_value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                              {v.valuation_complete === false && (
                                <span className="ml-1 rounded border border-amber-500/40 bg-amber-950/50 px-1 py-0.5 text-[10px] font-normal text-amber-300">
                                  Partial
                                </span>
                              )}
                            </span>
                          )}
                        </td>
                        <td className="py-1.5 text-right">{v.weighted_avg_unit_cost !== null && v.weighted_avg_unit_cost !== undefined ? formatQty(v.weighted_avg_unit_cost) : '—'}</td>
                        <td className="py-1.5 text-right text-amber-300">{formatQty(v.uncosted_qty)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <h3 className="mb-2 text-sm font-semibold text-slate-100">Stock by Warehouse</h3>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-surface-elevated text-slate-400">
                  <tr><th className="py-1.5">Code</th><th className="py-1.5 text-right">On-Hand</th><th className="py-1.5 text-right">Reserved</th><th className="py-1.5 text-right">In-Transit</th><th className="py-1.5 text-right">Available</th></tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                  {bi.by_warehouse.map((w) => (
                    <tr key={w.warehouse_id}>
                      <td className="py-1.5 font-mono">{w.code}</td>
                      <td className="py-1.5 text-right">{formatQty(w.on_hand_qty)}</td>
                      <td className="py-1.5 text-right">{formatQty(w.reserved_qty)}</td>
                      <td className="py-1.5 text-right text-cyan-300">{formatQty(w.in_transit_qty)}</td>
                      <td className="py-1.5 text-right font-semibold">{formatQty(w.available_qty)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === 'warehouses' && (
        <div className="space-y-4">
          {canOperate && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <form
                onSubmit={async (e) => {
                  e.preventDefault(); setError(null);
                  try {
                    await InventoryOpsApi.createWarehouse(businessId, { code: whForm.code, name: whForm.name, warehouse_type: whForm.type, allow_negative_stock: whForm.allowNeg });
                    setNotice(`Created warehouse ${whForm.code}.`);
                    setWhForm({ code: '', name: '', type: 'STANDARD', allowNeg: false });
                    await loadAll();
                  } catch (err: any) { setError(err?.data?.detail || err?.message); }
                }}
                className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-4"
              >
                <input required placeholder="Code (WH-DXB)" value={whForm.code} onChange={(e) => setWhForm({ ...whForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
                <input required placeholder="Warehouse Name" value={whForm.name} onChange={(e) => setWhForm({ ...whForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
                <select value={whForm.type} onChange={(e) => setWhForm({ ...whForm, type: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                  <option value="STANDARD">STANDARD</option><option value="DISTRIBUTION">DISTRIBUTION</option><option value="RETAIL">RETAIL</option><option value="QUARANTINE">QUARANTINE</option>
                </select>
                <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Warehouse</button>
              </form>

              <form
                onSubmit={async (e) => {
                  e.preventDefault(); setError(null);
                  try {
                    await InventoryOpsApi.createLocation(businessId, locForm.whId, { code: locForm.code, name: locForm.name, zone: locForm.zone || null, aisle: locForm.aisle || null, rack: locForm.rack || null, bin: locForm.bin || null, is_quarantine: locForm.isQuarantine });
                    setNotice(`Added location ${locForm.code}.`);
                    setLocForm({ ...locForm, code: '', name: '', zone: '', aisle: '', rack: '', bin: '', isQuarantine: false });
                    await loadAll();
                  } catch (err: any) { setError(err?.data?.detail || err?.message); }
                }}
                className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-4"
              >
                <select required value={locForm.whId} onChange={(e) => setLocForm({ ...locForm, whId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                  <option value="">Warehouse...</option>{activeWhs.map((w) => <option key={w.id} value={w.id}>{w.code}</option>)}
                </select>
                <input required placeholder="Loc Code (Z1-A1-B1)" value={locForm.code} onChange={(e) => setLocForm({ ...locForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
                <input required placeholder="Name" value={locForm.name} onChange={(e) => setLocForm({ ...locForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
                <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Location</button>
              </form>
            </div>
          )}

          {canOperate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault(); setError(null);
                try {
                  await InventoryOpsApi.createUom(businessId, { code: uomForm.code, name: uomForm.name, allow_fractional: uomForm.allowFrac, precision_decimals: uomForm.allowFrac ? uomForm.precision : 0 });
                  setNotice(`Created UoM ${uomForm.code}.`);
                  setUomForm({ code: '', name: '', allowFrac: true, precision: 3 });
                  await loadAll();
                } catch (err: any) { setError(err?.data?.detail || err?.message); }
              }}
              className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-5"
            >
              <input required placeholder="UoM Code (KG)" value={uomForm.code} onChange={(e) => setUomForm({ ...uomForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Name (Kilogram)" value={uomForm.name} onChange={(e) => setUomForm({ ...uomForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-300"><input type="checkbox" checked={uomForm.allowFrac} onChange={(e) => setUomForm({ ...uomForm, allowFrac: e.target.checked })} /> Fractional</label>
              <input type="number" min={0} max={4} disabled={!uomForm.allowFrac} value={uomForm.allowFrac ? uomForm.precision : 0} onChange={(e) => setUomForm({ ...uomForm, precision: Number(e.target.value) })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add UoM</button>
            </form>
          )}

          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Code</th><th className="py-2">Name</th><th className="py-2">Type</th><th className="py-2">Status</th><th className="py-2">Locations</th><th className="py-2 text-right">Action</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {warehouses.map((w) => (
                  <tr key={w.id}>
                    <td className="py-2 font-mono">{w.code}</td>
                    <td className="py-2">{w.name}</td>
                    <td className="py-2">{w.warehouse_type}</td>
                    <td className="py-2 font-mono text-[11px]">{w.status}</td>
                    <td className="py-2 text-[11px] text-slate-400">{w.locations.map((l) => l.code).join(', ')}</td>
                    <td className="py-2 text-right">
                      {canOperate && w.status === 'ACTIVE' && (
                        <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.updateWarehouse(businessId, w.id, { status: 'INACTIVE' }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded border border-rose-500/40 px-2 py-0.5 text-[11px] text-rose-300">Deactivate</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'balances' && (
        <div className="space-y-4">
          {canOperate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault(); setError(null);
                try {
                  const created = await InventoryOpsApi.createProduct(businessId, {
                    sku: prodForm.sku.trim(),
                    name: prodForm.name.trim(),
                    category: prodForm.category.trim(),
                    subcategory: prodForm.subcategory.trim() || 'General',
                    unit_cost: prodForm.unitCost.trim() === '' ? null : prodForm.unitCost.trim(),
                    selling_price: prodForm.sellingPrice.trim() || '0',
                    cost_applicability: prodForm.costApplicability,
                  });
                  setNotice(`Registered product ${created.sku} (zero stock movements created).`);
                  setProdForm({ sku: '', name: '', category: '', subcategory: '', unitCost: '', sellingPrice: '0', costApplicability: 'APPLICABLE' });
                  await loadAll();
                } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to create product.'); }
              }}
              className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-8"
            >
              <input required placeholder="SKU (SKU-001)" value={prodForm.sku} onChange={(e) => setProdForm({ ...prodForm, sku: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Product name" value={prodForm.name} onChange={(e) => setProdForm({ ...prodForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Category" value={prodForm.category} onChange={(e) => setProdForm({ ...prodForm, category: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Subcategory" value={prodForm.subcategory} onChange={(e) => setProdForm({ ...prodForm, subcategory: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input type="number" step="0.01" min="0" placeholder="Unit Cost (opt)" value={prodForm.unitCost} onChange={(e) => setProdForm({ ...prodForm, unitCost: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required type="number" step="0.01" min="0" placeholder="Selling Price" value={prodForm.sellingPrice} onChange={(e) => setProdForm({ ...prodForm, sellingPrice: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select value={prodForm.costApplicability} onChange={(e) => setProdForm({ ...prodForm, costApplicability: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                <option value="APPLICABLE">Costed Item</option>
                <option value="NOT_APPLICABLE">Non-Stock / Virtual</option>
              </select>
              <button type="submit" className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white">Add Product</button>
            </form>
          )}
          {canOperate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault(); setError(null);
                const chosenUom = uoms.find((u) => u.id === opForm.uomId);
                const qErr = validateUomQty(opForm.qty, chosenUom);
                if (qErr) { setError(qErr); return; }
                try {
                  await InventoryOpsApi.recordOperation(businessId, {
                    warehouse_id: opForm.whId, location_id: opForm.locId || null, product_id: Number(opForm.productId),
                    uom_id: opForm.uomId || null, movement_type: opForm.type, quantity: opForm.qty,
                    unit_cost: opForm.unitCost === '' ? null : opForm.unitCost, currency: opForm.currency,
                    movement_date: today, reference: opForm.ref || null,
                  });
                  setNotice(`Recorded ${opForm.type} (${opForm.qty}) — zero GL postings.`);
                  setOpForm({ ...opForm, qty: '', unitCost: '', ref: '' });
                  await loadAll();
                } catch (err: any) { setError(err?.data?.detail || err?.message); }
              }}
              className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-8"
            >
              <select required value={opForm.whId} onChange={(e) => setOpForm({ ...opForm, whId: e.target.value, locId: '' })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                <option value="">Warehouse...</option>{activeWhs.map((w) => <option key={w.id} value={w.id}>{w.code}</option>)}
              </select>
              <select required value={opForm.productId} onChange={(e) => setOpForm({ ...opForm, productId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                <option value="">Product...</option>{products.map((p) => <option key={p.id} value={p.id}>{p.sku}</option>)}
              </select>
              <select value={opForm.uomId} onChange={(e) => setOpForm({ ...opForm, uomId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                <option value="">Default UoM</option>{uoms.map((u) => <option key={u.id} value={u.id}>{u.code}</option>)}
              </select>
              <select value={opForm.type} onChange={(e) => setOpForm({ ...opForm, type: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                <option value="OPENING_STOCK">OPENING_STOCK</option><option value="RECEIPT">RECEIPT</option><option value="ISSUE">ISSUE</option><option value="RETURN">RETURN</option><option value="QUARANTINE">QUARANTINE</option><option value="QUARANTINE_RELEASE">QUARANTINE_RELEASE</option><option value="DAMAGE">DAMAGE</option>
              </select>
              <input required type="number" step="0.0001" placeholder="Qty" value={opForm.qty} onChange={(e) => setOpForm({ ...opForm, qty: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input type="number" step="0.0001" placeholder="Unit Cost (opt)" value={opForm.unitCost} onChange={(e) => setOpForm({ ...opForm, unitCost: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Reference" value={opForm.ref} onChange={(e) => setOpForm({ ...opForm, ref: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Post Move</button>
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Warehouse</th><th className="py-2">Location</th><th className="py-2">SKU</th><th className="py-2 text-right">On-Hand</th><th className="py-2 text-right">Reserved</th><th className="py-2 text-right">In-Transit</th><th className="py-2 text-right">Quar/Dmg</th><th className="py-2 text-right">Available</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {balances.map((b) => (
                  <tr key={b.id}>
                    <td className="py-2 font-mono">{b.warehouse_code}</td>
                    <td className="py-2 font-mono">{b.location_code}</td>
                    <td className="py-2 font-mono">{b.sku}</td>
                    <td className="py-2 text-right">{formatQty(b.on_hand_qty)}</td>
                    <td className="py-2 text-right">{formatQty(b.reserved_qty)}</td>
                    <td className="py-2 text-right text-cyan-300">{formatQty(b.in_transit_in_qty)}</td>
                    <td className="py-2 text-right text-amber-300">{formatQty(Number(b.quarantined_qty) + Number(b.damaged_qty))}</td>
                    <td className="py-2 text-right font-semibold text-emerald-300">{formatQty(b.available_qty)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'transfers' && (
        <div className="space-y-4">
          {canOperate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault(); setError(null);
                try {
                  await InventoryOpsApi.createTransfer(businessId, {
                    transfer_number: trForm.num, source_warehouse_id: trForm.srcWh, destination_warehouse_id: trForm.dstWh,
                    transfer_date: today, lines: [{ product_id: Number(trForm.productId), quantity_requested: trForm.qty }],
                  });
                  setNotice(`Created transfer ${trForm.num}.`);
                  setTrForm({ num: '', srcWh: '', dstWh: '', productId: '', qty: '' });
                  await loadAll();
                } catch (err: any) { setError(err?.data?.detail || err?.message); }
              }}
              className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-6"
            >
              <input required placeholder="TRF-001" value={trForm.num} onChange={(e) => setTrForm({ ...trForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select required value={trForm.srcWh} onChange={(e) => setTrForm({ ...trForm, srcWh: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">From WH...</option>{activeWhs.map((w) => <option key={w.id} value={w.id}>{w.code}</option>)}</select>
              <select required value={trForm.dstWh} onChange={(e) => setTrForm({ ...trForm, dstWh: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">To WH...</option>{activeWhs.map((w) => <option key={w.id} value={w.id}>{w.code}</option>)}</select>
              <select required value={trForm.productId} onChange={(e) => setTrForm({ ...trForm, productId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Product...</option>{products.map((p) => <option key={p.id} value={p.id}>{p.sku}</option>)}</select>
              <input required type="number" step="0.0001" placeholder="Qty" value={trForm.qty} onChange={(e) => setTrForm({ ...trForm, qty: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Create Transfer</button>
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Transfer #</th><th className="py-2">Route</th><th className="py-2">Status</th><th className="py-2">Lines</th><th className="py-2 text-right">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {transfers.map((tr) => (
                  <tr key={tr.id}>
                    <td className="py-2 font-mono">{tr.transfer_number}</td>
                    <td className="py-2 font-mono text-[11px]">{whName(tr.source_warehouse_id)} → {whName(tr.destination_warehouse_id)}</td>
                    <td className="py-2 font-mono text-[11px]">{tr.status}</td>
                    <td className="py-2 text-[11px] text-slate-400">
                      {tr.lines.map((l) => `${prodSku(l.product_id)}: req ${formatQty(l.quantity_requested)}, disp ${formatQty(l.quantity_dispatched)}, recv ${formatQty(l.quantity_received)}`).join(' | ')}
                    </td>
                    <td className="py-2 text-right space-x-1">
                      {canOperate && tr.status === 'DRAFT' && <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.transferAction(businessId, tr.id, 'submit'); setNotice(`Submitted ${tr.transfer_number}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to submit transfer.'); } }} className="rounded bg-amber-600 px-2 py-0.5 text-[11px] text-white">Submit</button>}
                      {canOperate && tr.status === 'SUBMITTED' && (
                        <>
                          <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.transferAction(businessId, tr.id, 'approve', {}); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Approve</button>
                          <button type="button" onClick={() => setReasonModal({ label: `Reject ${tr.transfer_number}`, reason: '', onConfirm: async (r) => { await InventoryOpsApi.transferAction(businessId, tr.id, 'reject', { reason: r }); } })} className="rounded bg-rose-700 px-2 py-0.5 text-[11px] text-white">Reject</button>
                        </>
                      )}
                      {canOperate && tr.status === 'APPROVED' && <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.dispatchTransfer(businessId, tr.id, { movement_date: today }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-cyan-600 px-2 py-0.5 text-[11px] text-white">Dispatch</button>}
                      {canOperate && ['IN_TRANSIT', 'PARTIALLY_RECEIVED', 'DISPATCHED'].includes(tr.status) && tr.lines[0] && (
                        <button type="button" onClick={() => { const ln = tr.lines[0]; const out = String(Number(ln.quantity_dispatched) - Number(ln.quantity_received) - Number(ln.quantity_damaged) - Number(ln.quantity_missing)); setRecvModal({ transfer: tr, lineId: ln.id, outstanding: out, ref: `RCV-${Date.now()}`, recv: out, dmg: '0', miss: '0' }); }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Receive</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'reservations' && (
        <div className="space-y-4">
          {canOperate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault(); setError(null);
                try {
                  await InventoryOpsApi.createReservation(businessId, { reservation_number: resForm.num, warehouse_id: resForm.whId, product_id: Number(resForm.productId), quantity: resForm.qty, source_ref: resForm.sourceRef || null });
                  setNotice(`Reserved ${resForm.qty} units.`);
                  setResForm({ num: '', whId: '', productId: '', qty: '', sourceRef: '' });
                  await loadAll();
                } catch (err: any) { setError(err?.data?.detail || err?.message); }
              }}
              className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-6"
            >
              <input required placeholder="RES-001" value={resForm.num} onChange={(e) => setResForm({ ...resForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select required value={resForm.whId} onChange={(e) => setResForm({ ...resForm, whId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Warehouse...</option>{activeWhs.map((w) => <option key={w.id} value={w.id}>{w.code}</option>)}</select>
              <select required value={resForm.productId} onChange={(e) => setResForm({ ...resForm, productId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Product...</option>{products.map((p) => <option key={p.id} value={p.id}>{p.sku}</option>)}</select>
              <input required type="number" step="0.0001" placeholder="Qty" value={resForm.qty} onChange={(e) => setResForm({ ...resForm, qty: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Source Ref" value={resForm.sourceRef} onChange={(e) => setResForm({ ...resForm, sourceRef: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Reserve</button>
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Res #</th><th className="py-2">WH</th><th className="py-2">SKU</th><th className="py-2 text-right">Qty</th><th className="py-2 text-right">Remaining</th><th className="py-2">Status</th><th className="py-2 text-right">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {reservations.map((r) => (
                  <tr key={r.id}>
                    <td className="py-2 font-mono">{r.reservation_number}</td>
                    <td className="py-2 font-mono">{whName(r.warehouse_id)}</td>
                    <td className="py-2 font-mono">{prodSku(r.product_id)}</td>
                    <td className="py-2 text-right">{formatQty(r.quantity)}</td>
                    <td className="py-2 text-right">{formatQty(r.remaining_qty)}</td>
                    <td className="py-2 font-mono text-[11px]">{r.status}</td>
                    <td className="py-2 text-right space-x-1">
                      {canOperate && ['ACTIVE', 'PARTIAL'].includes(r.status) && (
                        <>
                          <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.consumeReservation(businessId, r.id, { quantity: r.remaining_qty, movement_date: today }); setNotice(`Consumed ${r.reservation_number}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to consume reservation.'); } }} className="rounded bg-cyan-600 px-2 py-0.5 text-[11px] text-white">Consume</button>
                          <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.releaseReservation(businessId, r.id); setNotice(`Released ${r.reservation_number}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to release reservation.'); } }} className="rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-slate-300">Release</button>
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

      {tab === 'counts' && (
        <div className="space-y-4">
          {canOperate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault(); setError(null);
                try {
                  await InventoryOpsApi.createCount(businessId, { count_number: cntForm.num, warehouse_id: cntForm.whId, count_type: cntForm.type, count_date: today, lines: [{ product_id: Number(cntForm.productId), counted_qty: cntForm.countedQty }] });
                  setNotice(`Created stock count ${cntForm.num}.`);
                  setCntForm({ num: '', whId: '', productId: '', countedQty: '', type: 'CYCLE' });
                  await loadAll();
                } catch (err: any) { setError(err?.data?.detail || err?.message); }
              }}
              className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-6"
            >
              <input required placeholder="CNT-001" value={cntForm.num} onChange={(e) => setCntForm({ ...cntForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select required value={cntForm.whId} onChange={(e) => setCntForm({ ...cntForm, whId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Warehouse...</option>{activeWhs.map((w) => <option key={w.id} value={w.id}>{w.code}</option>)}</select>
              <select required value={cntForm.productId} onChange={(e) => setCntForm({ ...cntForm, productId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Product...</option>{products.map((p) => <option key={p.id} value={p.id}>{p.sku}</option>)}</select>
              <input required type="number" step="0.0001" placeholder="Counted Qty" value={cntForm.countedQty} onChange={(e) => setCntForm({ ...cntForm, countedQty: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select value={cntForm.type} onChange={(e) => setCntForm({ ...cntForm, type: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="CYCLE">CYCLE</option><option value="FULL">FULL</option></select>
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Create Count</button>
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Count #</th><th className="py-2">WH</th><th className="py-2">Status</th><th className="py-2">Variances</th><th className="py-2 text-right">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {counts.map((c) => (
                  <tr key={c.id}>
                    <td className="py-2 font-mono">{c.count_number}</td>
                    <td className="py-2 font-mono">{whName(c.warehouse_id)}</td>
                    <td className="py-2 font-mono text-[11px]">{c.status}</td>
                    <td className="py-2 text-[11px] text-slate-300">{c.lines.map((l) => `${prodSku(l.product_id)}: exp ${formatQty(l.expected_qty)} / cnt ${formatQty(l.counted_qty)} (var ${formatQty(l.variance_qty)})`).join(' | ')}</td>
                    <td className="py-2 text-right space-x-1">
                      {canOperate && ['DRAFT', 'IN_PROGRESS'].includes(c.status) && <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.countAction(businessId, c.id, 'submit'); setNotice(`Submitted count ${c.count_number}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to submit stock count.'); } }} className="rounded bg-amber-600 px-2 py-0.5 text-[11px] text-white">Submit</button>}
                      {canOperate && c.status === 'SUBMITTED' && (
                        <>
                          <button type="button" onClick={async () => { setError(null); try { await InventoryOpsApi.countAction(businessId, c.id, 'approve', {}); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Approve</button>
                          <button type="button" onClick={() => setReasonModal({ label: `Reject ${c.count_number}`, reason: '', onConfirm: async (r) => { await InventoryOpsApi.countAction(businessId, c.id, 'reject', { reason: r }); } })} className="rounded bg-rose-700 px-2 py-0.5 text-[11px] text-white">Reject</button>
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

      {tab === 'ledger' && (
        <div className="space-y-3 rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">Immutable Inventory Movements Ledger</h3>
            <button type="button" onClick={() => InventoryOpsApi.exportCsv(businessId, 'movements')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2.5 py-1 text-[11px] text-slate-200"><Download className="h-3 w-3" /> Export CSV</button>
          </div>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-surface-elevated text-slate-400">
              <tr><th className="py-2">Date</th><th className="py-2">Type</th><th className="py-2">SKU</th><th className="py-2 text-right">Qty</th><th className="py-2 text-right">Unit Cost</th><th className="py-2">Valuation</th><th className="py-2">Ref</th><th className="py-2">GL</th></tr>
            </thead>
            <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
              {movements.map((m) => (
                <tr key={m.id}>
                  <td className="py-2 font-mono">{m.movement_date}</td>
                  <td className="py-2 font-mono text-[11px]">{m.movement_type}</td>
                  <td className="py-2 font-mono">{prodSku(m.product_id)}</td>
                  <td className="py-2 text-right">{formatQty(m.quantity)}</td>
                  <td className="py-2 text-right">{m.unit_cost !== null && m.unit_cost !== undefined ? formatQty(m.unit_cost) : '—'}</td>
                  <td className="py-2 text-[11px]">
                    <span
                      className={
                        m.valuation_status === 'UNCOSTED_HOLD' || m.valuation_status === 'UNKNOWN_COST'
                          ? 'rounded border border-amber-500/40 bg-amber-950/50 px-1.5 py-0.5 text-amber-300'
                          : m.valuation_status === 'EXPLICIT_ZERO_COST'
                            ? 'rounded border border-cyan-500/40 bg-cyan-950/40 px-1.5 py-0.5 text-cyan-200'
                            : m.valuation_status === 'NOT_APPLICABLE'
                              ? 'rounded border border-slate-600 bg-slate-900 px-1.5 py-0.5 text-slate-400'
                              : 'text-emerald-300'
                      }
                    >
                      {m.valuation_status}
                    </span>
                  </td>
                  <td className="py-2 font-mono text-[11px] text-slate-400">{m.reference || '—'}</td>
                  <td className="py-2 font-mono text-[11px]">{m.gl_posted ? 'POSTED' : 'NO'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {recvModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault(); setError(null);
              const vErr = validateTransferReceipt(recvModal.recv, recvModal.dmg, recvModal.miss, recvModal.outstanding);
              if (vErr) { setError(vErr); return; }
              try {
                await InventoryOpsApi.receiveTransfer(businessId, recvModal.transfer.id, {
                  receipt_reference: recvModal.ref, movement_date: today,
                  lines: [{ transfer_line_id: recvModal.lineId, quantity_received: recvModal.recv, quantity_damaged: recvModal.dmg, quantity_missing: recvModal.miss }],
                });
                setRecvModal(null);
                setNotice('Transfer receipt recorded (zero GL postings).');
                await loadAll();
              } catch (err: any) { setError(err?.data?.detail || err?.message); }
            }}
            className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5 text-xs"
          >
            <h4 className="text-sm font-bold text-slate-100">Receive {recvModal.transfer.transfer_number} (outstanding {recvModal.outstanding})</h4>
            <input required placeholder="Receipt Reference" value={recvModal.ref} onChange={(e) => setRecvModal({ ...recvModal, ref: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-slate-100" />
            <div className="grid grid-cols-3 gap-2">
              <label className="text-slate-300">Good<input type="number" step="0.0001" value={recvModal.recv} onChange={(e) => setRecvModal({ ...recvModal, recv: e.target.value })} className="mt-1 w-full rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" /></label>
              <label className="text-slate-300">Damaged<input type="number" step="0.0001" value={recvModal.dmg} onChange={(e) => setRecvModal({ ...recvModal, dmg: e.target.value })} className="mt-1 w-full rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" /></label>
              <label className="text-slate-300">Missing<input type="number" step="0.0001" value={recvModal.miss} onChange={(e) => setRecvModal({ ...recvModal, miss: e.target.value })} className="mt-1 w-full rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" /></label>
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setRecvModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-slate-300">Cancel</button>
              <button type="submit" className="rounded bg-emerald-600 px-3 py-1 font-semibold text-white">Confirm Receipt</button>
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
