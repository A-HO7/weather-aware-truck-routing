import { Box, Paper, Typography } from '@mui/material';
import { useState, type ReactNode } from 'react';

import { AppHeader } from '../features/route-planner/components/AppHeader';

/**
 * Minimal Day 1 shell. Regions follow the reference layout: header → trip form →
 * route alternatives | map | weather risk profile → forecast timeline.
 * The real components replace these placeholders on Day 3.
 */
export function App() {
  const [today] = useState(() => new Date());

  return (
    <Box sx={{ minHeight: '100vh', bgcolor: 'background.default' }}>
      <AppHeader tripDate={today} />

      <Box component="main" sx={{ px: { xs: 2, md: 3 }, pb: 3, mt: -5 }}>
        <Region title="Trip details" minHeight={88}>
          Origin, destination, departure, cargo load, and sampling interval.
        </Region>

        <Box
          sx={{
            mt: 2,
            display: 'grid',
            gap: 2,
            gridTemplateColumns: { xs: '1fr', lg: '25fr 55fr 20fr' },
            gridTemplateAreas: {
              xs: '"routes" "map" "timeline" "profile"',
              lg: '"routes map profile" "routes timeline timeline"',
            },
          }}
        >
          <Region title="Route Alternatives" area="routes" minHeight={480}>
            Enter a trip to compare routes.
          </Region>
          <Region title="Map" area="map" minHeight={480}>
            Map appears here.
          </Region>
          <Region title="Weather Risk Profile" area="profile" minHeight={480}>
            Select a route to see its weather risk.
          </Region>
          <Region title="Weather Forecast — Hours After Departure" area="timeline" minHeight={140}>
            Forecast slider appears here.
          </Region>
        </Box>
      </Box>
    </Box>
  );
}

type RegionProps = {
  title: string;
  area?: string;
  minHeight: number;
  children: ReactNode;
};

function Region({ title, area, minHeight, children }: RegionProps) {
  return (
    <Paper sx={{ p: 2, gridArea: area, minHeight }}>
      <Typography variant="h2" component="h2" gutterBottom>
        {title}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {children}
      </Typography>
    </Paper>
  );
}
