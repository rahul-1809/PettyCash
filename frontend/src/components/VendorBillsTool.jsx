import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import { api } from '../api';
import {
  FileText, Plus, Trash2, Edit2, Search, Download,
  Calendar, IndianRupee, CheckCircle2, AlertCircle,
  RefreshCw, Paperclip, Wallet, Archive,
} from 'lucide-react';
import Modal from './Modal';
import TablePagination from './TablePagination';

const DEFAULT_MODES = [
  'Cash',
  'UPI',
  'Credit Card',
  'Debit Card',
  'Bank Transfer',
  'Cheque',
  'Other',
];

const CUSTOM_MODE_VALUE = '__custom_mode__';

const formatCurrency = (val) => {
  if (val === null || val === undefined || isNaN(val)) return '—';
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number(val));
};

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

export default function VendorBillsTool({ readOnly = false }) {
  const [loading, setLoading] = useState(true);
  const [bills, setBills] = useState([]);
  const [availableModes, setAvailableModes] = useState(DEFAULT_MODES);
  const [summary, setSummary] = useState({ total_bills: 0, total_amount: 0, by_mode: [] });

  // Filters & Pagination
  const [periodMode, setPeriodMode] = useState('all'); // 'all' | 'month' | 'custom'
  const [selectedMonth, setSelectedMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [customStartDate, setCustomStartDate] = useState('');
  const [customEndDate, setCustomEndDate] = useState('');
  const [selectedMode, setSelectedMode] = useState('ALL');
  const [searchTerm, setSearchTerm] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const cacheRef = useRef(new Map());

  // Modal state
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingBill, setEditingBill] = useState(null);
  const [useCustomMode, setUseCustomMode] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [isExportingZip, setIsExportingZip] = useState(false);
  const [toast, setToast] = useState(null);
  const attachmentInputRef = useRef(null);

  const initialForm = {
    date: new Date().toISOString().split('T')[0],
    payment_mode: 'UPI',
    amount: '',
    vendor_name: '',
    description: '',
    attachment: null,
  };
  const [formState, setFormState] = useState(initialForm);

  const showToast = useCallback((message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  }, []);

  const getQueryParams = useCallback(() => {
    const params = {};
    if (periodMode === 'month' && selectedMonth) {
      params.month = selectedMonth;
    } else if (periodMode === 'custom') {
      if (customStartDate) params.startDate = customStartDate;
      if (customEndDate) params.endDate = customEndDate;
    }
    if (selectedMode && selectedMode !== 'ALL') {
      params.paymentMode = selectedMode;
    }
    return params;
  }, [periodMode, selectedMonth, customStartDate, customEndDate, selectedMode]);

  const fetchBills = useCallback(async ({ forceRefresh = false } = {}) => {
    const query = getQueryParams();
    const cacheKey = JSON.stringify(query);

    if (forceRefresh) {
      cacheRef.current.clear();
    } else if (cacheRef.current.has(cacheKey)) {
      const cached = cacheRef.current.get(cacheKey);
      setBills(cached.bills || []);
      setAvailableModes(cached.available_modes || DEFAULT_MODES);
      setSummary(cached.summary || { total_bills: 0, total_amount: 0, by_mode: [] });
      setLoading(false);
      return;
    }

    setLoading(true);
    try {
      const res = await api.listVendorBills(query, forceRefresh ? { noCache: true } : {});
      cacheRef.current.set(cacheKey, res);
      setBills(res.bills || []);
      setAvailableModes(res.available_modes || DEFAULT_MODES);
      setSummary(res.summary || { total_bills: 0, total_amount: 0, by_mode: [] });
    } catch (err) {
      showToast(err.message || 'Failed to load vendor bills', 'error');
    } finally {
      setLoading(false);
    }
  }, [getQueryParams, showToast]);

  useEffect(() => {
    fetchBills();
  }, [periodMode, selectedMonth, customStartDate, customEndDate, selectedMode, fetchBills]);

  const filteredBills = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return bills;
    return bills.filter((b) =>
      String(b.vendor_name || '').toLowerCase().includes(q) ||
      String(b.description || '').toLowerCase().includes(q) ||
      String(b.payment_mode || '').toLowerCase().includes(q) ||
      String(b.date || '').toLowerCase().includes(q)
    );
  }, [bills, searchTerm]);

  const filteredTotalAmount = useMemo(
    () => filteredBills.reduce((acc, b) => acc + Number(b.amount || 0), 0),
    [filteredBills]
  );

  useEffect(() => {
    setCurrentPage(1);
  }, [searchTerm, selectedMode, periodMode, selectedMonth, customStartDate, customEndDate]);

  const paginatedBills = useMemo(() => {
    const start = (currentPage - 1) * pageSize;
    return filteredBills.slice(start, start + pageSize);
  }, [filteredBills, currentPage, pageSize]);

  const openAddModal = () => {
    setEditingBill(null);
    setUseCustomMode(false);
    setFormState({
      ...initialForm,
      payment_mode: selectedMode !== 'ALL' ? selectedMode : 'UPI',
    });
    setIsModalOpen(true);
  };

  const openEditModal = (bill) => {
    setEditingBill(bill);
    const modeKnown = availableModes.some(
      (m) => m.toLowerCase() === String(bill.payment_mode || '').toLowerCase()
    );
    setUseCustomMode(!modeKnown && Boolean(bill.payment_mode));
    setFormState({
      date: bill.date || new Date().toISOString().split('T')[0],
      payment_mode: bill.payment_mode || 'UPI',
      amount: String(bill.amount ?? ''),
      vendor_name: bill.vendor_name || '',
      description: bill.description || '',
      attachment: bill.attachment || null,
    });
    setIsModalOpen(true);
  };

  const closeModal = () => {
    setIsModalOpen(false);
    setEditingBill(null);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    const amt = parseFloat(formState.amount);
    if (!formState.date) {
      showToast('Date is required.', 'error');
      return;
    }
    if (!formState.payment_mode.trim()) {
      showToast('Mode of transaction is required.', 'error');
      return;
    }
    if (isNaN(amt) || amt <= 0) {
      showToast('Amount must be greater than zero.', 'error');
      return;
    }

    const payload = {
      date: formState.date,
      payment_mode: formState.payment_mode.trim(),
      amount: amt,
      vendor_name: formState.vendor_name.trim(),
      description: formState.description.trim(),
      attachment: formState.attachment,
    };

    setIsSaving(true);
    try {
      if (editingBill) {
        await api.updateVendorBill(editingBill.id, payload);
        showToast('Vendor bill updated.');
      } else {
        await api.createVendorBill(payload);
        showToast('Vendor bill added.');
      }
      closeModal();
      await fetchBills({ forceRefresh: true });
    } catch (err) {
      showToast(err.message || 'Failed to save vendor bill', 'error');
    } finally {
      setIsSaving(false);
    }
  };

  const handleDelete = async (bill) => {
    const label = bill.vendor_name || bill.description || `${bill.date} (${formatCurrency(bill.amount)})`;
    if (!window.confirm(`Delete vendor bill "${label}"?`)) return;
    try {
      await api.deleteVendorBill(bill.id);
      showToast('Vendor bill deleted.');
      await fetchBills({ forceRefresh: true });
    } catch (err) {
      showToast(err.message || 'Failed to delete vendor bill', 'error');
    }
  };

  const handleExportExcel = async () => {
    setIsExporting(true);
    try {
      const q = getQueryParams();
      const response = await api.exportVendorBillsExcel({
        bills: filteredBills,
        start_date: q.month ? `${q.month}-01` : (q.startDate || ''),
        end_date: q.month ? q.month : (q.endDate || ''),
      });
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `Vendor_Bills_${selectedMode === 'ALL' ? 'All' : selectedMode.replace(/\s+/g, '_')}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showToast('Vendor bills exported.');
    } catch (err) {
      showToast(err.message || 'Export failed', 'error');
    } finally {
      setIsExporting(false);
    }
  };

  const handleExportZip = async () => {
    setIsExportingZip(true);
    try {
      const q = getQueryParams();
      const response = await api.exportVendorBillsZip({
        bills: filteredBills,
        start_date: q.month ? `${q.month}-01` : (q.startDate || ''),
        end_date: q.month ? q.month : (q.endDate || ''),
      });
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `Vendor_Bills_${selectedMode === 'ALL' ? 'All' : selectedMode.replace(/\s+/g, '_')}_Bundle.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showToast('ZIP bundle with attachments exported.');
    } catch (err) {
      showToast(err.message || 'ZIP export failed', 'error');
    } finally {
      setIsExportingZip(false);
    }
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
          {toast.type === 'error'
            ? <AlertCircle className="w-4 h-4 text-rose-400" />
            : <CheckCircle2 className="w-4 h-4 text-emerald-400" />}
          <span>{toast.message}</span>
        </div>
      )}

      {/* Header Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-950/70 border border-slate-800 rounded-xl p-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
            <FileText className="w-5 h-5 text-emerald-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold text-white">Vendor Bills</h2>
              {readOnly && (
                <span className="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded bg-sky-950 text-sky-300 border border-sky-800">
                  View Only
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              Isolated vendor bill register · {filteredBills.length} bill{filteredBills.length === 1 ? '' : 's'} shown
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!readOnly && (
            <button
              type="button"
              onClick={openAddModal}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold shadow-lg shadow-emerald-950/50 transition-colors cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              Add Vendor Bill
            </button>
          )}
          <button
            type="button"
            onClick={handleExportExcel}
            disabled={isExporting}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100 transition-colors disabled:opacity-50 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-400" />
            {isExporting ? 'Exporting…' : 'Download Excel'}
          </button>
          <button
            type="button"
            onClick={handleExportZip}
            disabled={isExportingZip}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-100 transition-colors disabled:opacity-50 cursor-pointer"
          >
            <Archive className="w-3.5 h-3.5 text-amber-400" />
            {isExportingZip ? 'Zipping…' : 'Download ZIP Bundle'}
          </button>
          <button
            type="button"
            onClick={() => fetchBills({ forceRefresh: true })}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-300 transition-colors cursor-pointer"
            title="Refresh"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Period Bar */}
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
                className={`px-3 py-1 rounded-md text-xs font-semibold transition-colors cursor-pointer ${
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
              />
              <span className="text-slate-500">to</span>
              <input
                type="date"
                value={customEndDate}
                onChange={(e) => setCustomEndDate(e.target.value)}
                className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
              />
            </div>
          )}
        </div>

        <div className="text-[11px] text-slate-400">
          Mode Filter:{' '}
          <span className="text-slate-200 font-semibold">{selectedMode === 'ALL' ? 'All Modes' : selectedMode}</span>
        </div>
      </div>

      {/* KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 uppercase tracking-wider font-semibold">
            <span>Total Bills</span>
            <FileText className="w-4 h-4 text-sky-400" />
          </div>
          <div className="text-2xl font-bold text-white mt-2">{filteredBills.length}</div>
          <div className="text-[11px] text-slate-500 mt-1">Matching current filters</div>
        </div>

        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 uppercase tracking-wider font-semibold">
            <span>Total Amount</span>
            <IndianRupee className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-2xl font-bold text-amber-400 mt-2">{formatCurrency(filteredTotalAmount)}</div>
          <div className="text-[11px] text-slate-500 mt-1">Does not affect Vault Balance</div>
        </div>

        <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 uppercase tracking-wider font-semibold">
            <span>Payment Modes Used</span>
            <Wallet className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="flex flex-wrap gap-1.5 mt-2">
            {(summary?.by_mode || []).length === 0 ? (
              <span className="text-xs text-slate-500">No bills recorded</span>
            ) : (
              summary.by_mode.slice(0, 4).map((m) => (
                <span
                  key={m.mode}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
                >
                  {m.mode}: <strong className="text-emerald-400">{formatCurrency(m.amount)}</strong>
                </span>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Filters Row */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
        <div className="md:col-span-8 relative">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search vendor name, description, mode, or date…"
            className="w-full pl-9 pr-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500"
          />
        </div>
        <div className="md:col-span-4">
          <select
            value={selectedMode}
            onChange={(e) => setSelectedMode(e.target.value)}
            className="w-full px-3 py-2 bg-slate-950 border border-emerald-700/60 rounded-lg text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
            aria-label="Filter by Mode of Transaction"
          >
            <option value="ALL">All Modes of Transaction</option>
            {availableModes.map((m) => (
              <option key={m} value={m}>{m}</option>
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
                <th className="py-3 px-4">Date</th>
                <th className="py-3 px-4">Mode of Transaction</th>
                <th className="py-3 px-4 text-right">Amount</th>
                <th className="py-3 px-4">Vendor Name</th>
                <th className="py-3 px-4 min-w-[200px]">Description</th>
                <th className="py-3 px-4 text-center">File</th>
                {!readOnly && <th className="py-3 px-4 text-right">Actions</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {loading ? (
                <tr>
                  <td colSpan={readOnly ? 6 : 7} className="py-12 text-center text-slate-400">
                    Loading vendor bills…
                  </td>
                </tr>
              ) : paginatedBills.length === 0 ? (
                <tr>
                  <td colSpan={readOnly ? 6 : 7} className="py-12 text-center text-slate-500">
                    No vendor bills found.
                  </td>
                </tr>
              ) : (
                paginatedBills.map((bill) => (
                  <tr key={bill.id} className="hover:bg-slate-900/50 transition-colors">
                    <td className="py-2.5 px-4 whitespace-nowrap text-slate-300 font-mono text-[11px]">
                      {bill.date}
                    </td>
                    <td className="py-2.5 px-4 whitespace-nowrap">
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded bg-emerald-950/70 text-emerald-300 border border-emerald-800/60 text-[11px] font-medium">
                        {bill.payment_mode}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-right whitespace-nowrap font-mono font-semibold text-amber-400">
                      {formatCurrency(bill.amount)}
                    </td>
                    <td className="py-2.5 px-4 whitespace-nowrap text-slate-200 font-medium">
                      {bill.vendor_name || '—'}
                    </td>
                    <td className="py-2.5 px-4 text-slate-400 max-w-[280px] truncate" title={bill.description || ''}>
                      {bill.description || '—'}
                    </td>
                    <td className="py-2.5 px-4 text-center">
                      {bill.attachment ? (
                        <button
                          type="button"
                          onClick={() => {
                            const byteChars = atob(bill.attachment.data || '');
                            const bytes = new Uint8Array(byteChars.length);
                            for (let i = 0; i < byteChars.length; i++) bytes[i] = byteChars.charCodeAt(i);
                            const blob = new Blob([bytes], { type: bill.attachment.type || 'application/octet-stream' });
                            const url = URL.createObjectURL(blob);
                            window.open(url, '_blank', 'noopener,noreferrer');
                          }}
                          className="inline-flex items-center gap-1 text-sky-400 hover:text-sky-300 text-[11px] cursor-pointer"
                          title={bill.attachment.name}
                        >
                          <Paperclip className="w-3.5 h-3.5" />
                        </button>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    {!readOnly && (
                      <td className="py-2.5 px-4 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => openEditModal(bill)}
                            className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white transition-colors cursor-pointer"
                            title="Edit Bill"
                          >
                            <Edit2 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDelete(bill)}
                            className="p-1.5 rounded bg-slate-800 hover:bg-rose-900/70 text-slate-300 hover:text-rose-200 transition-colors cursor-pointer"
                            title="Delete Bill"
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

        {filteredBills.length > 0 && (
          <TablePagination
            totalItems={filteredBills.length}
            currentPage={currentPage}
            pageSize={pageSize}
            onPageChange={setCurrentPage}
            onPageSizeChange={setPageSize}
          />
        )}
      </div>

      {/* Add / Edit Vendor Bill Modal (uses shared Modal with drag-safe backdrop) */}
      {!readOnly && (
        <Modal
          isOpen={isModalOpen}
          onClose={closeModal}
          title={editingBill ? 'Edit Vendor Bill' : 'Add Vendor Bill'}
          maxWidth="max-w-lg"
        >
          <form onSubmit={handleSave} className="space-y-4 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-300 font-medium mb-1">Date *</label>
                <input
                  type="date"
                  required
                  value={formState.date}
                  onChange={(e) => setFormState((s) => ({ ...s, date: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-md text-slate-100 focus:outline-none focus:border-emerald-500"
                />
              </div>
              <div>
                <label className="block text-slate-300 font-medium mb-1">Amount (₹) *</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  placeholder="0.00"
                  value={formState.amount}
                  onChange={(e) => setFormState((s) => ({ ...s, amount: e.target.value }))}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-md text-slate-100 focus:outline-none focus:border-emerald-500"
                />
              </div>
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Mode of Transaction *</label>
              {!useCustomMode ? (
                <select
                  value={formState.payment_mode}
                  onChange={(e) => {
                    if (e.target.value === CUSTOM_MODE_VALUE) {
                      setUseCustomMode(true);
                      setFormState((s) => ({ ...s, payment_mode: '' }));
                    } else {
                      setFormState((s) => ({ ...s, payment_mode: e.target.value }));
                    }
                  }}
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-md text-slate-100 focus:outline-none focus:border-emerald-500"
                  required
                >
                  {availableModes.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                  <option value={CUSTOM_MODE_VALUE}>+ Custom mode…</option>
                </select>
              ) : (
                <div className="flex gap-2">
                  <input
                    type="text"
                    required
                    placeholder="Enter mode (e.g. NEFT, Wallet)"
                    value={formState.payment_mode}
                    onChange={(e) => setFormState((s) => ({ ...s, payment_mode: e.target.value }))}
                    className="flex-1 px-3 py-2 bg-slate-950 border border-slate-700 rounded-md text-slate-100 focus:outline-none focus:border-emerald-500"
                    autoFocus
                  />
                  <button
                    type="button"
                    onClick={() => {
                      setUseCustomMode(false);
                      setFormState((s) => ({ ...s, payment_mode: 'UPI' }));
                    }}
                    className="px-3 py-2 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                  >
                    List
                  </button>
                </div>
              )}
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Vendor Name (Optional)</label>
              <input
                type="text"
                maxLength={150}
                placeholder="e.g. ABC Suppliers"
                value={formState.vendor_name}
                onChange={(e) => setFormState((s) => ({ ...s, vendor_name: e.target.value }))}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-md text-slate-100 focus:outline-none focus:border-emerald-500"
              />
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Description / Notes (Optional)</label>
              <textarea
                rows={2}
                maxLength={1000}
                placeholder="Bill reference or remarks…"
                value={formState.description}
                onChange={(e) => setFormState((s) => ({ ...s, description: e.target.value }))}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-700 rounded-md text-slate-100 focus:outline-none focus:border-emerald-500"
              />
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Bill Attachment (Optional)</label>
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

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-800">
              <button
                type="button"
                onClick={closeModal}
                className="px-4 py-2 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSaving}
                className="px-4 py-2 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white font-bold disabled:opacity-50 cursor-pointer"
              >
                {isSaving ? 'Saving…' : (editingBill ? 'Save Changes' : 'Add Bill')}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
