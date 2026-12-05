import React, { useState, useEffect, useCallback } from 'react';
import {
  Activity,
  FileText,
  Clock,
  Download,
  Share2,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Plus,
  RotateCw,
  TrendingUp,
  DollarSign,
  Package,
  ShieldCheck,
  AlertOctagon,
  Trash2,
  X,
  Bell,
  MessageSquare,
  Check,
  ExternalLink,
  Eye,
  Copy,
  Info,
  Users,
  Database,
  Sparkles,
  Send,
} from 'lucide-react';
import { NotificationChannelHub } from '../components/settings/NotificationChannelHub';
import {
  getPulseDashboard,
  listPulseReports,
  getPulseReportDetail,
  downloadPulseReportPdf,
  generatePulseReport,
  listPulseSchedules,
  createPulseSchedule,
  updatePulseSchedule,
  deletePulseSchedule,
  listPulseDeliveries,
  retryPulseDelivery,
  listPulseRecipients,
  updatePulseRecipientOpt,
  approvePulseReport,
  updatePulseSharingStatus,
  getPulseWhatsAppShareLink,
} from '../services/pulse';
import {
  PulseDashboardOverview,
  PulseReportListItem,
  PulseReportDetail,
  PulseScheduleResponse,
  PulseScheduleCreateRequest,
  PulseDeliveryLogItem,
  PulseRecipientItem,
  PulseReportType,
  PulseReportFrequency,
  PulseDeliveryChannel,
  PulsePlainLanguageGuidance,
  PulseWhatsAppShareResponse,
} from '../types/api';
import { formatCurrency, formatDate } from '../utils/formatters';
import { LoadingState } from '../components/common/LoadingState';

interface PulsePageProps {
  onNavigate: (route: string) => void;
  onAskQuery?: (query: string) => void;
}

export type PulseTab =
  | 'dashboard'
  | 'generate'
  | 'preview'
  | 'archive'
  | 'schedules'
  | 'sharing'
  | 'recipients'
  | 'data_quality'
  | 'channels';

