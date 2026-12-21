import type {
  GeocodeResult,
  HealthResponse,
  HeatmapRequest,
  HeatmapResponse,
  RoutePlanRequest,
  RoutePlanResponse,
} from '../types/route';
import { apiRequest } from './client';

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiRequest<HealthResponse>('/health/', { signal });
}

export async function searchPlaces(query: string, signal?: AbortSignal): Promise<GeocodeResult[]> {
  const params = new URLSearchParams({ q: query });
  const body = await apiRequest<{ results: GeocodeResult[] }>(`/geocode/?${params}`, { signal });
  return body.results;
}

export function createRoutePlan(request: RoutePlanRequest): Promise<RoutePlanResponse> {
  return apiRequest<RoutePlanResponse>('/route-plans/', { method: 'POST', json: request });
}

export function createHeatmap(
  request: HeatmapRequest,
  signal?: AbortSignal,
): Promise<HeatmapResponse> {
  return apiRequest<HeatmapResponse>('/route-plans/heatmap/', {
    method: 'POST',
    json: request,
    signal,
  });
}
