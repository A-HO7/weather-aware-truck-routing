import { Box, Paper, Typography } from '@mui/material';
import { memo } from 'react';

import type { RoutePlanResponse } from '../types/route';
import { formatMiles, formatRiskMiles } from '../utils/format';
import { routeTitle } from '../utils/routeInsights';
import { formatDateTime, formatDuration } from '../utils/time';
import { Num } from './common/Num';

/** One-line answer above the dashboard: which route to take, and its key numbers. */
export const TripSummary = memo(function TripSummary({ plan }: { plan: RoutePlanResponse }) {
  const best = plan.routes.find((route) => route.id === plan.recommended_route_id) ?? null;

  return (
    <Paper
      component="section"
      aria-label="Trip summary"
      sx={(theme) => ({
        mt: 2,
        px: 2.5,
        py: 1.75,
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        columnGap: 4,
        rowGap: 1.5,
        borderLeft: `4px solid ${best ? theme.palette.primary.main : theme.palette.warning.main}`,
      })}
    >
      <Box sx={{ minWidth: 0, flex: '1 1 280px' }}>
        <Typography
          variant="caption"
          sx={{ color: 'text.secondary', fontWeight: 600, letterSpacing: '0.06em' }}
        >
          {best ? 'RECOMMENDED ROUTE' : 'NO ROUTE RECOMMENDED'}
        </Typography>
        <Typography variant="h2" component="p" sx={{ fontSize: '1.125rem' }}>
          {best ? routeTitle(best) : 'Every route crosses No Travel weather'}
        </Typography>
        {plan.recommendation_reason && (
          <Typography variant="body2" color="text.secondary">
            {plan.recommendation_reason.text}
          </Typography>
        )}
      </Box>

      {best && (
        <Box
          component="dl"
          sx={{
            m: 0,
            display: 'grid',
            // Two per row on phones, one row of six from tablet width.
            gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', sm: 'repeat(6, auto)' },
            columnGap: { xs: 2, md: 3.5 },
            rowGap: 1,
            '& dt': { typography: 'caption', color: 'text.secondary', whiteSpace: 'nowrap' },
            '& dd': { m: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' },
          }}
        >
          <Kpi label="Distance" value={formatMiles(best.distance_miles)} />
          <Kpi label="Drive time" value={formatDuration(best.duration_seconds)} />
          <Kpi label="Arrives" value={formatDateTime(best.arrival_time)} />
          <Kpi label="Severe" value={formatRiskMiles(best.summary.severe_miles)} />
          <Kpi label="High" value={formatRiskMiles(best.summary.high_miles)} />
          <Kpi label="Routes compared" value={String(plan.routes.length)} />
        </Box>
      )}
    </Paper>
  );
});

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        <Num sx={{ fontSize: 15, fontWeight: 600 }}>{value}</Num>
      </dd>
    </div>
  );
}
