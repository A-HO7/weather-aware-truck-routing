import { Alert, Box, Button, Paper, Typography } from '@mui/material';
import { useCallback, useRef, useState } from 'react';

import type { ApiError } from '../features/route-planner/api/client';
import { AppHeader } from '../features/route-planner/components/AppHeader';
import { ForecastTimeline } from '../features/route-planner/components/ForecastTimeline';
import { RouteMap } from '../features/route-planner/components/map/RouteMap';
import type { RiskFocus } from '../features/route-planner/components/map/HeatmapLayer';
import type { CheckpointFocus } from '../features/route-planner/components/map/RouteOverlays';
import { RiskAlongRoute } from '../features/route-planner/components/RiskAlongRoute';
import { RouteAlternatives } from '../features/route-planner/components/RouteAlternatives';
import { TripForm } from '../features/route-planner/components/TripForm';
import { TripSummary } from '../features/route-planner/components/TripSummary';
import { WeatherRiskProfile } from '../features/route-planner/components/WeatherRiskProfile';
import { useForecastPlayback } from '../features/route-planner/hooks/useForecastPlayback';
import { useApiStatus } from '../features/route-planner/hooks/useHealth';
import { useHeatmap, type HeatmapSource } from '../features/route-planner/hooks/useHeatmap';
import { useTakingLong } from '../features/route-planner/hooks/useTakingLong';
import { useRoutePlan } from '../features/route-planner/hooks/useRoutePlan';
import type { RoutePlanRequest, RoutePlanResponse } from '../features/route-planner/types/route';
import { routeStatus } from '../features/route-planner/utils/routeInsights';

type PlanResult = HeatmapSource;

