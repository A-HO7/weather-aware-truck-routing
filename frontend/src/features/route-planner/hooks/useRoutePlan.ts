import { useMutation } from '@tanstack/react-query';

import { ApiError } from '../api/client';
import { createRoutePlan } from '../api/routePlannerApi';
import type { RoutePlanRequest, RoutePlanResponse } from '../types/route';

/**
 * Route planning request. Not retried automatically: each plan costs routing and
 * weather calls, so a failed plan is retried only when the user asks.
 */
export function useRoutePlan() {
  return useMutation<RoutePlanResponse, ApiError, RoutePlanRequest>({
    mutationKey: ['route-plan'],
    mutationFn: createRoutePlan,
    retry: false,
  });
}
