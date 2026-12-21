/**
 * Time display helpers. The API sends UTC; everything is shown in the browser's
 * time zone with its abbreviation (for example "CST" or "GMT+2").
 */

const LOCALE = 'en-US';

const dateTimeFormat = new Intl.DateTimeFormat(LOCALE, {
  month: 'short',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZoneName: 'short',
});

const timeFormat = new Intl.DateTimeFormat(LOCALE, {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZoneName: 'short',
});

const dateFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: 'medium' });

const zoneFormat = new Intl.DateTimeFormat(LOCALE, { timeZoneName: 'short' });

/** "Dec 21, 14:30 CST" */
export function formatDateTime(value: string | Date): string {
  return dateTimeFormat.format(new Date(value));
}

/** "14:30 CST" */
export function formatTime(value: string | Date): string {
  return timeFormat.format(new Date(value));
}

/** "Dec 21, 2026" */
export function formatDate(value: string | Date): string {
  return dateFormat.format(new Date(value));
}

/** The browser's zone abbreviation at a moment, e.g. "CST" (changes with daylight saving). */
export function zoneAbbreviation(at: Date = new Date()): string {
  return zoneFormat.formatToParts(at).find((part) => part.type === 'timeZoneName')?.value ?? '';
}

/** "12h 02m" */
export function formatDuration(seconds: number): string {
  const totalMinutes = Math.round(seconds / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return `${hours}h ${String(minutes).padStart(2, '0')}m`;
}

// --- <input type="datetime-local"> values ("YYYY-MM-DDTHH:mm", browser time) -------

const pad = (n: number) => String(n).padStart(2, '0');

export function toLocalInputValue(date: Date): string {
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

/** Parses a datetime-local value as browser-local time; null when empty or invalid. */
export function fromLocalInputValue(value: string): Date | null {
  if (!value) return null;
  const date = new Date(value); // no offset in the string: parsed as local time
  return Number.isNaN(date.getTime()) ? null : date;
}

/** The next full hour from now, the default departure. */
export function nextFullHour(now: Date = new Date()): Date {
  const date = new Date(now);
  date.setMinutes(0, 0, 0);
  date.setHours(date.getHours() + 1);
  return date;
}

/** ISO 8601 in local time with an explicit offset, e.g. "2026-12-21T08:00:00-06:00". */
export function toIsoWithOffset(date: Date): string {
  const offsetMinutes = -date.getTimezoneOffset();
  const sign = offsetMinutes >= 0 ? '+' : '-';
  const abs = Math.abs(offsetMinutes);
  return (
    `${toLocalInputValue(date)}:${pad(date.getSeconds())}` +
    `${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`
  );
}
