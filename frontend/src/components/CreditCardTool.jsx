import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import { api } from '../api';
import {
  Upload, Download, Plus, Trash2, Edit2, Search,
  CreditCard, IndianRupee, TrendingUp, TrendingDown,
  PieChart, Table, CheckCircle2, AlertCircle, X,
  Paperclip, FileDown, RefreshCw, Archive, ExternalLink, Calendar,
} from 'lucide-react';
import TablePagination from './TablePagination';

const formatCurrency = (val) => {
  if (val === null || val === undefined || isNaN(val)) return '—';
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number(val));
};

const formatDateDisplay = (val) => {
  if (!val) return '—';
  const num = Number(val);
  if (
    !isNaN(num) && num >= 20000 && num <= 80000 &&
    !String(val).includes('-') && !String(val).includes('/') && !String(val).includes('.')
  ) {
    const utcDays = Math.floor(num - 25569);
    const date = new Date(utcDays * 86400 * 1000);
    return date.toISOString().split('T')[0];
  }
  return String(val).split('T')[0];
};

const CUSTOM_PROJECT_VALUE = '__custom_project__';

const readAttachment = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve({
    name: file.name,
    type: file.type || 'application/octet-stream',
    size: file.size,
    data: String(reader.result).split(',')[1] || '',
  });
  reader.onerror = reject;
  reader.readAsDataURL(file);
});

