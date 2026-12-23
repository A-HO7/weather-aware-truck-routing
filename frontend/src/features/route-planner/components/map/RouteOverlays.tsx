import { Box, Typography, useTheme } from '@mui/material';
import type L from 'leaflet';
import { memo, useEffect, useMemo, useRef, useState } from 'react';
import {
  CircleMarker,
  FeatureGroup,
  Marker,
  Polyline,
  Popup,
  Tooltip,
  useMap,
  useMapEvents,
} from 'react-leaflet';

import type { Checkpoint, Place, RouteOption, RoutePlanResponse } from '../../types/route';
import { formatAverageRisk, formatMiles, formatRiskMiles } from '../../utils/format';
import { averageRiskLabel, RISK_COLORS, riskCode, riskColor, riskLabel } from '../../utils/risk';
import { driversText, routeStatus, routeTitle, STATUS_LABELS } from '../../utils/routeInsights';
import { formatDateTime, formatDuration } from '../../utils/time';
import { Num } from '../common/Num';
import { RiskDot } from '../common/RiskDot';
import { badgePositions, toLatLng, toLatLngs } from './mapGeometry';
import { PANES } from './mapPanes';
import { destinationIcon, routeBadgeIcon, routeLetter, startIcon } from './markerIcons';

export type CheckpointFocus = { id: string; nonce: number };

type RouteOverlaysProps = {
  plan: RoutePlanResponse;
  origin: Place | null;
  destination: Place | null;
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  showRoutes: boolean;
  showCheckpoints: boolean;
  focus: CheckpointFocus | null;
  /** Satellite photos: outline routes in white so they stand out from fields and forests. */
  onImagery: boolean;
  /** The heatmap is on: draw thinner lines so the weather cells under them show. */
  slim: boolean;
};

/** Route lines, start/end markers, and the selected route's checkpoints. */
export const RouteOverlays = memo(function RouteOverlays({
  plan,
  origin,
  destination,
  selectedRouteId,
  onSelectRoute,
  showRoutes,
  showCheckpoints,
  focus,
  onImagery,
  slim,
}: RouteOverlaysProps) {
  const theme = useTheme();
  const icons = useMemo(
    () => ({
      start: startIcon(theme.palette.brand.navy),
      end: destinationIcon(theme.palette.brand.ink),
    }),
    [theme],
  );
  const selected = plan.routes.find((route) => route.id === selectedRouteId) ?? null;

  return (
    <>
      {showRoutes &&
        plan.routes.map((route) => (
          <RouteLine
            // Remount when selection changes so the line moves to the selected pane.
            key={`${route.id}-${route.id === selectedRouteId}`}
            route={route}
            selected={route.id === selectedRouteId}
            recommended={route.id === plan.recommended_route_id}
            status={STATUS_LABELS[routeStatus(route, plan.recommended_route_id)]}
            onImagery={onImagery}
            slim={slim}
            onSelect={() => onSelectRoute(route.id)}
          />
        ))}

      {showRoutes && (
        <RouteBadges plan={plan} selectedRouteId={selectedRouteId} onSelectRoute={onSelectRoute} />
      )}

      {showCheckpoints && selected && <CheckpointMarkers route={selected} focus={focus} />}

      {origin && (
        <Marker
          position={[origin.lat, origin.lon]}
          icon={icons.start}
          pane={PANES.endpoints.name}
          keyboard
        >
          <Tooltip direction="top">Start: {origin.label}</Tooltip>
        </Marker>
      )}
      {destination && (
        <Marker
          position={[destination.lat, destination.lon]}
          icon={icons.end}
          pane={PANES.endpoints.name}
          keyboard
        >
          <Tooltip direction="top">Destination: {destination.label}</Tooltip>
        </Marker>
      )}
    </>
  );
});

type RouteLineProps = {
  route: RouteOption;
  selected: boolean;
  recommended: boolean;
  status: string;
  onImagery: boolean;
  slim: boolean;
  onSelect: () => void;
};

/** Line widths in px: [selected casing, other casing, selected risk, other risk]. */
const WIDTHS = { normal: [11, 8, 6, 4], slim: [7, 5, 4, 3] } as const;

