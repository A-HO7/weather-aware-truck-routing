import { Box, Typography } from '@mui/material';
import { memo } from 'react';

import type { RouteOption } from '../types/route';
import { formatMiles } from '../utils/format';
import { RISK_LABELS, ROUTE_RISK_LEVELS, riskCode, riskLabel } from '../utils/risk';
import { Mono } from './common/Mono';
import { Panel } from './common/Panel';
import { RiskBar } from './common/RiskBar';
import { RiskDot } from './common/RiskDot';

/** The selected route's risk segments drawn to scale: shows *where* risk occurs. */
export const RiskAlongRoute = memo(function RiskAlongRoute({
  route,
}: {
  route: RouteOption | null;
}) {
  return (
    <Panel title="Risk along selected route" id="risk-along-route">
      {!route ? (
        <Typography variant="body2" color="text.secondary">
          Shows where along the selected route each risk level occurs.
        </Typography>
      ) : (
        <>
          <RiskBar
            height={14}
            label={`Risk along ${route.name}: ${route.risk_segments
              .map(
                (s) =>
                  `${riskLabel(s.risk)} from mile ${Math.round(s.from_mile)} to ${Math.round(s.to_mile)}`,
              )
              .join('; ')}`}
            parts={route.risk_segments.map((s) => ({
              level: s.risk,
              value: s.to_mile - s.from_mile,
              key: `${s.from_mile}`,
            }))}
          />
          <Box
            sx={{
              display: 'flex',
              justifyContent: 'space-between',
              mt: 0.75,
              color: 'text.secondary',
            }}
          >
            <Mono>0 mi</Mono>
            <Mono>{formatMiles(route.distance_miles / 2)}</Mono>
            <Mono>{formatMiles(route.distance_miles)}</Mono>
          </Box>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.5, mt: 1.25 }}>
            {ROUTE_RISK_LEVELS.filter((level) =>
              route.risk_segments.some((s) => s.risk === level),
            ).map((level) => (
              <Box key={level} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
                <RiskDot code={riskCode(level)} size={8} />
                <Typography variant="caption">{RISK_LABELS[riskCode(level)]}</Typography>
              </Box>
            ))}
          </Box>
        </>
      )}
    </Panel>
  );
});
