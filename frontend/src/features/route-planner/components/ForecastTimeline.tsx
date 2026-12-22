import HelpOutline from '@mui/icons-material/HelpOutlineOutlined';
import Pause from '@mui/icons-material/Pause';
import PlayArrow from '@mui/icons-material/PlayArrow';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Link,
  Slider,
  Tooltip,
  Typography,
} from '@mui/material';
import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useState,
  type Dispatch,
  type SetStateAction,
} from 'react';

import type { ApiError } from '../api/client';
import type { HeatmapResponse } from '../types/route';
import { formatMiles } from '../utils/format';
import { FORECAST_HOURS, forecastTime, hourlySummary, type HourSummary } from '../utils/heatmap';
import { RISK_COLORS, RISK_LABELS, UNKNOWN_CODE } from '../utils/risk';
import { formatDateTime } from '../utils/time';
import { Panel } from './common/Panel';

const MARKS = [0, 6, 12, 18, 24, 30, 36, 42, 48].map((hour) => ({
  value: hour,
  label: `${hour === 0 ? '' : '+'}${hour}h`,
}));
const JUMPS = [0, 6, 12, 24, 48];
const PLAY_STEP_MS = 600;

const HELP =
  'Route safety uses the weather at each checkpoint at the truck’s ETA. ' +
  'This slider shows the corridor heatmap at departure + N hours, the same moment everywhere; ' +
  'it never changes the route ranking.';

type ForecastTimelineProps = {
  hasPlan: boolean;
  heatmap: HeatmapResponse | undefined;
  loading: boolean;
  error: ApiError | null;
  onRetry: () => void;
  hour: number;
  onHourChange: Dispatch<SetStateAction<number>>;
  /** A risk-strip cell was clicked: show where that hour's worst weather is. */
  onPickRiskHour: (hour: number) => void;
  selectedRouteId: string | null;
  routeName: string | null;
};

/**
 * Bottom forecast timeline. It drives only the corridor heatmap. Everything it
 * shows comes from the heatmap already loaded: moving it never calls the API.
 */
export function ForecastTimeline({
  hasPlan,
  heatmap,
  loading,
  error,
  onRetry,
  hour,
  onHourChange,
  onPickRiskHour,
  selectedRouteId,
  routeName,
}: ForecastTimelineProps) {
  const ready = Boolean(heatmap);
  const [playing, setPlaying] = useState(false);
  const isPlaying = playing && ready;

  const summary = useMemo(
    () => (heatmap ? hourlySummary(heatmap.samples, selectedRouteId) : []),
    [heatmap, selectedRouteId],
  );

  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(() => {
      onHourChange((current) => Math.min(current + 1, FORECAST_HOURS));
    }, PLAY_STEP_MS);
    return () => window.clearInterval(timer);
  }, [isPlaying, onHourChange]);

  // Stop at the end of the forecast.
  if (isPlaying && hour >= FORECAST_HOURS) setPlaying(false);

  function togglePlay() {
    if (!isPlaying && hour >= FORECAST_HOURS) onHourChange(0);
    setPlaying(!isPlaying);
  }

  const jumpTo = useCallback(
    (target: number) => {
      setPlaying(false);
      onHourChange(target);
    },
    [onHourChange],
  );
  const pickFromStrip = useCallback(
    (target: number) => {
      jumpTo(target);
      onPickRiskHour(target);
    },
    [jumpTo, onPickRiskHour],
  );

  const shownTime = heatmap ? formatDateTime(forecastTime(heatmap, hour)) : null;

  return (
    <Panel
      title="Weather Forecast — Hours After Departure"
      id="forecast-timeline"
      action={
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          {shownTime && (
            <Typography
              variant="mono"
              sx={{
                display: { xs: 'none', sm: 'block' },
                fontSize: 13,
                color: 'text.secondary',
                whiteSpace: 'nowrap',
              }}
            >
              {shownTime} · +{hour}h
            </Typography>
          )}
          <Tooltip title={HELP}>
            <HelpOutline fontSize="small" color="action" aria-label={HELP} tabIndex={0} />
          </Tooltip>
        </Box>
      }
    >
      {shownTime && (
        <Typography
          variant="mono"
          sx={{ display: { xs: 'block', sm: 'none' }, fontSize: 13, color: 'text.secondary' }}
        >
          {shownTime} · +{hour}h
        </Typography>
      )}
      <Box sx={{ px: 1 }}>
        <Slider
          disabled={!ready}
          min={0}
          max={FORECAST_HOURS}
          step={1}
          value={hour}
          marks={MARKS}
          onChange={(_event, value) => {
            setPlaying(false);
            onHourChange(value as number);
          }}
          valueLabelDisplay="auto"
          valueLabelFormat={(value) => `+${value}h`}
          getAriaValueText={(value) =>
            heatmap
              ? `${value} hours after departure, ${formatDateTime(forecastTime(heatmap, value))}`
              : `${value} hours after departure`
          }
          aria-label="Forecast hours after departure"
        />
        {ready && (
          <RiskStrip summary={summary} hour={hour} onPick={pickFromStrip} routeName={routeName} />
        )}
      </Box>

      <Box
        sx={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 1,
          mt: 1,
        }}
      >
        <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center', flexWrap: 'wrap' }}>
          <Button
            size="small"
            variant="outlined"
            onClick={togglePlay}
            disabled={!ready}
            startIcon={isPlaying ? <Pause fontSize="small" /> : <PlayArrow fontSize="small" />}
            sx={{ minWidth: 88 }}
          >
            {isPlaying ? 'Pause' : 'Play'}
          </Button>
          {JUMPS.map((target) => (
            <Chip
              key={target}
              label={target === 0 ? 'Departure' : `+${target}h`}
              size="small"
              variant={hour === target ? 'filled' : 'outlined'}
              color={hour === target ? 'primary' : 'default'}
              onClick={() => jumpTo(target)}
              disabled={!ready}
            />
          ))}
          <TimelineStatus
            hasPlan={hasPlan}
            heatmap={heatmap}
            loading={loading}
            error={error}
            onRetry={onRetry}
          />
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

