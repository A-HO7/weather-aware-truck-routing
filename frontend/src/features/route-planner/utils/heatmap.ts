/**
 * Heatmap helpers. Everything here works on data already in the browser: moving
 * the slider never calls the API.
 */

import type { HeatmapResponse, HeatmapSample, LonLat } from '../types/route';
import { UNKNOWN_CODE, type RiskCode } from './risk';

export const FORECAST_HOURS = 48;
/** The backend accepts at most 500 points per route; 300 is ample for ~10-mile samples. */
export const MAX_HEATMAP_POINTS = 300;
const METERS_PER_MILE = 1609.344;

/**
 * Keeps every n-th point (and always the last) so the line has at most `limit`
 * points. The heatmap samples are miles apart, so this loses nothing visible.
 */
export function thinLine(coordinates: LonLat[], limit = MAX_HEATMAP_POINTS): LonLat[] {
  if (coordinates.length <= limit) return coordinates;
  const step = Math.ceil((coordinates.length - 1) / (limit - 1));
  const thinned = coordinates.filter((_, i) => i % step === 0);
  const last = coordinates[coordinates.length - 1];
  if (thinned[thinned.length - 1] !== last) thinned.push(last);
  return thinned;
}

/**
 * Circle radius: neighbouring samples overlap into a continuous band that is wider
 * than the route lines drawn on top of it.
 */
export function sampleRadiusMeters(heatmap: HeatmapResponse): number {
  const spacing = heatmap.sample_spacing_miles;
  const reach = Math.max(spacing, heatmap.lateral_offset_miles + spacing * 0.6, 8);
  return reach * METERS_PER_MILE;
}

export interface HourSummary {
  hour: number;
  /** Worst known risk on the route's corridor; Unknown only if nothing is known. */
  worst: RiskCode;
  /** Share of known samples above Low, 0–1. */
  elevatedShare: number;
}

/** One entry per forecast hour for the timeline strip under the slider. */
export function hourlySummary(samples: HeatmapSample[], routeId: string | null): HourSummary[] {
  const own = routeId ? samples.filter((s) => s.route_ids.includes(routeId)) : samples;
  return Array.from({ length: FORECAST_HOURS + 1 }, (_, hour) => {
    let worst = -1;
    let known = 0;
    let elevated = 0;
    for (const sample of own) {
      const code = sample.risk_codes[hour];
      if (code === undefined || code === UNKNOWN_CODE) continue;
      known += 1;
      if (code > 0) elevated += 1;
      if (code > worst) worst = code;
    }
    return {
      hour,
      worst: worst < 0 ? UNKNOWN_CODE : (worst as RiskCode),
      elevatedShare: known ? elevated / known : 0,
    };
  });
}

/** The moment shown at `hour` (departure + hour). */
export function forecastTime(heatmap: HeatmapResponse, hour: number): Date {
  return new Date(Date.parse(heatmap.forecast_start_time) + hour * 3_600_000);
}