export const PulsePage: React.FC<PulsePageProps> = ({ onNavigate, onAskQuery }) => {
  // Navigation Tabs: 8 core owner-friendly tabs + Notification Settings
  const resolvePulseTab = (): PulseTab => {
    if (typeof window === 'undefined') return 'dashboard';
    const raw = new URLSearchParams(window.location.search).get('tab');
    const valid: PulseTab[] = [
      'dashboard', 'generate', 'preview', 'archive', 'schedules',
      'sharing', 'recipients', 'data_quality', 'channels',
    ];
    return raw && (valid as string[]).includes(raw) ? (raw as PulseTab) : 'dashboard';
  };
  const [activeTab, setActiveTab] = useState<PulseTab>(resolvePulseTab);

  // Dashboard Overview state
  const [dashboard, setDashboard] = useState<PulseDashboardOverview | null>(null);
  const [loadingDashboard, setLoadingDashboard] = useState<boolean>(true);
  const [dashboardError, setDashboardError] = useState<string | null>(null);
  const [dateRangeFilter, setDateRangeFilter] = useState<'30d' | 'month' | 'last_month' | '7d'>('30d');

  // Reports History state
  const [reports, setReports] = useState<PulseReportListItem[]>([]);
  const [reportsTotal, setReportsTotal] = useState<number>(0);
  const [reportsPage, setReportsPage] = useState<number>(1);
  const [loadingReports, setLoadingReports] = useState<boolean>(false);
  const [selectedReportDetail, setSelectedReportDetail] = useState<PulseReportDetail | null>(null);
  const [loadingReportDetail, setLoadingReportDetail] = useState<boolean>(false);

  // Generate Report state
  const [genReportType, setGenReportType] = useState<PulseReportType>('MONTHLY_EXECUTIVE');
  const [genPeriodStart, setGenPeriodStart] = useState<string>(
    new Date(Date.now() - 30 * 86400000).toISOString().split('T')[0]
  );
  const [genPeriodEnd, setGenPeriodEnd] = useState<string>(new Date().toISOString().split('T')[0]);
  const [genTitle, setGenTitle] = useState<string>('');
  const [generatingReport, setGeneratingReport] = useState<boolean>(false);

  // Schedules state
  const [schedules, setSchedules] = useState<PulseScheduleResponse[]>([]);
  const [loadingSchedules, setLoadingSchedules] = useState<boolean>(false);
  const [showScheduleModal, setShowScheduleModal] = useState<boolean>(false);
  const [savingSchedule, setSavingSchedule] = useState<boolean>(false);

  // New Schedule form
  const [newScheduleName, setNewScheduleName] = useState<string>('Owner Weekly Performance Brief');
  const [newSchedReportType, setNewSchedReportType] = useState<PulseReportType>('WEEKLY_MANAGEMENT');
  const [newSchedFrequency, setNewSchedFrequency] = useState<PulseReportFrequency>('WEEKLY');
  const [newSchedTime, setNewSchedTime] = useState<string>('09:00');
  const [newSchedTimezone, setNewSchedTimezone] = useState<string>('UTC');
  const [newSchedDayOfMonth, setNewSchedDayOfMonth] = useState<number>(1);
  const [newSchedDayOfWeek, setNewSchedDayOfWeek] = useState<number>(0);
  const [newSchedChannels, setNewSchedChannels] = useState<PulseDeliveryChannel[]>(['WHATSAPP', 'EMAIL']);
  const [newRecipientName, setNewRecipientName] = useState<string>('Business Owner');
  const [newRecipientChannel, setNewRecipientChannel] = useState<PulseDeliveryChannel>('WHATSAPP');
  const [newRecipientDest, setNewRecipientDest] = useState<string>('+14155552671');

  // Delivery Logs state
  const [deliveryLogs, setDeliveryLogs] = useState<PulseDeliveryLogItem[]>([]);
  const [loadingLogs, setLoadingLogs] = useState<boolean>(false);

  // Recipient Preferences state
  const [recipients, setRecipients] = useState<PulseRecipientItem[]>([]);

  // Approval & WhatsApp Sharing state
  const [approvingReport, setApprovingReport] = useState<boolean>(false);
  const [whatsAppModalOpen, setWhatsAppModalOpen] = useState<boolean>(false);
  const [whatsAppShareData, setWhatsAppShareData] = useState<PulseWhatsAppShareResponse | null>(null);
  const [whatsAppRecipientPhone, setWhatsAppRecipientPhone] = useState<string>('');
  const [loadingWhatsAppShare, setLoadingWhatsAppShare] = useState<boolean>(false);
  const [confirmingSent, setConfirmingSent] = useState<boolean>(false);
  const [whatsAppReportId, setWhatsAppReportId] = useState<string>('');

  // Toast notice
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToastMessage(msg);
    setTimeout(() => {
      setToastMessage(null);
    }, 4500);
  }, []);

  // 1. Fetch Dashboard Overview
  const fetchDashboard = useCallback(async () => {
    setLoadingDashboard(true);
    setDashboardError(null);
    try {
      const now = new Date();
      let start: Date;
      let end = now;

      if (dateRangeFilter === '30d') {
        start = new Date(now.getTime() - 30 * 86400000);
      } else if (dateRangeFilter === '7d') {
        start = new Date(now.getTime() - 7 * 86400000);
      } else if (dateRangeFilter === 'month') {
        start = new Date(now.getFullYear(), now.getMonth(), 1);
      } else {
        // last_month
        start = new Date(now.getFullYear(), now.getMonth() - 1, 1);
        end = new Date(now.getFullYear(), now.getMonth(), 0, 23, 59, 59);
      }

      const data = await getPulseDashboard({
        date_from: start.toISOString(),
        date_to: end.toISOString(),
      });
      setDashboard(data);
    } catch (err: any) {
      setDashboardError(err.message || 'Failed to load executive intelligence overview.');
    } finally {
      setLoadingDashboard(false);
    }
  }, [dateRangeFilter]);

  // 2. Fetch Reports History
  const fetchReports = useCallback(async () => {
    setLoadingReports(true);
    try {
      const res = await listPulseReports(reportsPage, 20);
      if (res.success && res.data) {
        setReports(res.data.items);
        setReportsTotal(res.data.total_count);
        // Automatically load latest report for preview if none selected
        if (!selectedReportDetail && res.data.items.length > 0) {
          try {
            const firstDetail = await getPulseReportDetail(res.data.items[0].id);
            setSelectedReportDetail(firstDetail);
          } catch {
            // non-fatal
          }
        }
      }
    } catch (err: any) {
      console.error('Failed to load pulse reports:', err);
    } finally {
      setLoadingReports(false);
    }
  }, [reportsPage, selectedReportDetail]);

  // 3. Fetch Automation & Deliveries
  const fetchAutomation = useCallback(async () => {
    setLoadingSchedules(true);
    setLoadingLogs(true);
    try {
      const [schedList, delivRes, recipList] = await Promise.all([
        listPulseSchedules(),
        listPulseDeliveries(undefined, 1, 50),
        listPulseRecipients(),
      ]);
      setSchedules(schedList);
      if (delivRes.success && delivRes.data) {
        setDeliveryLogs(delivRes.data.items);
      }
      setRecipients(recipList);
    } catch (err: any) {
      console.error('Failed to load pulse automation metadata:', err);
    } finally {
      setLoadingSchedules(false);
      setLoadingLogs(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === 'dashboard') {
      fetchDashboard();
    } else if (activeTab === 'data_quality') {
      fetchDashboard();
      fetchReports();
    } else if (activeTab === 'archive' || activeTab === 'preview') {
      fetchReports();
    } else if (activeTab === 'schedules' || activeTab === 'sharing' || activeTab === 'recipients' || activeTab === 'channels') {
      fetchAutomation();
      if (reports.length === 0) {
        fetchReports();
      }
    }
  }, [activeTab, fetchDashboard, fetchReports, fetchAutomation, reports.length]);

  // Report Type Preset Helper
  const handleSelectReportType = (type: PulseReportType) => {
    setGenReportType(type);
    const now = new Date();
    if (type === 'DAILY_BUSINESS') {
      // Yesterday's date
      const yesterday = new Date(now.getTime() - 86400000);
      const yStr = yesterday.toISOString().split('T')[0];
      setGenPeriodStart(yStr);
      setGenPeriodEnd(yStr);
      setGenTitle(`Daily Business Report — ${yStr}`);
    } else if (type === 'WEEKLY_MANAGEMENT') {
      const start = new Date(now.getTime() - 7 * 86400000).toISOString().split('T')[0];
      const end = now.toISOString().split('T')[0];
      setGenPeriodStart(start);
      setGenPeriodEnd(end);
      setGenTitle('Weekly Management Report Card');
    } else if (type === 'MONTHLY_EXECUTIVE') {
      const start = new Date(now.getTime() - 30 * 86400000).toISOString().split('T')[0];
      const end = now.toISOString().split('T')[0];
      setGenPeriodStart(start);
      setGenPeriodEnd(end);
      setGenTitle('Monthly Executive Business Review');
    } else {
      // CUSTOM
      setGenTitle('Custom Date-Range Business Report');
    }
  };

  // Handlers
  const handleGenerateReportSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (generatingReport) return;
    setGeneratingReport(true);
    try {
      const idempotencyKey = `gen_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      const res = await generatePulseReport({
        report_type: genReportType,
        date_from: new Date(genPeriodStart).toISOString(),
        date_to: new Date(genPeriodEnd + 'T23:59:59Z').toISOString(),
        report_title: genTitle.trim() || undefined,
        idempotency_key: idempotencyKey,
      });
      showToast(`Report '${res.data.report_title}' generated in DRAFT state! Previewing now.`);
      // Fetch details and switch directly to Preview tab
      const detail = await getPulseReportDetail(res.data.report_id);
      setSelectedReportDetail(detail);
      await fetchReports();
      setActiveTab('preview');
    } catch (err: any) {
      alert(`Generation failed: ${err.message}`);
    } finally {
      setGeneratingReport(false);
    }
  };

  const handleDownloadPdf = async (reportId: string, title: string) => {
    try {
      const safeFilename = `NEXUS_Pulse_${title.replace(/[^a-zA-Z0-9]/g, '_')}.pdf`;
      await downloadPulseReportPdf(reportId, safeFilename);
      showToast('11-section professional PDF downloaded successfully.');
    } catch (err: any) {
      alert(`Download failed: ${err.message}`);
    }
  };

  const handleViewReportDetail = async (reportId: string, switchTab: boolean = true) => {
    setLoadingReportDetail(true);
    try {
      const detail = await getPulseReportDetail(reportId);
      setSelectedReportDetail(detail);
      if (switchTab) {
        setActiveTab('preview');
      }
    } catch (err: any) {
      alert(`Failed to load report: ${err.message}`);
    } finally {
      setLoadingReportDetail(false);
    }
  };

  const handleCopyPublicLink = (accessToken: string) => {
    const url = `${window.location.origin}/pulse/public/report?token=${accessToken}`;
    navigator.clipboard.writeText(url);
    showToast('Secure expiring public report link copied to clipboard (valid 30 days).');
  };

  // Owner Approval Handler
  const handleApproveReport = async (reportId: string) => {
    if (approvingReport) return;
    setApprovingReport(true);
    try {
      const updated = await approvePulseReport(reportId, 'Business Owner');
      setSelectedReportDetail(updated);
      setReports((prev) =>
        prev.map((r) =>
          r.id === reportId
            ? { ...r, approval_status: 'APPROVED', sharing_status: 'APPROVED' }
            : r
        )
      );
      showToast('Report Card officially approved by owner! Ready for manual WhatsApp sharing.');
    } catch (err: any) {
      alert(`Approval failed: ${err.message}`);
    } finally {
      setApprovingReport(false);
    }
  };

  // Zero-Cost WhatsApp Sharing Workflow Handlers
  const handleOpenWhatsAppModal = async (reportId: string, destination?: string) => {
    setWhatsAppReportId(reportId);
    setLoadingWhatsAppShare(true);
    setWhatsAppModalOpen(true);
    try {
      const dest = destination || whatsAppRecipientPhone || undefined;
      const data = await getPulseWhatsAppShareLink(reportId, dest, 'Business Stakeholder');
      setWhatsAppShareData(data);
      // Mark as OPENED_FOR_SHARING in state and reports list
      setReports((prev) =>
        prev.map((r) =>
          r.id === reportId ? { ...r, sharing_status: 'OPENED_FOR_SHARING' } : r
        )
      );
      if (selectedReportDetail?.id === reportId) {
        setSelectedReportDetail({
          ...selectedReportDetail,
          sharing_status: 'OPENED_FOR_SHARING',
        });
      }
    } catch (err: any) {
      alert(`Failed to prepare WhatsApp sharing: ${err.message}`);
    } finally {
      setLoadingWhatsAppShare(false);
    }
  };

  const handleConfirmWhatsAppSent = async () => {
    if (!whatsAppReportId || confirmingSent) return;
    setConfirmingSent(true);
    try {
      const updated = await updatePulseSharingStatus(
        whatsAppReportId,
        'CONFIRMED_SENT',
        {
          channel: 'WHATSAPP',
          recipientDestination: whatsAppRecipientPhone || whatsAppShareData?.recipient_destination || 'Direct',
          recipientName: whatsAppShareData?.recipient_name || 'Business Stakeholder',
          notes: 'Owner verified manual dispatch with attached ReportLab PDF in WhatsApp.',
        }
      );
      setSelectedReportDetail(updated);
      setReports((prev) =>
        prev.map((r) =>
          r.id === whatsAppReportId
            ? { ...r, sharing_status: 'CONFIRMED_SENT' }
            : r
        )
      );
      showToast('Delivery recorded as CONFIRMED_SENT in tamper-evident audit ledger!');
      setWhatsAppModalOpen(false);
      fetchAutomation(); // refresh delivery logs
    } catch (err: any) {
      alert(`Confirmation failed: ${err.message}`);
    } finally {
      setConfirmingSent(false);
    }
  };

  const handleToggleScheduleActive = async (sched: PulseScheduleResponse) => {
    try {
      const updated = await updatePulseSchedule(sched.id, {
        is_enabled: !sched.is_enabled,
      });
      setSchedules((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      showToast(`Schedule '${sched.schedule_name}' ${updated.is_enabled ? 'activated' : 'paused'}.`);
    } catch (err: any) {
      alert(`Toggle failed: ${err.message}`);
    }
  };

  const handleDeleteSchedule = async (scheduleId: number) => {
    if (!confirm('Are you sure you want to delete this automated report schedule?')) return;
    try {
      await deletePulseSchedule(scheduleId);
      setSchedules((prev) => prev.filter((s) => s.id !== scheduleId));
      showToast('Schedule deleted.');
    } catch (err: any) {
      alert(`Delete failed: ${err.message}`);
    }
  };

  const handleCreateScheduleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingSchedule(true);
    try {
      const payload: PulseScheduleCreateRequest = {
        schedule_name: newScheduleName,
        report_type: newSchedReportType,
        frequency: newSchedFrequency,
        time_of_day: newSchedTime,
        timezone: newSchedTimezone,
        day_of_month: newSchedFrequency === 'MONTHLY' ? newSchedDayOfMonth : undefined,
        day_of_week: newSchedFrequency === 'WEEKLY' ? newSchedDayOfWeek : undefined,
        channel_types: newSchedChannels,
        recipients: [
          {
            name: newRecipientName,
            channel: newRecipientChannel,
            destination: newRecipientDest,
            role: 'Owner',
          },
        ],
        kpi_categories: ['FINANCIAL', 'CUSTOMER', 'CHURN', 'RETENTION', 'PRODUCT', 'OPERATIONAL'],
      };
      const created = await createPulseSchedule(payload);
      setSchedules((prev) => [created, ...prev]);
      setShowScheduleModal(false);
      showToast(`Schedule '${created.schedule_name}' created. Reports will be drafted for preview before sharing.`);
    } catch (err: any) {
      alert(`Schedule creation failed: ${err.message}`);
    } finally {
      setSavingSchedule(false);
    }
  };

  const handleRetryDelivery = async (deliveryId: number) => {
    try {
      const res = await retryPulseDelivery(deliveryId);
      setDeliveryLogs((prev) => prev.map((l) => (l.id === res.id ? res : l)));
      showToast(`Delivery #${deliveryId} retried. New status: ${res.status}`);
    } catch (err: any) {
      alert(`Retry failed: ${err.message}`);
    }
  };

  const handleToggleRecipientOpt = async (recip: PulseRecipientItem) => {
    const nextStatus = recip.opt_status === 'OPTED_IN' ? 'OPTED_OUT' : 'OPTED_IN';
    try {
      const res = await updatePulseRecipientOpt({
        recipient_name: recip.recipient_name,
        channel: recip.channel,
        destination: recip.destination,
        opt_status: nextStatus,
        opt_out_reason: nextStatus === 'OPTED_OUT' ? 'Manager dashboard manual override' : undefined,
      });
      setRecipients((prev) => prev.map((r) => (r.id === res.id ? res : r)));
      showToast(`Recipient '${recip.recipient_name}' marked as ${nextStatus}.`);
    } catch (err: any) {
      alert(`Opt update failed: ${err.message}`);
    }
  };

  // Plain-Language Guidance Section Component
  const PlainLanguageBox: React.FC<{
    guidance?: PulsePlainLanguageGuidance;
    defaultTitle?: string;
  }> = ({ guidance, defaultTitle = 'Business Intelligence Explanation' }) => {
    if (!guidance) return null;
    return (
      <div className="bg-surface-elevated/70 dark:bg-surface-elevated/40 border border-surface-border rounded-xl p-4 my-3 space-y-3">
        <div className="flex items-center gap-2 text-indigo-700 dark:text-indigo-400 font-semibold text-xs tracking-wide uppercase">
          <Sparkles className="w-4 h-4 shrink-0" />
          <span>{guidance.title || defaultTitle}</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          <div className="p-3 bg-surface rounded-lg border border-surface-border">
            <span className="font-semibold text-slate-900 dark:text-white block mb-1">
              What happened?
            </span>
            <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
              {guidance.what_happened}
            </p>
          </div>
          <div className="p-3 bg-surface rounded-lg border border-surface-border">
            <span className="font-semibold text-slate-900 dark:text-white block mb-1">
              What does it mean?
            </span>
            <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
              {guidance.what_it_means}
            </p>
          </div>
          <div className="p-3 bg-surface rounded-lg border border-surface-border">
            <span className="font-semibold text-slate-900 dark:text-white block mb-1">
              Why does it matter?
            </span>
            <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
              {guidance.why_it_matters}
            </p>
          </div>
          <div className="p-3 bg-indigo-50/70 dark:bg-indigo-950/30 rounded-lg border border-indigo-200/60 dark:border-indigo-800/60">
            <span className="font-semibold text-indigo-900 dark:text-indigo-300 block mb-1">
              What should the owner consider doing next?
            </span>
            <p className="text-indigo-800 dark:text-indigo-200 leading-relaxed">
              {guidance.suggested_action}
            </p>
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="min-h-full pb-16 text-slate-900 dark:text-slate-100">
      {/* Toast Notification */}
      {toastMessage && (
        <div className="fixed bottom-6 right-6 z-50 flex items-center gap-3 bg-slate-900 text-white px-5 py-3 rounded-lg shadow-xl border border-slate-700 animate-slide-up">
          <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
          <span className="text-sm font-medium">{toastMessage}</span>
        </div>
      )}

      {/* Top Header Bar */}
      <div className="bg-surface border-b border-surface-border sticky top-0 z-30 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <div className="flex items-center gap-3">
                <div className="p-2 bg-indigo-600 text-white rounded-lg shadow-xs">
                  <Activity className="w-6 h-6" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">NEXUS Pulse</h1>
                    <span className="px-2 py-0.5 text-xs font-semibold uppercase tracking-wider bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 rounded-full">
                      Owner Business Report Card
                    </span>
                    <span className="px-2 py-0.5 text-xs font-semibold uppercase tracking-wider bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-800 rounded-full">
                      Zero-Cost ₹0 Local
                    </span>
                  </div>
                  <p className="text-sm text-slate-500 dark:text-slate-400">
                    Professional, owner-friendly business report card & zero-cost manual WhatsApp dispatch
                  </p>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-3">
              {onAskQuery && (
                <button
                  onClick={() => onAskQuery('Explain our latest business report card KPIs and suggested priorities in simple terms')}
                  className="inline-flex items-center gap-2 px-3.5 py-2 bg-indigo-50 dark:bg-indigo-950/50 hover:bg-indigo-100 dark:hover:bg-indigo-900/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 text-sm font-medium rounded-lg transition-colors"
                  title="Ask NEXUS AI Copilot about Pulse metrics"
                >
                  <Activity className="w-4 h-4" />
                  <span>Ask NEXUS</span>
                </button>
              )}
              <button
                onClick={() => setActiveTab('generate')}
                className="inline-flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium rounded-lg shadow-xs transition-colors"
              >
                <Plus className="w-4 h-4" />
                <span>Generate Report Card</span>
              </button>
            </div>
          </div>

          {/* 8 Core Owner-Friendly Navigation Tabs */}
          <div className="flex items-center gap-4 mt-6 border-b border-surface-border overflow-x-auto">
            <button
              onClick={() => setActiveTab('dashboard')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'dashboard'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <TrendingUp className="w-4 h-4" />
              <span>Dashboard</span>
            </button>

            <button
              onClick={() => setActiveTab('generate')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'generate'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Plus className="w-4 h-4" />
              <span>Generate Report</span>
            </button>

            <button
              onClick={() => setActiveTab('preview')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'preview'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Eye className="w-4 h-4" />
              <span>Preview</span>
              {selectedReportDetail && (
                <span className="px-1.5 py-0.2 text-[10px] bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 rounded font-mono">
                  {selectedReportDetail.approval_status || 'DRAFT'}
                </span>
              )}
            </button>

            <button
              onClick={() => setActiveTab('archive')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'archive'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <FileText className="w-4 h-4" />
              <span>Archive</span>
              {reportsTotal > 0 && (
                <span className="px-1.5 py-0.5 text-xs bg-surface-elevated text-slate-700 dark:text-slate-300 rounded-full font-mono">
                  {reportsTotal}
                </span>
              )}
            </button>

            <button
              onClick={() => setActiveTab('schedules')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'schedules'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Clock className="w-4 h-4" />
              <span>Schedules</span>
              {schedules.length > 0 && (
                <span className="px-1.5 py-0.5 text-xs bg-surface-elevated text-slate-700 dark:text-slate-300 rounded-full font-mono">
                  {schedules.length}
                </span>
              )}
            </button>

            <button
              onClick={() => setActiveTab('sharing')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'sharing'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Send className="w-4 h-4" />
              <span>Sharing History</span>
              {deliveryLogs.length > 0 && (
                <span className="px-1.5 py-0.5 text-xs bg-surface-elevated text-slate-700 dark:text-slate-300 rounded-full font-mono">
                  {deliveryLogs.length}
                </span>
              )}
            </button>

            <button
              onClick={() => setActiveTab('recipients')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'recipients'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Users className="w-4 h-4" />
              <span>Recipients</span>
              {recipients.length > 0 && (
                <span className="px-1.5 py-0.5 text-xs bg-surface-elevated text-slate-700 dark:text-slate-300 rounded-full font-mono">
                  {recipients.length}
                </span>
              )}
            </button>

            <button
              onClick={() => setActiveTab('data_quality')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'data_quality'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <ShieldCheck className="w-4 h-4" />
              <span>Data Quality</span>
            </button>

            <button
              onClick={() => setActiveTab('channels')}
              className={`pb-3 text-sm font-medium border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                activeTab === 'channels'
                  ? 'border-indigo-600 text-indigo-600 dark:text-indigo-400 font-semibold'
                  : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Bell className="w-4 h-4" />
              <span>Notification Settings</span>
            </button>
          </div>
        </div>
      </div>

      {/* Main Workspace Body */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-6">
        {/* ============================================================== */}
        {/* TAB 1: EXECUTIVE DASHBOARD */}
        {/* ============================================================== */}
        {activeTab === 'dashboard' && (
          <div className="space-y-6">
            {/* Filter Bar & Freshness */}
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-surface p-4 rounded-xl border border-surface-border shadow-xs">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mr-2">
                  Period Window:
                </span>
                {(['30d', 'month', 'last_month', '7d'] as const).map((range) => (
                  <button
                    key={range}
                    onClick={() => setDateRangeFilter(range)}
                    className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-colors ${
                      dateRangeFilter === range
                        ? 'bg-indigo-600 text-white'
                        : 'bg-void text-slate-700 dark:text-slate-300 hover:bg-surface-elevated border border-surface-border'
                    }`}
                  >
                    {range === '30d' && 'Last 30 Days'}
                    {range === 'month' && 'This Month'}
                    {range === 'last_month' && 'Last Month'}
                    {range === '7d' && 'Last 7 Days'}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-4 text-xs text-slate-500 dark:text-slate-400">
                {dashboard && (
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-2 h-2 rounded-full ${
                        dashboard.data_freshness_hours === null || dashboard.data_freshness_hours === undefined
                          ? 'bg-slate-400'
                          : dashboard.data_freshness_hours > 48
                          ? 'bg-amber-500'
                          : 'bg-emerald-500'
                      }`}
                    ></span>
                    <span>
                      Sync Latency:{' '}
                      <b className="text-slate-700 dark:text-slate-200">
                        {dashboard.data_freshness_hours !== null && dashboard.data_freshness_hours !== undefined
                          ? `${dashboard.data_freshness_hours.toFixed(1)} hrs`
                          : 'Unavailable'}
                      </b>
                    </span>
                  </div>
                )}
                <button
                  onClick={fetchDashboard}
                  className="inline-flex items-center gap-1.5 text-indigo-600 dark:text-indigo-400 hover:text-indigo-800 dark:hover:text-indigo-300 font-medium transition-colors"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Refresh Telemetry</span>
                </button>
              </div>
            </div>

            {loadingDashboard && <LoadingState message="Aggregating executive intelligence and verified KPIs..." />}

            {dashboardError && (
              <div className="p-4 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 rounded-xl text-rose-700 dark:text-rose-300 text-sm flex items-center gap-3">
                <AlertOctagon className="w-5 h-5 flex-shrink-0" />
                <span>{dashboardError}</span>
              </div>
            )}

            {dashboard && !loadingDashboard && (
              <>
                {/* Authoritative Watermark & Governance Banner */}
                <div
                  className={`p-4 rounded-xl border flex flex-col sm:flex-row sm:items-center justify-between gap-4 ${
                    dashboard.is_actionable
                      ? 'bg-emerald-50/60 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-800/60 text-emerald-900 dark:text-emerald-200'
                      : 'bg-amber-50/70 dark:bg-amber-950/30 border-amber-200 dark:border-amber-800/60 text-amber-900 dark:text-amber-200'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    {dashboard.is_actionable ? (
                      <ShieldCheck className="w-6 h-6 text-emerald-600 dark:text-emerald-400 flex-shrink-0" />
                    ) : (
                      <AlertTriangle className="w-6 h-6 text-amber-600 dark:text-amber-400 flex-shrink-0" />
                    )}
                    <div>
                      <div className="font-semibold text-sm flex items-center gap-2">
                        <span>
                          {dashboard.is_actionable
                            ? 'Authoritative Production Data Certified'
                            : 'Diagnostic & Synthetic Telemetry Notice'}
                        </span>
                        <span
                          className={`px-2 py-0.5 text-xs font-mono uppercase rounded ${
                            dashboard.is_actionable
                              ? 'bg-emerald-100 dark:bg-emerald-900/60 text-emerald-800 dark:text-emerald-300'
                              : 'bg-amber-100 dark:bg-amber-900/60 text-amber-800 dark:text-amber-300'
                          }`}
                        >
                          Status: {dashboard.watermark_status}
                        </span>
                      </div>
                      <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                        {dashboard.is_actionable
                          ? 'All commercial transactions, payments, and settlements are cryptographically sealed through period-close boundaries.'
                          : 'Tenant ingestion boundary is incomplete or in diagnostic rehearsal mode. Prescriptive retention proposals remain advisory only.'}
                      </p>
                    </div>
                  </div>

                  <div className="text-xs text-right text-slate-500 dark:text-slate-400 whitespace-nowrap">
                    Period: {formatDate(dashboard.period_start)} – {formatDate(dashboard.period_end)}
                  </div>
                </div>

                {/* Four-Pillar Operational, Quality Gate & Security Monitor */}
                <div className="bg-surface p-5 rounded-xl border border-surface-border shadow-xs space-y-4">
                  <div className="flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-indigo-500" />
                      <span>Four-Pillar Governance & Operational Health</span>
                    </h2>
                    <button
                      onClick={() => setActiveTab('data_quality')}
                      className="text-xs text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
                    >
                      Inspect Full Diagnostics
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                    <button
                      type="button"
                      onClick={() => onNavigate('/finance?tab=quality_gates')}
                      className="text-left p-3.5 rounded-xl bg-surface-elevated border border-surface-border hover:border-indigo-400 transition space-y-1"
                    >
                      <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400 block">
                        Finance Quality Gate
                      </span>
                      <span className={`text-sm font-bold block ${
                        dashboard.quality_gate_status === 'READY'
                          ? 'text-emerald-500'
                          : dashboard.quality_gate_status === 'BLOCKED'
                          ? 'text-rose-500'
                          : 'text-amber-500'
                      }`}>
                        {dashboard.quality_gate_status || 'UNAVAILABLE'}
                      </span>
                      <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                        {dashboard.quality_gate_score !== null && dashboard.quality_gate_score !== undefined
                          ? `Score: ${(dashboard.quality_gate_score * 100).toFixed(0)}%`
                          : 'Score unavailable'}
                      </span>
                    </button>

                    <button
                      type="button"
                      onClick={() => onNavigate('/finance?tab=quality_gates')}
                      className="text-left p-3.5 rounded-xl bg-surface-elevated border border-surface-border hover:border-indigo-400 transition space-y-1"
                    >
                      <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400 block">
                        Ledger Chain & Security
                      </span>
                      <span className={`text-sm font-bold block ${
                        dashboard.ledger_integrity_status === 'VALID'
                          ? 'text-emerald-500'
                          : dashboard.ledger_integrity_status === 'TAMPERED'
                          ? 'text-rose-500'
                          : 'text-amber-500'
                      }`}>
                        {dashboard.ledger_integrity_status || 'UNAVAILABLE'}
                      </span>
                      <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                        {dashboard.ledger_posted_entries_count ?? 0} posted entries • Backup:{' '}
                        {dashboard.security_and_backup_status?.backup_verification_status || 'UNAVAILABLE'}
                      </span>
                    </button>

                    <button
                      type="button"
                      onClick={() => onNavigate('/connectors')}
                      className="text-left p-3.5 rounded-xl bg-surface-elevated border border-surface-border hover:border-indigo-400 transition space-y-1"
                    >
                      <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400 block">
                        Ingestion & Connectors
                      </span>
                      <span className={`text-sm font-bold block ${
                        dashboard.ingestion_health?.status === 'HEALTHY'
                          ? 'text-emerald-500'
                          : dashboard.ingestion_health?.status === 'FAILED'
                          ? 'text-rose-500'
                          : 'text-amber-500'
                      }`}>
                        {dashboard.ingestion_health?.status || 'UNAVAILABLE'}
                      </span>
                      <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                        Freshness: {dashboard.ingestion_health?.freshness_state || 'UNAVAILABLE'} • Failed jobs:{' '}
                        {(dashboard.ingestion_health?.failed_ingestion_jobs ?? 0) +
                          (dashboard.ingestion_health?.failed_connector_syncs ?? 0)}
                      </span>
                    </button>

                    <button
                      type="button"
                      onClick={() => onNavigate('/retention')}
                      className="text-left p-3.5 rounded-xl bg-surface-elevated border border-surface-border hover:border-indigo-400 transition space-y-1"
                    >
                      <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400 block">
                        Intelligence & Retention
                      </span>
                      <span className={`text-sm font-bold block ${
                        (dashboard.intelligence_findings?.anomaly_count ?? 0) > 0 || dashboard.critical_risk_count > 0
                          ? 'text-amber-500'
                          : 'text-emerald-500'
                      }`}>
                        {dashboard.intelligence_findings?.anomaly_count ?? 0} Anomalies • {dashboard.critical_risk_count} At-Risk
                      </span>
                      <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                        {dashboard.intelligence_findings?.pending_cfo_decisions ?? 0} CFO pending •{' '}
                        {dashboard.retention_pending_count} retention pending
                      </span>
                    </button>
                  </div>

                  {dashboard.cross_pillar_alerts && dashboard.cross_pillar_alerts.length > 0 && (
                    <div className="space-y-2 pt-2 border-t border-surface-border">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 block">
                        Active Cross-Pillar Warnings & Navigation
                      </span>
                      <div className="space-y-2">
                        {dashboard.cross_pillar_alerts.map((alert) => (
                          <div
                            key={alert.id}
                            className={`p-3 rounded-lg border flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs ${
                              alert.severity === 'CRITICAL'
                                ? 'bg-rose-500/10 border-rose-500/30 text-rose-200'
                                : alert.severity === 'WARNING'
                                ? 'bg-amber-500/10 border-amber-500/30 text-amber-200'
                                : 'bg-indigo-500/10 border-indigo-500/30 text-indigo-200'
                            }`}
                          >
                            <div>
                              <span className="font-mono text-[10px] uppercase px-1.5 py-0.5 rounded bg-black/20 mr-2">
                                {alert.pillar}
                              </span>
                              <span className="font-semibold">{alert.title}:</span>{' '}
                              <span className="text-slate-300">{alert.detail}</span>
                            </div>
                            <button
                              type="button"
                              onClick={() => onNavigate(alert.target_route)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-surface border border-surface-border text-indigo-300 hover:text-white font-medium whitespace-nowrap"
                            >
                              <span>Inspect</span>
                              <ExternalLink className="w-3 h-3" />
                            </button>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* Core Financial & Performance Scorecard */}
                <div>
                  <h2 className="text-base font-semibold text-slate-900 dark:text-white mb-3 flex items-center gap-2">
                    <DollarSign className="w-4 h-4 text-indigo-500" />
                    <span>Commercial & Financial Scorecard</span>
                  </h2>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                    {/* Total Revenue */}
                    <div className="bg-surface p-5 rounded-xl border border-surface-border shadow-xs relative overflow-hidden">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                        Total Commercial Revenue
                      </div>
                      <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2">
                        {dashboard.kpi_payload.financial.total_revenue?.formatted_value || 'Unavailable'}
                      </div>
                      {dashboard.kpi_payload.financial.revenue_growth?.value !== null && (
                        <div className="mt-2 flex items-center gap-1.5 text-xs font-medium text-emerald-500">
                          <TrendingUp className="w-3.5 h-3.5" />
                          <span>
                            {dashboard.kpi_payload.financial.revenue_growth?.formatted_value || '0.0%'} vs Prior Period
                          </span>
                        </div>
                      )}
                      <div className="text-[11px] text-slate-400 mt-1">
                        Completed orders:{' '}
                        <b className="text-slate-700 dark:text-slate-200">
                          {dashboard.kpi_payload.financial.total_orders?.formatted_value || '0'}
                        </b>
                      </div>
                    </div>

                    {/* Average Order Value (AOV) */}
                    <div className="bg-surface p-5 rounded-xl border border-surface-border shadow-xs">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                        Average Order Value
                      </div>
                      <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2">
                        {dashboard.kpi_payload.financial.average_order_value?.formatted_value || '$0.00'}
                      </div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-2">
                        Order size baseline across active accounts
                      </div>
                      <div className="text-[11px] text-slate-400 mt-1">
                        Gross Margin:{' '}
                        <b className="text-slate-700 dark:text-slate-200">
                          {dashboard.kpi_payload.financial.gross_margin?.formatted_value || 'Unavailable — cost data required'}
                        </b>
                      </div>
                    </div>

                    {/* Customer Cadence & Retention */}
                    <div className="bg-surface p-5 rounded-xl border border-surface-border shadow-xs">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                        Active Buyers & Repeat Rate
                      </div>
                      <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2">
                        {dashboard.kpi_payload.customer.active_customers?.formatted_value || '0'}
                      </div>
                      <div className="text-xs text-indigo-500 font-medium mt-2">
                        Repeat Rate: {dashboard.kpi_payload.customer.repeat_purchase_rate?.formatted_value || '0.0%'}
                      </div>
                      <div className="text-[11px] text-slate-400 mt-1">
                        Evaluated for cadence: {dashboard.kpi_payload.churn.total_evaluated_customers?.formatted_value || '0'}
                      </div>
                    </div>

                    {/* Revenue at Churn Risk */}
                    <div className="p-5 rounded-xl border border-rose-300 dark:border-rose-900/50 bg-rose-50/40 dark:bg-rose-950/30 shadow-xs">
                      <div className="text-xs font-medium text-rose-700 dark:text-rose-400 uppercase tracking-wider">
                        Revenue at Churn Risk
                      </div>
                      <div className="text-2xl font-bold text-rose-900 dark:text-rose-200 mt-2">
                        {formatCurrency(dashboard.revenue_at_risk_usd)}
                      </div>
                      <div className="text-xs text-rose-700 dark:text-rose-400 font-medium mt-2">
                        {dashboard.critical_risk_count} Critical & High Risk Buyers
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                        Pending Reviews: <b className="text-slate-700 dark:text-slate-200">{dashboard.retention_pending_count} proposals</b>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Charts & Risk Distribution Row */}
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                  {/* Revenue Progression Trend (2 Cols) */}
                  <div className="lg:col-span-2 bg-surface p-6 rounded-xl border border-surface-border shadow-xs">
                    <div className="flex items-center justify-between mb-4">
                      <div>
                        <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Commercial Revenue Progression</h3>
                        <p className="text-xs text-slate-500 dark:text-slate-400">Verified commercial sales by transaction date</p>
                      </div>
                      <span className="text-xs font-mono text-slate-500 dark:text-slate-400">Daily granularity</span>
                    </div>

                    {/* Mini SVG Trend Chart */}
                    <div className="h-48 w-full flex items-end gap-1 pt-6 pb-2 border-b border-surface-border">
                      {dashboard.kpi_payload.revenue_trend.length === 0 ? (
                        <div className="w-full h-full flex items-center justify-center text-xs text-slate-500 dark:text-slate-400">
                          No daily transactions recorded in selected window
                        </div>
                      ) : (
                        dashboard.kpi_payload.revenue_trend.map((pt, idx) => {
                          const maxRev = Math.max(
                            ...dashboard.kpi_payload.revenue_trend.map((p) => p.revenue),
                            1
                          );
                          const heightPct = Math.max((pt.revenue / maxRev) * 100, 4);
                          return (
                            <div
                              key={idx}
                              className="flex-1 flex flex-col items-center group relative h-full justify-end"
                            >
                              <div
                                style={{ height: `${heightPct}%` }}
                                className="w-full bg-indigo-500 hover:bg-indigo-600 rounded-t transition-all group-hover:shadow-md"
                              ></div>
                              {/* Hover Tooltip */}
                              <div className="absolute bottom-full mb-2 hidden group-hover:flex flex-col bg-slate-900 dark:bg-slate-800 text-white text-[10px] p-2 rounded shadow-lg z-20 whitespace-nowrap border border-slate-700">
                                <span className="font-semibold">{pt.date}</span>
                                <span>Revenue: {formatCurrency(pt.revenue)}</span>
                                <span>Orders: {pt.orders}</span>
                              </div>
                            </div>
                          );
                        })
                      )}
                    </div>
                    <div className="flex justify-between text-[11px] text-slate-500 dark:text-slate-400 mt-2">
                      <span>{dashboard.period_start.split('T')[0]}</span>
                      <span>{dashboard.period_end.split('T')[0]}</span>
                    </div>
                  </div>

                  {/* Customer Risk & Urgency Distribution (1 Col) */}
                  <div className="bg-surface p-6 rounded-xl border border-surface-border shadow-xs flex flex-col justify-between">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900 dark:text-white mb-1">Customer Churn Exposure</h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">Empirical inter-purchase cadence ratio tiers</p>

                      <div className="space-y-3">
                        {/* Critical Risk */}
                        <div>
                          <div className="flex justify-between text-xs mb-1">
                            <span className="font-medium text-rose-700 dark:text-rose-400 flex items-center gap-1.5">
                              <span className="w-2 h-2 rounded-full bg-rose-500"></span>
                              Critical (&ge; 3.0x delay)
                            </span>
                            <span className="font-bold text-slate-800 dark:text-slate-200">
                              {dashboard.kpi_payload.risk_distribution.critical || 0}
                            </span>
                          </div>
                          <div className="w-full bg-surface-elevated rounded-full h-2 overflow-hidden border border-surface-border">
                            <div
                              className="bg-rose-500 h-2 rounded-full"
                              style={{
                                width: `${Math.min(
                                  ((dashboard.kpi_payload.risk_distribution.critical || 0) /
                                    Math.max(
                                      Object.values(dashboard.kpi_payload.risk_distribution).reduce(
                                        (a, b) => a + b,
                                        0
                                      ),
                                      1
                                    )) *
                                    100,
                                  100
                                )}%`,
                              }}
                            ></div>
                          </div>
                        </div>

                        {/* High Risk */}
                        <div>
                          <div className="flex justify-between text-xs mb-1">
                            <span className="font-medium text-amber-700 dark:text-amber-400 flex items-center gap-1.5">
                              <span className="w-2 h-2 rounded-full bg-amber-500"></span>
                              High (2.0x - 3.0x delay)
                            </span>
                            <span className="font-bold text-slate-800 dark:text-slate-200">
                              {dashboard.kpi_payload.risk_distribution.high || 0}
                            </span>
                          </div>
                          <div className="w-full bg-surface-elevated rounded-full h-2 overflow-hidden border border-surface-border">
                            <div
                              className="bg-amber-500 h-2 rounded-full"
                              style={{
                                width: `${Math.min(
                                  ((dashboard.kpi_payload.risk_distribution.high || 0) /
                                    Math.max(
                                      Object.values(dashboard.kpi_payload.risk_distribution).reduce(
                                        (a, b) => a + b,
                                        0
                                      ),
                                      1
                                    )) *
                                    100,
                                  100
                                )}%`,
                              }}
                            ></div>
                          </div>
                        </div>

                        {/* Moderate Risk */}
                        <div>
                          <div className="flex justify-between text-xs mb-1">
                            <span className="font-medium text-yellow-600 dark:text-yellow-400 flex items-center gap-1.5">
                              <span className="w-2 h-2 rounded-full bg-yellow-500"></span>
                              Moderate (1.5x - 2.0x delay)
                            </span>
                            <span className="font-bold text-slate-800 dark:text-slate-200">
                              {dashboard.kpi_payload.risk_distribution.medium || 0}
                            </span>
                          </div>
                          <div className="w-full bg-surface-elevated rounded-full h-2 overflow-hidden border border-surface-border">
                            <div
                              className="bg-yellow-500 h-2 rounded-full"
                              style={{
                                width: `${Math.min(
                                  ((dashboard.kpi_payload.risk_distribution.medium || 0) /
                                    Math.max(
                                      Object.values(dashboard.kpi_payload.risk_distribution).reduce(
                                        (a, b) => a + b,
                                        0
                                      ),
                                      1
                                    )) *
                                    100,
                                  100
                                )}%`,
                              }}
                            ></div>
                          </div>
                        </div>

                        {/* Low Risk */}
                        <div>
                          <div className="flex justify-between text-xs mb-1">
                            <span className="font-medium text-emerald-600 dark:text-emerald-400 flex items-center gap-1.5">
                              <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
                              Active Regular (&lt; 1.5x delay)
                            </span>
                            <span className="font-bold text-slate-800 dark:text-slate-200">
                              {dashboard.kpi_payload.risk_distribution.low || 0}
                            </span>
                          </div>
                          <div className="w-full bg-surface-elevated rounded-full h-2 overflow-hidden border border-surface-border">
                            <div
                              className="bg-emerald-500 h-2 rounded-full"
                              style={{
                                width: `${Math.min(
                                  ((dashboard.kpi_payload.risk_distribution.low || 0) /
                                    Math.max(
                                      Object.values(dashboard.kpi_payload.risk_distribution).reduce(
                                        (a, b) => a + b,
                                        0
                                      ),
                                      1
                                    )) *
                                    100,
                                  100
                                )}%`,
                              }}
                            ></div>
                          </div>
                        </div>
                      </div>
                    </div>

                    <div className="mt-4 pt-3 border-t border-surface-border text-xs text-slate-500 dark:text-slate-400 flex items-center justify-between">
                      <span>Evaluated Customers:</span>
                      <span className="font-semibold text-slate-800 dark:text-slate-200">
                        {dashboard.kpi_payload.churn.total_evaluated_customers?.formatted_value || '0'}
                      </span>
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {/* ============================================================== */}
        {/* TAB 2: GENERATE REPORT (DEDICATED VIEW) */}
        {/* ============================================================== */}
        {activeTab === 'generate' && (
          <div className="max-w-4xl mx-auto space-y-6">
            <div className="bg-surface p-6 rounded-2xl border border-surface-border shadow-xs">
              <div className="flex items-center gap-3 mb-2">
                <div className="p-2 bg-indigo-50 dark:bg-indigo-950/50 text-indigo-600 dark:text-indigo-400 rounded-lg">
                  <FileText className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                    Generate Business Report Card
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Compile a professional, owner-friendly 11-section business report card and high-fidelity PDF.
                  </p>
                </div>
              </div>

              {/* 4 Report Card Type Options */}
              <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 gap-4">
                {/* 1. Daily Business Report */}
                <div
                  onClick={() => handleSelectReportType('DAILY_BUSINESS')}
                  className={`p-4 rounded-xl border cursor-pointer transition-all ${
                    genReportType === 'DAILY_BUSINESS'
                      ? 'border-indigo-600 bg-indigo-50/50 dark:bg-indigo-950/40 ring-1 ring-indigo-600'
                      : 'border-surface-border bg-surface hover:bg-surface-elevated'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="font-semibold text-sm text-slate-900 dark:text-white">
                      Daily Business Report
                    </span>
                    <span className="px-2 py-0.5 text-[10px] font-mono rounded uppercase bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300">
                      1 Day
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Yesterday's commercial sales, customer visits, and operations. Compares to the previous day.
                  </p>
                </div>

                {/* 2. Weekly Management Report */}
                <div
                  onClick={() => handleSelectReportType('WEEKLY_MANAGEMENT')}
                  className={`p-4 rounded-xl border cursor-pointer transition-all ${
                    genReportType === 'WEEKLY_MANAGEMENT'
                      ? 'border-indigo-600 bg-indigo-50/50 dark:bg-indigo-950/40 ring-1 ring-indigo-600'
                      : 'border-surface-border bg-surface hover:bg-surface-elevated'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="font-semibold text-sm text-slate-900 dark:text-white">
                      Weekly Management Report
                    </span>
                    <span className="px-2 py-0.5 text-[10px] font-mono rounded uppercase bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-300">
                      7 Days
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    7-day sales velocity, customer cadence trends, and top categories. Compares to prior week.
                  </p>
                </div>

                {/* 3. Monthly Executive Report */}
                <div
                  onClick={() => handleSelectReportType('MONTHLY_EXECUTIVE')}
                  className={`p-4 rounded-xl border cursor-pointer transition-all ${
                    genReportType === 'MONTHLY_EXECUTIVE'
                      ? 'border-indigo-600 bg-indigo-50/50 dark:bg-indigo-950/40 ring-1 ring-indigo-600'
                      : 'border-surface-border bg-surface hover:bg-surface-elevated'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="font-semibold text-sm text-slate-900 dark:text-white">
                      Monthly Executive Report
                    </span>
                    <span className="px-2 py-0.5 text-[10px] font-mono rounded uppercase bg-purple-100 dark:bg-purple-950 text-purple-800 dark:text-purple-300">
                      30 Days
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Full 30-day executive scorecard, customer retention distribution, and category share. Compares to prior month.
                  </p>
                </div>

                {/* 4. Custom Date-Range Report */}
                <div
                  onClick={() => handleSelectReportType('CUSTOM')}
                  className={`p-4 rounded-xl border cursor-pointer transition-all ${
                    genReportType === 'CUSTOM'
                      ? 'border-indigo-600 bg-indigo-50/50 dark:bg-indigo-950/40 ring-1 ring-indigo-600'
                      : 'border-surface-border bg-surface hover:bg-surface-elevated'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="font-semibold text-sm text-slate-900 dark:text-white">
                      Custom Date-Range Report
                    </span>
                    <span className="px-2 py-0.5 text-[10px] font-mono rounded uppercase bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-300">
                      Flexible
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Pick exact start and end dates for promotions, fiscal quarters, or specific date windows.
                  </p>
                </div>
              </div>

              {/* Form Inputs */}
              <form onSubmit={handleGenerateReportSubmit} className="mt-6 space-y-4 text-xs">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Period Start Date
                    </label>
                    <input
                      type="date"
                      value={genPeriodStart}
                      onChange={(e) => setGenPeriodStart(e.target.value)}
                      className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                      required
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Period End Date
                    </label>
                    <input
                      type="date"
                      value={genPeriodEnd}
                      onChange={(e) => setGenPeriodEnd(e.target.value)}
                      className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                      required
                    />
                  </div>
                </div>

                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Custom Report Title (Optional)
                  </label>
                  <input
                    type="text"
                    value={genTitle}
                    onChange={(e) => setGenTitle(e.target.value)}
                    placeholder="e.g. October 2026 Executive Performance Scorecard"
                    className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white text-xs"
                  />
                </div>

                {/* Local & Privacy Notice */}
                <div className="p-3 bg-indigo-50/60 dark:bg-indigo-950/30 rounded-xl border border-indigo-200/50 dark:border-indigo-800/50 flex items-start gap-2 text-indigo-900 dark:text-indigo-200">
                  <Info className="w-4 h-4 shrink-0 mt-0.5 text-indigo-600 dark:text-indigo-400" />
                  <div className="text-[11px] leading-relaxed">
                    <b>Owner Control Guarantee:</b> Reports are generated locally into <b>DRAFT</b> status. No data leaves your machine. You can preview all 11 sections, review plain-language guidance, and officially approve the report before any manual WhatsApp dispatch.
                  </div>
                </div>

                <div className="pt-2 flex justify-end gap-3">
                  <button
                    type="submit"
                    disabled={generatingReport}
                    className="px-5 py-2.5 bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-300 dark:disabled:bg-slate-700 text-white font-medium rounded-lg flex items-center gap-2 shadow-xs"
                  >
                    {generatingReport ? (
                      <>
                        <RefreshCw className="w-4 h-4 animate-spin" />
                        <span>Compiling 11-Section Report Card & PDF...</span>
                      </>
                    ) : (
                      <>
                        <FileText className="w-4 h-4" />
                        <span>Compile Report Card & PDF Now</span>
                      </>
                    )}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* ============================================================== */}
        {/* TAB 3: REPORT CARD PREVIEW (INTERACTIVE DIGITAL VIEWER) */}
        {/* ============================================================== */}
        {activeTab === 'preview' && (
          <div className="space-y-6">
            {/* Top Toolbar / Report Selector */}
            <div className="bg-surface p-4 rounded-xl border border-surface-border shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  Active Report:
                </span>
                {reports.length > 0 ? (
                  <select
                    value={selectedReportDetail?.id || ''}
                    onChange={(e) => handleViewReportDetail(e.target.value, false)}
                    className="text-xs border border-surface-border rounded-lg px-3 py-1.5 bg-surface text-slate-900 dark:text-white max-w-xs font-medium"
                  >
                    {reports.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.report_title} ({r.report_type})
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="text-xs text-slate-500 dark:text-slate-400">No reports generated yet.</span>
                )}
              </div>

              {selectedReportDetail && (
                <div className="flex flex-wrap items-center gap-2">
                  {/* Approval Status Badge */}
                  <span
                    className={`px-2.5 py-1 text-xs font-semibold rounded-full flex items-center gap-1.5 border ${
                      selectedReportDetail.approval_status === 'APPROVED'
                        ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-800'
                        : 'bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-400 border-amber-200 dark:border-amber-800'
                    }`}
                  >
                    {selectedReportDetail.approval_status === 'APPROVED' ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                        <span>Approved by Owner</span>
                      </>
                    ) : (
                      <>
                        <AlertTriangle className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
                        <span>Draft / Pending Approval</span>
                      </>
                    )}
                  </span>

                  {/* Sharing Status Badge */}
                  <span
                    className={`px-2.5 py-1 text-xs font-semibold rounded-full border ${
                      selectedReportDetail.sharing_status === 'CONFIRMED_SENT'
                        ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-800'
                        : selectedReportDetail.sharing_status === 'OPENED_FOR_SHARING'
                        ? 'bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-400 border-amber-200 dark:border-amber-800'
                        : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-300 dark:border-slate-700'
                    }`}
                  >
                    Sharing: {selectedReportDetail.sharing_status || 'GENERATED'}
                  </span>

                  {/* Approve Button (if not approved) */}
                  {selectedReportDetail.approval_status !== 'APPROVED' && (
                    <button
                      onClick={() => handleApproveReport(selectedReportDetail.id)}
                      disabled={approvingReport}
                      className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-xs"
                    >
                      <Check className="w-3.5 h-3.5" />
                      <span>{approvingReport ? 'Sealing...' : 'Approve Report Card'}</span>
                    </button>
                  )}

                  {/* WhatsApp Share Button */}
                  <button
                    onClick={() => handleOpenWhatsAppModal(selectedReportDetail.id)}
                    className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-xs"
                  >
                    <MessageSquare className="w-3.5 h-3.5" />
                    <span>Share via WhatsApp</span>
                  </button>

                  {/* Download PDF Button */}
                  <button
                    onClick={() =>
                      handleDownloadPdf(selectedReportDetail.id, selectedReportDetail.report_title)
                    }
                    className="px-3 py-1.5 bg-indigo-50 dark:bg-indigo-950/50 hover:bg-indigo-100 text-indigo-700 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>Download PDF</span>
                  </button>

                  {/* Copy Link */}
                  <button
                    onClick={() => handleCopyPublicLink(selectedReportDetail.access_token)}
                    className="p-1.5 hover:bg-surface-elevated text-slate-500 dark:text-slate-400 rounded-lg border border-surface-border"
                    title="Copy 30-day expiring public link"
                  >
                    <Share2 className="w-4 h-4" />
                  </button>
                </div>
              )}
            </div>

            {loadingReportDetail && <LoadingState message="Loading digital report package..." />}

            {!loadingReportDetail && !selectedReportDetail && (
              <div className="bg-surface rounded-2xl border border-surface-border p-12 text-center">
                <FileText className="w-12 h-12 text-slate-400 mx-auto mb-3" />
                <h3 className="text-base font-semibold text-slate-800 dark:text-slate-200">
                  No Report Selected for Preview
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 max-w-sm mx-auto mt-1 mb-4">
                  Generate your first report card or pick an existing publication from the Archive.
                </p>
                <button
                  onClick={() => setActiveTab('generate')}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium rounded-lg"
                >
                  Generate Business Report Card
                </button>
              </div>
            )}

            {/* 11-SECTION BUSINESS REPORT CARD CONTAINER */}
            {!loadingReportDetail && selectedReportDetail && (
              <div className="bg-surface rounded-2xl border border-surface-border shadow-xs p-6 md:p-8 space-y-8">
                {/* -------------------------------------------------------- */}
                {/* SECTION 1: BUSINESS HEADER */}
                {/* -------------------------------------------------------- */}
                <div className="border-b border-surface-border pb-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2 mb-2">
                      <span className="px-2.5 py-0.5 text-xs font-mono uppercase bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 rounded-full font-semibold">
                        {selectedReportDetail.report_type}
                      </span>
                      <span
                        className={`px-2.5 py-0.5 text-xs font-mono rounded-full font-semibold ${
                          selectedReportDetail.watermark_status === 'verified_complete'
                            ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-800'
                            : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-400 border border-amber-200 dark:border-amber-800'
                        }`}
                      >
                        Watermark: {selectedReportDetail.watermark_status}
                      </span>
                    </div>
                    <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white tracking-tight">
                      {selectedReportDetail.report_title}
                    </h2>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                      Period: <b>{formatDate(selectedReportDetail.period_start)}</b> to{' '}
                      <b>{formatDate(selectedReportDetail.period_end)}</b> | Generated:{' '}
                      {formatDate(selectedReportDetail.created_at)}
                    </p>
                  </div>

                  <div className="text-right text-xs text-slate-500 dark:text-slate-400 space-y-1">
                    <div>
                      Report ID: <span className="font-mono text-slate-700 dark:text-slate-300">{selectedReportDetail.id.slice(0, 12)}...</span>
                    </div>
                    {selectedReportDetail.approved_by && (
                      <div className="text-emerald-600 dark:text-emerald-400 font-medium">
                        Approved by: {selectedReportDetail.approved_by}
                      </div>
                    )}
                  </div>
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 2: EXECUTIVE SUMMARY SCORECARD (8 KPI CARDS) */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-3 flex items-center gap-2">
                    <Activity className="w-4 h-4 text-indigo-500" />
                    <span>Executive Summary Scorecard</span>
                  </h3>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                    <div className="bg-surface-elevated p-4 rounded-xl border border-surface-border">
                      <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                        Total Commercial Revenue
                      </span>
                      <span className="text-lg font-bold text-slate-900 dark:text-white mt-1 block">
                        {selectedReportDetail.kpi_payload.financial.total_revenue?.formatted_value || '$0.00'}
                      </span>
                      {selectedReportDetail.kpi_payload.financial.revenue_growth?.formatted_value && (
                        <span className="text-[10px] text-emerald-600 font-medium mt-1 block">
                          {selectedReportDetail.kpi_payload.financial.revenue_growth?.formatted_value} vs prior period
                        </span>
                      )}
                    </div>

                    <div className="bg-surface-elevated p-4 rounded-xl border border-surface-border">
                      <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                        Completed Orders
                      </span>
                      <span className="text-lg font-bold text-slate-900 dark:text-white mt-1 block">
                        {selectedReportDetail.kpi_payload.financial.total_orders?.formatted_value || '0'}
                      </span>
                      <span className="text-[10px] text-slate-400 mt-1 block">
                        Verified settled transactions
                      </span>
                    </div>

                    <div className="bg-surface-elevated p-4 rounded-xl border border-surface-border">
                      <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                        Average Order Value (AOV)
                      </span>
                      <span className="text-lg font-bold text-slate-900 dark:text-white mt-1 block">
                        {selectedReportDetail.kpi_payload.financial.average_order_value?.formatted_value || '$0.00'}
                      </span>
                      <span className="text-[10px] text-slate-400 mt-1 block">
                        Baseline basket size
                      </span>
                    </div>

                    <div className="bg-surface-elevated p-4 rounded-xl border border-surface-border">
                      <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                        Gross Margin
                      </span>
                      <span
                        className={`text-base font-bold mt-1 block ${
                          selectedReportDetail.kpi_payload.financial.gross_margin?.value === null
                            ? 'text-amber-600 dark:text-amber-400 text-xs'
                            : 'text-slate-900 dark:text-white'
                        }`}
                      >
                        {selectedReportDetail.kpi_payload.financial.gross_margin?.formatted_value || 'Unavailable — cost data required'}
                      </span>
                      <span className="text-[10px] text-slate-400 mt-1 block">
                        Requires product unit cost
                      </span>
                    </div>

                    <div className="bg-surface-elevated p-4 rounded-xl border border-surface-border">
                      <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                        Active Buyers
                      </span>
                      <span className="text-lg font-bold text-slate-900 dark:text-white mt-1 block">
                        {selectedReportDetail.kpi_payload.customer.active_customers?.formatted_value || '0'}
                      </span>
                      <span className="text-[10px] text-slate-400 mt-1 block">
                        Transacting in period
                      </span>
                    </div>

                    <div className="bg-surface-elevated p-4 rounded-xl border border-surface-border">
                      <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                        Repeat Purchase Rate
                      </span>
                      <span className="text-lg font-bold text-slate-900 dark:text-white mt-1 block">
                        {selectedReportDetail.kpi_payload.customer.repeat_purchase_rate?.formatted_value || '0.0%'}
                      </span>
                      <span className="text-[10px] text-slate-400 mt-1 block">
                        Multiple order cadence
                      </span>
                    </div>

                    <div className="bg-surface-elevated p-4 rounded-xl border border-surface-border">
                      <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                        Evaluated Buyers
                      </span>
                      <span className="text-lg font-bold text-slate-900 dark:text-white mt-1 block">
                        {selectedReportDetail.kpi_payload.churn.total_evaluated_customers?.formatted_value || '0'}
                      </span>
                      <span className="text-[10px] text-slate-400 mt-1 block">
                        Inter-purchase cadence
                      </span>
                    </div>

                    <div className="p-4 rounded-xl border border-rose-300 dark:border-rose-900/50 bg-rose-50/40 dark:bg-rose-950/30">
                      <span className="text-rose-700 dark:text-rose-400 block text-[11px] font-medium">
                        Revenue at Churn Risk
                      </span>
                      <span className="text-lg font-bold text-rose-900 dark:text-rose-200 mt-1 block">
                        {selectedReportDetail.kpi_payload.churn.revenue_at_risk?.formatted_value || '$0.00'}
                      </span>
                      <span className="text-[10px] text-rose-700 dark:text-rose-400 mt-1 block">
                        Cadence drift & delay
                      </span>
                    </div>
                  </div>
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 3: PLAIN-LANGUAGE EXECUTIVE NARRATIVE */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-indigo-500" />
                    <span>Executive Plain-Language Guidance</span>
                  </h3>
                  <PlainLanguageBox
                    guidance={selectedReportDetail.plain_language_narrative?.executive_summary}
                    defaultTitle="Executive Business Health Summary"
                  />
                  {selectedReportDetail.executive_summary && (
                    <div className="p-4 rounded-xl bg-surface-elevated/40 border border-surface-border text-xs text-slate-700 dark:text-slate-300 leading-relaxed whitespace-pre-line mt-2">
                      {selectedReportDetail.executive_summary}
                    </div>
                  )}
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 4: SALES PERFORMANCE ANALYSIS */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-2">
                    <TrendingUp className="w-4 h-4 text-indigo-500" />
                    <span>Sales Performance & Trend Analysis</span>
                  </h3>
                  <PlainLanguageBox
                    guidance={selectedReportDetail.plain_language_narrative?.sales_analysis}
                    defaultTitle="Commercial Sales Velocity & Trajectory"
                  />
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 5: CUSTOMER BEHAVIOR & LOYALTY */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-2">
                    <Users className="w-4 h-4 text-indigo-500" />
                    <span>Customer Behavior & Loyalty Analysis</span>
                  </h3>

                  {/* Observational Intelligence Disclosure Banner */}
                  <div className="p-3 bg-amber-50/60 dark:bg-amber-950/30 rounded-xl border border-amber-200/50 dark:border-amber-800/50 flex items-start gap-2 text-amber-900 dark:text-amber-200 text-xs my-2">
                    <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
                    <p className="text-[11px] leading-relaxed">
                      <b>Observational Intelligence Disclosure:</b> Customer cadence metrics and repeat purchase rates reflect historical transaction timestamps. They are descriptive observations of past purchasing patterns, not guaranteed future contractual commitments or infallible predictions.
                    </p>
                  </div>

                  <PlainLanguageBox
                    guidance={selectedReportDetail.plain_language_narrative?.customer_analysis}
                    defaultTitle="Customer Loyalty & Frequency Observations"
                  />
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 6: PRODUCT & CATEGORY PERFORMANCE */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-2">
                    <Package className="w-4 h-4 text-indigo-500" />
                    <span>Product & Category Performance</span>
                  </h3>
                  <PlainLanguageBox
                    guidance={selectedReportDetail.plain_language_narrative?.product_analysis}
                    defaultTitle="Product Velocity & Revenue Concentration"
                  />
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 7: PROFITABILITY & FINANCIAL MARGINS */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-2">
                    <DollarSign className="w-4 h-4 text-indigo-500" />
                    <span>Profitability & Financial Margins</span>
                  </h3>

                  {/* Prominent Missing Cost Data Callout */}
                  {selectedReportDetail.kpi_payload.financial.gross_margin?.value === null && (
                    <div className="p-4 bg-amber-50/80 dark:bg-amber-950/40 rounded-xl border-2 border-amber-300 dark:border-amber-700 flex items-start gap-3 my-2 text-amber-950 dark:text-amber-200">
                      <AlertTriangle className="w-5 h-5 shrink-0 text-amber-600 dark:text-amber-400 mt-0.5" />
                      <div className="text-xs leading-relaxed">
                        <span className="font-bold text-sm block mb-1">
                          Margin & Profitability Unavailable — Cost Data Required
                        </span>
                        <p>
                          No product unit cost was provided in uploaded commercial sales records. To prevent misleading business decisions, NEXUS will not guess, invent, or extrapolate profit margins. Upload product purchase costs to unlock gross margin intelligence.
                        </p>
                      </div>
                    </div>
                  )}

                  <PlainLanguageBox
                    guidance={selectedReportDetail.plain_language_narrative?.profit_and_financial}
                    defaultTitle="Commercial Margin & Net Take Understanding"
                  />
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 8: RETENTION WATCHLIST (5 TIERS) */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-2">
                    <Clock className="w-4 h-4 text-indigo-500" />
                    <span>Customer Retention Watchlist & Re-order Cadence</span>
                  </h3>

                  {/* Operational Notice: Recommendations vs Execution */}
                  <div className="p-3 bg-blue-50/60 dark:bg-blue-950/30 rounded-xl border border-blue-200/50 dark:border-blue-800/50 flex items-start gap-2 text-blue-900 dark:text-blue-200 text-xs my-2">
                    <Info className="w-4 h-4 shrink-0 mt-0.5 text-blue-600 dark:text-blue-400" />
                    <p className="text-[11px] leading-relaxed">
                      <b>Operational Notice:</b> The suggested engagement steps below are algorithmic recommendations based on purchase lapse ratios. They have <b>NOT</b> been automatically executed or dispatched to customers. The business owner retains full discretion.
                    </p>
                  </div>

                  <PlainLanguageBox
                    guidance={selectedReportDetail.plain_language_narrative?.retention_intelligence}
                    defaultTitle="Retention Watchlist & Re-Engagement Priorities"
                  />
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 9: OPERATIONAL PRIORITIES & RECOMMENDATIONS */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-3 flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                    <span>Operational Priorities & Strategic Insights ({selectedReportDetail.insights.length})</span>
                  </h3>
                  <div className="space-y-2.5">
                    {selectedReportDetail.insights.map((ins, idx) => (
                      <div
                        key={idx}
                        className="p-3.5 bg-surface-elevated rounded-xl border border-surface-border text-xs"
                      >
                        <div className="flex items-center justify-between mb-1">
                          <span className="font-semibold text-slate-900 dark:text-white">{ins.title}</span>
                          <span className="font-mono text-[10px] text-indigo-600 dark:text-indigo-400 bg-indigo-50 dark:bg-indigo-950/60 px-2 py-0.5 rounded border border-indigo-200 dark:border-indigo-800">
                            {ins.type}
                          </span>
                        </div>
                        <p className="text-slate-600 dark:text-slate-300 leading-relaxed">{ins.description}</p>
                      </div>
                    ))}
                  </div>
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 10: DATA QUALITY & WATERMARK DISCLOSURE */}
                {/* -------------------------------------------------------- */}
                <div>
                  <h3 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-2">
                    <Database className="w-4 h-4 text-indigo-500" />
                    <span>Data Quality, Watermark & Reconciliation Disclosure</span>
                  </h3>
                  <PlainLanguageBox
                    guidance={selectedReportDetail.plain_language_narrative?.data_quality}
                    defaultTitle="Data Completeness & Ingestion Integrity"
                  />
                </div>

                {/* -------------------------------------------------------- */}
                {/* SECTION 11: CRYPTOGRAPHIC PROVENANCE & FOOTER */}
                {/* -------------------------------------------------------- */}
                <div className="pt-6 border-t border-surface-border flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-slate-500 dark:text-slate-400">
                  <div className="space-y-0.5">
                    <div>
                      SHA-256 PDF Digest:{' '}
                      <span className="font-mono text-slate-700 dark:text-slate-300">
                        {selectedReportDetail.pdf_sha256 || 'Rendered via ReportLab Engine'}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400">
                      NEXUS Pulse Local Owner Architecture • Strictly ₹0 • Confidential Business Record
                    </div>
                  </div>
                  <div className="text-right">
                    <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                      Report Card Status: <b>{selectedReportDetail.approval_status || 'DRAFT'}</b>
                    </span>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* ============================================================== */}
        {/* TAB 4: ARCHIVE (REPORTS & PUBLICATIONS TABLE) */}
        {/* ============================================================== */}
        {activeTab === 'archive' && (
          <div className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
              <div>
                <h2 className="text-lg font-bold text-slate-900 dark:text-white">Reports & Publications Archive</h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Search, review approval states, download PDFs, and dispatch via WhatsApp.
                </p>
              </div>
              <button
                onClick={() => setActiveTab('generate')}
                className="inline-flex items-center gap-2 px-3.5 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium rounded-lg shadow-xs"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Generate New Report</span>
              </button>
            </div>

            {loadingReports && <LoadingState message="Loading generated reports archive..." />}

            {!loadingReports && reports.length === 0 ? (
              <div className="bg-surface rounded-xl border border-surface-border p-12 text-center">
                <FileText className="w-12 h-12 text-slate-400 mx-auto mb-3" />
                <h3 className="text-base font-semibold text-slate-800 dark:text-slate-200">No Reports Generated Yet</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 max-w-sm mx-auto mt-1 mb-4">
                  Generate your first executive report or configure an automated monthly schedule to begin.
                </p>
                <button
                  onClick={() => setActiveTab('generate')}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium rounded-lg"
                >
                  Generate Initial Report
                </button>
              </div>
            ) : (
              <div className="bg-surface rounded-xl border border-surface-border shadow-xs overflow-hidden">
                <table className="min-w-full divide-y divide-surface-border text-xs">
                  <thead className="bg-surface-elevated">
                    <tr className="text-left text-slate-500 dark:text-slate-400 font-medium">
                      <th className="py-3 px-4">Report Title & Type</th>
                      <th className="py-3 px-4">Period Window</th>
                      <th className="py-3 px-4">Approval Status</th>
                      <th className="py-3 px-4">Sharing Status</th>
                      <th className="py-3 px-4">Generated At</th>
                      <th className="py-3 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-border">
                    {reports.map((rep) => (
                      <tr key={rep.id} className="hover:bg-surface-elevated transition-colors">
                        <td className="py-3.5 px-4">
                          <div className="font-semibold text-slate-900 dark:text-white">{rep.report_title}</div>
                          <div className="flex items-center gap-2 mt-1">
                            <span className="px-2 py-0.5 text-[10px] font-mono bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 rounded">
                              {rep.report_type}
                            </span>
                            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-mono">
                              ID: {rep.id.slice(0, 8)}...
                            </span>
                          </div>
                        </td>
                        <td className="py-3.5 px-4 text-slate-600 dark:text-slate-300">
                          {formatDate(rep.period_start)} – {formatDate(rep.period_end)}
                        </td>
                        <td className="py-3.5 px-4">
                          <span
                            className={`px-2 py-0.5 text-[10px] font-semibold rounded-full border ${
                              rep.approval_status === 'APPROVED'
                                ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-800'
                                : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-400 border-amber-200 dark:border-amber-800'
                            }`}
                          >
                            {rep.approval_status || 'DRAFT'}
                          </span>
                        </td>
                        <td className="py-3.5 px-4">
                          <span
                            className={`px-2 py-0.5 text-[10px] font-mono rounded-full font-semibold border ${
                              rep.sharing_status === 'CONFIRMED_SENT'
                                ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-800'
                                : rep.sharing_status === 'OPENED_FOR_SHARING'
                                ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-400 border-amber-200 dark:border-amber-800'
                                : 'bg-surface-elevated text-slate-700 dark:text-slate-300 border-surface-border'
                            }`}
                          >
                            {rep.sharing_status || 'GENERATED'}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400">
                          {formatDate(rep.created_at)}
                        </td>
                        <td className="py-3.5 px-4 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              onClick={() => handleViewReportDetail(rep.id, true)}
                              className="px-2.5 py-1 bg-surface-elevated hover:bg-surface-border text-slate-700 dark:text-slate-200 rounded font-medium text-xs transition-colors border border-surface-border flex items-center gap-1"
                              title="Preview report card"
                            >
                              <Eye className="w-3 h-3" />
                              <span>Preview</span>
                            </button>

                            {rep.approval_status !== 'APPROVED' && (
                              <button
                                onClick={() => handleApproveReport(rep.id)}
                                className="px-2.5 py-1 bg-emerald-50 dark:bg-emerald-950/50 hover:bg-emerald-100 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 rounded font-medium text-xs flex items-center gap-1 transition-colors"
                                title="Approve report card"
                              >
                                <Check className="w-3 h-3" />
                                <span>Approve</span>
                              </button>
                            )}

                            <button
                              onClick={() => handleOpenWhatsAppModal(rep.id)}
                              className="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded font-medium text-xs flex items-center gap-1 transition-colors shadow-xs"
                              title="Share through WhatsApp"
                            >
                              <MessageSquare className="w-3 h-3" />
                              <span>WhatsApp</span>
                            </button>

                            <button
                              onClick={() => handleDownloadPdf(rep.id, rep.report_title)}
                              className="px-2 py-1 bg-indigo-50 dark:bg-indigo-950/50 hover:bg-indigo-100 text-indigo-700 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 rounded font-medium text-xs flex items-center gap-1 transition-colors"
                              title="Download ReportLab PDF"
                            >
                              <Download className="w-3 h-3" />
                              <span>PDF</span>
                            </button>

                            <button
                              onClick={() => handleCopyPublicLink(rep.access_token)}
                              className="p-1 hover:bg-surface-elevated text-slate-500 dark:text-slate-400 rounded"
                              title="Copy 30-day expiring public link"
                            >
                              <Share2 className="w-4 h-4" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                {/* Reports Archive Pagination Controls */}
                <div className="p-3 border-t border-surface-border flex items-center justify-between text-xs text-slate-500 dark:text-slate-400 bg-surface-elevated">
                  <span>
                    Showing {reports.length} of {reportsTotal} reports
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      disabled={reportsPage <= 1}
                      onClick={() => setReportsPage((p) => Math.max(1, p - 1))}
                      className="px-2.5 py-1 border border-surface-border rounded bg-surface hover:bg-surface-elevated text-slate-700 dark:text-slate-200 disabled:opacity-40"
                    >
                      Previous
                    </button>
                    <span className="font-semibold text-slate-700 dark:text-slate-200">Page {reportsPage}</span>
                    <button
                      disabled={reports.length < 20 || reportsPage * 20 >= reportsTotal}
                      onClick={() => setReportsPage((p) => p + 1)}
                      className="px-2.5 py-1 border border-surface-border rounded bg-surface hover:bg-surface-elevated text-slate-700 dark:text-slate-200 disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* ============================================================== */}
        {/* TAB 5: AUTOMATION & SCHEDULES */}
        {/* ============================================================== */}
        {activeTab === 'schedules' && (
          <div className="space-y-6">
            <div className="bg-surface rounded-xl border border-surface-border shadow-xs overflow-hidden">
              <div className="p-4 border-b border-surface-border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                    Owner-Controlled Automation Schedules
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Recurring triggers compile reports into DRAFT status for owner preview and sign-off before manual dispatch.
                  </p>
                </div>
                <button
                  onClick={() => setShowScheduleModal(true)}
                  className="inline-flex items-center gap-2 px-3.5 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium rounded-lg transition-colors shadow-xs"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Create Schedule</span>
                </button>
              </div>

              {loadingSchedules && <LoadingState message="Loading scheduled report triggers..." />}

              {!loadingSchedules && schedules.length === 0 ? (
                <div className="p-8 text-center text-xs text-slate-500 dark:text-slate-400">
                  No automated schedules currently configured. Click "Create Schedule" to establish your cadence.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-surface-border text-xs">
                    <thead className="bg-surface-elevated text-slate-500 dark:text-slate-400">
                      <tr className="text-left font-medium">
                        <th className="py-3 px-4">Schedule Name</th>
                        <th className="py-3 px-4">Report Type</th>
                        <th className="py-3 px-4">Cadence / Time</th>
                        <th className="py-3 px-4">Channels</th>
                        <th className="py-3 px-4">Next Run (UTC)</th>
                        <th className="py-3 px-4 text-center">Status</th>
                        <th className="py-3 px-4 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-surface-border">
                      {schedules.map((s) => (
                        <tr key={s.id} className="hover:bg-surface-elevated transition-colors">
                          <td className="py-3 px-4 font-semibold text-slate-900 dark:text-white">
                            {s.schedule_name}
                          </td>
                          <td className="py-3 px-4 text-slate-600 dark:text-slate-300">
                            <span className="font-mono text-[10px] bg-surface-elevated border border-surface-border px-2 py-0.5 rounded">
                              {s.report_type}
                            </span>
                          </td>
                          <td className="py-3 px-4 text-slate-600 dark:text-slate-300">
                            {s.frequency} at {s.time_of_day} ({s.timezone})
                          </td>
                          <td className="py-3 px-4">
                            <div className="flex items-center gap-1.5">
                              {s.channel_types.map((ch, idx) => (
                                <span
                                  key={idx}
                                  className="px-1.5 py-0.5 text-[10px] font-mono bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 rounded"
                                >
                                  {ch}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="py-3 px-4 text-slate-500 dark:text-slate-400 font-mono text-[11px]">
                            {s.next_run_at ? formatDate(s.next_run_at) : '—'}
                          </td>
                          <td className="py-3 px-4 text-center">
                            <button
                              onClick={() => handleToggleScheduleActive(s)}
                              className={`px-2.5 py-1 text-[11px] font-semibold rounded-full border transition-colors ${
                                s.is_enabled
                                  ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-800'
                                  : 'bg-surface-elevated text-slate-500 border-surface-border'
                              }`}
                            >
                              {s.is_enabled ? 'Active' : 'Paused'}
                            </button>
                          </td>
                          <td className="py-3 px-4 text-right">
                            <button
                              onClick={() => handleDeleteSchedule(s.id)}
                              className="p-1 text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 rounded transition-colors"
                              title="Delete Schedule"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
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

        {/* ============================================================== */}
        {/* TAB 6: SHARING & DELIVERY HISTORY */}
        {/* ============================================================== */}
        {activeTab === 'sharing' && (
          <div className="space-y-6">
            <div className="bg-surface rounded-xl border border-surface-border p-6 shadow-xs">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                    Delivery & WhatsApp Sharing Audit Ledger ({deliveryLogs.length})
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Tamper-evident record of WhatsApp dispatches, approvals, carrier logs, and delivery confirmations
                  </p>
                </div>
                <button
                  onClick={fetchAutomation}
                  className="text-xs text-indigo-600 dark:text-indigo-400 hover:underline font-medium flex items-center gap-1"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Refresh Ledger</span>
                </button>
              </div>

              {loadingLogs && <LoadingState message="Loading delivery log audit records..." />}

              {!loadingLogs && deliveryLogs.length === 0 ? (
                <div className="text-center py-12 text-xs text-slate-500 dark:text-slate-400">
                  No delivery logs recorded yet. Share an approved report card through WhatsApp to initialize the ledger.
                </div>
              ) : (
                <div className="overflow-x-auto max-h-96">
                  <table className="min-w-full divide-y divide-surface-border text-xs">
                    <thead className="bg-surface-elevated text-slate-500 dark:text-slate-400 sticky top-0">
                      <tr className="text-left font-medium">
                        <th className="py-2.5 px-3">Dispatched</th>
                        <th className="py-2.5 px-3">Channel</th>
                        <th className="py-2.5 px-3">Recipient / Destination</th>
                        <th className="py-2.5 px-3 text-center">Status</th>
                        <th className="py-2.5 px-3 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-surface-border">
                      {deliveryLogs.map((log) => (
                        <tr key={log.id} className="hover:bg-surface-elevated transition-colors">
                          <td className="py-2.5 px-3 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                            {formatDate(log.created_at)}
                          </td>
                          <td className="py-2.5 px-3">
                            <span className="font-mono text-[10px] bg-surface-elevated border border-surface-border px-1.5 py-0.5 rounded text-slate-700 dark:text-slate-300">
                              {log.channel}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 font-mono text-slate-800 dark:text-slate-200">
                            {log.recipient_name ? `${log.recipient_name} (${log.recipient_destination})` : log.recipient_destination}
                          </td>
                          <td className="py-2.5 px-3 text-center">
                            <span
                              className={`px-2 py-0.5 text-[10px] font-mono rounded-full font-semibold ${
                                log.status === 'CONFIRMED_SENT' || log.status === 'SENT' || log.status === 'DELIVERED' || log.status === 'MOCKED'
                                  ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-800'
                                  : log.status === 'OPENED_FOR_SHARING'
                                  ? 'bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-400 border border-amber-200 dark:border-amber-800'
                                  : 'bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-400 border border-rose-200 dark:border-rose-800'
                              }`}
                            >
                              {log.status}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 text-right">
                            {log.status === 'FAILED' ? (
                              <button
                                onClick={() => handleRetryDelivery(log.id)}
                                className="px-2 py-0.5 bg-rose-50 hover:bg-rose-100 text-rose-700 dark:bg-rose-950 dark:text-rose-300 border border-rose-200 dark:border-rose-800 rounded font-medium text-[11px] flex items-center gap-1 ml-auto"
                              >
                                <RotateCw className="w-3 h-3" />
                                <span>Retry</span>
                              </button>
                            ) : (
                              <span className="text-[10px] text-slate-500 dark:text-slate-400">Recorded</span>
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

        {/* ============================================================== */}
        {/* TAB 7: RECIPIENTS (OPT REGISTRY & PREFERENCES) */}
        {/* ============================================================== */}
        {activeTab === 'recipients' && (
          <div className="space-y-6">
            <div className="bg-surface rounded-xl border border-surface-border p-6 shadow-xs">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400 mb-4">
                <div>
                  <h4 className="text-sm font-semibold text-slate-900 dark:text-white">
                    Recipient Registry & Consent Management ({recipients.length})
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Consent & opt-out policy enforcement for WhatsApp, Email, and multi-channel reports
                  </p>
                </div>
              </div>

              {recipients.length === 0 ? (
                <div className="text-xs text-slate-500 dark:text-slate-400 py-8 text-center">
                  No recipients registered yet. Register contacts in Notification Settings or during schedule creation.
                </div>
              ) : (
                <div className="space-y-2 max-h-96 overflow-y-auto">
                  {recipients.map((recip) => (
                    <div
                      key={recip.id}
                      className="flex items-center justify-between p-3.5 rounded-lg bg-surface-elevated border border-surface-border text-xs"
                    >
                      <div>
                        <span className="font-semibold text-slate-900 dark:text-white">{recip.recipient_name}</span>
                        <span className="text-slate-400 dark:text-slate-500 mx-2">•</span>
                        <span className="font-mono text-[11px] text-slate-600 dark:text-slate-300">{recip.destination}</span>
                        <span className="text-slate-400 dark:text-slate-500 mx-2">•</span>
                        <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 bg-surface border border-surface-border text-slate-700 dark:text-slate-300 rounded">
                          {recip.channel}
                        </span>
                        <span className="text-slate-400 dark:text-slate-500 mx-2">•</span>
                        <span className="text-[11px] text-slate-500">{recip.role}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`px-2.5 py-0.5 text-[10px] font-semibold rounded-full ${
                            recip.opt_status === 'OPTED_IN'
                              ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                              : 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300'
                          }`}
                        >
                          {recip.opt_status}
                        </span>
                        <button
                          type="button"
                          onClick={() => handleToggleRecipientOpt(recip)}
                          className="text-[11px] font-medium text-indigo-600 dark:text-indigo-400 hover:underline"
                        >
                          {recip.opt_status === 'OPTED_IN' ? 'Opt Out' : 'Opt In'}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* ============================================================== */}
        {/* TAB 8: DATA QUALITY & RECONCILIATION */}
        {/* ============================================================== */}
        {activeTab === 'data_quality' && (
          <div className="space-y-6">
            <div className="bg-surface rounded-xl border border-surface-border p-6 shadow-xs">
              <div className="flex items-center gap-3 mb-4">
                <div className="p-2 bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 rounded-lg">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                    Data Quality, Ingestion Boundary & Watermark Integrity
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Cryptographic boundaries, completeness validation, and cost coverage telemetry
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs mt-4">
                {/* 1. Watermark Status */}
                <div className="p-4 bg-surface-elevated rounded-xl border border-surface-border space-y-1">
                  <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                    Authoritative Watermark State
                  </span>
                  <span className="text-base font-bold text-slate-900 dark:text-white block">
                    {dashboard?.watermark_status || 'UNAVAILABLE'}
                  </span>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                    {dashboard?.is_actionable
                      ? 'Period close certified. All transactions immutable.'
                      : 'Diagnostic rehearsal, unverified, or unavailable boundary.'}
                  </p>
                </div>

                {/* 2. Sync Latency */}
                <div className="p-4 bg-surface-elevated rounded-xl border border-surface-border space-y-1">
                  <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                    Sync Freshness Latency
                  </span>
                  <span className="text-base font-bold text-slate-900 dark:text-white block">
                    {dashboard?.data_freshness_hours !== null && dashboard?.data_freshness_hours !== undefined
                      ? `${dashboard.data_freshness_hours.toFixed(1)} Hours`
                      : 'Unavailable'}
                  </span>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                    Time elapsed since the most recent commercial sale was recorded.
                  </p>
                </div>

                {/* 3. Cost Data Coverage */}
                <div className="p-4 bg-surface-elevated rounded-xl border border-surface-border space-y-1">
                  <span className="text-slate-500 dark:text-slate-400 block text-[11px] font-medium">
                    Product Cost Coverage
                  </span>
                  <span
                    className={`text-base font-bold block ${
                      dashboard?.kpi_payload?.financial?.gross_margin?.value === null
                        ? 'text-amber-600 dark:text-amber-400'
                        : 'text-emerald-600 dark:text-emerald-400'
                    }`}
                  >
                    {dashboard?.kpi_payload?.financial?.gross_margin?.value === null
                      ? 'Cost data missing'
                      : 'Verified complete'}
                  </span>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                    Gross margins require verified item purchase costs.
                  </p>
                </div>
              </div>

              {/* Data Minimization & Local Security Guarantee */}
              <div className="mt-6 p-4 rounded-xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800 text-xs space-y-2">
                <span className="font-semibold text-slate-900 dark:text-white block">
                  Zero-Cost Owner-Operated Security & Privacy Seal
                </span>
                <ul className="list-disc list-inside space-y-1 text-slate-600 dark:text-slate-400 text-[11px]">
                  <li>All reports compiled on local PostgreSQL/SQLite database with zero external AI or cloud API transmissions.</li>
                  <li>WhatsApp dispatch uses zero-cost direct browser link generation without third-party fees or telemetry.</li>
                  <li>No customer payment card data or unnecessary PII is ever ingested, processed, or displayed.</li>
                </ul>
              </div>
            </div>
          </div>
        )}

        {/* ============================================================== */}
        {/* TAB 9: NOTIFICATION SETTINGS HUB */}
        {/* ============================================================== */}
        {activeTab === 'channels' && (
          <div className="space-y-6">
            <NotificationChannelHub onStatusChange={fetchAutomation} />
          </div>
        )}
      </div>

      {/* ============================================================== */}
      {/* ZERO-COST WHATSAPP SHARING MODAL */}
      {/* ============================================================== */}
      {whatsAppModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 backdrop-blur-xs p-4 overflow-y-auto">
          <div className="bg-surface rounded-2xl max-w-xl w-full p-6 shadow-2xl border border-surface-border animate-scale-in">
            <div className="flex items-center justify-between pb-3 border-b border-surface-border">
              <div className="flex items-center gap-2.5">
                <div className="p-2 bg-emerald-600 text-white rounded-lg">
                  <MessageSquare className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-slate-900 dark:text-white">
                    Share Business Report via WhatsApp
                  </h3>
                  <span className="text-xs text-emerald-600 dark:text-emerald-400 font-medium">
                    Zero-Cost Direct Dispatch Workflow (₹0 Fee)
                  </span>
                </div>
              </div>
              <button
                onClick={() => setWhatsAppModalOpen(false)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {loadingWhatsAppShare ? (
              <div className="py-8">
                <LoadingState message="Formatting executive summary and WhatsApp links..." />
              </div>
            ) : (
              <div className="mt-4 space-y-4 text-xs">
                {/* 4-Step Instructions Banner */}
                <div className="p-3.5 bg-emerald-50/70 dark:bg-emerald-950/30 rounded-xl border border-emerald-200 dark:border-emerald-800 text-emerald-900 dark:text-emerald-200 space-y-1.5">
                  <span className="font-bold text-xs flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                    <span>Simple 4-Step WhatsApp Sharing Workflow:</span>
                  </span>
                  <ol className="list-decimal list-inside space-y-1 text-[11px] text-emerald-800 dark:text-emerald-300">
                    <li>Download the approved PDF report to your device.</li>
                    <li>Click <b>"Open WhatsApp Web"</b> or <b>"Open WhatsApp App"</b> below.</li>
                    <li>In WhatsApp, paste the pre-filled summary and attach the downloaded PDF.</li>
                    <li>Return here and click <b>"Confirm Sent"</b> to log delivery in your audit trail.</li>
                  </ol>
                </div>

                {/* Recipient Phone (Optional) */}
                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Recipient Phone Number (Optional)
                  </label>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      placeholder="e.g. +14155552671 or +919876543210"
                      value={whatsAppRecipientPhone}
                      onChange={(e) => setWhatsAppRecipientPhone(e.target.value)}
                      className="flex-1 border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white font-mono text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => handleOpenWhatsAppModal(whatsAppReportId, whatsAppRecipientPhone)}
                      className="px-3 py-2 bg-surface-elevated hover:bg-surface-border border border-surface-border rounded-lg text-slate-700 dark:text-slate-300 font-medium"
                    >
                      Update
                    </button>
                  </div>
                  <span className="text-[10px] text-slate-400 mt-0.5 block">
                    If left blank, WhatsApp will let you select any contact or group upon opening.
                  </span>
                </div>

                {/* Formatted Message Preview */}
                {whatsAppShareData && (
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="font-medium text-slate-700 dark:text-slate-300">
                        Pre-Formatted Executive Summary:
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard.writeText(whatsAppShareData.formatted_summary);
                          showToast('WhatsApp summary copied to clipboard!');
                        }}
                        className="text-indigo-600 dark:text-indigo-400 hover:underline flex items-center gap-1 text-[11px] font-medium"
                      >
                        <Copy className="w-3 h-3" />
                        <span>Copy Text</span>
                      </button>
                    </div>
                    <textarea
                      readOnly
                      rows={5}
                      value={whatsAppShareData.formatted_summary}
                      className="w-full border border-surface-border rounded-lg p-2.5 bg-surface-elevated text-slate-800 dark:text-slate-200 font-mono text-[11px] resize-none"
                    />
                  </div>
                )}

                {/* Dispatch Buttons */}
                <div className="grid grid-cols-2 gap-3 pt-2">
                  <button
                    type="button"
                    onClick={() => {
                      if (whatsAppShareData?.web_whatsapp_url) {
                        window.open(whatsAppShareData.web_whatsapp_url, '_blank');
                      }
                    }}
                    className="px-4 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-semibold flex items-center justify-center gap-2 shadow-xs"
                  >
                    <ExternalLink className="w-4 h-4" />
                    <span>Open in WhatsApp Web</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      if (whatsAppShareData?.whatsapp_url) {
                        window.location.href = whatsAppShareData.whatsapp_url;
                      }
                    }}
                    className="px-4 py-2.5 bg-emerald-700 hover:bg-emerald-800 text-white rounded-lg font-semibold flex items-center justify-center gap-2 shadow-xs"
                  >
                    <MessageSquare className="w-4 h-4" />
                    <span>Open WhatsApp App</span>
                  </button>
                </div>

                {/* Confirm Sent Action */}
                <div className="pt-3 border-t border-surface-border flex items-center justify-between">
                  <button
                    type="button"
                    onClick={() => setWhatsAppModalOpen(false)}
                    className="px-3.5 py-2 border border-surface-border text-slate-700 dark:text-slate-300 hover:bg-surface-elevated font-medium rounded-lg"
                  >
                    Close
                  </button>
                  <button
                    type="button"
                    disabled={confirmingSent}
                    onClick={handleConfirmWhatsAppSent}
                    className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-400 text-white font-semibold rounded-lg flex items-center gap-2 shadow-xs"
                  >
                    <Check className="w-4 h-4" />
                    <span>{confirmingSent ? 'Logging...' : 'Confirm Sent (Seal Audit Log)'}</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* MODAL: CREATE REPORT SCHEDULE */}
      {/* ============================================================== */}
      {showScheduleModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 backdrop-blur-xs p-4 overflow-y-auto">
          <div className="bg-surface rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-surface-border animate-scale-in">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-slate-900 dark:text-white">Create Report Automation Schedule</h3>
              <button onClick={() => setShowScheduleModal(false)} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateScheduleSubmit} className="space-y-4 text-xs">
              <div>
                <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Schedule Name</label>
                <input
                  type="text"
                  value={newScheduleName}
                  onChange={(e) => setNewScheduleName(e.target.value)}
                  className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Cadence / Frequency</label>
                  <select
                    value={newSchedFrequency}
                    onChange={(e) => setNewSchedFrequency(e.target.value as PulseReportFrequency)}
                    className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                  >
                    <option value="DAILY">Daily</option>
                    <option value="WEEKLY">Weekly</option>
                    <option value="MONTHLY">Monthly</option>
                  </select>
                </div>

                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Publication Format</label>
                  <select
                    value={newSchedReportType}
                    onChange={(e) => setNewSchedReportType(e.target.value as PulseReportType)}
                    className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                  >
                    <option value="DAILY_BUSINESS">Daily Business</option>
                    <option value="WEEKLY_MANAGEMENT">Weekly Management</option>
                    <option value="MONTHLY_EXECUTIVE">Executive Monthly</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Active Dispatch Channels</label>
                <div className="flex items-center gap-4">
                  {(['WHATSAPP', 'EMAIL', 'TELEGRAM'] as PulseDeliveryChannel[]).map((ch) => (
                    <label key={ch} className="inline-flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={newSchedChannels.includes(ch)}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setNewSchedChannels([...newSchedChannels, ch]);
                          } else {
                            if (newSchedChannels.length > 1) {
                              setNewSchedChannels(newSchedChannels.filter((c) => c !== ch));
                            }
                          }
                        }}
                        className="rounded border-surface-border text-indigo-600 focus:ring-indigo-500"
                      />
                      <span>{ch}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Trigger Time (HH:MM)</label>
                  <input
                    type="time"
                    value={newSchedTime}
                    onChange={(e) => setNewSchedTime(e.target.value)}
                    className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                    required
                  />
                </div>
                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Timezone</label>
                  <select
                    value={newSchedTimezone}
                    onChange={(e) => setNewSchedTimezone(e.target.value)}
                    className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                  >
                    <option value="UTC">UTC</option>
                    <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                    <option value="America/New_York">America/New_York (EST/EDT)</option>
                    <option value="America/Los_Angeles">America/Los_Angeles (PST/PDT)</option>
                    <option value="Europe/London">Europe/London (GMT/BST)</option>
                  </select>
                </div>
              </div>

              {newSchedFrequency === 'MONTHLY' && (
                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Day of Month (1-31)</label>
                  <input
                    type="number"
                    min={1}
                    max={31}
                    value={newSchedDayOfMonth}
                    onChange={(e) => setNewSchedDayOfMonth(parseInt(e.target.value) || 1)}
                    className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                  />
                </div>
              )}

              {newSchedFrequency === 'WEEKLY' && (
                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Day of Week</label>
                  <select
                    value={newSchedDayOfWeek}
                    onChange={(e) => setNewSchedDayOfWeek(parseInt(e.target.value))}
                    className="w-full border border-surface-border rounded-lg px-3 py-2 bg-surface text-slate-900 dark:text-white"
                  >
                    <option value={0}>Monday</option>
                    <option value={1}>Tuesday</option>
                    <option value={2}>Wednesday</option>
                    <option value={3}>Thursday</option>
                    <option value={4}>Friday</option>
                    <option value={5}>Saturday</option>
                    <option value={6}>Sunday</option>
                  </select>
                </div>
              )}

              {/* Initial Primary Recipient */}
              <div className="pt-2 border-t border-surface-border space-y-2">
                <span className="font-semibold text-slate-800 dark:text-slate-200 block text-xs">Primary Recipient</span>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-slate-500 dark:text-slate-400 mb-1">Name</label>
                    <input
                      type="text"
                      value={newRecipientName}
                      onChange={(e) => setNewRecipientName(e.target.value)}
                      className="w-full border border-surface-border rounded-lg px-3 py-1.5 bg-surface text-slate-900 dark:text-white"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-slate-500 dark:text-slate-400 mb-1">Channel</label>
                    <select
                      value={newRecipientChannel}
                      onChange={(e) => setNewRecipientChannel(e.target.value as PulseDeliveryChannel)}
                      className="w-full border border-surface-border rounded-lg px-3 py-1.5 bg-surface text-slate-900 dark:text-white"
                    >
                      <option value="WHATSAPP">WhatsApp</option>
                      <option value="EMAIL">Email</option>
                      <option value="TELEGRAM">Telegram</option>
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block text-slate-500 dark:text-slate-400 mb-1">Destination Address / Number</label>
                  <input
                    type="text"
                    value={newRecipientDest}
                    onChange={(e) => setNewRecipientDest(e.target.value)}
                    placeholder="+14155552671 or email@company.com"
                    className="w-full border border-surface-border rounded-lg px-3 py-1.5 bg-surface text-slate-900 dark:text-white font-mono"
                    required
                  />
                </div>
              </div>

              <div className="pt-2 flex justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setShowScheduleModal(false)}
                  className="px-4 py-2 border border-surface-border text-slate-700 dark:text-slate-300 hover:bg-surface-elevated font-medium rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingSchedule}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-300 dark:disabled:bg-slate-700 text-white font-medium rounded-lg flex items-center gap-2"
                >
                  {savingSchedule ? (
                    <span>Registering Schedule...</span>
                  ) : (
                    <>
                      <Clock className="w-4 h-4" />
                      <span>Activate Schedule</span>
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
