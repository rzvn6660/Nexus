import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Briefcase,
  CheckCircle2,
  Download,
  FileSignature,
  Kanban,
  Plus,
  RefreshCw,
  ShieldCheck,
  Upload,
  Users,
  X,
} from 'lucide-react';
import {
  CrmActivity,
  CrmApi,
  CrmBiSummary,
  CrmContract,
  CrmContractDetail,
  CrmContractType,
  CrmCustomer,
  CrmLead,
  CrmOpportunity,
  OPPORTUNITY_STAGES,
  computeWeightedForecast,
  formatCrmMoney,
  validateContractDates,
} from '../services/crm';
import { getActiveBusinessId } from '../utils/activeBusiness';
import { AuthService } from '../services/auth';
import { useEffectivePermissions } from '../hooks/useEffectivePermissions';

interface CrmContractsPageProps {
  businessId?: string;
  activeRole?: string | null;
}

type CrmTab = 'dashboard' | 'customers' | 'leads' | 'pipeline' | 'contracts';

export const CrmContractsPage: React.FC<CrmContractsPageProps> = ({
  businessId: bizProp,
  activeRole: _activeRole,
}) => {
  const businessId = getActiveBusinessId(bizProp);
  const { hasAnyPermission } = useEffectivePermissions(AuthService.getActiveOrgId());
  const canOperate = hasAnyPermission('crm.customers.create', 'crm.customers.update', 'crm.opportunities.manage');

  const [tab, setTab] = useState<CrmTab>('dashboard');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [bi, setBi] = useState<CrmBiSummary | null>(null);
  const [customers, setCustomers] = useState<CrmCustomer[]>([]);
  const [customerSearch, setCustomerSearch] = useState('');
  const [customerTotal, setCustomerTotal] = useState(0);
  const [selectedCustomer, setSelectedCustomer] = useState<CrmCustomer | null>(null);
  const [finCustomers, setFinCustomers] = useState<Array<{ id: number; customer_code: string; name: string }>>([]);
  const [finInvoices, setFinInvoices] = useState<Array<{ id: string; invoice_number: string; customer_id: number; status: string; currency: string; total_amount: string }>>([]);
  const [activities, setActivities] = useState<CrmActivity[]>([]);

  const [leads, setLeads] = useState<CrmLead[]>([]);
  const [opps, setOpps] = useState<CrmOpportunity[]>([]);
  const [contractTypes, setContractTypes] = useState<CrmContractType[]>([]);
  const [contracts, setContracts] = useState<CrmContract[]>([]);
  const [selectedContract, setSelectedContract] = useState<CrmContractDetail | null>(null);

  // Forms
  const [custForm, setCustForm] = useState({ code: '', legalName: '', classification: 'SMB', currency: 'AED', email: '', taxId: '' });
  const [contactForm, setContactForm] = useState({ fullName: '', role: 'PRIMARY', email: '', phone: '', isPrimary: true });
  const [leadForm, setLeadForm] = useState({ code: '', company: '', contact: '', source: 'WEBSITE', value: '', currency: 'AED', email: '' });
  const [oppForm, setOppForm] = useState({ code: '', title: '', customerId: '', value: '', currency: 'AED', prob: '40', closeDate: new Date().toISOString().slice(0, 10) });
  const [ctypeForm, setCtypeForm] = useState({ code: '', name: '', noticeDays: '30' });
  const [contractForm, setContractForm] = useState({
    number: '', title: '', customerId: '', opportunityId: '', typeId: '',
    value: '', currency: 'AED', startDate: new Date().toISOString().slice(0, 10),
    endDate: new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10),
    noticeDays: '30', paymentTerms: 'NET_30',
  });
  const [msForm, setMsForm] = useState({ code: '', title: '', dueDate: new Date().toISOString().slice(0, 10), amount: '' });
  const [reasonModal, setReasonModal] = useState<{ kind: 'reject' | 'cancel' | 'lost' | 'disqualify'; id: string; label: string; reason: string } | null>(null);
  const [reviseModal, setReviseModal] = useState<{ id: string; value: string; summary: string } | null>(null);

  const loadAll = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [biRes, custRes, leadRes, oppRes, ctRes, cRes, fcRes, fiRes] = await Promise.all([
        CrmApi.getBiSummary(businessId),
        CrmApi.listCustomers(businessId, { search: customerSearch || undefined, page: 1, page_size: 50 }),
        CrmApi.listLeads(businessId),
        CrmApi.listOpportunities(businessId),
        CrmApi.listContractTypes(businessId),
        CrmApi.listContracts(businessId),
        CrmApi.listFinanceCustomers(businessId).catch(() => []),
        CrmApi.listFinanceInvoices(businessId).catch(() => []),
      ]);
      setBi(biRes);
      setCustomers(custRes.items);
      setCustomerTotal(custRes.total);
      setLeads(leadRes);
      setOpps(oppRes);
      setContractTypes(ctRes);
      setContracts(cRes);
      setFinCustomers(fcRes);
      setFinInvoices(fiRes);
      if (custRes.items.length > 0 && !oppForm.customerId) {
        setOppForm((p) => ({ ...p, customerId: custRes.items[0].id }));
        setContractForm((p) => ({ ...p, customerId: custRes.items[0].id }));
      }
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Unable to load CRM & Contracts data.');
    } finally {
      setLoading(false);
    }
  }, [businessId, customerSearch, oppForm.customerId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const openContract = async (id: string) => {
    setError(null);
    try {
      const [detail, acts] = await Promise.all([
        CrmApi.getContract(businessId, id),
        CrmApi.listActivities(businessId, 'CONTRACT', id).catch(() => []),
      ]);
      setSelectedContract(detail);
      setActivities(acts);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to load contract details.');
    }
  };

  const openCustomer = async (cust: CrmCustomer) => {
    setSelectedCustomer(cust);
    const acts = await CrmApi.listActivities(businessId, 'CUSTOMER', cust.id).catch(() => []);
    setActivities(acts);
  };

  const handleCreateCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await CrmApi.createCustomer(businessId, {
        customer_code: custForm.code,
        legal_name: custForm.legalName,
        classification: custForm.classification,
        currency: custForm.currency,
        email: custForm.email || null,
        tax_identifier: custForm.taxId || null,
      });
      setNotice(`Created customer ${custForm.legalName}.`);
      setCustForm({ code: '', legalName: '', classification: 'SMB', currency: 'AED', email: '', taxId: '' });
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to create customer.');
    }
  };

  const handleCreateContract = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const dateErr = validateContractDates(contractForm.startDate, contractForm.endDate);
    if (dateErr) {
      setError(dateErr);
      return;
    }
    try {
      const detail = await CrmApi.createContract(businessId, {
        contract_number: contractForm.number,
        title: contractForm.title,
        customer_id: contractForm.customerId,
        opportunity_id: contractForm.opportunityId || null,
        contract_type_id: contractForm.typeId || null,
        contract_value: contractForm.value || '0',
        currency: contractForm.currency,
        start_date: contractForm.startDate,
        end_date: contractForm.endDate,
        notice_period_days: Number(contractForm.noticeDays || 30),
        payment_terms: contractForm.paymentTerms,
      });
      setNotice(`Created draft contract ${detail.contract_number} (v1).`);
      setContractForm((p) => ({ ...p, number: '', title: '', value: '' }));
      setSelectedContract(detail);
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to create contract.');
    }
  };

  const handleReasonSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reasonModal) return;
    setError(null);
    try {
      if (reasonModal.kind === 'reject') {
        await CrmApi.contractAction(businessId, reasonModal.id, 'reject', { reason: reasonModal.reason });
        setNotice('Contract rejected and returned to DRAFT.');
        await openContract(reasonModal.id);
      } else if (reasonModal.kind === 'cancel') {
        await CrmApi.contractAction(businessId, reasonModal.id, 'cancel', { reason: reasonModal.reason });
        setNotice('Contract cancelled/terminated with audit rationale.');
        await openContract(reasonModal.id);
      } else if (reasonModal.kind === 'lost') {
        await CrmApi.transitionOpportunity(businessId, reasonModal.id, { stage: 'LOST', loss_reason: reasonModal.reason });
        setNotice('Opportunity closed as LOST.');
      } else {
        await CrmApi.updateLeadStatus(businessId, reasonModal.id, 'DISQUALIFIED', reasonModal.reason);
        setNotice('Lead disqualified.');
      }
      setReasonModal(null);
      await loadAll();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Action failed.');
    }
  };

  return (
    <div data-testid="crm-contracts-page" className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col gap-3 border-b border-surface-elevated pb-4 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-3">
          <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/10 p-2.5 text-cyan-400">
            <Briefcase className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-slate-100">CRM & Contract Management</h1>
            <p className="text-xs text-slate-400">
              Customers, contacts, leads, opportunity forecasts, contracts, versions, Maker/Checker approvals & invoice traceability.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => loadAll()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 self-start rounded-lg border border-surface-elevated px-3 py-1.5 text-xs text-slate-200 hover:bg-surface-elevated/50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {/* Explicit non-revenue notice */}
      <div className="flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-950/25 px-3.5 py-2 text-xs text-amber-200">
        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
        Opportunity forecasts and contract values are NOT recognized revenue. No automatic invoices, receipts, or GL postings occur. Finance activation remains NO-GO pending WP24-01..03.
      </div>

      {!canOperate && (
        <div className="flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-2 text-xs text-cyan-200">
          <ShieldCheck className="h-4 w-4 shrink-0" /> Read-only access: mutations and approvals require Owner or Admin permissions.
        </div>
      )}

      {error && (
        <div role="alert" className="flex items-center justify-between gap-2 rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2 text-xs text-rose-200">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)}><X className="h-3.5 w-3.5" /></button>
        </div>
      )}
      {notice && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3.5 py-2 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" /> {notice}
        </div>
      )}

      {/* Tabs */}
      <nav aria-label="CRM Sections" className="flex flex-wrap gap-1.5 border-b border-surface-elevated pb-2.5">
        {[
          { id: 'dashboard', label: 'BI & Renewals', icon: Briefcase },
          { id: 'customers', label: 'Customers & Contacts', icon: Users },
          { id: 'leads', label: 'Leads', icon: Plus },
          { id: 'pipeline', label: 'Pipeline Board', icon: Kanban },
          { id: 'contracts', label: 'Contracts & Approvals', icon: FileSignature },
        ].map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              data-testid={`crm-tab-${item.id}`}
              onClick={() => setTab(item.id as CrmTab)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                active
                  ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-200'
                  : 'border-surface-elevated text-slate-300 hover:bg-surface-elevated/40'
              }`}
            >
              <Icon className="h-3.5 w-3.5" /> {item.label}
            </button>
          );
        })}
      </nav>

      {/* DASHBOARD */}
      {tab === 'dashboard' && bi && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="text-xs text-slate-400">Lead Conversion Rate</div>
              <div className="mt-1 text-2xl font-bold text-slate-100">{bi.lead_conversion_rate_pct}%</div>
            </div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="text-xs text-slate-400">Pending Contract Approvals</div>
              <div className="mt-1 text-2xl font-bold text-amber-300">{bi.pending_contract_approvals}</div>
            </div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="text-xs text-slate-400">Renewals Due (90d)</div>
              <div className="mt-1 text-2xl font-bold text-cyan-300">{bi.renewals_due_90d}</div>
            </div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="text-xs text-slate-400">Linked Milestones</div>
              <div className="mt-1 text-2xl font-bold text-emerald-300">
                {bi.linked_milestones_count} / {bi.total_milestones_count}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-100">Opportunity Pipeline (Forecast Only)</h3>
                <button type="button" onClick={() => CrmApi.exportCsv(businessId, 'opportunities')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-slate-200">
                  <Download className="h-3 w-3" /> CSV
                </button>
              </div>
              {bi.pipeline_by_currency.length === 0 ? (
                <p className="mt-3 text-xs text-slate-400">No opportunities recorded yet.</p>
              ) : (
                <table className="mt-3 w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr><th className="py-1.5">Cur</th><th className="py-1.5 text-right">Unweighted</th><th className="py-1.5 text-right">Weighted Forecast</th><th className="py-1.5 text-right">Won</th></tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                    {bi.pipeline_by_currency.map((p) => (
                      <tr key={p.currency}>
                        <td className="py-1.5 font-mono">{p.currency}</td>
                        <td className="py-1.5 text-right">{formatCrmMoney(p.unweighted_pipeline_value, p.currency)}</td>
                        <td className="py-1.5 text-right text-cyan-300">{formatCrmMoney(p.weighted_forecast_value, p.currency)}</td>
                        <td className="py-1.5 text-right">{formatCrmMoney(p.won_value, p.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="rounded-xl border border-surface-elevated bg-surface p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-100">Contracts & Linked Invoices</h3>
                <button type="button" onClick={() => CrmApi.exportCsv(businessId, 'contracts')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-slate-200">
                  <Download className="h-3 w-3" /> CSV
                </button>
              </div>
              {bi.contracts_by_currency.length === 0 ? (
                <p className="mt-3 text-xs text-slate-400">No contracts recorded yet.</p>
              ) : (
                <table className="mt-3 w-full text-left text-xs">
                  <thead className="border-b border-surface-elevated text-slate-400">
                    <tr><th className="py-1.5">Cur</th><th className="py-1.5 text-right">Active Value</th><th className="py-1.5 text-right">Linked Invoices</th><th className="py-1.5 text-right">Exp 90d</th></tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                    {bi.contracts_by_currency.map((c) => (
                      <tr key={c.currency}>
                        <td className="py-1.5 font-mono">{c.currency}</td>
                        <td className="py-1.5 text-right">{formatCrmMoney(c.active_contract_value, c.currency)}</td>
                        <td className="py-1.5 text-right text-emerald-300">{formatCrmMoney(c.linked_invoice_total, c.currency)}</td>
                        <td className="py-1.5 text-right">{c.expiring_90d_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </div>
      )}

      {/* CUSTOMERS & CONTACTS */}
      {tab === 'customers' && (
        <div className="space-y-4">
          {canOperate && (
            <form onSubmit={handleCreateCustomer} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-6">
              <input placeholder="Code (CUST-01)" required value={custForm.code} onChange={(e) => setCustForm({ ...custForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100" />
              <input placeholder="Legal name" required value={custForm.legalName} onChange={(e) => setCustForm({ ...custForm, legalName: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100" />
              <input placeholder="Email" type="email" value={custForm.email} onChange={(e) => setCustForm({ ...custForm, email: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100" />
              <input placeholder="Tax ID / TRN" value={custForm.taxId} onChange={(e) => setCustForm({ ...custForm, taxId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100" />
              <select value={custForm.classification} onChange={(e) => setCustForm({ ...custForm, classification: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100">
                <option value="ENTERPRISE">Enterprise</option><option value="SMB">SMB</option><option value="RETAIL">Retail</option><option value="WHOLESALE">Wholesale</option><option value="GOVERNMENT">Government</option>
              </select>
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500">Add Customer</button>
            </form>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <input placeholder="Search customers..." value={customerSearch} onChange={(e) => setCustomerSearch(e.target.value)} className="w-64 rounded-lg border border-surface-elevated bg-slate-900/60 px-3 py-1.5 text-xs text-slate-100" />
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <span>{customerTotal} total</span>
              <button type="button" onClick={() => CrmApi.exportCsv(businessId, 'customers')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2.5 py-1 text-slate-200"><Download className="h-3 w-3" /> Export CSV</button>
            </div>
          </div>
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Code</th><th className="py-2">Legal Name</th><th className="py-2">Status</th><th className="py-2">Contacts</th><th className="py-2">Finance Link</th><th className="py-2 text-right">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {customers.map((c) => (
                  <tr key={c.id}>
                    <td className="py-2 font-mono">{c.customer_code}</td>
                    <td className="py-2">{c.legal_name}</td>
                    <td className="py-2 font-mono text-[11px]">{c.lifecycle_status}</td>
                    <td className="py-2">{c.contacts.length}</td>
                    <td className="py-2 font-mono text-[11px]">{c.finance_customer_id ? `#${c.finance_customer_id}` : 'unlinked'}</td>
                    <td className="py-2 text-right space-x-1">
                      <button type="button" onClick={() => openCustomer(c)} className="rounded border border-surface-elevated px-2 py-0.5 text-[11px]">Details</button>
                      {canOperate && !c.is_archived && c.lifecycle_status === 'PROSPECT' && (
                        <button
                          type="button"
                          onClick={async () => {
                            setError(null);
                            try {
                              await CrmApi.updateCustomer(businessId, c.id, { lifecycle_status: 'ACTIVE' });
                              setNotice(`Qualified ${c.customer_code} as ACTIVE customer.`);
                              await loadAll();
                            } catch (err: any) {
                              setError(err?.data?.detail || err?.message || 'Failed to activate customer.');
                            }
                          }}
                          className="rounded bg-emerald-700/80 px-2 py-0.5 text-[11px] text-white"
                        >
                          Activate
                        </button>
                      )}
                      {canOperate && !c.is_archived && (
                        <button type="button" onClick={async () => { setError(null); try { await CrmApi.archiveCustomer(businessId, c.id); setNotice(`Archived ${c.customer_code}.`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to archive customer.'); } }} className="rounded bg-rose-700/80 px-2 py-0.5 text-[11px] text-white">Archive</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selectedCustomer && (
            <div className="space-y-3 rounded-xl border border-cyan-500/30 bg-surface p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-slate-100">{selectedCustomer.customer_code} — {selectedCustomer.legal_name}</h3>
                <button type="button" onClick={() => setSelectedCustomer(null)} className="text-xs text-slate-400">Close</button>
              </div>
              {canOperate && (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <form onSubmit={async (e) => {
                    e.preventDefault();
                    await CrmApi.addContact(businessId, selectedCustomer.id, { full_name: contactForm.fullName, contact_role: contactForm.role, email: contactForm.email || null, phone: contactForm.phone || null, is_primary: contactForm.isPrimary });
                    setContactForm({ fullName: '', role: 'PRIMARY', email: '', phone: '', isPrimary: false });
                    setNotice('Added contact.');
                    await loadAll();
                  }} className="space-y-2 rounded-lg border border-surface-elevated p-3">
                    <div className="text-xs font-semibold text-slate-200">Add Contact</div>
                    <div className="grid grid-cols-2 gap-2">
                      <input required placeholder="Full name" value={contactForm.fullName} onChange={(e) => setContactForm({ ...contactForm, fullName: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                      <select value={contactForm.role} onChange={(e) => setContactForm({ ...contactForm, role: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100">
                        <option value="PRIMARY">Primary</option><option value="DECISION_MAKER">Decision Maker</option><option value="BILLING">Billing</option><option value="LEGAL">Legal</option><option value="TECHNICAL">Technical</option>
                      </select>
                      <input placeholder="Email" value={contactForm.email} onChange={(e) => setContactForm({ ...contactForm, email: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                      <button type="submit" className="rounded bg-cyan-600 px-2 py-1 text-xs text-white">Save Contact</button>
                    </div>
                  </form>
                  <div className="space-y-2 rounded-lg border border-surface-elevated p-3">
                    <div className="text-xs font-semibold text-slate-200">Link Existing Finance Customer</div>
                    <select defaultValue="" onChange={async (e) => {
                      if (!e.target.value) return;
                      await CrmApi.linkFinanceCustomer(businessId, selectedCustomer.id, Number(e.target.value));
                      setNotice('Linked to existing finance customer.');
                      await loadAll();
                    }} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                      <option value="">Select finance customer...</option>
                      {finCustomers.map((fc) => <option key={fc.id} value={fc.id}>{fc.customer_code} — {fc.name}</option>)}
                    </select>
                  </div>
                </div>
              )}
              <div className="text-xs text-slate-300">
                <div className="font-semibold mb-1">Contacts ({selectedCustomer.contacts.length})</div>
                {selectedCustomer.contacts.map((ct) => (
                  <div key={ct.id} className="py-0.5">{ct.full_name} · {ct.contact_role}{ct.is_primary ? ' (PRIMARY)' : ''} · {ct.email || '—'}</div>
                ))}
              </div>
              <div className="text-xs text-slate-400">
                <div className="font-semibold text-slate-300 mb-1">Activity Timeline</div>
                {activities.length === 0 ? 'No activities yet.' : activities.map((a) => <div key={a.id} className="py-0.5">[{a.activity_type}] {a.summary}</div>)}
              </div>
            </div>
          )}
        </div>
      )}

      {/* LEADS */}
      {tab === 'leads' && (
        <div className="space-y-4">
          {canOperate && (
            <form onSubmit={async (e) => {
              e.preventDefault();
              setError(null);
              try {
                await CrmApi.createLead(businessId, {
                  lead_code: leadForm.code, company_name: leadForm.company, contact_name: leadForm.contact,
                  source: leadForm.source, estimated_value: leadForm.value || null, currency: leadForm.currency, email: leadForm.email || null,
                });
                setNotice(`Created lead ${leadForm.code}.`);
                setLeadForm({ code: '', company: '', contact: '', source: 'WEBSITE', value: '', currency: 'AED', email: '' });
                await loadAll();
              } catch (err: any) { setError(err?.data?.detail || err?.message || 'Lead creation failed.'); }
            }} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-6">
              <input required placeholder="Code (LD-01)" value={leadForm.code} onChange={(e) => setLeadForm({ ...leadForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Company" value={leadForm.company} onChange={(e) => setLeadForm({ ...leadForm, company: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Contact name" value={leadForm.contact} onChange={(e) => setLeadForm({ ...leadForm, contact: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select value={leadForm.source} onChange={(e) => setLeadForm({ ...leadForm, source: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                <option value="WEBSITE">Website</option><option value="REFERRAL">Referral</option><option value="OUTBOUND">Outbound</option><option value="EVENT">Event</option><option value="PARTNER">Partner</option>
              </select>
              <input type="number" step="0.01" placeholder="Est. value" value={leadForm.value} onChange={(e) => setLeadForm({ ...leadForm, value: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Lead</button>
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">Code</th><th className="py-2">Company</th><th className="py-2">Source</th><th className="py-2">Status</th><th className="py-2 text-right">Est. Value</th><th className="py-2 text-right">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {leads.map((l) => (
                  <tr key={l.id}>
                    <td className="py-2 font-mono">{l.lead_code}</td>
                    <td className="py-2">{l.company_name}</td>
                    <td className="py-2">{l.source}</td>
                    <td className="py-2 font-mono text-[11px]">{l.status}</td>
                    <td className="py-2 text-right">{l.estimated_value ? formatCrmMoney(l.estimated_value, l.currency) : '—'}</td>
                    <td className="py-2 text-right space-x-1">
                      {canOperate && l.status === 'NEW' && (
                        <button type="button" onClick={async () => { setError(null); try { await CrmApi.updateLeadStatus(businessId, l.id, 'QUALIFIED'); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to qualify lead.'); } }} className="rounded bg-emerald-600/80 px-2 py-0.5 text-[11px] text-white">Qualify</button>
                      )}
                      {canOperate && l.status === 'QUALIFIED' && (
                        <button type="button" onClick={async () => {
                          setError(null);
                          try {
                            await CrmApi.convertLead(businessId, l.id, { customer_code: `CUST-${l.lead_code}`, create_opportunity: true });
                            setNotice(`Converted lead ${l.lead_code} to customer & opportunity.`);
                            await loadAll();
                          } catch (err: any) { setError(err?.data?.detail || err?.message || 'Conversion failed.'); }
                        }} className="rounded bg-cyan-600 px-2 py-0.5 text-[11px] text-white">Convert</button>
                      )}
                      {canOperate && (l.status === 'NEW' || l.status === 'QUALIFIED') && (
                        <button type="button" onClick={() => setReasonModal({ kind: 'disqualify', id: l.id, label: l.lead_code, reason: '' })} className="rounded bg-rose-700/80 px-2 py-0.5 text-[11px] text-white">Disqualify</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* PIPELINE BOARD */}
      {tab === 'pipeline' && (
        <div className="space-y-4">
          {canOperate && (
            <form onSubmit={async (e) => {
              e.preventDefault();
              setError(null);
              try {
                await CrmApi.createOpportunity(businessId, {
                  opportunity_code: oppForm.code, title: oppForm.title, customer_id: oppForm.customerId,
                  expected_value: oppForm.value || '0', currency: oppForm.currency, probability_pct: oppForm.prob, expected_close_date: oppForm.closeDate,
                });
                setNotice(`Created opportunity ${oppForm.code} (weighted forecast: ${computeWeightedForecast(oppForm.value, oppForm.prob)} ${oppForm.currency}).`);
                setOppForm((p) => ({ ...p, code: '', title: '', value: '' }));
                await loadAll();
              } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to create opportunity.'); }
            }} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-6">
              <input required placeholder="Code (OPP-01)" value={oppForm.code} onChange={(e) => setOppForm({ ...oppForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Title" value={oppForm.title} onChange={(e) => setOppForm({ ...oppForm, title: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select required value={oppForm.customerId} onChange={(e) => setOppForm({ ...oppForm, customerId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100">
                <option value="">Customer...</option>
                {customers.map((c) => <option key={c.id} value={c.id}>{c.customer_code} — {c.legal_name}</option>)}
              </select>
              <input required type="number" step="0.01" placeholder="Expected value" value={oppForm.value} onChange={(e) => setOppForm({ ...oppForm, value: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input type="number" min={0} max={100} placeholder="Prob %" value={oppForm.prob} onChange={(e) => setOppForm({ ...oppForm, prob: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Opportunity</button>
            </form>
          )}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3 xl:grid-cols-6">
            {OPPORTUNITY_STAGES.map((stage) => {
              const items = opps.filter((o) => o.stage === stage);
              return (
                <div key={stage} className="rounded-xl border border-surface-elevated bg-surface p-3 space-y-2">
                  <div className="flex items-center justify-between text-xs font-semibold text-slate-200">
                    <span>{stage}</span>
                    <span className="rounded bg-slate-900/60 px-1.5 py-0.5 text-[10px] text-slate-400">{items.length}</span>
                  </div>
                  {items.map((o) => (
                    <div key={o.id} className="rounded-lg border border-surface-elevated/80 bg-slate-900/40 p-2.5 text-xs space-y-1">
                      <div className="font-mono text-[10px] text-slate-400">{o.opportunity_code}</div>
                      <div className="font-medium text-slate-100">{o.title}</div>
                      <div className="text-slate-300">{formatCrmMoney(o.expected_value, o.currency)}</div>
                      <div className="text-[11px] text-cyan-300">Wtd: {formatCrmMoney(o.weighted_value, o.currency)} ({o.probability_pct}%)</div>
                      {canOperate && o.stage !== 'WON' && o.stage !== 'LOST' && (
                        <div className="flex flex-wrap gap-1 pt-1">
                          {stage !== 'WON' && <button type="button" onClick={async () => { setError(null); try { await CrmApi.transitionOpportunity(businessId, o.id, { stage: 'WON' }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to mark opportunity won.'); } }} className="rounded bg-emerald-700/80 px-1.5 py-0.5 text-[10px] text-white">Won</button>}
                          <button type="button" onClick={() => setReasonModal({ kind: 'lost', id: o.id, label: o.opportunity_code, reason: '' })} className="rounded bg-rose-700/80 px-1.5 py-0.5 text-[10px] text-white">Lost</button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* CONTRACTS & APPROVALS */}
      {tab === 'contracts' && (
        <div className="space-y-4">
          {canOperate && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              <form onSubmit={async (e) => {
                e.preventDefault();
                await CrmApi.createContractType(businessId, { code: ctypeForm.code, name: ctypeForm.name, default_notice_days: Number(ctypeForm.noticeDays || 30) });
                setCtypeForm({ code: '', name: '', noticeDays: '30' });
                setNotice('Added contract type.');
                await loadAll();
              }} className="space-y-2 rounded-xl border border-surface-elevated bg-surface p-4">
                <div className="text-xs font-semibold text-slate-200">Contract Types ({contractTypes.length})</div>
                <div className="flex gap-2">
                  <input required placeholder="Code (MSA)" value={ctypeForm.code} onChange={(e) => setCtypeForm({ ...ctypeForm, code: e.target.value })} className="w-24 rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                  <input required placeholder="Name" value={ctypeForm.name} onChange={(e) => setCtypeForm({ ...ctypeForm, name: e.target.value })} className="flex-1 rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                  <button type="submit" className="rounded bg-cyan-600 px-2.5 py-1 text-xs text-white">Add</button>
                </div>
              </form>

              <form onSubmit={handleCreateContract} className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-4 lg:col-span-2">
                <div className="col-span-full text-xs font-semibold text-slate-200">New Contract (v1 Draft)</div>
                <input required placeholder="Contract #" value={contractForm.number} onChange={(e) => setContractForm({ ...contractForm, number: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                <input required placeholder="Title" value={contractForm.title} onChange={(e) => setContractForm({ ...contractForm, title: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                <select required value={contractForm.customerId} onChange={(e) => setContractForm({ ...contractForm, customerId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100">
                  <option value="">Customer...</option>
                  {customers.map((c) => <option key={c.id} value={c.id}>{c.customer_code}</option>)}
                </select>
                <input required type="number" step="0.01" placeholder="Value" value={contractForm.value} onChange={(e) => setContractForm({ ...contractForm, value: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                <input type="date" value={contractForm.startDate} onChange={(e) => setContractForm({ ...contractForm, startDate: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                <input type="date" value={contractForm.endDate} onChange={(e) => setContractForm({ ...contractForm, endDate: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
                <select value={contractForm.typeId} onChange={(e) => setContractForm({ ...contractForm, typeId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-xs text-slate-100">
                  <option value="">Type (optional)</option>
                  {contractTypes.map((ct) => <option key={ct.id} value={ct.id}>{ct.code}</option>)}
                </select>
                <button type="submit" className="rounded bg-cyan-600 px-3 py-1 text-xs font-semibold text-white">Create Draft</button>
              </form>
            </div>
          )}

          <div className="rounded-xl border border-surface-elevated bg-surface p-4 space-y-2 overflow-x-auto">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">Contract Register</h3>
              <div className="flex gap-2">
                {canOperate && <button type="button" onClick={async () => { const r = await CrmApi.markExpired(businessId); setNotice(`Marked ${r.expired_count} expired contract(s).`); await loadAll(); }} className="rounded border border-surface-elevated px-2.5 py-1 text-[11px] text-slate-200">Sweep Expired</button>}
                <button type="button" onClick={() => CrmApi.exportCsv(businessId, 'contracts')} className="inline-flex items-center gap-1 rounded border border-surface-elevated px-2.5 py-1 text-[11px] text-slate-200"><Download className="h-3 w-3" /> Export CSV</button>
              </div>
            </div>
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400">
                <tr><th className="py-2">#</th><th className="py-2">Title</th><th className="py-2">Counterparty</th><th className="py-2 text-right">Value</th><th className="py-2">Term</th><th className="py-2">Ver</th><th className="py-2">Status</th><th className="py-2 text-right">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                {contracts.map((c) => (
                  <tr key={c.id}>
                    <td className="py-2 font-mono">{c.contract_number}</td>
                    <td className="py-2">{c.title}</td>
                    <td className="py-2">{c.counterparty_name}</td>
                    <td className="py-2 text-right">{formatCrmMoney(c.contract_value, c.currency)}</td>
                    <td className="py-2">{c.start_date} → {c.end_date}</td>
                    <td className="py-2 font-mono">v{c.current_version_number}</td>
                    <td className="py-2 font-mono text-[11px]">{c.status}</td>
                    <td className="py-2 text-right"><button type="button" onClick={() => openContract(c.id)} className="rounded border border-surface-elevated px-2 py-0.5 text-[11px]">Manage</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selectedContract && (
            <div className="space-y-4 rounded-xl border border-cyan-500/30 bg-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="text-sm font-bold text-slate-100">{selectedContract.contract_number} — {selectedContract.title}</h4>
                  <p className="text-xs text-slate-400">Status: {selectedContract.status} · Version v{selectedContract.current_version_number} (approved: {selectedContract.approved_version_number ?? 'none'})</p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {canOperate && selectedContract.status === 'DRAFT' && <button type="button" onClick={async () => { setError(null); try { await CrmApi.contractAction(businessId, selectedContract.id, 'review'); await openContract(selectedContract.id); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to send contract to review.'); } }} className="rounded bg-amber-600/80 px-2.5 py-1 text-xs text-white">Review</button>}
                  {canOperate && (selectedContract.status === 'DRAFT' || selectedContract.status === 'REVIEW') && <button type="button" onClick={async () => { setError(null); try { await CrmApi.contractAction(businessId, selectedContract.id, 'submit'); await openContract(selectedContract.id); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to submit contract for approval.'); } }} className="rounded bg-cyan-600 px-2.5 py-1 text-xs text-white">Submit Approval</button>}
                  {canOperate && selectedContract.status === 'PENDING_APPROVAL' && (
                    <>
                      <button type="button" onClick={async () => { setError(null); try { await CrmApi.contractAction(businessId, selectedContract.id, 'approve', {}); setNotice('Approved.'); await openContract(selectedContract.id); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2.5 py-1 text-xs text-white">Approve</button>
                      <button type="button" onClick={() => setReasonModal({ kind: 'reject', id: selectedContract.id, label: selectedContract.contract_number, reason: '' })} className="rounded bg-rose-700 px-2.5 py-1 text-xs text-white">Reject</button>
                    </>
                  )}
                  {canOperate && selectedContract.status === 'APPROVED' && <button type="button" onClick={async () => { setError(null); try { await CrmApi.contractAction(businessId, selectedContract.id, 'activate'); setNotice('Contract activated.'); await openContract(selectedContract.id); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to activate contract.'); } }} className="rounded bg-emerald-600 px-2.5 py-1 text-xs text-white">Activate</button>}
                  {canOperate && (selectedContract.status === 'APPROVED' || selectedContract.status === 'ACTIVE') && (
                    <button type="button" onClick={() => setReviseModal({ id: selectedContract.id, value: selectedContract.contract_value, summary: '' })} className="rounded border border-cyan-500/40 px-2.5 py-1 text-xs text-cyan-200">New Revision</button>
                  )}
                  {canOperate && !['EXPIRED', 'TERMINATED', 'CANCELLED', 'RENEWED'].includes(selectedContract.status) && (
                    <button type="button" onClick={() => setReasonModal({ kind: 'cancel', id: selectedContract.id, label: selectedContract.contract_number, reason: '' })} className="rounded bg-rose-800 px-2.5 py-1 text-xs text-white">Cancel / Terminate</button>
                  )}
                  <button type="button" onClick={() => setSelectedContract(null)} className="text-xs text-slate-400">Close</button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="rounded-lg border border-surface-elevated p-3 space-y-2 text-xs">
                  <div className="font-semibold text-slate-200">Version History ({selectedContract.versions.length})</div>
                  {selectedContract.versions.map((v) => (
                    <div key={v.id} className="flex justify-between border-b border-surface-elevated/40 py-1 text-slate-300">
                      <span>v{v.version_number} ({v.status}) — {v.change_summary || v.title}</span>
                      <span className="font-mono">{formatCrmMoney(v.contract_value, v.currency)}</span>
                    </div>
                  ))}
                </div>
                <div className="rounded-lg border border-surface-elevated p-3 space-y-2 text-xs">
                  <div className="flex items-center justify-between font-semibold text-slate-200">
                    <span>Documents ({selectedContract.documents.length})</span>
                    {canOperate && (
                      <label className="inline-flex cursor-pointer items-center gap-1 rounded border border-surface-elevated px-2 py-0.5 text-[11px] text-cyan-300">
                        <Upload className="h-3 w-3" /> Upload
                        <input type="file" className="hidden" onChange={async (e) => {
                          const file = e.target.files?.[0];
                          if (!file) return;
                          setError(null);
                          try { await CrmApi.uploadDocument(businessId, selectedContract.id, file); setNotice(`Uploaded ${file.name}.`); await openContract(selectedContract.id); } catch (err: any) { setError(err?.message); }
                        }} />
                      </label>
                    )}
                  </div>
                  {selectedContract.documents.map((d) => (
                    <div key={d.id} className="flex items-center justify-between py-0.5 text-slate-300">
                      <span>{d.original_filename} (v{d.version_number ?? '—'})</span>
                      <button type="button" onClick={() => CrmApi.downloadDocument(businessId, selectedContract.id, d.id, d.original_filename)} className="text-cyan-300 hover:underline">Download</button>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-lg border border-surface-elevated p-3 space-y-2 text-xs">
                <div className="font-semibold text-slate-200">Billing Milestones & Existing Invoice Traceability</div>
                {canOperate && (
                  <form onSubmit={async (e) => {
                    e.preventDefault();
                    await CrmApi.addMilestone(businessId, selectedContract.id, { milestone_code: msForm.code, title: msForm.title, due_date: msForm.dueDate, amount: msForm.amount });
                    setMsForm({ code: '', title: '', dueDate: new Date().toISOString().slice(0, 10), amount: '' });
                    await openContract(selectedContract.id);
                    await loadAll();
                  }} className="grid grid-cols-1 gap-2 sm:grid-cols-4">
                    <input required placeholder="Code (MS-1)" value={msForm.code} onChange={(e) => setMsForm({ ...msForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" />
                    <input required placeholder="Title" value={msForm.title} onChange={(e) => setMsForm({ ...msForm, title: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" />
                    <input required type="number" step="0.01" placeholder="Amount" value={msForm.amount} onChange={(e) => setMsForm({ ...msForm, amount: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1 text-slate-100" />
                    <button type="submit" className="rounded bg-cyan-600 px-2 py-1 text-white">Add Milestone</button>
                  </form>
                )}
                {selectedContract.milestones.map((m) => (
                  <div key={m.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-surface-elevated/40 py-1.5 text-slate-300">
                    <span>{m.milestone_code} — {m.title} ({formatCrmMoney(m.amount, m.currency)}) · {m.status}</span>
                    {m.linked_invoice_number ? (
                      <span className="font-mono text-emerald-300">Invoice {m.linked_invoice_number} ({m.linked_invoice_status})</span>
                    ) : canOperate && finInvoices.length > 0 ? (
                      <select defaultValue="" onChange={async (e) => {
                        if (!e.target.value) return;
                        setError(null);
                        try { await CrmApi.linkMilestoneInvoice(businessId, selectedContract.id, m.id, e.target.value); await openContract(selectedContract.id); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); }
                      }} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-0.5 text-[11px] text-slate-100">
                        <option value="">Link existing invoice...</option>
                        {finInvoices.map((inv) => <option key={inv.id} value={inv.id}>{inv.invoice_number} ({inv.total_amount} {inv.currency})</option>)}
                      </select>
                    ) : <span className="text-slate-500">No linked invoice</span>}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* REASON MODAL */}
      {reasonModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={handleReasonSubmit} className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5">
            <h4 className="text-sm font-bold text-slate-100">Reason Required — {reasonModal.label}</h4>
            <textarea required minLength={3} rows={3} value={reasonModal.reason} onChange={(e) => setReasonModal({ ...reasonModal, reason: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-3 py-2 text-xs text-slate-100" />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setReasonModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-xs text-slate-300">Cancel</button>
              <button type="submit" className="rounded bg-rose-600 px-3 py-1 text-xs font-semibold text-white">Confirm</button>
            </div>
          </form>
        </div>
      )}

      {/* REVISE CONTRACT MODAL */}
      {reviseModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              await CrmApi.reviseContract(businessId, reviseModal.id, { contract_value: reviseModal.value, change_summary: reviseModal.summary });
              setNotice('Created new draft revision while preserving the previously approved version.');
              setReviseModal(null);
              await openContract(reviseModal.id);
              await loadAll();
            } catch (err: any) { setError(err?.data?.detail || err?.message); }
          }} className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5">
            <h4 className="text-sm font-bold text-slate-100">Create New Contract Revision</h4>
            <input required type="number" step="0.01" value={reviseModal.value} onChange={(e) => setReviseModal({ ...reviseModal, value: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-3 py-1.5 text-xs text-slate-100" />
            <textarea required minLength={3} placeholder="Change summary..." value={reviseModal.summary} onChange={(e) => setReviseModal({ ...reviseModal, summary: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-3 py-2 text-xs text-slate-100" />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setReviseModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-xs text-slate-300">Cancel</button>
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1 text-xs font-semibold text-white">Create Revision</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
