import { Alert, Box, Skeleton, Stack, Typography } from '@mui/material';
import { memo } from 'react';

import type { RoutePlanResponse } from '../types/route';
import { routeStatus } from '../utils/routeInsights';
import { Panel } from './common/Panel';
import { RouteCard } from './RouteCard';

type RouteAlternativesProps = {
  plan: RoutePlanResponse | null;
  loading: boolean;
  selectedRouteId: string | null;
  onSelect: (routeId: string) => void;
};

const NO_RECOMMENDATION =
  'No route meets the recommendation policy: every route has No Travel conditions. ' +
  'All routes are shown for reference.';

/** Route cards in the order the backend returns them. Never re-sorted here. */
export const RouteAlternatives = memo(function RouteAlternatives({
  plan,
  loading,
  selectedRouteId,
  onSelect,
}: RouteAlternativesProps) {
  return (
    <Panel title="Route Alternatives" id="route-alternatives" sx={{ flexGrow: 1 }}>
      {loading ? (
        <Stack spacing={1.5} aria-busy>
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} variant="rounded" height={168} />
          ))}
        </Stack>
      ) : !plan ? (
        <Typography variant="body2" color="text.secondary">
          Enter a trip and select <b>Analyze Routes</b> to compare up to three truck routes by
          weather risk and travel time.
        </Typography>
      ) : (
        <Stack spacing={1.5}>
          {plan.routes_note && (
            <Alert severity="info" variant="outlined" sx={{ py: 0 }}>
              {plan.routes_note}
            </Alert>
          )}
          {plan.recommended_route_id === null && (
            <Alert severity="warning" variant="outlined" sx={{ py: 0 }}>
              {NO_RECOMMENDATION}
            </Alert>
          )}
          {plan.routes.map((route) => {
            const status = routeStatus(route, plan.recommended_route_id);
            const reason =
              status === 'recommended'
                ? (plan.recommendation_reason?.text ?? null)
                : route.ineligibility_reason;
            return (
              <Box key={route.id}>
                <RouteCard
                  route={route}
                  status={status}
                  reason={reason}
                  selected={route.id === selectedRouteId}
                  onSelect={() => onSelect(route.id)}
                />
              </Box>
            );
          })}
        </Stack>
      )}
    </Panel>
  );
});
