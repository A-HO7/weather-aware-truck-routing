import { useQuery } from '@tanstack/react-query';

import { ApiError } from '../api/client';
import { createHeatmap } from '../api/routePlannerApi';
import type { HeatmapResponse, RoutePlanRequest, RoutePlanResponse } from '../types/route';
import { thinLine } from '../utils/heatmap';

export type HeatmapSource = {
  /** Changes for every new plan, so an old trip's heatmap is never reused. */
  planId: number;
  plan: RoutePlanResponse;
  request: RoutePlanRequest;
};

/**
 * Loads the corridor heatmap after the route results are on screen. It is a
 * separate request so the routes never wait for it. One automatic retry, only for
 * network and server errors (never for a refused or invalid request). The result
 * is kept for the life of the plan, so the slider and re-renders never refetch.
 */
export function useHeatmap(source: HeatmapSource | null) {
  return useQuery<HeatmapResponse, ApiError>({
    queryKey: ['heatmap', source?.planId],
    enabled: source !== null,
    queryFn: ({ signal }) => {
      if (!source) throw new Error('No plan to build a heatmap for.');
      return createHeatmap(
        {
          departure_time: source.request.departure_time,
          load_weight_lb: source.request.load_weight_lb,
          routes: source.plan.routes.map((route) => ({
            id: route.id,
            coordinates: thinLine(route.geometry.coordinates),
          })),
        },
        signal,
      );
    },
    staleTime: Infinity,
    gcTime: 5 * 60_000,
    retry: (failureCount, error) => failureCount < 1 && error.isTransient,
    // Wait as long as the server asks (its weather budget counts per minute).
    retryDelay: (_attempt, error) => Math.min((error.retryAfterSeconds ?? 2) * 1000, 60_000),
  });
}
