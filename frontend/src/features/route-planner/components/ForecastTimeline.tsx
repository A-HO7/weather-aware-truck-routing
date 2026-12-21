import HelpOutline from '@mui/icons-material/HelpOutlineOutlined';
import { Box, Chip, Link, Slider, Tooltip, Typography } from '@mui/material';

import { Panel } from './common/Panel';

const MARKS = [0, 6, 12, 18, 24, 30, 36, 42, 48].map((hour) => ({
  value: hour,
  label: `${hour === 0 ? '' : '+'}${hour}h`,
}));

const HELP =
  'Route safety uses the weather at each checkpoint at the truck’s ETA. ' +
  'This slider shows the corridor heatmap at departure + N hours, the same moment everywhere; ' +
  'it never changes the route ranking.';

/**
 * Bottom forecast timeline. It drives only the corridor heatmap, which loads after
 * the routes; until then it is shown disabled with an explanation.
 */
export function ForecastTimeline({ hasPlan }: { hasPlan: boolean }) {
  return (
    <Panel
      title="Weather Forecast — Hours After Departure"
      id="forecast-timeline"
      action={
        <Tooltip title={HELP}>
          <HelpOutline fontSize="small" color="action" aria-label={HELP} tabIndex={0} />
        </Tooltip>
      }
    >
      <Box sx={{ px: 1 }}>
        <Slider
          disabled
          min={0}
          max={48}
          step={1}
          value={0}
          marks={MARKS}
          aria-label="Forecast hours after departure"
        />
      </Box>
      <Box
        sx={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 1,
        }}
      >
        <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center', flexWrap: 'wrap' }}>
          {['Play', '+6h', '+12h', '+24h', '+48h'].map((label) => (
            <Chip key={label} label={label} size="small" variant="outlined" disabled />
          ))}
          <Typography variant="caption" color="text.secondary">
            {hasPlan
              ? 'The corridor heatmap for the next 48 hours is coming in the next build step.'
              : 'Available after routes are analyzed.'}
          </Typography>
        </Box>
        <Typography variant="caption" color="text.secondary">
          Weather data by{' '}
          <Link href="https://open-meteo.com/" target="_blank" rel="noopener noreferrer">
            Open-Meteo
          </Link>{' '}
          ·{' '}
          <Link
            href="https://creativecommons.org/licenses/by/4.0/"
            target="_blank"
            rel="noopener noreferrer"
          >
            CC BY 4.0
          </Link>
        </Typography>
      </Box>
    </Panel>
  );
}
