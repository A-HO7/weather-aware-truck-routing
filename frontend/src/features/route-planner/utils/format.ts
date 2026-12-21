/** Number formatting for distances and risk values. */

const wholeMiles = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
const tenthMiles = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const percent = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 0 });

/** "799 mi" */
export function formatMiles(miles: number): string {
  return `${wholeMiles.format(miles)} mi`;
}

/** "12.5 mi", for risk mileage where tenths matter. */
export function formatRiskMiles(miles: number): string {
  return `${tenthMiles.format(miles)} mi`;
}

/** "82%" */
export function formatPercent(fraction: number): string {
  return percent.format(fraction);
}

/** "0.64", or "—" when the backend has no average (route entirely No Travel). */
export function formatAverageRisk(value: number | null): string {
  return value === null ? '—' : value.toFixed(2);
}

/** "32,000 lb" */
export function formatPounds(pounds: number): string {
  return `${wholeMiles.format(pounds)} lb`;
}