function RouteLine({
  route,
  selected,
  recommended,
  status,
  onImagery,
  slim,
  onSelect,
}: RouteLineProps) {
  const [casingOn, casingOff, riskOn, riskOff] = WIDTHS[slim ? 'slim' : 'normal'];
  const theme = useTheme();
  const casing = useMemo(() => toLatLngs(route.geometry.coordinates), [route]);
  const segments = useMemo(
    () =>
      route.risk_segments.map((s) => ({
        key: s.from_mile,
        color: riskColor(s.risk),
        positions: toLatLngs(s.coordinates),
      })),
    [route],
  );
  const pane = selected ? PANES.selected.name : PANES.segments.name;
  let casingColor = recommended ? theme.palette.primary.main : theme.palette.brand.routeCasing;
  if (onImagery) casingColor = theme.palette.common.white;

  return (
    <FeatureGroup eventHandlers={{ click: onSelect }}>
      <Polyline
        positions={casing}
        pane={selected ? PANES.selected.name : PANES.casings.name}
        pathOptions={{
          color: casingColor,
          weight: selected ? casingOn : casingOff,
          opacity: selected ? 0.95 : onImagery ? 0.7 : 0.45,
          lineCap: 'round',
          lineJoin: 'round',
        }}
      />
      {segments.map((segment) => (
        <Polyline
          key={segment.key}
          positions={segment.positions}
          pane={pane}
          pathOptions={{
            color: segment.color,
            weight: selected ? riskOn : riskOff,
            opacity: selected ? 1 : 0.6,
            lineCap: 'round',
            lineJoin: 'round',
          }}
        />
      ))}
      <Tooltip sticky>
        <RouteSummaryContent route={route} status={status} />
      </Tooltip>
    </FeatureGroup>
  );
}

/** A lettered badge on each route line, matching the route cards, so lines are easy to tell apart. */
function RouteBadges({
  plan,
  selectedRouteId,
  onSelectRoute,
}: Pick<RouteOverlaysProps, 'plan' | 'selectedRouteId' | 'onSelectRoute'>) {
  const theme = useTheme();
  const positions = useMemo(() => badgePositions(plan.routes), [plan]);
  const icons = useMemo(() => {
    const { brand, primary, common } = theme.palette;
    return plan.routes.map((route, index) => {
      const letter = routeLetter(route.name, index);
      const selected = route.id === selectedRouteId;
      const recommended = route.id === plan.recommended_route_id;
      return routeBadgeIcon(letter, {
        fill: selected ? brand.navy : common.white,
        text: selected ? common.white : recommended ? primary.dark : brand.ink,
        ring: selected ? common.white : recommended ? primary.main : brand.routeCasing,
      });
    });
  }, [plan, selectedRouteId, theme]);

  return plan.routes.map((route, index) => (
    <Marker
      key={route.id}
      position={positions[route.id]}
      icon={icons[index]}
      pane={PANES.endpoints.name}
      keyboard
      title={`Select ${route.name}`}
      eventHandlers={{ click: () => onSelectRoute(route.id) }}
    >
      <Tooltip direction="top">
        {routeTitle(route)} · {STATUS_LABELS[routeStatus(route, plan.recommended_route_id)]}
      </Tooltip>
    </Marker>
  ));
}

function RouteSummaryContent({ route, status }: { route: RouteOption; status: string }) {
  const s = route.summary;
  return (
    <Box sx={{ minWidth: 200 }}>
      <Typography variant="h3" component="p">
        {routeTitle(route)}
      </Typography>
      <Typography variant="caption" color="text.secondary">
        {status}
      </Typography>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 1.5, mt: 0.5 }}>
        <Typography variant="caption">Distance</Typography>
        <Num>{formatMiles(route.distance_miles)}</Num>
        <Typography variant="caption">Duration</Typography>
        <Num>{formatDuration(route.duration_seconds)}</Num>
        <Typography variant="caption">ETA</Typography>
        <Num>{formatDateTime(route.arrival_time)}</Num>
        <Typography variant="caption">Severe / High</Typography>
        <Num>
          {formatRiskMiles(s.severe_miles)} / {formatRiskMiles(s.high_miles)}
        </Num>
        <Typography variant="caption">No Travel</Typography>
        <Num>{formatRiskMiles(s.no_travel_miles)}</Num>
        <Typography variant="caption">Average risk</Typography>
        <Num>
          {formatAverageRisk(s.average_risk)} ({averageRiskLabel(s.average_risk)})
        </Num>
      </Box>
    </Box>
  );
}

