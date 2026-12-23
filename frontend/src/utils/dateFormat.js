/**
 * Shared date formatting utilities.
 * Display everywhere as DD-MM-YYYY while keeping YYYY-MM-DD for <input type="date"> and APIs.
 */

function fromExcelSerial(num) {
  const utcDays = Math.floor(num - 25569);
  const d = new Date(utcDays * 86400 * 1000);
  if (isNaN(d.getTime())) return null;
  return d.toISOString().split('T')[0];
}

export function formatDateForInput(val) {
  if (!val && val !== 0) return '';
  const str = String(val).trim();
  if (!str) return '';

  // Excel serial number
  const num = Number(str);
  if (
    !isNaN(num) &&
    num >= 20000 &&
    num <= 80000 &&
    !str.includes('-') &&
    !str.includes('/') &&
    !str.includes('.')
  ) {
    return fromExcelSerial(num) || '';
  }

  const datePart = str.split('T')[0].split(' ')[0].trim();

  // Already YYYY-MM-DD
  if (/^\d{4}-\d{2}-\d{2}$/.test(datePart)) {
    return datePart;
  }

  // DD-MM-YYYY or DD/MM/YYYY or DD.MM.YYYY
  const dmy = datePart.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/);
  if (dmy) {
    const [, dd, mm, yyyy] = dmy;
    return `${yyyy}-${mm.padStart(2, '0')}-${dd.padStart(2, '0')}`;
  }

  return '';
}

export function formatDateDDMMYYYY(val) {
  if (!val && val !== 0) return '—';
  const str = String(val).trim();
  if (!str) return '—';

  const iso = formatDateForInput(str);
  if (iso && /^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    const [yyyy, mm, dd] = iso.split('-');
    return `${dd}-${mm}-${yyyy}`;
  }

  return str.split('T')[0];
}
