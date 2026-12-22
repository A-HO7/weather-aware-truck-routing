import L from 'leaflet';
import { useEffect, useLayoutEffect, useRef } from 'react';
import { useMap } from 'react-leaflet';

import type { HeatmapResponse, HeatmapSample } from '../../types/route';
import { forecastTime, sampleRadiusMeters } from '../../utils/heatmap';
import { RISK_COLORS, RISK_LABELS, UNKNOWN_CODE, type RiskCode } from '../../utils/risk';
import { formatDateTime } from '../../utils/time';
import { PANES } from './mapPanes';

// Circles are painted solid and the whole heatmap pane is translucent (see
// PANES.heatmap), so overlapping circles form an even band instead of darker rings.
// Low is kept faint and risk levels strong, so bad weather stands out like on a
// weather map; other routes' corridors are fainter than the selected one.
const LEVEL_OPACITY: Record<RiskCode, number> = { 0: 0.3, 1: 1, 2: 1, 3: 1, 4: 1, 5: 0.6 };
const OTHER_ROUTE_FACTOR = 0.6;

function styleFor(code: RiskCode, own: boolean): L.PathOptions {
  return {
    fillColor: RISK_COLORS[code],
    fillOpacity: LEVEL_OPACITY[code] * (own ? 1 : OTHER_ROUTE_FACTOR),
  };
}

function isRisky(code: RiskCode): boolean {
  return code !== 0 && code !== UNKNOWN_CODE;
}

/** Fly to where the worst weather is at this hour (from a risk-strip click). */
export type RiskFocus = { hour: number; nonce: number };

type HeatmapLayerProps = {
  heatmap: HeatmapResponse;
  hour: number;
  visible: boolean;
  selectedRouteId: string | null;
  routeNames: Record<string, string>;
  focus: RiskFocus | null;
};

type Drawn = {
  group: L.LayerGroup;
  circles: L.Circle[];
  codes: RiskCode[]; // the code each circle is currently painted with
  own: boolean[]; // whether each circle belongs to the selected route's corridor
};

/** Draw risky samples above Low ones, the selected route's on top. */
function raiseRisky({ circles, codes, own }: Drawn) {
  for (const mine of [false, true]) {
    circles.forEach((circle, i) => {
      if (own[i] === mine && isRisky(codes[i])) circle.bringToFront();
    });
  }
}

/**
 * Corridor heatmap drawn directly with Leaflet, outside React's render cycle.
 *
 * One canvas circle per sample is created when a heatmap arrives. Moving the
 * slider only repaints circles whose risk code changed, at most once per animation
 * frame, so dragging stays smooth and React never re-creates map layers.
 */
