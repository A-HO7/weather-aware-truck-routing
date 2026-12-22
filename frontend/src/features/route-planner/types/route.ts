/**
 * API contracts, mirroring backend/planner/api/serializers.py.
 * Coordinates are GeoJSON order: [lon, lat]. All timestamps are UTC ISO strings.
 */

import type { RiskCode, RiskLevel } from '../utils/risk';

export type LonLat = [number, number];

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export type CheckpointInterval = 10 | 25 | 50;

export interface RoutePlanRequest {
  origin: Place;
  destination: Place;
  /** ISO 8601 with an explicit UTC offset. */
  departure_time: string;
  load_weight_lb: number;
  checkpoint_interval_miles: CheckpointInterval;
}

export type RiskDriver = 'wind' | 'rain' | 'snow' | 'load';

export interface Checkpoint {
  id: string;
  index: number;
  coordinates: LonLat;
  distance_miles: number;
  eta: string;
  wind_mph: number;
  rain_in_per_hour: number;
  snow_in_per_hour: number;
  risk: RiskLevel;
  risk_drivers: RiskDriver[];
}

export interface RiskSegment {
  from_mile: number;
  to_mile: number;
  risk: RiskLevel;
  coordinates: LonLat[];
}

export interface RouteSummary {
  low_miles: number;
  moderate_miles: number;
  high_miles: number;
  severe_miles: number;
  no_travel_miles: number;
  /** Distance-weighted 0–3 (Low…Severe); null when the whole route is No Travel. */
  average_risk: number | null;
}

export type RouteSource =
  | 'provider_primary'
  | 'provider_alternative'
  | 'fallback_eco'
  | 'fallback_shortest'
  | 'fallback_toll_free';

export interface RouteOption {
  id: string;
  name: string;
  via: string | null;
  source: RouteSource;
  geometry: { type: 'LineString'; coordinates: LonLat[] };
  distance_miles: number;
  duration_seconds: number;
  departure_time: string;
  arrival_time: string;
  is_recommendation_eligible: boolean;
  ineligibility_reason: string | null;
  summary: RouteSummary;
  risk_segments: RiskSegment[];
  checkpoints: Checkpoint[];
}

export interface RecommendationReason {
  decided_by: string;
  text: string;
}

export interface RoutePlanResponse {
  /** Already in display order. Never re-sort in the UI. */
  routes: RouteOption[];
  recommended_route_id: string | null;
  recommendation_reason: RecommendationReason | null;
  routes_note: string | null;
}

export interface GeocodeResult extends Place {
  kind: 'region' | 'address' | 'street' | 'place';
}

export interface HealthResponse {
  status: 'ok';
  time: string;
}

export interface HeatmapRequest {
  departure_time: string;
  load_weight_lb: number;
  routes: { id: string; coordinates: LonLat[] }[];
}

export interface HeatmapSample {
  id: string;
  /** Every route whose corridor uses this weather cell. */
  route_ids: string[];
  /** Centre of the weather cell this forecast applies to. */
  coordinates: LonLat;
  /** Along the first route in `route_ids`. */
  distance_miles: number;
  /** 49 codes: forecast hours 0–48 after departure. 5 = Unknown. */
  risk_codes: RiskCode[];
}

export interface HeatmapResponse {
  /** The departure instant that hour 0 refers to. */
  forecast_start_time: string;
  sample_spacing_miles: number;
  /** 0 when the corridor is a single row along the road. */
  lateral_offset_miles: number;
  /** Each sample's coordinates are the centre of a weather cell this many degrees wide. */
  cell_size_degrees: number;
  samples: HeatmapSample[];
}
