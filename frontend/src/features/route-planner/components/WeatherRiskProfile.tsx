import {
  Box,
  ButtonBase,
  Divider,
  LinearProgress,
  Skeleton,
  Stack,
  Typography,
} from '@mui/material';
import { memo, type ReactNode } from 'react';

import type { Checkpoint, RouteOption } from '../types/route';
import { formatAverageRisk, formatMiles, formatPercent, formatRiskMiles } from '../utils/format';
import { averageRiskLabel, RISK_COLORS, riskCode, riskLabel } from '../utils/risk';
import {
  driversText,
  highestRiskCheckpoints,
  keyFinding,
  riskDistribution,
  routeTitle,
  type RouteStatus,
} from '../utils/routeInsights';
import { formatTime } from '../utils/time';
import { Mono } from './common/Mono';
import { Panel } from './common/Panel';
import { RiskDot } from './common/RiskDot';
import { StatusBadge } from './common/StatusBadge';

type WeatherRiskProfileProps = {
  route: RouteOption | null;
  status: RouteStatus | null;
  reason: string | null;
  loading: boolean;
  onFocusCheckpoint: (checkpointId: string) => void;
};

/** Everything here describes the selected route. */
export const WeatherRiskProfile = memo(function WeatherRiskProfile({
  route,
  status,
  reason,
  loading,
  onFocusCheckpoint,
}: WeatherRiskProfileProps) {
  return (
    <Panel
      title="Weather Risk Profile"
      id="weather-risk-profile"
      sx={{ height: '100%', overflowY: 'auto' }}
    >
      {loading ? (
        <Stack spacing={1.5} aria-busy>
          <Skeleton variant="rounded" height={64} />
          <Skeleton variant="rounded" height={150} />
          <Skeleton variant="rounded" height={140} />
        </Stack>
      ) : !route || !status ? (
        <Typography variant="body2" color="text.secondary">
          Select a route to see where its weather risk is, how far it extends, and the checkpoints
          to watch.
        </Typography>
      ) : (
        <Stack spacing={2} divider={<Divider flexItem />}>
          <Box>
            <Box
              sx={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: 1,
                alignItems: 'flex-start',
              }}
            >
              <Typography variant="h3" component="h3" sx={{ overflowWrap: 'anywhere' }}>
                {routeTitle(route)}
              </Typography>
              <StatusBadge status={status} />
            </Box>
            {reason && (
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                {reason}
              </Typography>
            )}
          </Box>

          <Section title="Highest-risk checkpoints">
            <HighestRisk route={route} onFocus={onFocusCheckpoint} />
          </Section>

          <Section title="Risk distribution">
            <Stack spacing={1}>
              {riskDistribution(route).map((row) => (
                <Box key={row.level}>
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 1 }}>
                    <Typography variant="caption">{riskLabel(row.level)}</Typography>
                    <Mono sx={{ fontSize: 12 }}>
                      {formatRiskMiles(row.miles)} · {formatPercent(row.fraction)}
                    </Mono>
                  </Box>
                  <LinearProgress
                    variant="determinate"
                    value={row.fraction * 100}
                    aria-label={`${riskLabel(row.level)}: ${formatPercent(row.fraction)} of the route`}
                    sx={{
                      height: 6,
                      borderRadius: 3,
                      bgcolor: 'divider',
                      '& .MuiLinearProgress-bar': {
                        bgcolor: RISK_COLORS[riskCode(row.level)],
                        borderRadius: 3,
                      },
                    }}
                  />
                </Box>
              ))}
            </Stack>
          </Section>

          <Section title="Risk summary">
            <Box
              sx={{ display: 'grid', gridTemplateColumns: '1fr auto', rowGap: 0.5, columnGap: 1 }}
            >
              <SummaryRow
                label="Severe miles"
                value={formatRiskMiles(route.summary.severe_miles)}
              />
              <SummaryRow label="High miles" value={formatRiskMiles(route.summary.high_miles)} />
              <SummaryRow
                label="No Travel miles"
                value={formatRiskMiles(route.summary.no_travel_miles)}
              />
              <SummaryRow
                label="Average risk"
                value={`${formatAverageRisk(route.summary.average_risk)} (${averageRiskLabel(route.summary.average_risk)})`}
              />
              <SummaryRow label="Total distance" value={formatMiles(route.distance_miles)} />
            </Box>
          </Section>

          <Section title="Key finding">
            <Typography variant="body2">{keyFinding(route)}</Typography>
          </Section>
        </Stack>
      )}
    </Panel>
  );
});

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Box>
      <Typography variant="overline" component="h3" color="text.secondary" sx={{ lineHeight: 1.6 }}>
        {title}
      </Typography>
      {children}
    </Box>
  );
}

function SummaryRow({ label, value }: { label: string; value: string }) {
  return (
    <>
      <Typography variant="body2">{label}</Typography>
      <Mono sx={{ textAlign: 'right' }}>{value}</Mono>
    </>
  );
}

function HighestRisk({ route, onFocus }: { route: RouteOption; onFocus: (id: string) => void }) {
  const checkpoints = highestRiskCheckpoints(route);
  if (checkpoints.length === 0) {
    return (
      <Typography variant="body2" color="text.secondary">
        All {route.checkpoints.length} checkpoints are Low risk at the truck’s expected arrival
        time.
      </Typography>
    );
  }
  return (
    <Stack component="ul" spacing={0.5} sx={{ listStyle: 'none', m: 0, p: 0 }}>
      {checkpoints.map((cp) => (
        <li key={cp.id}>
          <CheckpointRow checkpoint={cp} onClick={() => onFocus(cp.id)} />
        </li>
      ))}
    </Stack>
  );
}

function CheckpointRow({
  checkpoint: cp,
  onClick,
}: {
  checkpoint: Checkpoint;
  onClick: () => void;
}) {
  const drivers = driversText(cp);
  return (
    <ButtonBase
      onClick={onClick}
      aria-label={`Show checkpoint ${cp.index} on the map`}
      sx={{
        width: '100%',
        justifyContent: 'flex-start',
        textAlign: 'left',
        gap: 1,
        p: 0.75,
        borderRadius: 1.5,
        '&:hover, &.Mui-focusVisible': { bgcolor: 'action.hover' },
      }}
    >
      <RiskDot code={riskCode(cp.risk)} />
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          {riskLabel(cp.risk)} · Checkpoint #{cp.index}
        </Typography>
        <Mono sx={{ fontSize: 12, color: 'text.secondary' }}>
          mile {Math.round(cp.distance_miles)} · ETA {formatTime(cp.eta)}
          {drivers ? ` · ${drivers}` : ''}
        </Mono>
      </Box>
    </ButtonBase>
  );
}