export function App() {
  const apiStatus = useApiStatus();
  const routePlan = useRoutePlan();
  const [result, setResult] = useState<PlanResult | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [focus, setFocus] = useState<CheckpointFocus | null>(null);
  const [forecastHour, setForecastHour] = useState(0);
  const [riskFocus, setRiskFocus] = useState<RiskFocus | null>(null);
  const [today] = useState(() => new Date());
  const planCount = useRef(0);
  const heatmap = useHeatmap(result);
  const playback = useForecastPlayback(forecastHour, setForecastHour, Boolean(heatmap.data));

  const plan = result?.plan ?? null;
  const selectedId = plan ? resolveSelection(plan, selectedRouteId) : null;
  const selectedRoute = plan?.routes.find((route) => route.id === selectedId) ?? null;
  const selectedStatus =
    plan && selectedRoute ? routeStatus(selectedRoute, plan.recommended_route_id) : null;
  const selectedReason =
    selectedStatus === 'recommended'
      ? (plan?.recommendation_reason?.text ?? null)
      : (selectedRoute?.ineligibility_reason ?? null);
  const loading = routePlan.isPending;
  const takingLong = useTakingLong(loading);

  const { mutate } = routePlan;
  const { stop: stopPlayback } = playback;
  // Stable callbacks, so the memoized panels skip re-rendering while the slider moves.
  const submit = useCallback(
    (request: RoutePlanRequest) => {
      setResult(null); // never show an old trip's results next to a new request
      setFocus(null);
      setRiskFocus(null);
      stopPlayback();
      setForecastHour(0);
      mutate(request, {
        onSuccess: (data) => {
          planCount.current += 1;
          setSelectedRouteId(null);
          setResult({ plan: data, request, planId: planCount.current });
        },
      });
    },
    [mutate, stopPlayback],
  );
  const { refetch: refetchHeatmap } = heatmap;
  const retryHeatmap = useCallback(() => void refetchHeatmap(), [refetchHeatmap]);
  const focusCheckpoint = useCallback((id: string) => setFocus({ id, nonce: Date.now() }), []);
  const focusRiskHour = useCallback(
    (hour: number) => setRiskFocus({ hour, nonce: Date.now() }),
    [],
  );

  return (
    <Box sx={{ minHeight: '100vh', bgcolor: 'background.default' }}>
      <AppHeader apiStatus={apiStatus} tripDate={result?.request.departure_time ?? today} />

      <Box component="main" sx={{ px: { xs: 1.5, md: 3 }, pb: 3, mt: -5 }}>
        <TripForm
          onSubmit={submit}
          submitting={loading}
          serverErrors={routePlan.error?.fieldErrors}
        />

        <Box aria-live="polite" sx={{ '&:not(:empty)': { mt: 2 }, display: 'grid', gap: 1 }}>
          {apiStatus === 'waking' && (
            <Alert severity="info">
              Starting the server. The first request after a quiet period can take a few seconds.
            </Alert>
          )}
          {takingLong && (
            <Alert severity="info">
              Still working. Long trips take longer: the routing service can need up to a minute to
              work out truck routes across the country.
            </Alert>
          )}
          {routePlan.error && (
            <RequestError
              error={routePlan.error}
              onRetry={routePlan.variables ? () => submit(routePlan.variables) : undefined}
            />
          )}
        </Box>

        {plan && <TripSummary plan={plan} />}

        <Box
          sx={{
            mt: 2,
            display: 'grid',
            gap: 2,
            gridTemplateColumns: {
              xs: 'minmax(0, 1fr)',
              md: 'minmax(280px, 1fr) minmax(0, 2fr)',
              lg: 'minmax(300px, 25fr) minmax(0, 55fr) minmax(260px, 20fr)',
            },
            // Each column stacks its own panels, so a tall panel in one column never
            // pushes the forecast slider away from the map.
            gridTemplateAreas: {
              xs: '"left" "center" "profile"',
              md: '"left center" "profile profile"',
              lg: '"left center profile"',
            },
            alignItems: 'start',
          }}
        >
          <Box
            sx={{ gridArea: 'left', display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}
          >
            <RouteAlternatives
              plan={plan}
              loading={loading}
              selectedRouteId={selectedId}
              onSelect={setSelectedRouteId}
            />
            <RiskAlongRoute route={selectedRoute} />
          </Box>

          <Box
            sx={{
              gridArea: 'center',
              display: 'flex',
              flexDirection: 'column',
              gap: 2,
              minWidth: 0,
            }}
          >
            <Paper
              sx={{
                p: 0,
                height: { xs: '60vh', md: 540, lg: 'max(520px, calc(100vh - 420px))' },
                minHeight: 360,
                overflow: 'hidden',
              }}
            >
              <RouteMap
                plan={plan}
                origin={result?.request.origin ?? null}
                destination={result?.request.destination ?? null}
                selectedRouteId={selectedId}
                onSelectRoute={setSelectedRouteId}
                focus={focus}
                heatmap={heatmap.data}
                heatmapLoading={heatmap.isFetching}
                heatmapFailed={heatmap.isError}
                onRetryHeatmap={retryHeatmap}
                forecastHour={forecastHour}
                riskFocus={riskFocus}
                playing={playback.playing}
                onTogglePlay={playback.toggle}
              />
            </Paper>

            <ForecastTimeline
              hasPlan={Boolean(plan)}
              heatmap={heatmap.data}
              loading={heatmap.isFetching}
              error={heatmap.error}
              onRetry={retryHeatmap}
              hour={forecastHour}
              onHourChange={setForecastHour}
              onPickRiskHour={focusRiskHour}
              playing={playback.playing}
              onTogglePlay={playback.toggle}
              onStopPlay={stopPlayback}
              selectedRouteId={selectedId}
              routeName={selectedRoute?.name ?? null}
            />
          </Box>

          <Box sx={{ gridArea: 'profile', minWidth: 0, minHeight: 0 }}>
            <WeatherRiskProfile
              route={selectedRoute}
              status={selectedStatus}
              reason={selectedReason}
              loading={loading}
              onFocusCheckpoint={focusCheckpoint}
            />
          </Box>
        </Box>

        <Typography
          variant="caption"
          color="text.secondary"
          component="p"
          sx={{ mt: 2, textAlign: 'center' }}
        >
          Recommendations are based on weather forecasts and do not replace official road
          restrictions or dispatch decisions.
        </Typography>
      </Box>
    </Box>
  );
}

/** The selected route if it is in this plan, else the recommended route, else the first. */
function resolveSelection(plan: RoutePlanResponse, selectedId: string | null): string | null {
  if (selectedId && plan.routes.some((route) => route.id === selectedId)) return selectedId;
  return plan.recommended_route_id ?? plan.routes[0]?.id ?? null;
}

function RequestError({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  if (error.code === 'invalid_request') {
    return <Alert severity="error">Please fix the highlighted fields and try again.</Alert>;
  }
  const wait = error.retryAfterSeconds
    ? ` You can try again in about ${error.retryAfterSeconds} s.`
    : '';
  return (
    <Alert
      severity="error"
      role="alert"
      action={
        onRetry && (
          <Button color="inherit" size="small" onClick={onRetry}>
            Retry
          </Button>
        )
      }
    >
      {error.message}
      {wait}
    </Alert>
  );
}
