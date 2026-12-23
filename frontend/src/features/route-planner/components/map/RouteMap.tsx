import CenterFocusStrongOutlined from '@mui/icons-material/CenterFocusStrongOutlined';
import Pause from '@mui/icons-material/Pause';
import PlayArrow from '@mui/icons-material/PlayArrow';
import {
  Box,
  Button,
  CircularProgress,
  IconButton,
  Paper,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material';
import { useEffect, useMemo, useRef, useState } from 'react';
import { MapContainer, Pane, TileLayer, useMap } from 'react-leaflet';

import type { HeatmapResponse, Place, RoutePlanResponse } from '../../types/route';
import { forecastTime } from '../../utils/heatmap';
import { RISK_COLORS } from '../../utils/risk';
import { formatDateTime } from '../../utils/time';
import { floatingPanelSx } from './floatingPanel';
import { HeatmapLayer, type RiskFocus } from './HeatmapLayer';
import { routesBounds } from './mapGeometry';
import { MapLegend } from './MapLegend';
import {
  BASEMAPS,
  PANES,
  saveBasemap,
  savedBasemap,
  US_CENTER,
  US_ZOOM,
  type BasemapId,
} from './mapPanes';
import { RouteOverlays, type CheckpointFocus } from './RouteOverlays';

type RouteMapProps = {
  plan: RoutePlanResponse | null;
  origin: Place | null;
  destination: Place | null;
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  focus: CheckpointFocus | null;
  heatmap: HeatmapResponse | undefined;
  heatmapLoading: boolean;
  heatmapFailed: boolean;
  onRetryHeatmap: () => void;
  forecastHour: number;
  riskFocus: RiskFocus | null;
  playing: boolean;
  onTogglePlay: () => void;
};

/**
 * The map is created once. Route data and selection only change its overlays, and
 * the toolbar and legend sit on top of it (outside Leaflet, so clicks never reach
 * the map).
 */
export function RouteMap({
  plan,
  origin,
  destination,
  selectedRouteId,
  onSelectRoute,
  focus,
  heatmap,
  heatmapLoading,
  heatmapFailed,
  onRetryHeatmap,
  forecastHour,
  riskFocus,
  playing,
  onTogglePlay,
}: RouteMapProps) {
  const theme = useTheme();
  const compact = useMediaQuery(theme.breakpoints.down('md'));
  const [showRoutes, setShowRoutes] = useState(true);
  const [showCheckpoints, setShowCheckpoints] = useState(true);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [fitRequest, setFitRequest] = useState(0);
  const heatmapShown = Boolean(plan && heatmap && showHeatmap);
  const scrubbing = useRecentChange(forecastHour, plan);
  // "Weather mode": while the forecast moves, routes and checkpoints fade back so
  // the heatmap is the main picture. Checkpoints show the truck's own arrival times,
  // not the slider's hour, so dimming them also avoids mixing the two.
  const weatherMode = heatmapShown && (playing || scrubbing);
  const [basemapId, setBasemapId] = useState<BasemapId>(savedBasemap);
  const basemap = BASEMAPS[basemapId];
  const routeNames = useMemo(
    () => Object.fromEntries((plan?.routes ?? []).map((route) => [route.id, route.name])),
    [plan],
  );
  let heatmapHint = 'Show or hide the corridor weather at the slider’s hour';
  if (!plan) heatmapHint = 'Available after routes are analyzed';
  else if (heatmapLoading) heatmapHint = 'Loading corridor weather…';
  else if (!heatmap) heatmapHint = 'Corridor weather is unavailable';

  return (
    <Box
      className={weatherMode ? 'weather-mode' : undefined}
      sx={{
        position: 'relative',
        [FADING_PANES]: {
          transition: 'opacity 250ms ease-out',
          '@media (prefers-reduced-motion: reduce)': { transition: 'none' },
        },
        [FADED_PANES]: {
          opacity: 0.25,
        },
        height: '100%',
        minHeight: 'inherit',
        borderRadius: 3,
        overflow: 'hidden',
        // Keep wrapped attribution lines clear of the rounded corner.
        '& .leaflet-control-attribution': { pl: 1.5, borderTopLeftRadius: 6 },
        '& .heatmap-sample': {
          display: 'grid',
          gap: 0.5,
          minWidth: 200,
          fontSize: 13,
          lineHeight: 1.45,
          '& small': { color: 'text.secondary' },
        },
        '& .heatmap-sample-risk': { display: 'flex', alignItems: 'center', gap: 0.75 },
        '& .map-route-badge span': {
          display: 'grid',
          placeItems: 'center',
          width: 26,
          height: 26,
          borderRadius: '50%',
          font: '700 13px/1 Inter, system-ui, sans-serif',
          cursor: 'pointer',
        },
        '& .heatmap-sample-risk span': {
          width: 10,
          height: 10,
          borderRadius: '50%',
          border: `1px solid ${RISK_COLORS[5]}`,
        },
      }}
    >
      <MapContainer
        center={US_CENTER}
        zoom={US_ZOOM}
        minZoom={3}
        maxZoom={14}
        zoomControl={false}
        style={{ height: '100%', width: '100%' }}
      >
        {/* Keyed so the attribution changes with the basemap. */}
        <TileLayer
          key={basemapId}
          url={basemap.url}
          attribution={basemap.attribution}
          maxNativeZoom={16}
        />
        {Object.values(PANES).map((pane) => (
          <Pane
            key={pane.name}
            name={pane.name}
            style={{
              zIndex: pane.zIndex,
              opacity: 'opacity' in pane ? pane.opacity : undefined,
              pointerEvents: pane === PANES.labels ? 'none' : undefined,
            }}
          >
            {pane === PANES.labels && basemap.labelsUrl && (
              <TileLayer key={basemapId} url={basemap.labelsUrl} maxNativeZoom={16} />
            )}
          </Pane>
        ))}
        <MapController plan={plan} fitRequest={fitRequest} />
        {plan && (
          <RouteOverlays
            plan={plan}
            origin={origin}
            destination={destination}
            selectedRouteId={selectedRouteId}
            onSelectRoute={onSelectRoute}
            showRoutes={showRoutes}
            showCheckpoints={showCheckpoints}
            focus={focus}
            onImagery={basemapId === 'satellite'}
            slim={heatmapShown}
          />
        )}
        {plan && heatmap && (
          <HeatmapLayer
            heatmap={heatmap}
            hour={forecastHour}
            visible={showHeatmap}
            selectedRouteId={selectedRouteId}
            routeNames={routeNames}
            focus={riskFocus}
          />
        )}
      </MapContainer>

      {/* Toolbar: layer toggles and fit (reference position: top left). */}
      <Paper
        sx={{
          ...floatingPanelSx,
          top: 12,
          left: 12,
          p: 0.5,
          display: 'flex',
          flexWrap: 'wrap',
          gap: 0.5,
          maxWidth: 'calc(100% - 24px)',
        }}
      >
        <LayerToggle
          label="Routes"
          selected={showRoutes}
          onChange={() => setShowRoutes((v) => !v)}
        />
        <LayerToggle
          label="Checkpoints"
          selected={showCheckpoints}
          onChange={() => setShowCheckpoints((v) => !v)}
        />
        <Tooltip title={heatmapHint}>
          <span>
            <LayerToggle
              label="Risk heatmap"
              selected={showHeatmap && Boolean(heatmap)}
              disabled={!heatmap}
              onChange={() => setShowHeatmap((v) => !v)}
            />
          </span>
        </Tooltip>
        {compact ? (
          <Tooltip title="Fit to routes">
            <span>
              <IconButton
                size="small"
                aria-label="Fit to routes"
                onClick={() => setFitRequest((n) => n + 1)}
                disabled={!plan}
              >
                <CenterFocusStrongOutlined fontSize="small" />
              </IconButton>
            </span>
          </Tooltip>
        ) : (
          <Button
            size="small"
            startIcon={<CenterFocusStrongOutlined fontSize="small" />}
            onClick={() => setFitRequest((n) => n + 1)}
            disabled={!plan}
          >
            Fit to routes
          </Button>
        )}
      </Paper>

      <Box
        sx={{
          position: 'absolute',
          top: compact ? 60 : 12, // compact: below the toolbar, clear of the attribution
          right: 12,
          zIndex: 1000,
        }}
      >
        <MapLegend />
      </Box>

      {/* Basemap switch: bottom right above the attribution; on small screens below the
          toolbar, so it never meets the hour label at the bottom. */}
      <Paper
        sx={{
          ...floatingPanelSx,
          p: 0.5,
          ...(compact ? { top: 60, left: 12 } : { right: 12, bottom: 36 }),
        }}
      >
        <ToggleButtonGroup
          exclusive
          size="small"
          value={basemapId}
          aria-label="Basemap"
          onChange={(_event, value: BasemapId | null) => {
            if (!value) return; // keep one selected
            setBasemapId(value);
            saveBasemap(value);
          }}
        >
          {(Object.keys(BASEMAPS) as BasemapId[]).map((id) => (
            <ToggleButton
              key={id}
              value={id}
              sx={{ px: 1.25, py: 0.25, border: 0, borderRadius: '6px !important', fontSize: 13 }}
            >
              {BASEMAPS[id].label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
      </Paper>

      {plan && heatmap && showHeatmap && !heatmapLoading && (
        <Paper
          sx={{
            ...floatingPanelSx,
            left: 12,
            bottom: 36,
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            pl: 0.5,
            pr: 1.5,
            py: 0.5,
            maxWidth: 'calc(100% - 24px)',
          }}
        >
          <Tooltip title={playing ? 'Pause the forecast' : 'Play the next 48 hours'}>
            <IconButton
              size="small"
              color="primary"
              onClick={onTogglePlay}
              aria-label={playing ? 'Pause forecast' : 'Play forecast'}
              sx={{ bgcolor: 'brand.selectedWash', '&:hover': { bgcolor: 'brand.selectedWash' } }}
            >
              {playing ? <Pause fontSize="small" /> : <PlayArrow fontSize="small" />}
            </IconButton>
          </Tooltip>
          <Box>
            <Typography variant="caption" component="p">
              <strong>Corridor weather at +{forecastHour}h</strong> ·{' '}
              {formatDateTime(forecastTime(heatmap, forecastHour))}
            </Typography>
            <Typography variant="caption" color="text.secondary" component="p">
              Press play, or drag the slider below.
            </Typography>
          </Box>
        </Paper>
      )}

      {plan && (heatmapLoading || (heatmapFailed && !heatmap)) && (
        <Paper
          role="status"
          sx={{
            ...floatingPanelSx,
            left: 12,
            bottom: 36,
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            pl: 1.5,
            pr: heatmapLoading ? 1.5 : 0.5,
            py: 0.5,
          }}
        >
          {heatmapLoading ? (
            <>
              <CircularProgress size={14} />
              <Typography variant="caption">Loading corridor weather…</Typography>
            </>
          ) : (
            <>
              <Typography variant="caption" color="warning.dark">
                Heatmap unavailable
              </Typography>
              <Button size="small" onClick={onRetryHeatmap}>
                Retry
              </Button>
            </>
          )}
        </Paper>
      )}

      {!plan && (
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            zIndex: 900,
            display: 'grid',
            placeItems: 'center',
            pointerEvents: 'none',
          }}
        >
          <Paper sx={{ ...floatingPanelSx, position: 'static', px: 2.5, py: 1.5 }}>
            <Typography variant="body2" color="text.secondary">
              Enter a trip to compare routes
            </Typography>
          </Paper>
        </Box>
      )}
    </Box>
  );
}

/** Leaflet gives each pane the class `leaflet-<name>-pane`. */
const FADING_PANE_CLASSES = [PANES.casings, PANES.segments, PANES.selected, PANES.checkpoints].map(
  (pane) => `.leaflet-${pane.name}-pane`,
);
const FADING_PANES = FADING_PANE_CLASSES.map((cls) => `& ${cls}`).join(', ');
const FADED_PANES = FADING_PANE_CLASSES.map((cls) => `&.weather-mode ${cls}`).join(', ');
const SCRUB_FADE_MS = 1500;

/**
 * True for a moment after `value` changes, e.g. while the slider is being dragged.
 * A new plan resets it instead of starting it.
 */
function useRecentChange(value: number, plan: RoutePlanResponse | null): boolean {
  const [recent, setRecent] = useState(false);
  const last = useRef({ value, plan });

  useEffect(() => {
    const moved = value !== last.current.value && plan === last.current.plan;
    last.current = { value, plan };
    if (!moved) {
      setRecent(false);
      return;
    }
    setRecent(true);
    const timer = window.setTimeout(() => setRecent(false), SCRUB_FADE_MS);
    return () => window.clearTimeout(timer);
  }, [value, plan]);

  return recent;
}

type LayerToggleProps = {
  label: string;
  selected: boolean;
  onChange: () => void;
  disabled?: boolean;
};

function LayerToggle({ label, selected, onChange, disabled }: LayerToggleProps) {
  return (
    <ToggleButton
      value={label}
      size="small"
      selected={selected}
      onChange={onChange}
      disabled={disabled}
      sx={{ px: 1.25, py: 0.25, border: 0, borderRadius: 1.5, fontSize: 13 }}
    >
      {label}
    </ToggleButton>
  );
}

/** Fits the map to the routes when a plan arrives or on request; keeps size in sync. */
function MapController({
  plan,
  fitRequest,
}: {
  plan: RoutePlanResponse | null;
  fitRequest: number;
}) {
  const map = useMap();

  useEffect(() => {
    const bounds = plan ? routesBounds(plan.routes) : null;
    if (bounds) map.fitBounds(bounds, { padding: [48, 48] });
  }, [map, plan, fitRequest]);

  useEffect(() => {
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  }, [map]);

  return null;
}
