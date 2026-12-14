import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Edit3,
  Package,
  Plus,
  RefreshCw,
  Search,
  Truck,
  Users,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import {
  CustomerMasterRecord,
  ProductMasterRecord,
  SupplierMasterRecord,
} from '../../types/financeIntelligence';

export type MasterDataSection = 'customers' | 'products' | 'suppliers';

interface MasterDataWorkspaceProps {
  businessId: string;
  initialSection?: MasterDataSection;
}

export const MasterDataWorkspace: React.FC<MasterDataWorkspaceProps> = ({
  businessId,
  initialSection = 'customers',
}) => {
  const [section, setSection] = useState<MasterDataSection>(initialSection);
  const [search, setSearch] = useState<string>('');
  const [includeInactive, setIncludeInactive] = useState<boolean>(true);
  const [loading, setLoading] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [customers, setCustomers] = useState<CustomerMasterRecord[]>([]);
  const [selectedCustomer, setSelectedCustomer] = useState<CustomerMasterRecord | null>(null);
  const [editingCustomerId, setEditingCustomerId] = useState<number | null>(null);

  const [products, setProducts] = useState<ProductMasterRecord[]>([]);
  const [editingProductId, setEditingProductId] = useState<number | null>(null);

  const [suppliers, setSuppliers] = useState<SupplierMasterRecord[]>([]);
  const [editingSupplierId, setEditingSupplierId] = useState<string | null>(null);

  // Customer Form
  const [custCode, setCustCode] = useState<string>('');
  const [custName, setCustName] = useState<string>('');
  const [custEmail, setCustEmail] = useState<string>('');
  const [custPhone, setCustPhone] = useState<string>('');
  const [custCity, setCustCity] = useState<string>('');
  const [custSegment, setCustSegment] = useState<string>('Corporate');

  // Product / Service Form
  const [prodSku, setProdSku] = useState<string>('');
  const [prodName, setProdName] = useState<string>('');
  const [prodCategory, setProdCategory] = useState<string>('Service');
  const [prodSubcategory, setProdSubcategory] = useState<string>('General');
  const [prodPrice, setProdPrice] = useState<string>('0.00');
  const [prodCost, setProdCost] = useState<string>('');
  const [prodActive, setProdActive] = useState<boolean>(true);

  // Supplier Form
  const [supCode, setSupCode] = useState<string>('');
  const [supName, setSupName] = useState<string>('');
  const [supTaxId, setSupTaxId] = useState<string>('');
  const [supEmail, setSupEmail] = useState<string>('');
  const [supPhone, setSupPhone] = useState<string>('');
  const [supTerms, setSupTerms] = useState<string>('NET_30');
  const [supActive, setSupActive] = useState<boolean>(true);

  const loadRecords = useCallback(async () => {
    if (!businessId) {
      setCustomers([]);
      setProducts([]);
      setSuppliers([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      if (section === 'customers') {
        const rows = await FinanceIntelligenceService.listCustomers(businessId, search);
        setCustomers(rows as CustomerMasterRecord[]);
      } else if (section === 'products') {
        const rows = await FinanceIntelligenceService.listProducts(
          businessId,
          search,
          includeInactive
        );
        setProducts(rows as ProductMasterRecord[]);
      } else {
        const rows = await FinanceIntelligenceService.listSuppliers(businessId);
        const q = search.trim().toLowerCase();
        const filtered = (rows as SupplierMasterRecord[]).filter((s) => {
          const name = (s.name || s.supplier_name || '').toLowerCase();
          const code = (s.supplier_code || '').toLowerCase();
          const matchesQ = !q || name.includes(q) || code.includes(q);
          const matchesActive = includeInactive || s.is_active !== false;
          return matchesQ && matchesActive;
        });
        setSuppliers(filtered);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to load master records.');
    } finally {
      setLoading(false);
    }
  }, [businessId, section, search, includeInactive]);

  useEffect(() => {
    loadRecords();
  }, [loadRecords]);

  if (!businessId) {
    return (
      <div
        data-testid="master-data-business-required"
        className="p-6 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 flex items-start gap-3"
      >
        <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <h3 className="text-sm font-semibold text-amber-100">Active Business Selection Required</h3>
          <p className="text-xs text-amber-200/80 mt-1">
            Select or onboard a business before viewing or managing Customers, Products &amp; Services, or Suppliers.
          </p>
        </div>
      </div>
    );
  }

  const resetCustomerForm = () => {
    setEditingCustomerId(null);
    setCustCode('');
    setCustName('');
    setCustEmail('');
    setCustPhone('');
    setCustCity('');
    setCustSegment('Corporate');
  };

  const resetProductForm = () => {
    setEditingProductId(null);
    setProdSku('');
    setProdName('');
    setProdCategory('Service');
    setProdSubcategory('General');
    setProdPrice('0.00');
    setProdCost('');
    setProdActive(true);
  };

  const resetSupplierForm = () => {
    setEditingSupplierId(null);
    setSupCode('');
    setSupName('');
    setSupTaxId('');
    setSupEmail('');
    setSupPhone('');
    setSupTerms('NET_30');
    setSupActive(true);
  };

  const handleViewCustomer = async (id: number) => {
    setBusy(true);
    setError(null);
    try {
      const detail = await FinanceIntelligenceService.getCustomerDetail(businessId, id);
      setSelectedCustomer(detail as CustomerMasterRecord);
    } catch (err: any) {
      setError(err?.message || 'Failed to load customer details.');
    } finally {
      setBusy(false);
    }
  };

  const handleEditCustomer = async (id: number) => {
    setBusy(true);
    setError(null);
    try {
      const detail = (await FinanceIntelligenceService.getCustomerDetail(
        businessId,
        id
      )) as CustomerMasterRecord;
      setEditingCustomerId(detail.id);
      setCustCode(detail.customer_code);
      setCustName(detail.name);
      setCustEmail(detail.email || '');
      setCustPhone(detail.phone || '');
      setCustCity(detail.city || '');
      setCustSegment(detail.customer_segment || 'Corporate');
    } catch (err: any) {
      setError(err?.message || 'Failed to load customer for editing.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const payload = {
        customer_code: custCode,
        name: custName,
        email: custEmail,
        phone: custPhone || null,
        city: custCity,
        customer_segment: custSegment,
      };
      if (editingCustomerId !== null) {
        await FinanceIntelligenceService.updateCustomer(businessId, editingCustomerId, payload);
        setNotice(`Customer ${custCode} updated.`);
      } else {
        await FinanceIntelligenceService.createCustomer(businessId, payload);
        setNotice(`Customer ${custCode} created.`);
      }
      resetCustomerForm();
      await loadRecords();
    } catch (err: any) {
      setError(err?.message || 'Failed to save customer.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const payload = {
        sku: prodSku,
        name: prodName,
        category: prodCategory,
        subcategory: prodSubcategory,
        selling_price: prodPrice,
        unit_cost: prodCost.trim() ? prodCost.trim() : null,
        active: prodActive,
      };
      if (editingProductId !== null) {
        await FinanceIntelligenceService.updateProduct(businessId, editingProductId, payload);
        setNotice(`Product/Service ${prodSku} updated.`);
      } else {
        await FinanceIntelligenceService.createProduct(businessId, payload);
        setNotice(`Product/Service ${prodSku} created.`);
      }
      resetProductForm();
      await loadRecords();
    } catch (err: any) {
      setError(err?.message || 'Failed to save product/service.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveSupplier = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (editingSupplierId !== null) {
        await FinanceIntelligenceService.updateSupplier(businessId, editingSupplierId, {
          supplier_code: supCode,
          supplier_name: supName,
          tax_id: supTaxId || null,
          email: supEmail || null,
          phone: supPhone || null,
          payment_terms: supTerms,
          is_active: supActive,
        });
        setNotice(`Supplier ${supCode} updated.`);
      } else {
        await FinanceIntelligenceService.createSupplier(businessId, {
          supplier_code: supCode || undefined,
          supplier_name: supName,
          tax_id: supTaxId || undefined,
          email: supEmail || undefined,
          phone: supPhone || undefined,
          payment_terms: supTerms,
        });
        setNotice(`Supplier ${supName} created.`);
      }
      resetSupplierForm();
      await loadRecords();
    } catch (err: any) {
      setError(err?.message || 'Failed to save supplier.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5" data-testid="master-data-workspace">
      <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            Master Data Catalog (Customers, Products &amp; Services, Suppliers)
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Tenant-scoped master records immediately available in AR Invoices, AP Vendor Bills, and Inventory selectors.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 bg-surface-elevated/40 border border-surface-elevated rounded-lg px-2.5 py-1.5 text-xs">
            <Search className="w-3.5 h-3.5 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search code, SKU, or name"
              data-testid="master-data-search"
              className="bg-transparent text-slate-200 focus:outline-none text-xs w-44"
            />
          </div>
          {(section === 'products' || section === 'suppliers') && (
            <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer px-2 py-1 rounded border border-surface-elevated">
              <input
                type="checkbox"
                checked={includeInactive}
                onChange={(e) => setIncludeInactive(e.target.checked)}
              />
              Show inactive
            </label>
          )}
          <button
            type="button"
            onClick={() => loadRecords()}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface-elevated text-xs text-slate-200 hover:bg-surface-elevated/80"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Section tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: 'customers' as MasterDataSection, label: 'Customers', icon: Users },
          { id: 'products' as MasterDataSection, label: 'Products & Services', icon: Package },
          { id: 'suppliers' as MasterDataSection, label: 'Suppliers', icon: Truck },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = section === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              data-testid={`master-tab-${tab.id}`}
              onClick={() => setSection(tab.id)}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium border transition-colors ${
                active
                  ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40'
                  : 'bg-surface border-surface-elevated text-slate-400 hover:text-slate-200'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {notice && (
        <div
          data-testid="master-data-notice"
          className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-center gap-2"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {error && (
        <div
          data-testid="master-data-error"
          className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* CUSTOMERS SECTION */}
      {section === 'customers' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <form
            onSubmit={handleSaveCustomer}
            className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-3"
          >
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Plus className="w-4 h-4 text-cyan-400" />
              {editingCustomerId !== null ? 'Edit Customer' : 'New Customer'}
            </h3>
            <input
              required
              value={custCode}
              onChange={(e) => setCustCode(e.target.value)}
              placeholder="Customer Code (e.g. CUST-001)"
              data-testid="customer-code-input"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <input
              required
              value={custName}
              onChange={(e) => setCustName(e.target.value)}
              placeholder="Customer Name"
              data-testid="customer-name-input"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <input
              required
              type="email"
              value={custEmail}
              onChange={(e) => setCustEmail(e.target.value)}
              placeholder="Contact Email"
              data-testid="customer-email-input"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                value={custPhone}
                onChange={(e) => setCustPhone(e.target.value)}
                placeholder="Phone"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
              <input
                value={custCity}
                onChange={(e) => setCustCity(e.target.value)}
                placeholder="City / Location"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
            </div>
            <select
              value={custSegment}
              onChange={(e) => setCustSegment(e.target.value)}
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            >
              <option value="Corporate">Corporate</option>
              <option value="Retail">Retail</option>
              <option value="Wholesale">Wholesale</option>
              <option value="VIP">VIP</option>
            </select>
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={busy}
                data-testid="customer-save-btn"
                className="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs text-white font-medium disabled:opacity-50"
              >
                {editingCustomerId !== null ? 'Save Changes' : 'Create Customer'}
              </button>
              {editingCustomerId !== null && (
                <button
                  type="button"
                  onClick={resetCustomerForm}
                  className="px-3 py-1.5 rounded bg-surface-elevated text-xs text-slate-300"
                >
                  Cancel
                </button>
              )}
            </div>
          </form>

          <div className="lg:col-span-2 space-y-4">
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
              <table className="w-full text-left text-xs text-slate-300">
                <thead className="border-b border-surface-elevated text-slate-400">
                  <tr>
                    <th className="py-2">Code</th>
                    <th>Name</th>
                    <th>Segment</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40">
                  {customers.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="py-6 text-center text-slate-400">
                        No customers registered yet.
                      </td>
                    </tr>
                  ) : (
                    customers.map((c) => (
                      <tr key={c.id}>
                        <td className="py-2 font-mono text-cyan-300">{c.customer_code}</td>
                        <td>{c.name}</td>
                        <td>{c.customer_segment}</td>
                        <td className="text-right space-x-1.5">
                          <button
                            type="button"
                            onClick={() => handleViewCustomer(c.id)}
                            className="px-2 py-1 rounded bg-surface-elevated text-[11px] text-slate-200"
                          >
                            View
                          </button>
                          <button
                            type="button"
                            onClick={() => handleEditCustomer(c.id)}
                            className="px-2 py-1 rounded bg-indigo-600 text-[11px] text-white inline-flex items-center gap-1"
                          >
                            <Edit3 className="w-3 h-3" /> Edit
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            {selectedCustomer && (
              <div
                data-testid="customer-detail-card"
                className="p-4 rounded-xl bg-surface border border-cyan-500/30 text-xs space-y-1.5"
              >
                <div className="flex justify-between items-center">
                  <h4 className="font-semibold text-cyan-300">
                    {selectedCustomer.name} ({selectedCustomer.customer_code})
                  </h4>
                  <button
                    type="button"
                    onClick={() => setSelectedCustomer(null)}
                    className="text-slate-400 hover:text-slate-200"
                  >
                    Close
                  </button>
                </div>
                <p className="text-slate-300">Email: {selectedCustomer.email || '—'}</p>
                <p className="text-slate-300">Phone: {selectedCustomer.phone || '—'}</p>
                <p className="text-slate-300">City: {selectedCustomer.city || '—'}</p>
                <p className="text-slate-300">Segment: {selectedCustomer.customer_segment}</p>
              </div>
            )}
          </div>
        </div>
      )}

      {/* PRODUCTS & SERVICES SECTION */}
      {section === 'products' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <form
            onSubmit={handleSaveProduct}
            className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-3"
          >
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Plus className="w-4 h-4 text-cyan-400" />
              {editingProductId !== null ? 'Edit Product / Service' : 'New Product / Service'}
            </h3>
            <input
              required
              value={prodSku}
              onChange={(e) => setProdSku(e.target.value)}
              placeholder="SKU / Code (e.g. SVC-001)"
              data-testid="product-sku-input"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <input
              required
              value={prodName}
              onChange={(e) => setProdName(e.target.value)}
              placeholder="Product or Service Name"
              data-testid="product-name-input"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                value={prodCategory}
                onChange={(e) => setProdCategory(e.target.value)}
                placeholder="Category (Product/Service)"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
              <input
                required
                value={prodSubcategory}
                onChange={(e) => setProdSubcategory(e.target.value)}
                placeholder="Subcategory"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                type="number"
                step="0.01"
                min="0"
                value={prodPrice}
                onChange={(e) => setProdPrice(e.target.value)}
                placeholder="Selling Price"
                data-testid="product-price-input"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
              <input
                type="number"
                step="0.01"
                min="0"
                value={prodCost}
                onChange={(e) => setProdCost(e.target.value)}
                placeholder="Unit Cost (optional)"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={prodActive}
                onChange={(e) => setProdActive(e.target.checked)}
              />
              Active in catalog
            </label>
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={busy}
                data-testid="product-save-btn"
                className="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs text-white font-medium disabled:opacity-50"
              >
                {editingProductId !== null ? 'Save Changes' : 'Create Product/Service'}
              </button>
              {editingProductId !== null && (
                <button
                  type="button"
                  onClick={resetProductForm}
                  className="px-3 py-1.5 rounded bg-surface-elevated text-xs text-slate-300"
                >
                  Cancel
                </button>
              )}
            </div>
          </form>

          <div className="lg:col-span-2 p-4 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr>
                  <th className="py-2">SKU</th>
                  <th>Name</th>
                  <th>Category</th>
                  <th className="text-right">Price</th>
                  <th>Status</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/40">
                {products.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-slate-400">
                      No products or services registered yet.
                    </td>
                  </tr>
                ) : (
                  products.map((p) => (
                    <tr key={p.id}>
                      <td className="py-2 font-mono text-cyan-300">{p.sku}</td>
                      <td>{p.name}</td>
                      <td>{p.category}</td>
                      <td className="text-right font-mono">{p.selling_price}</td>
                      <td>{p.active ? 'ACTIVE' : 'INACTIVE'}</td>
                      <td className="text-right space-x-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingProductId(p.id);
                            setProdSku(p.sku);
                            setProdName(p.name);
                            setProdCategory(p.category);
                            setProdSubcategory(p.subcategory || 'General');
                            setProdPrice(String(p.selling_price));
                            setProdCost(p.unit_cost !== null && p.unit_cost !== undefined ? String(p.unit_cost) : '');
                            setProdActive(p.active);
                          }}
                          className="px-2 py-1 rounded bg-indigo-600 text-[11px] text-white"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            setBusy(true);
                            try {
                              await FinanceIntelligenceService.updateProduct(businessId, p.id, {
                                active: !p.active,
                              });
                              await loadRecords();
                            } catch (err: any) {
                              setError(err?.message || 'Failed to update product status.');
                            } finally {
                              setBusy(false);
                            }
                          }}
                          className="px-2 py-1 rounded bg-surface-elevated text-[11px] text-slate-200"
                        >
                          {p.active ? 'Deactivate' : 'Activate'}
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* SUPPLIERS SECTION */}
      {section === 'suppliers' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <form
            onSubmit={handleSaveSupplier}
            className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-3"
          >
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Plus className="w-4 h-4 text-cyan-400" />
              {editingSupplierId !== null ? 'Edit Supplier' : 'New Supplier'}
            </h3>
            <input
              value={supCode}
              onChange={(e) => setSupCode(e.target.value)}
              placeholder="Supplier Code (e.g. SUP-001)"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <input
              required
              value={supName}
              onChange={(e) => setSupName(e.target.value)}
              placeholder="Supplier Name"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <input
              value={supTaxId}
              onChange={(e) => setSupTaxId(e.target.value)}
              placeholder="Tax ID / TRN (optional)"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                value={supEmail}
                onChange={(e) => setSupEmail(e.target.value)}
                placeholder="Email"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
              <input
                value={supPhone}
                onChange={(e) => setSupPhone(e.target.value)}
                placeholder="Phone"
                className="px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
              />
            </div>
            <input
              value={supTerms}
              onChange={(e) => setSupTerms(e.target.value)}
              placeholder="Payment Terms (e.g. NET_30)"
              className="w-full px-3 py-1.5 bg-surface-primary border border-surface-elevated rounded text-xs text-white"
            />
            {editingSupplierId !== null && (
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={supActive}
                  onChange={(e) => setSupActive(e.target.checked)}
                />
                Active supplier
              </label>
            )}
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={busy}
                className="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs text-white font-medium disabled:opacity-50"
              >
                {editingSupplierId !== null ? 'Save Changes' : 'Create Supplier'}
              </button>
              {editingSupplierId !== null && (
                <button
                  type="button"
                  onClick={resetSupplierForm}
                  className="px-3 py-1.5 rounded bg-surface-elevated text-xs text-slate-300"
                >
                  Cancel
                </button>
              )}
            </div>
          </form>

          <div className="lg:col-span-2 p-4 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr>
                  <th className="py-2">Code</th>
                  <th>Name</th>
                  <th>Terms</th>
                  <th>Status</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/40">
                {suppliers.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-slate-400">
                      No suppliers registered yet.
                    </td>
                  </tr>
                ) : (
                  suppliers.map((s) => (
                    <tr key={s.id}>
                      <td className="py-2 font-mono text-cyan-300">{s.supplier_code}</td>
                      <td>{s.name || s.supplier_name}</td>
                      <td>{s.payment_terms}</td>
                      <td>{s.is_active !== false ? 'ACTIVE' : 'INACTIVE'}</td>
                      <td className="text-right space-x-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingSupplierId(s.id);
                            setSupCode(s.supplier_code);
                            setSupName(s.name || s.supplier_name || '');
                            setSupTaxId(s.tax_id || '');
                            setSupEmail(s.email || '');
                            setSupPhone(s.phone || '');
                            setSupTerms(s.payment_terms || 'NET_30');
                            setSupActive(s.is_active !== false);
                          }}
                          className="px-2 py-1 rounded bg-indigo-600 text-[11px] text-white"
                        >
                          Edit
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