function CheckpointMarkers({
  route,
  focus,
}: {
  route: RouteOption;
  focus: CheckpointFocus | null;
}) {
  const map = useMap();
  const theme = useTheme();
  const markers = useRef(new Map<string, L.CircleMarker>());
  const [zoom, setZoom] = useState(() => map.getZoom());
  useMapEvents({ zoomend: () => setZoom(map.getZoom()) });
  const shown = useMemo(
    () => visibleCheckpoints(map, route.checkpoints, zoom, focus?.id ?? null),
    [map, route, zoom, focus],
  );

  useEffect(() => {
    if (!focus) return;
    const marker = markers.current.get(focus.id);
    if (!marker) return;
    map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), 8), { duration: 0.6 });
    map.once('moveend', () => marker.openPopup());
  }, [focus, map]);

  return shown.map((cp) => (
    <CircleMarker
      key={cp.id}
      ref={(marker) => {
        if (marker) markers.current.set(cp.id, marker);
        else markers.current.delete(cp.id);
      }}
      center={toLatLng(cp.coordinates)}
      radius={zoom < SMALL_DOT_ZOOM ? 4.5 : 5.5}
      pane={PANES.checkpoints.name}
      pathOptions={{
        color: theme.palette.common.white,
        weight: 2,
        fillColor: RISK_COLORS[riskCode(cp.risk)],
        fillOpacity: 1,
      }}
    >
      <Popup>
        <CheckpointPopup checkpoint={cp} via={route.via} />
      </Popup>
    </CircleMarker>
  ));
}

/** Closest two drawn checkpoints may be, in screen pixels. */
const MIN_CHECKPOINT_GAP_PX = 9;
/** Below this zoom (about a whole country in view) dots are drawn a little smaller. */
const SMALL_DOT_ZOOM = 6;

/**
 * Every checkpoint above Low, the first and last, and the focused one are always drawn.
 * When zoomed out, a Low checkpoint is skipped only if it would sit on top of the
 * last one drawn, so the dots stay readable instead of merging into one thick line.
 */
function visibleCheckpoints(
  map: L.Map,
  checkpoints: Checkpoint[],
  zoom: number,
  focusId: string | null,
): Checkpoint[] {
  let last: L.Point | null = null;
  return checkpoints.filter((cp, i) => {
    const point = map.project(toLatLng(cp.coordinates), zoom);
    const keep =
      riskCode(cp.risk) !== 0 ||
      i === 0 ||
      i === checkpoints.length - 1 ||
      cp.id === focusId ||
      !last ||
      point.distanceTo(last) >= MIN_CHECKPOINT_GAP_PX;
    if (keep) last = point;
    return keep;
  });
}

function CheckpointPopup({ checkpoint: cp, via }: { checkpoint: Checkpoint; via: string | null }) {
  const drivers = driversText(cp);
  return (
    <Box sx={{ minWidth: 190 }}>
      <Typography variant="h3" component="p">
        Checkpoint #{cp.index}
      </Typography>
      <Typography variant="caption" color="text.secondary">
        {via ? `${via}, ` : ''}mile {Math.round(cp.distance_miles)}
      </Typography>
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: 'auto 1fr',
          columnGap: 1.5,
          rowGap: 0.25,
          mt: 0.75,
        }}
      >
        <Typography variant="caption">ETA</Typography>
        <Num>{formatDateTime(cp.eta)}</Num>
        <Typography variant="caption">Wind</Typography>
        <Num>{cp.wind_mph.toFixed(0)} mph</Num>
        <Typography variant="caption">Rain</Typography>
        <Num>{cp.rain_in_per_hour.toFixed(2)} in/hr</Num>
        <Typography variant="caption">Snowfall</Typography>
        <Num>{cp.snow_in_per_hour.toFixed(2)} in/hr</Num>
        <Typography variant="caption">Risk</Typography>
        <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>
          <RiskDot code={riskCode(cp.risk)} size={8} />
          <Typography variant="caption" sx={{ fontWeight: 600 }}>
            {riskLabel(cp.risk)}
          </Typography>
        </Box>
        {drivers && (
          <>
            <Typography variant="caption">Cause</Typography>
            <Typography variant="caption">{drivers}</Typography>
          </>
        )}
      </Box>
    </Box>
  );
}
