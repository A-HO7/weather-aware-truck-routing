import AccessTimeOutlined from '@mui/icons-material/AccessTimeOutlined';
import FlagOutlined from '@mui/icons-material/FlagOutlined';
import StraightenOutlined from '@mui/icons-material/StraightenOutlined';
import { Box, ButtonBase, Divider, Typography } from '@mui/material';
import type { ReactNode } from 'react';

import type { RouteOption } from '../types/route';
import { formatAverageRisk, formatMiles, formatRiskMiles } from '../utils/format';
import { averageRiskLabel, type RiskCode } from '../utils/risk';
import { riskDistribution, routeTitle, type RouteStatus } from '../utils/routeInsights';
import { formatDateTime, formatDuration } from '../utils/time';
import { Num } from './common/Num';
import { RiskBar } from './common/RiskBar';
import { RiskDot } from './common/RiskDot';
import { StatusBadge } from './common/StatusBadge';

type RouteCardProps = {
  route: RouteOption;
  status: RouteStatus;
  reason: string | null;
  selected: boolean;
  onSelect: () => void;
};

const SOURCE_CAPTIONS: Partial<Record<RouteOption['source'], string>> = {
  fallback_eco: 'Fuel-saving (eco) option',
  fallback_shortest: 'Shortest-distance option',
  fallback_toll_free: 'Toll-free option',
};

export function RouteCard({ route, status, reason, selected, onSelect }: RouteCardProps) {
  const s = route.summary;
  const recommended = status === 'recommended';
  const caption = SOURCE_CAPTIONS[route.source];

  return (
    <ButtonBase
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={`${routeTitle(route)}, ${status}. ${selected ? 'Selected.' : 'Select this route.'}`}
      focusRipple
      sx={(theme) => ({
        display: 'block',
        width: '100%',
        textAlign: 'left',
        borderRadius: '10px',
        p: 1.75,
        border: `1px solid ${recommended ? theme.palette.primary.main : theme.palette.divider}`,
        boxShadow: selected ? `inset 4px 0 0 ${theme.palette.brand.navy}` : 'none',
        bgcolor: selected ? 'brand.selectedWash' : 'background.paper',
        transition: 'background-color 150ms, box-shadow 150ms',
        '&:hover': { bgcolor: selected ? 'brand.selectedWash' : 'action.hover' },
        '&.Mui-focusVisible': {
          outline: `2px solid ${theme.palette.brand.navy}`,
          outlineOffset: 2,
        },
      })}
    >
      <Box
        sx={{ display: 'flex', justifyContent: 'space-between', gap: 1, alignItems: 'flex-start' }}
      >
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="h3" component="h3" sx={{ overflowWrap: 'anywhere' }}>
            {routeTitle(route)}
          </Typography>
          {caption && (
            <Typography variant="caption" color="text.secondary">
              {caption}
            </Typography>
          )}
        </Box>
        <StatusBadge status={status} />
      </Box>

      <Box
        sx={{
          display: 'flex',
          flexWrap: 'wrap',
          columnGap: 1.5,
          rowGap: 0.5,
          mt: 1,
          color: 'text.secondary',
        }}
      >
        <Stat
          icon={<StraightenOutlined sx={{ fontSize: 15 }} />}
          text={formatMiles(route.distance_miles)}
        />
        <Stat
          icon={<AccessTimeOutlined sx={{ fontSize: 15 }} />}
          text={formatDuration(route.duration_seconds)}
        />
        <Stat
          icon={<FlagOutlined sx={{ fontSize: 15 }} />}
          text={`ETA ${formatDateTime(route.arrival_time)}`}
          label="Arrival at destination"
        />
      </Box>

      <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 1.5, rowGap: 0.5, mt: 1 }}>
        <RiskMiles code={3} label="Severe" miles={s.severe_miles} />
        <RiskMiles code={2} label="High" miles={s.high_miles} />
        {s.no_travel_miles > 0 && (
          <RiskMiles code={4} label="No Travel" miles={s.no_travel_miles} />
        )}
      </Box>

      <Box sx={{ mt: 1.25 }}>
        <RiskBar
          parts={riskDistribution(route).map((row) => ({ level: row.level, value: row.miles }))}
          label={`Risk distribution for ${route.name}`}
        />
      </Box>

      <Divider sx={{ my: 1.25 }} />

      <Typography variant="body2">
        Average risk:{' '}
        <Box component="span" sx={{ fontWeight: 600 }}>
          {averageRiskLabel(s.average_risk)} ({formatAverageRisk(s.average_risk)})
        </Box>
      </Typography>
      {reason && (
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          {reason}
        </Typography>
      )}
    </ButtonBase>
  );
}

function Stat({ icon, text, label }: { icon: ReactNode; text: string; label?: string }) {
  return (
    <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }} title={label}>
      {icon}
      <Num>{text}</Num>
    </Box>
  );
}

const RISK_MILES_HELP =
  'miles of this route where the weather at the truck’s arrival time is at this level. ' +
  'Routes are ranked by fewest Severe miles first, then fewest High miles.';

function RiskMiles({ code, label, miles }: { code: RiskCode; label: string; miles: number }) {
  return (
    <Box
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}
      title={`${label}: ${RISK_MILES_HELP}`}
    >
      <RiskDot code={code} />
      <Typography variant="body2">
        {label}: <Num component="span">{formatRiskMiles(miles)}</Num>
      </Typography>
    </Box>
  );
}
