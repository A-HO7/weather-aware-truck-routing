/**
 * Risk display mapping: code ↔ label ↔ colour.
 * Display only. Risk thresholds and ranking live in the backend.
 */

export type RiskLevel = 'low' | 'moderate' | 'high' | 'severe' | 'no_travel';

/** Heatmap codes: 0–4 mirror RiskLevel; 5 is Unknown (display state only). */
export type RiskCode = 0 | 1 | 2 | 3 | 4 | 5;

export const UNKNOWN_CODE: RiskCode = 5;

export const RISK_COLORS: Record<RiskCode, string> = {
  0: '#39966A',
  1: '#D9A438',
  2: '#E38A42',
  3: '#C95151',
  4: '#813D52',
  5: '#818B92',
};

export const RISK_LABELS: Record<RiskCode, string> = {
  0: 'Low',
  1: 'Moderate',
  2: 'High',
  3: 'Severe',
  4: 'No Travel',
  5: 'Unknown',
};

const LEVEL_TO_CODE: Record<RiskLevel, RiskCode> = {
  low: 0,
  moderate: 1,
  high: 2,
  severe: 3,
  no_travel: 4,
};

export function riskCode(level: RiskLevel): RiskCode {
  return LEVEL_TO_CODE[level];
}

export function riskColor(level: RiskLevel): string {
  return RISK_COLORS[LEVEL_TO_CODE[level]];
}

export function riskLabel(level: RiskLevel): string {
  return RISK_LABELS[LEVEL_TO_CODE[level]];
}

/** Codes in legend order. */
export const RISK_CODES: RiskCode[] = [0, 1, 2, 3, 4, 5];

/** Levels used on routes (Unknown never appears in route results). */
export const ROUTE_RISK_LEVELS: RiskLevel[] = ['low', 'moderate', 'high', 'severe', 'no_travel'];

const DRIVER_LABELS: Record<string, string> = {
  wind: 'Wind',
  rain: 'Rain',
  snow: 'Snow',
  load: 'Heavy load in wind',
};

export function driverLabel(driver: string): string {
  return DRIVER_LABELS[driver] ?? driver;
}

/**
 * Name of the level an average risk value is closest to ("Low" for 0.64).
 * Display only: the 0–3 scale is the backend's distance-weighted average.
 */
export function averageRiskLabel(average: number | null): string {
  if (average === null) return 'No scored miles';
  const code = Math.min(3, Math.max(0, Math.round(average))) as RiskCode;
  return RISK_LABELS[code];
}