export function HeatmapLayer({
  heatmap,
  hour,
  visible,
  selectedRouteId,
  routeNames,
  focus,
}: HeatmapLayerProps) {
  const map = useMap();
  const drawn = useRef<Drawn | null>(null);
  const hourRef = useRef(hour);
  const namesRef = useRef(routeNames);
  const frame = useRef(0);
  const selectedRef = useRef(selectedRouteId);
  useLayoutEffect(() => {
    hourRef.current = hour;
    namesRef.current = routeNames;
    selectedRef.current = selectedRouteId;
  });

  // Create the circles once per heatmap.
  useEffect(() => {
    const renderer = L.canvas({ pane: PANES.heatmap.name, padding: 0.5 });
    const radius = sampleRadiusMeters(heatmap);
    const codes: RiskCode[] = [];
    const circles = heatmap.samples.map((sample) => {
      const code = codeAt(sample, hourRef.current);
      codes.push(code);
      const circle = L.circle([sample.coordinates[1], sample.coordinates[0]], {
        renderer,
        radius,
        stroke: false,
        bubblingMouseEvents: false,
        ...styleFor(code, true),
      });
      // Built when opened, so it always shows the current hour.
      circle.bindPopup(() => samplePopup(sample, heatmap, hourRef.current, namesRef.current), {
        className: 'heatmap-popup',
      });
      return circle;
    });
    drawn.current = {
      group: L.layerGroup(circles),
      circles,
      codes,
      own: circles.map(() => true),
    };
    return () => {
      drawn.current?.group.remove();
      drawn.current = null;
      // Leaflet keeps a renderer's canvas on the map after its circles are gone.
      renderer.remove();
    };
  }, [heatmap]);

  useEffect(() => {
    const group = drawn.current?.group;
    if (!group) return;
    if (visible) group.addTo(map);
    else group.remove();
  }, [map, visible, heatmap]);

  // Emphasise the selected route's corridor.
  useEffect(() => {
    const current = drawn.current;
    if (!current) return;
    heatmap.samples.forEach((sample, i) => {
      const own = !selectedRouteId || sample.route_ids.includes(selectedRouteId);
      current.own[i] = own;
      current.circles[i].setStyle(styleFor(current.codes[i], own));
    });
    raiseRisky(current);
  }, [heatmap, selectedRouteId]);

  // Repaint for the selected hour, at most once per frame.
  useEffect(() => {
    if (frame.current) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const current = drawn.current;
      if (!current) return;
      const shownHour = hourRef.current;
      let riskChanged = false;
      heatmap.samples.forEach((sample, i) => {
        const code = codeAt(sample, shownHour);
        const circle = current.circles[i];
        if (code !== current.codes[i]) {
          riskChanged ||= isRisky(code);
          current.codes[i] = code;
          circle.setStyle(styleFor(code, current.own[i]));
        }
        if (circle.isPopupOpen()) {
          circle.setPopupContent(samplePopup(sample, heatmap, shownHour, namesRef.current));
        }
      });
      if (riskChanged) raiseRisky(current);
    });
  }, [hour, heatmap]);

  // Show where the worst weather on the selected route is at the picked hour.
  useEffect(() => {
    if (!focus) return;
    const worst = worstSamples(heatmap.samples, focus.hour, selectedRef.current);
    if (worst.length === 0) return; // all Low: nothing to point at
    const bounds = L.latLngBounds(worst.map((s) => [s.coordinates[1], s.coordinates[0]]));
    map.flyToBounds(bounds, { padding: [80, 80], maxZoom: 7, duration: 0.8 });
  }, [focus, heatmap, map]);

  useEffect(
    () => () => {
      cancelAnimationFrame(frame.current);
      frame.current = 0; // otherwise a remount would think a repaint is still pending
    },
    [],
  );

  return null;
}

function codeAt(sample: HeatmapSample, hour: number): RiskCode {
  return sample.risk_codes[hour] ?? UNKNOWN_CODE;
}

/** The selected route's samples at the highest risk level above Low at this hour. */
function worstSamples(
  samples: HeatmapSample[],
  hour: number,
  routeId: string | null,
): HeatmapSample[] {
  let worst: RiskCode = 0;
  let found: HeatmapSample[] = [];
  for (const sample of samples) {
    if (routeId && !sample.route_ids.includes(routeId)) continue;
    const code = codeAt(sample, hour);
    if (!isRisky(code) || code < worst) continue;
    if (code > worst) {
      worst = code;
      found = [];
    }
    found.push(sample);
  }
  return found;
}

/** Popup built from text nodes only (no HTML strings), from data already loaded. */
function samplePopup(
  sample: HeatmapSample,
  heatmap: HeatmapResponse,
  hour: number,
  routeNames: Record<string, string>,
): HTMLElement {
  const code = codeAt(sample, hour);
  const root = document.createElement('div');
  root.className = 'heatmap-sample';

  const title = document.createElement('strong');
  title.textContent = 'Corridor weather sample';
  root.append(title);

  const names = sample.route_ids.map((id) => routeNames[id] ?? id).join(', ');
  const where = document.createElement('div');
  where.textContent = `${names} · near mile ${Math.round(sample.distance_miles)}`;
  root.append(where);

  const when = document.createElement('div');
  when.textContent = `${formatDateTime(forecastTime(heatmap, hour))} (departure +${hour}h)`;
  root.append(when);

  const risk = document.createElement('div');
  risk.className = 'heatmap-sample-risk';
  const dot = document.createElement('span');
  dot.style.background = RISK_COLORS[code];
  risk.append(dot, `Risk: ${RISK_LABELS[code]}`);
  root.append(risk);

  const note = document.createElement('small');
  note.textContent = 'Weather at this hour, not at the truck’s arrival time.';
  root.append(note);
  return root;
}