export default function CreditCardTool({ readOnly = false }) {
  const [loading, setLoading] = useState(true);
  const [cards, setCards] = useState([]);
  const [selectedCardId, setSelectedCardId] = useState('ALL');
  const [openingBalance, setOpeningBalance] = useState(0);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [transactions, setTransactions] = useState([]);
  const [summary, setSummary] = useState(null);
  const [globalProjects, setGlobalProjects] = useState([]);
  const [activeTab, setActiveTab] = useState('transactions');

  // Period & Filters & Pagination
  const [periodMode, setPeriodMode] = useState('all'); // 'all' | 'month' | 'custom'
  const [selectedMonth, setSelectedMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [customStartDate, setCustomStartDate] = useState('');
  const [customEndDate, setCustomEndDate] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedProject, setSelectedProject] = useState('ALL');
  const [selectedLedger, setSelectedLedger] = useState('ALL');
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const workspaceCacheRef = useRef(new Map());

  // Modals & UI state
  const [isAddCardModalOpen, setIsAddCardModalOpen] = useState(false);
  const [newCardName, setNewCardName] = useState('');
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [isConfigModalOpen, setIsConfigModalOpen] = useState(false);
  const [currentEditTx, setCurrentEditTx] = useState(null);
  const [drilldownData, setDrilldownData] = useState(null);
  const [toast, setToast] = useState(null);
  const [isExporting, setIsExporting] = useState(false);
  const [isExportingZip, setIsExportingZip] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  const fileInputRef = useRef(null);
  const attachmentInputRef = useRef(null);

  const initialTxForm = {
    card_id: '',
    date: new Date().toISOString().split('T')[0],
    ledger: 'Credit Card',
    memo: '',
    receipt: 0,
    payment: 0,
    approved_by: '',
    requested_by: '',
    category: '',
    project: '',
    notes: '',
    attachment: null,
  };
  const [formState, setFormState] = useState(initialTxForm);
  const [useCustomProject, setUseCustomProject] = useState(false);
  const [configState, setConfigState] = useState({ opening_balance: 0, start_date: '', end_date: '' });

  const showToast = useCallback((message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  }, []);

  const getActivePeriodParams = useCallback(() => {
    if (periodMode === 'month' && selectedMonth) {
      return { month: selectedMonth };
    }
    if (periodMode === 'custom') {
      return {
        startDate: customStartDate || undefined,
        endDate: customEndDate || undefined,
      };
    }
    return {};
  }, [periodMode, selectedMonth, customStartDate, customEndDate]);

  const fetchWorkspace = useCallback(async (cardFilter = selectedCardId, { forceRefresh = false } = {}) => {
    const periodParams = getActivePeriodParams();
    const cacheKey = JSON.stringify({ cardFilter, ...periodParams });

    if (forceRefresh) {
      workspaceCacheRef.current.clear();
    } else if (workspaceCacheRef.current.has(cacheKey)) {
      const cached = workspaceCacheRef.current.get(cacheKey);
      setCards(cached.cards || []);
      setOpeningBalance(Number(cached.opening_balance || 0));
      setStartDate(cached.start_date || '');
      setEndDate(cached.end_date || '');
      setTransactions(cached.transactions || []);
      setSummary(cached.summary || null);
      setConfigState({
        opening_balance: Number(cached.opening_balance || 0),
        start_date: cached.start_date || '',
        end_date: cached.end_date || '',
      });
      setLoading(false);
      return;
    }

    setLoading(true);
    try {
      const [ws, projRes] = await Promise.all([
        api.getCreditCardWorkspace(
          { cardId: cardFilter, ...periodParams },
          forceRefresh ? { noCache: true } : {}
        ),
        api.getProjectCategories().catch(() => ({ projects: [] })),
      ]);
      workspaceCacheRef.current.set(cacheKey, ws);
      setCards(ws.cards || []);
      setOpeningBalance(Number(ws.opening_balance || 0));
      setStartDate(ws.start_date || '');
      setEndDate(ws.end_date || '');
      setTransactions(ws.transactions || []);
      setSummary(ws.summary || null);
      setGlobalProjects(projRes.projects || []);
      setConfigState({
        opening_balance: Number(ws.opening_balance || 0),
        start_date: ws.start_date || '',
        end_date: ws.end_date || '',
      });
    } catch (err) {
      showToast(err.message || 'Failed to load credit card data', 'error');
    } finally {
      setLoading(false);
    }
  }, [selectedCardId, getActivePeriodParams, showToast]);

  useEffect(() => {
    fetchWorkspace(selectedCardId);
  }, [selectedCardId, periodMode, selectedMonth, customStartDate, customEndDate, fetchWorkspace]);

  const uniqueProjects = useMemo(() => {
    const s = new Set(globalProjects.filter(Boolean));
    transactions.forEach((t) => {
      if (t.project) s.add(t.project);
    });
    return Array.from(s).sort();
  }, [globalProjects, transactions]);

  const uniqueLedgers = useMemo(() => {
    const s = new Set();
    transactions.forEach((t) => {
      if (t.ledger) s.add(t.ledger);
    });
    return Array.from(s).sort();
  }, [transactions]);

  const filteredTransactions = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return transactions.filter((t) => {
      if (selectedProject !== 'ALL' && (t.project || '') !== selectedProject) return false;
      if (selectedLedger !== 'ALL' && (t.ledger || '') !== selectedLedger) return false;
      if (!q) return true;
      return (
        String(t.card || '').toLowerCase().includes(q) ||
        String(t.memo || '').toLowerCase().includes(q) ||
        String(t.ledger || '').toLowerCase().includes(q) ||
        String(t.category || '').toLowerCase().includes(q) ||
        String(t.project || '').toLowerCase().includes(q) ||
        String(t.requested_by || '').toLowerCase().includes(q) ||
        String(t.approved_by || '').toLowerCase().includes(q) ||
        String(t.notes || '').toLowerCase().includes(q)
      );
    });
  }, [transactions, selectedProject, selectedLedger, searchTerm]);

  useEffect(() => {
    setCurrentPage(1);
  }, [searchTerm, selectedProject, selectedLedger, selectedCardId, periodMode, selectedMonth, customStartDate, customEndDate]);

  const paginatedTransactions = useMemo(() => {
    const start = (currentPage - 1) * pageSize;
    return filteredTransactions.slice(start, start + pageSize);
  }, [filteredTransactions, currentPage, pageSize]);

  // ── Card management
  const handleAddCard = async (e) => {
    e.preventDefault();
    if (!newCardName.trim()) {
      showToast('Please enter a credit card name.', 'error');
      return;
    }
    setIsSaving(true);
    try {
      const created = await api.createCreditCard(newCardName.trim());
      setNewCardName('');
      showToast(`Card "${created.name}" added.`);
      await fetchWorkspace(selectedCardId, { forceRefresh: true });
    } catch (err) {
      showToast(err.message || 'Failed to add credit card', 'error');
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteCard = async (card) => {
    if (!window.confirm(`Delete credit card "${card.name}"? Existing entries will remain.`)) return;
    try {
      await api.deleteCreditCard(card.id);
      if (selectedCardId === card.id) {
        workspaceCacheRef.current.clear();
        setSelectedCardId('ALL');
      } else {
        await fetchWorkspace(selectedCardId, { forceRefresh: true });
      }
      showToast(`Card "${card.name}" removed.`);
    } catch (err) {
      showToast(err.message || 'Failed to delete card', 'error');
    }
  };

  // ── Entry CRUD
  const openAddModal = () => {
    const defaultCardId = selectedCardId !== 'ALL' ? selectedCardId : (cards[0]?.id || '');
    setFormState({ ...initialTxForm, card_id: defaultCardId });
    setUseCustomProject(false);
    setIsAddModalOpen(true);
  };

  const openEditModal = (tx) => {
    setCurrentEditTx(tx);
    const proj = tx.project || '';
    const isKnownProj = !proj || uniqueProjects.includes(proj);
    setUseCustomProject(!isKnownProj);
    setFormState({
      card_id: tx.card_id || '',
      card: tx.card || '',
      date: formatDateDisplay(tx.date) || new Date().toISOString().split('T')[0],
      ledger: tx.ledger || 'Credit Card',
      memo: tx.memo || '',
      receipt: Number(tx.receipt || 0),
      payment: Number(tx.payment || 0),
      approved_by: tx.approved_by || '',
      requested_by: tx.requested_by || '',
      category: tx.category || '',
      project: proj,
      notes: tx.notes || '',
      attachment: tx.attachment || null,
    });
    setIsEditModalOpen(true);
  };

  const handleSaveEntry = async (e) => {
    e.preventDefault();
    if (!formState.card_id && cards.length > 0) {
      showToast('Please select a credit card.', 'error');
      return;
    }
    setIsSaving(true);
    try {
      if (isEditModalOpen && currentEditTx) {
        await api.updateCreditCardEntry(currentEditTx.id, formState);
        showToast('Credit card entry updated.');
        setIsEditModalOpen(false);
        setCurrentEditTx(null);
      } else {
        await api.createCreditCardEntry(formState);
        showToast('Credit card entry added.');
        setIsAddModalOpen(false);
      }
      if (formState.project && !globalProjects.includes(formState.project)) {
        api.addProjectCategory(formState.project).catch(() => {});
      }
      await fetchWorkspace(selectedCardId, { forceRefresh: true });
    } catch (err) {
      showToast(err.message || 'Failed to save entry', 'error');
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteEntry = async (tx) => {
    if (!window.confirm(`Delete entry "${tx.memo || tx.date}"?`)) return;
    try {
      await api.deleteCreditCardEntry(tx.id);
      showToast('Entry deleted.');
      await fetchWorkspace(selectedCardId, { forceRefresh: true });
    } catch (err) {
      showToast(err.message || 'Failed to delete entry', 'error');
    }
  };

  const handleSaveConfig = async (e) => {
    e.preventDefault();
    setIsSaving(true);
    try {
      await api.updateCreditCardSettings({
        opening_balance: Number(configState.opening_balance || 0),
        start_date: configState.start_date || '',
        end_date: configState.end_date || '',
      });
      setIsConfigModalOpen(false);
      showToast('Settings updated.');
      await fetchWorkspace(selectedCardId, { forceRefresh: true });
    } catch (err) {
      showToast(err.message || 'Failed to update settings', 'error');
    } finally {
      setIsSaving(false);
    }
  };

  const handleFileUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    try {
      const res = await api.uploadCreditCardExcel(file, selectedCardId !== 'ALL' ? selectedCardId : null);
      showToast(`Imported ${res.imported_count || 0} row(s) from ${file.name}.`);
      await fetchWorkspace(selectedCardId, { forceRefresh: true });
    } catch (err) {
      showToast(err.message || 'Failed to upload Excel file', 'error');
      setLoading(false);
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const buildExportTransactions = () =>
    transactions.map((t) => ({
      id: t.id,
      date: formatDateDisplay(t.date),
      ledger: t.ledger || 'Credit Card',
      memo: t.memo || '',
      receipt: Number(t.receipt || 0),
      payment: Number(t.payment || 0),
      balance: Number(t.balance || 0),
      approved: t.approved_by || '',
      approved_by: t.approved_by || '',
      requested_by: t.requested_by || '',
      category: t.category || '',
      project: t.project || '',
      card: t.card || '',
      card_id: t.card_id || '',
      notes: t.notes || '',
    }));

  const handleDownloadExcel = async () => {
    setIsExporting(true);
    try {
      const response = await api.exportCreditCardExcel({
        opening_balance: openingBalance,
        start_date: startDate || 'All',
        end_date: endDate || 'Current',
        transactions: buildExportTransactions(),
      });
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      const cardLabel = selectedCardId === 'ALL'
        ? 'All_Cards'
        : (cards.find((c) => c.id === selectedCardId)?.name || 'Card').replace(/\s+/g, '_');
      a.download = `Credit_Card_${cardLabel}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showToast('Excel exported.');
    } catch (err) {
      showToast(err.message || 'Export failed', 'error');
    } finally {
      setIsExporting(false);
    }
  };

  const handleDownloadZip = async () => {
    setIsExportingZip(true);
    try {
      const cardLabel = selectedCardId === 'ALL'
        ? 'Credit_Card_All'
        : `Credit_Card_${(cards.find((c) => c.id === selectedCardId)?.name || 'Card').replace(/\s+/g, '_')}`;
      const response = await api.exportCreditCardZip({
        name: cardLabel,
        opening_balance: openingBalance,
        start_date: startDate || 'All',
        end_date: endDate || 'Current',
        transactions: buildExportTransactions(),
      });
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${cardLabel}_Bundle.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showToast('ZIP bundle exported.');
    } catch (err) {
      showToast(err.message || 'ZIP export failed', 'error');
    } finally {
      setIsExportingZip(false);
    }
  };

  const handleOpenDrilldown = (project, type) => {
    const rows = transactions.filter((t) => {
      if ((t.project || '') !== project) return false;
      return type === 'receipt' ? Number(t.receipt) > 0 : Number(t.payment) > 0;
    });
    setDrilldownData({ project, type, rows });
  };

  const handleExportDrilldown = async () => {
    if (!drilldownData) return;
    try {
      const response = await api.exportCreditCardDrilldown({
        project: drilldownData.project,
        type: drilldownData.type,
        transactions: buildExportTransactions(),
      });
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `CreditCard_${drilldownData.project}_${drilldownData.type}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      showToast(err.message || 'Drilldown export failed', 'error');
    }
  };

  const selectedCardName = selectedCardId === 'ALL'
    ? 'All Credit Cards'
    : (cards.find((c) => c.id === selectedCardId)?.name || 'Selected Card');

  const kpis = {
    opening_balance: summary?.opening_balance ?? openingBalance,
    total_receipts: summary?.total_receipts ?? 0,
    total_payments: summary?.total_payments ?? 0,
    closing_balance: summary?.closing_balance ?? openingBalance,
    inflow_heads: (summary?.additions || []).length,
    project_count: (summary?.withdrawals || []).length,
  };

  return (
    <div className="min-h-[600px] text-slate-100 p-3 sm:p-5 space-y-5 relative">
      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 flex items-center gap-2 px-4 py-3 rounded-lg shadow-xl border text-sm font-medium ${
            toast.type === 'error'
              ? 'bg-rose-950/95 border-rose-700 text-rose-100'
              : 'bg-emerald-950/95 border-emerald-700 text-emerald-100'
          }`}
        >
          {toast.type === 'error' ? <AlertCircle className="w-4 h-4 text-rose-400" /> : <CheckCircle2 className="w-4 h-4 text-emerald-400" />}
          <span>{toast.message}</span>
        </div>
      )}

      {/* Header Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-950/70 border border-slate-800 rounded-xl p-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
            <CreditCard className="w-5 h-5 text-emerald-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold text-white">Credit Card Ledger</h2>
              <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                {selectedCardName}
              </span>
              {readOnly && (
                <span className="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded bg-sky-950 text-sky-300 border border-sky-800">
                  View Only
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              {cards.length} card{cards.length === 1 ? '' : 's'} configured · {transactions.length} entr{transactions.length === 1 ? 'y' : 'ies'}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!readOnly && (
            <>
              <button
                type="button"
                onClick={() => setIsAddCardModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100 transition-colors"
              >
                <CreditCard className="w-3.5 h-3.5 text-emerald-400" />
                Add Credit Card
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".xlsx,.xls,.xlsm"
                className="hidden"
                onChange={handleFileUpload}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100 transition-colors"
              >
                <Upload className="w-3.5 h-3.5 text-sky-400" />
                Upload Sheet
              </button>
            </>
          )}

          <button
            type="button"
            onClick={handleDownloadExcel}
            disabled={isExporting}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100 transition-colors disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5 text-emerald-400" />
            {isExporting ? 'Exporting…' : 'Download Excel'}
          </button>

          <button
            type="button"
            onClick={handleDownloadZip}
            disabled={isExportingZip}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100 transition-colors disabled:opacity-50"
          >
            <Archive className="w-3.5 h-3.5 text-amber-400" />
            {isExportingZip ? 'Zipping…' : 'Download ZIP Bundle'}
          </button>

          <button
            type="button"
            onClick={() => fetchWorkspace(selectedCardId, { forceRefresh: true })}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-300 transition-colors"
            title="Refresh"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Period Selector Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-950/60 border border-slate-800 rounded-xl px-4 py-3 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-slate-400 font-semibold uppercase tracking-wider text-[11px]">
            <Calendar className="w-3.5 h-3.5 text-emerald-400" />
            Period:
          </span>
          <div className="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5">
            {[
              { id: 'all', label: 'All Dates' },
              { id: 'month', label: 'By Month' },
              { id: 'custom', label: 'Custom Range' },
            ].map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setPeriodMode(opt.id)}
                className={`px-3 py-1 rounded-md text-xs font-semibold transition-colors ${
                  periodMode === opt.id
                    ? 'bg-emerald-600 text-white'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {periodMode === 'month' && (
            <input
              type="month"
              value={selectedMonth}
              onChange={(e) => setSelectedMonth(e.target.value)}
              className="px-3 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
            />
          )}

          {periodMode === 'custom' && (
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="date"
                value={customStartDate}
                onChange={(e) => setCustomStartDate(e.target.value)}
                className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
                aria-label="Period Start Date"
              />
              <span className="text-slate-500">to</span>
              <input
                type="date"
                value={customEndDate}
                onChange={(e) => setCustomEndDate(e.target.value)}
                className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
                aria-label="Period End Date"
              />
            </div>
          )}
        </div>

        <div className="text-[11px] text-slate-400">
          Active Window:{' '}
          <span className="text-slate-200 font-semibold">
            {periodMode === 'all'
              ? (startDate || endDate ? `${startDate || 'Beginning'} → ${endDate || 'Present'}` : 'All Recorded Dates')
              : periodMode === 'month'
                ? `${startDate} → ${endDate}`
                : `${customStartDate || 'Beginning'} → ${customEndDate || 'Present'}`}
          </span>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 uppercase tracking-wider font-semibold">
            <span>Opening Balance</span>
            {!readOnly && (
              <button
                type="button"
                onClick={() => setIsConfigModalOpen(true)}
                className="text-emerald-400 hover:text-emerald-300 text-[11px] normal-case font-semibold"
              >
                Configure
              </button>
            )}
          </div>
          <div className="text-2xl font-bold text-white mt-2">{formatCurrency(kpis.opening_balance)}</div>
          <div className="text-[11px] text-slate-500 mt-1">
            {startDate || 'Start'} → {endDate || 'Present'}
          </div>
        </div>

        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 uppercase tracking-wider font-semibold">
            <span>Total Receipts / Credits</span>
            <TrendingUp className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold text-emerald-400 mt-2">{formatCurrency(kpis.total_receipts)}</div>
          <div className="text-[11px] text-slate-500 mt-1">{kpis.inflow_heads || 0} inflow heads</div>
        </div>

        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 uppercase tracking-wider font-semibold">
            <span>Total Payments / Spend</span>
            <TrendingDown className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-2xl font-bold text-amber-400 mt-2">{formatCurrency(kpis.total_payments)}</div>
          <div className="text-[11px] text-slate-500 mt-1">{kpis.project_count || 0} projects</div>
        </div>

        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 uppercase tracking-wider font-semibold">
            <span>Closing Balance</span>
            <IndianRupee className="w-4 h-4 text-sky-400" />
          </div>
          <div className={`text-2xl font-bold mt-2 ${Number(kpis.closing_balance) < 0 ? 'text-rose-400' : 'text-white'}`}>
            {formatCurrency(kpis.closing_balance)}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">Filtered by {selectedCardName}</div>
        </div>
      </div>

      {/* Tabs + Add Entry */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveTab('transactions')}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === 'transactions'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                : 'bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200'
            }`}
          >
            <Table className="w-3.5 h-3.5" />
            Credit Card Sheet ({filteredTransactions.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('summary')}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === 'summary'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                : 'bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200'
            }`}
          >
            <FileDown className="w-3.5 h-3.5" />
            Card Summary
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('analytics')}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === 'analytics'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                : 'bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200'
            }`}
          >
            <PieChart className="w-3.5 h-3.5" />
            Visual Analytics
          </button>
        </div>

        {!readOnly && (
          <button
            type="button"
            onClick={openAddModal}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold shadow-lg shadow-emerald-950/50 transition-colors"
          >
            <Plus className="w-4 h-4" />
            Add Entry
          </button>
        )}
      </div>

      {/* TAB 1: Transactions */}
      {activeTab === 'transactions' && (
        <div className="space-y-4">
          {/* Filters Bar */}
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <div className="md:col-span-4 relative">
              <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search card, memo, project, requester…"
                className="w-full pl-9 pr-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500"
              />
            </div>

            <div className="md:col-span-3">
              <select
                value={selectedCardId}
                onChange={(e) => setSelectedCardId(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-emerald-700/60 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
                aria-label="Filter by Credit Card"
              >
                <option value="ALL">All Cards ({cards.length})</option>
                {cards.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </div>

            <div className="md:col-span-3">
              <select
                value={selectedProject}
                onChange={(e) => setSelectedProject(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
              >
                <option value="ALL">All Projects ({uniqueProjects.length})</option>
                {uniqueProjects.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </div>

            <div className="md:col-span-2">
              <select
                value={selectedLedger}
                onChange={(e) => setSelectedLedger(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
              >
                <option value="ALL">All Ledgers ({uniqueLedgers.length})</option>
                {uniqueLedgers.map((l) => (
                  <option key={l} value={l}>{l}</option>
                ))}
              </select>
            </div>
          </div>

          {/* Table */}
          <div className="border border-slate-800 rounded-xl overflow-hidden bg-slate-950/60">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-slate-900/90 text-slate-400 uppercase tracking-wider text-[10px] border-b border-slate-800">
                    <th className="py-3 px-3">Date</th>
                    <th className="py-3 px-3">Card</th>
                    <th className="py-3 px-3">Ledger</th>
                    <th className="py-3 px-3 min-w-[180px]">Memo / Description</th>
                    <th className="py-3 px-3 text-right">Receipt</th>
                    <th className="py-3 px-3 text-right">Payment</th>
                    <th className="py-3 px-3 text-right">Balance</th>
                    <th className="py-3 px-3">Approved By</th>
                    <th className="py-3 px-3">Requested By</th>
                    <th className="py-3 px-3">Category</th>
                    <th className="py-3 px-3">Project</th>
                    <th className="py-3 px-3">Notes</th>
                    <th className="py-3 px-3 text-center">File</th>
                    {!readOnly && <th className="py-3 px-3 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {loading ? (
                    <tr>
                      <td colSpan={readOnly ? 13 : 14} className="py-12 text-center text-slate-400">
                        Loading credit card entries…
                      </td>
                    </tr>
                  ) : paginatedTransactions.length === 0 ? (
                    <tr>
                      <td colSpan={readOnly ? 13 : 14} className="py-12 text-center text-slate-500">
                        No credit card entries match your current filter.
                      </td>
                    </tr>
                  ) : (
                    paginatedTransactions.map((tx) => (
                      <tr key={tx.id} className="hover:bg-slate-900/50 transition-colors">
                        <td className="py-2.5 px-3 whitespace-nowrap text-slate-300 font-mono text-[11px]">
                          {formatDateDisplay(tx.date)}
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap">
                          {tx.card ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-950/70 text-emerald-300 border border-emerald-800/60 text-[11px] font-medium">
                              <CreditCard className="w-3 h-3" />
                              {tx.card}
                            </span>
                          ) : (
                            <span className="text-slate-500">—</span>
                          )}
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap text-slate-300">{tx.ledger || '—'}</td>
                        <td className="py-2.5 px-3 text-slate-100 font-medium">{tx.memo || '—'}</td>
                        <td className="py-2.5 px-3 text-right whitespace-nowrap font-mono text-emerald-400">
                          {Number(tx.receipt) > 0 ? formatCurrency(tx.receipt) : '—'}
                        </td>
                        <td className="py-2.5 px-3 text-right whitespace-nowrap font-mono text-amber-400">
                          {Number(tx.payment) > 0 ? formatCurrency(tx.payment) : '—'}
                        </td>
                        <td className={`py-2.5 px-3 text-right whitespace-nowrap font-mono font-semibold ${Number(tx.balance) < 0 ? 'text-rose-400' : 'text-slate-200'}`}>
                          {formatCurrency(tx.balance)}
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap text-slate-300">{tx.approved_by || '—'}</td>
                        <td className="py-2.5 px-3 whitespace-nowrap text-slate-300">{tx.requested_by || '—'}</td>
                        <td className="py-2.5 px-3 whitespace-nowrap text-slate-300">{tx.category || '—'}</td>
                        <td className="py-2.5 px-3 whitespace-nowrap text-slate-300">{tx.project || '—'}</td>
                        <td className="py-2.5 px-3 text-slate-400 max-w-[160px] truncate" title={tx.notes || ''}>
                          {tx.notes || '—'}
                        </td>
                        <td className="py-2.5 px-3 text-center">
                          {tx.attachment ? (
                            <button
                              type="button"
                              onClick={() => {
                                const byteChars = atob(tx.attachment.data || '');
                                const bytes = new Uint8Array(byteChars.length);
                                for (let i = 0; i < byteChars.length; i++) bytes[i] = byteChars.charCodeAt(i);
                                const blob = new Blob([bytes], { type: tx.attachment.type || 'application/octet-stream' });
                                const url = URL.createObjectURL(blob);
                                window.open(url, '_blank', 'noopener,noreferrer');
                              }}
                              className="inline-flex items-center gap-1 text-sky-400 hover:text-sky-300 text-[11px]"
                              title={tx.attachment.name}
                            >
                              <Paperclip className="w-3.5 h-3.5" />
                            </button>
                          ) : (
                            <span className="text-slate-600">—</span>
                          )}
                        </td>
                        {!readOnly && (
                          <td className="py-2.5 px-3 text-right whitespace-nowrap">
                            <div className="inline-flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() => openEditModal(tx)}
                                className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white transition-colors"
                                title="Edit Entry"
                              >
                                <Edit2 className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteEntry(tx)}
                                className="p-1.5 rounded bg-slate-800 hover:bg-rose-900/70 text-slate-300 hover:text-rose-200 transition-colors"
                                title="Delete Entry"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            {filteredTransactions.length > 0 && (
              <div className="border-t border-slate-800 px-3 py-2 bg-slate-900/50">
                <TablePagination
                  totalItems={filteredTransactions.length}
                  currentPage={currentPage}
                  pageSize={pageSize}
                  onPageChange={setCurrentPage}
                  onPageSizeChange={setPageSize}
                />
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: Summary */}
      {activeTab === 'summary' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-bold text-white">Receipts by Project</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-slate-400 border-b border-slate-800">
                    <th className="py-2 text-left">Project</th>
                    <th className="py-2 text-right">Amount</th>
                    <th className="py-2 text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {(summary?.additions || []).map((row) => (
                    <tr key={row.project}>
                      <td className="py-2 text-slate-200">{row.project || 'Unassigned'}</td>
                      <td className="py-2 text-right font-mono text-emerald-400">{formatCurrency(row.amount)}</td>
                      <td className="py-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleOpenDrilldown(row.project, 'receipt')}
                          className="text-sky-400 hover:text-sky-300 inline-flex items-center gap-1"
                        >
                          View <ExternalLink className="w-3 h-3" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {(!summary?.additions || summary.additions.length === 0) && (
                    <tr><td colSpan={3} className="py-6 text-center text-slate-500">No receipts recorded.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-bold text-white">Payments by Project</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-slate-400 border-b border-slate-800">
                    <th className="py-2 text-left">Project</th>
                    <th className="py-2 text-right">Amount</th>
                    <th className="py-2 text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {(summary?.withdrawals || []).map((row) => (
                    <tr key={row.project}>
                      <td className="py-2 text-slate-200">{row.project || 'Unassigned'}</td>
                      <td className="py-2 text-right font-mono text-amber-400">{formatCurrency(row.amount)}</td>
                      <td className="py-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleOpenDrilldown(row.project, 'payment')}
                          className="text-sky-400 hover:text-sky-300 inline-flex items-center gap-1"
                        >
                          View <ExternalLink className="w-3 h-3" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {(!summary?.withdrawals || summary.withdrawals.length === 0) && (
                    <tr><td colSpan={3} className="py-6 text-center text-slate-500">No payments recorded.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: Analytics */}
      {activeTab === 'analytics' && (
        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-5 space-y-4">
          <h3 className="text-sm font-bold text-white">Spend Breakdown by Credit Card</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {cards.map((card) => {
              const cardRows = transactions.filter((t) => t.card_id === card.id);
              const totalSpend = cardRows.reduce((acc, r) => acc + Number(r.payment || 0), 0);
              const totalCredit = cardRows.reduce((acc, r) => acc + Number(r.receipt || 0), 0);
              return (
                <div key={card.id} className="p-4 rounded-lg bg-slate-900 border border-slate-800 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-sm text-white">{card.name}</span>
                    <span className="text-[11px] text-slate-400">{cardRows.length} entries</span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-400">Payments:</span>
                    <span className="font-mono text-amber-400">{formatCurrency(totalSpend)}</span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-400">Receipts:</span>
                    <span className="font-mono text-emerald-400">{formatCurrency(totalCredit)}</span>
                  </div>
                </div>
              );
            })}
            {cards.length === 0 && (
              <p className="text-xs text-slate-500 col-span-full">Add a credit card to see per-card analytics.</p>
            )}
          </div>
        </div>
      )}

      {/* Add Credit Card Modal */}
      {isAddCardModalOpen && !readOnly && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-xl w-full max-w-md p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <CreditCard className="w-4 h-4 text-emerald-400" />
                Manage Credit Cards
              </h3>
              <button
                type="button"
                onClick={() => setIsAddCardModalOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleAddCard} className="flex gap-2">
              <input
                type="text"
                value={newCardName}
                onChange={(e) => setNewCardName(e.target.value)}
                placeholder="Enter credit card name (e.g. HDFC Corporate)"
                className="flex-1 px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-xs text-white focus:outline-none focus:border-emerald-500"
                autoFocus
              />
              <button
                type="submit"
                disabled={isSaving}
                className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold disabled:opacity-50"
              >
                Add
              </button>
            </form>

            <div className="space-y-2 max-h-56 overflow-y-auto">
              <p className="text-[11px] text-slate-400 uppercase tracking-wider font-semibold">
                Available Cards ({cards.length})
              </p>
              {cards.length === 0 ? (
                <p className="text-xs text-slate-500 py-2">No credit cards added yet.</p>
              ) : (
                cards.map((card) => (
                  <div
                    key={card.id}
                    className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs"
                  >
                    <span className="text-slate-100 font-medium">{card.name}</span>
                    <button
                      type="button"
                      onClick={() => handleDeleteCard(card)}
                      className="text-slate-400 hover:text-rose-400 p-1"
                      title="Delete Card"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Add / Edit Entry Modal */}
      {(isAddModalOpen || isEditModalOpen) && !readOnly && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-slate-900 border border-slate-700 rounded-xl w-full max-w-2xl p-5 space-y-4 shadow-2xl my-8">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">
                {isEditModalOpen ? 'Edit Credit Card Entry' : 'Add Credit Card Entry'}
              </h3>
              <button
                type="button"
                onClick={() => {
                  setIsAddModalOpen(false);
                  setIsEditModalOpen(false);
                  setCurrentEditTx(null);
                }}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleSaveEntry} className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Credit Card *</label>
                <select
                  value={formState.card_id}
                  onChange={(e) => setFormState((s) => ({ ...s, card_id: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                  required={cards.length > 0}
                >
                  <option value="">{cards.length === 0 ? 'No cards configured — add a card first' : 'Select card…'}</option>
                  {cards.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Date *</label>
                <input
                  type="date"
                  value={formState.date}
                  onChange={(e) => setFormState((s) => ({ ...s, date: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                  required
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Ledger</label>
                <input
                  type="text"
                  value={formState.ledger}
                  onChange={(e) => setFormState((s) => ({ ...s, ledger: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Memo / Description *</label>
                <input
                  type="text"
                  value={formState.memo}
                  onChange={(e) => setFormState((s) => ({ ...s, memo: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                  required
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Receipt (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={formState.receipt}
                  onChange={(e) => setFormState((s) => ({ ...s, receipt: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Payment (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={formState.payment}
                  onChange={(e) => setFormState((s) => ({ ...s, payment: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Approved By</label>
                <input
                  type="text"
                  value={formState.approved_by}
                  onChange={(e) => setFormState((s) => ({ ...s, approved_by: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Requested By</label>
                <input
                  type="text"
                  value={formState.requested_by}
                  onChange={(e) => setFormState((s) => ({ ...s, requested_by: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Category</label>
                <input
                  type="text"
                  value={formState.category}
                  onChange={(e) => setFormState((s) => ({ ...s, category: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Project</label>
                {!useCustomProject ? (
                  <select
                    value={formState.project}
                    onChange={(e) => {
                      if (e.target.value === CUSTOM_PROJECT_VALUE) {
                        setUseCustomProject(true);
                        setFormState((s) => ({ ...s, project: '' }));
                      } else {
                        setFormState((s) => ({ ...s, project: e.target.value }));
                      }
                    }}
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                  >
                    <option value="">Select project…</option>
                    {uniqueProjects.map((p) => (
                      <option key={p} value={p}>{p}</option>
                    ))}
                    <option value={CUSTOM_PROJECT_VALUE}>+ Custom project…</option>
                  </select>
                ) : (
                  <div className="flex gap-1">
                    <input
                      type="text"
                      value={formState.project}
                      onChange={(e) => setFormState((s) => ({ ...s, project: e.target.value }))}
                      placeholder="Enter project name"
                      className="flex-1 px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                    />
                    <button
                      type="button"
                      onClick={() => setUseCustomProject(false)}
                      className="px-2 py-1 rounded bg-slate-800 text-slate-300"
                    >
                      List
                    </button>
                  </div>
                )}
              </div>

              <div className="sm:col-span-2">
                <label className="block text-slate-400 mb-1">Notes</label>
                <input
                  type="text"
                  value={formState.notes}
                  onChange={(e) => setFormState((s) => ({ ...s, notes: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white focus:outline-none focus:border-emerald-500"
                />
              </div>

              <div className="sm:col-span-2">
                <label className="block text-slate-400 mb-1">Attachment (Optional)</label>
                <input
                  ref={attachmentInputRef}
                  type="file"
                  className="hidden"
                  onChange={async (e) => {
                    const f = e.target.files?.[0];
                    if (!f) return;
                    const att = await readAttachment(f);
                    setFormState((s) => ({ ...s, attachment: att }));
                  }}
                />
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => attachmentInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition-colors cursor-pointer"
                  >
                    <Paperclip className="w-3.5 h-3.5 text-emerald-400" />
                    {formState.attachment ? 'Replace File' : 'Attach File'}
                  </button>
                  {formState.attachment && (
                    <div className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-xs text-slate-200 max-w-full">
                      <Paperclip className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                      <span className="truncate max-w-[200px]" title={formState.attachment.name}>
                        {formState.attachment.name}
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setFormState((s) => ({ ...s, attachment: null }));
                          if (attachmentInputRef.current) attachmentInputRef.current.value = '';
                        }}
                        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-rose-950/70 hover:bg-rose-900 border border-rose-800/70 text-[11px] font-medium text-rose-300 hover:text-rose-100 transition-colors cursor-pointer shrink-0"
                        title="Remove attachment"
                      >
                        Remove
                      </button>
                    </div>
                  )}
                </div>
              </div>

              <div className="sm:col-span-2 flex justify-end gap-2 pt-2 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => {
                    setIsAddModalOpen(false);
                    setIsEditModalOpen(false);
                    setCurrentEditTx(null);
                  }}
                  className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSaving}
                  className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-bold disabled:opacity-50"
                >
                  {isSaving ? 'Saving…' : (isEditModalOpen ? 'Save Changes' : 'Add Entry')}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Configure Opening Balance Modal */}
      {isConfigModalOpen && !readOnly && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-xl w-full max-w-md p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">Configure Opening Balance & Dates</h3>
              <button type="button" onClick={() => setIsConfigModalOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleSaveConfig} className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Opening Balance (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  value={configState.opening_balance}
                  onChange={(e) => setConfigState((s) => ({ ...s, opening_balance: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-400 mb-1">Start Date</label>
                  <input
                    type="text"
                    value={configState.start_date}
                    onChange={(e) => setConfigState((s) => ({ ...s, start_date: e.target.value }))}
                    placeholder="YYYY-MM-DD"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">End Date</label>
                  <input
                    type="text"
                    value={configState.end_date}
                    onChange={(e) => setConfigState((s) => ({ ...s, end_date: e.target.value }))}
                    placeholder="YYYY-MM-DD"
                    className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-lg text-white"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsConfigModalOpen(false)} className="px-4 py-2 rounded-lg bg-slate-800 text-slate-200">
                  Cancel
                </button>
                <button type="submit" disabled={isSaving} className="px-4 py-2 rounded-lg bg-emerald-600 text-white font-bold">
                  Save
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Drilldown Modal */}
      {drilldownData && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-xl w-full max-w-3xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">
                {drilldownData.project || 'Unassigned'} — {drilldownData.type === 'receipt' ? 'Receipts' : 'Payments'}
              </h3>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleExportDrilldown}
                  className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold"
                >
                  Export Excel
                </button>
                <button type="button" onClick={() => setDrilldownData(null)} className="text-slate-400 hover:text-white">
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div className="max-h-80 overflow-y-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-slate-400 border-b border-slate-800">
                    <th className="py-2 text-left">Date</th>
                    <th className="py-2 text-left">Card</th>
                    <th className="py-2 text-left">Memo</th>
                    <th className="py-2 text-right">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {drilldownData.rows.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2 text-slate-300">{formatDateDisplay(r.date)}</td>
                      <td className="py-2 text-emerald-300">{r.card || '—'}</td>
                      <td className="py-2 text-slate-100">{r.memo || '—'}</td>
                      <td className="py-2 text-right font-mono text-white">
                        {formatCurrency(drilldownData.type === 'receipt' ? r.receipt : r.payment)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