function TimelineStatus({
  hasPlan,
  heatmap,
  loading,
  error,
  onRetry,
}: Pick<ForecastTimelineProps, 'hasPlan' | 'heatmap' | 'loading' | 'error' | 'onRetry'>) {
  if (!hasPlan) {
    return (
      <Typography variant="caption" color="text.secondary">
        Available after routes are analyzed.
      </Typography>
    );
  }
  if (loading) {
    return (
      <Box
        role="status"
        sx={{ display: 'inline-flex', alignItems: 'center', gap: 1, color: 'text.secondary' }}
      >
        <CircularProgress size={14} />
        <Typography variant="caption">Loading corridor weather…</Typography>
      </Box>
    );
  }
  if (error) {
    const wait = error.retryAfterSeconds ? ` Try again in about ${error.retryAfterSeconds} s.` : '';
    return (
      <Alert
        severity="warning"
        role="alert"
        sx={{ py: 0, '& .MuiAlert-message': { py: 0.75 } }}
        action={
          <Button color="inherit" size="small" onClick={onRetry}>
            Retry
          </Button>
        }
      >
        Heatmap unavailable. The routes above are not affected.{wait}
      </Alert>
    );
  }
  if (heatmap) {
    const rows = heatmap.lateral_offset_miles > 0 ? `, ±${heatmap.lateral_offset_miles} mi` : '';
    return (
      <Typography variant="caption" color="text.secondary">
        {heatmap.samples.length} corridor samples · every{' '}
        {formatMiles(heatmap.sample_spacing_miles)}
        {rows}
      </Typography>
    );
  }
  return null;
}

type RiskStripProps = {
  summary: HourSummary[];
  hour: number;
  onPick: (hour: number) => void;
  routeName: string | null;
};

/**
 * 49 cells: the worst corridor risk at each hour on the selected route. Clicking a
 * cell jumps there and moves the map to that hour's worst spot. The cells are drawn only when the data changes; moving the
 * slider moves one outline. The slider above is the keyboard-accessible control,
 * so the strip is described once in text for screen readers.
 */
function RiskStrip({ summary, hour, onPick, routeName }: RiskStripProps) {
  const description = useMemo(() => describePeak(summary, routeName), [summary, routeName]);
  const width = `calc(100% / ${summary.length})`;
  return (
    <Box sx={{ mt: 0.5 }}>
      <Box sx={{ position: 'relative' }}>
        <StripCells summary={summary} onPick={onPick} />
        <Box
          aria-hidden
          sx={{
            position: 'absolute',
            top: -3,
            bottom: -3,
            width,
            left: `calc(${hour} * ${width})`,
            border: '2px solid',
            borderColor: 'brand.navy',
            borderRadius: 1,
            pointerEvents: 'none',
            transition: 'left 120ms ease-out',
            '@media (prefers-reduced-motion: reduce)': { transition: 'none' },
          }}
        />
      </Box>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.75 }}>
        {description}
      </Typography>
    </Box>
  );
}

const StripCells = memo(function StripCells({
  summary,
  onPick,
}: Pick<RiskStripProps, 'summary' | 'onPick'>) {
  return (
    <Box
      aria-hidden
      onClick={(event) => {
        const cell = (event.target as HTMLElement).closest<HTMLElement>('[data-hour]');
        if (cell) onPick(Number(cell.dataset.hour));
      }}
      sx={{
        display: 'grid',
        gridTemplateColumns: `repeat(${summary.length}, 1fr)`,
        '& > div': {
          height: 12,
          cursor: 'pointer',
          borderRight: '2px solid',
          borderColor: 'background.paper',
          borderRadius: '2px',
          opacity: 0.8,
          transition: 'opacity 120ms, transform 120ms',
        },
        '& > div:hover': { opacity: 1, transform: 'scaleY(1.35)' },
        '@media (prefers-reduced-motion: reduce)': { '& > div': { transition: 'none' } },
      }}
    >
      {summary.map((entry) => (
        <div
          key={entry.hour}
          data-hour={entry.hour}
          title={`+${entry.hour}h · worst ${RISK_LABELS[entry.worst]} · click to show it on the map`}
          style={{ background: RISK_COLORS[entry.worst] }}
        />
      ))}
    </Box>
  );
});

function describePeak(summary: HourSummary[], routeName: string | null): string {
  let peak: HourSummary | null = null;
  for (const entry of summary) {
    if (entry.worst !== UNKNOWN_CODE && (!peak || entry.worst > peak.worst)) peak = entry;
  }
  if (!peak) return 'No corridor forecast available.';
  return (
    `Highest corridor risk${routeName ? ` on ${routeName}` : ''} in the next 48 hours: ` +
    `${RISK_LABELS[peak.worst]}, first at +${peak.hour}h. Click an hour to see where on the map.`
  );
}
