/**
 * Values derived from one route in the API response, for the side panels.
 * Nothing here classifies weather or ranks routes; it only reorganizes the
 * backend's results for display.
 */

import type { Checkpoint, RouteOption, RouteSummary } from '../types/route';
import { formatTime } from './time';
import { driverLabel, riskCode, riskLabel, ROUTE_RISK_LEVELS, type RiskLevel } from './risk';

export type RouteStatus = 'recommended' | 'alternative' | 'ineligible';

export function routeStatus(route: RouteOption, recommendedId: string | null): RouteStatus {
  if (route.id === recommendedId) return 'recommended';
  return route.is_recommendation_eligible ? 'alternative' : 'ineligible';
}

export const STATUS_LABELS: Record<RouteStatus, string> = {
  recommended: 'Recommended',
  alternative: 'Alternative',
  ineligible: 'Ineligible – No Travel',
};

/** Route title as shown everywhere, e.g. "Route A (I-80 E · I-90 E)". */
export function routeTitle(route: RouteOption): string {
  return route.via ? `${route.name} (${route.via})` : route.name;
}

export function milesByLevel(summary: RouteSummary): Record<RiskLevel, number> {
  return {
    low: summary.low_miles,
    moderate: summary.moderate_miles,
    high: summary.high_miles,
    severe: summary.severe_miles,
    no_travel: summary.no_travel_miles,
  };
}

export interface DistributionRow {
  level: RiskLevel;
  miles: number;
  fraction: number;
}

/** Miles per level as a share of the route, in level order. */
export function riskDistribution(route: RouteOption): DistributionRow[] {
  const miles = milesByLevel(route.summary);
  const total = ROUTE_RISK_LEVELS.reduce((sum, level) => sum + miles[level], 0);
  return ROUTE_RISK_LEVELS.map((level) => ({
    level,
    miles: miles[level],
    fraction: total > 0 ? miles[level] / total : 0,
  }));
}

/** Up to `limit` checkpoints above Low, highest risk first, then by distance. */
export function highestRiskCheckpoints(route: RouteOption, limit = 5): Checkpoint[] {
  return route.checkpoints
    .filter((cp) => cp.risk !== 'low')
    .sort((a, b) => riskCode(b.risk) - riskCode(a.risk) || a.distance_miles - b.distance_miles)
    .slice(0, limit);
}

export function driversText(checkpoint: Checkpoint): string {
  return checkpoint.risk_drivers.map(driverLabel).join(', ');
}

/** One sentence summarizing the worst point of the route. */
export function keyFinding(route: RouteOption): string {
  const [worst] = highestRiskCheckpoints(route, 1);
  if (!worst) {
    return 'Every checkpoint is Low risk at the truck’s expected arrival time.';
  }
  const drivers = driversText(worst);
  return (
    `Highest risk: ${riskLabel(worst.risk)} near mile ${Math.round(worst.distance_miles)}, ` +
    `ETA ${formatTime(worst.eta)}${drivers ? ` (${drivers.toLowerCase()})` : ''}.`
  );
}
