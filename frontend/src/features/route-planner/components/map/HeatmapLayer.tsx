import L from 'leaflet';
import { useEffect, useLayoutEffect, useRef } from 'react';
import { useMap } from 'react-leaflet';

import type { HeatmapResponse, HeatmapSample } from '../../types/route';
import { cellBounds, cellSizeMiles, forecastTime } from '../../utils/heatmap';
import { RISK_COLORS, RISK_LABELS, UNKNOWN_CODE, type RiskCode } from '../../utils/risk';
import { formatDateTime } from '../../utils/time';
import { PANES } from './mapPanes';

// Cells are painted solid and the whole heatmap pane is translucent (see
// PANES.heatmap), so neighbouring cells join into an even band.
// Low is lighter than the risk levels, so bad weather stands out, but still clearly
// visible, so the corridor reads as a band; other routes' corridors are fainter.
const LEVEL_OPACITY: Record<RiskCode, number> = { 0: 0.7, 1: 1, 2: 1, 3: 1, 4: 1, 5: 0.8 };
const OTHER_ROUTE_FACTOR = 0.6;
/** Thin dark edge on Moderate and worse, so a risky cell pops even when small. */
const RISK_OUTLINE: L.PathOptions = { stroke: true, color: '#142F38', weight: 1, opacity: 0.8 };

/**
 * Zoomed out, a 7-mile cell is a pixel or two and hides under the route line, so it
 * is drawn at least this wide (a map symbol). Zoomed in past that, it is drawn at
 * its true size. The popup always gives the true area.
 */
const MIN_CELL_PX = 24;

/**
 * Smooth when zoomed out, exact when zoomed in. While cells are drawn as symbols
 * (bigger than their true size), the heatmap pane is softly blurred so neighbouring
 * cells blend into one band along the route. The colours still come only from real
 * forecasts and stay inside the corridor: nothing is invented between samples. The
 * blur fades out as cells grow to SHARP_CELL_PX on screen, where each square is shown
 * exactly, with its dark edge if risky.
 *
 * A blur spreads colour thinner, so while smooth the symbols are drawn a little bigger
 * and the pane a little stronger; otherwise the band would fade to barely visible.
 */
const SHARP_CELL_PX = 40;
const MAX_BLUR_PX = 6;
const SMOOTH_GROW_PX = 8;
const SMOOTH_EXTRA_OPACITY = 0.15;

/** 1 = fully smooth (zoomed out), 0 = exact squares (zoomed in). */
function softness(map: L.Map, heatmap: HeatmapResponse): number {
  const sample = heatmap.samples[0];
  if (!sample) return 0;
  const truth = L.latLngBounds(cellBounds(sample, heatmap.cell_size_degrees));
  const zoom = map.getZoom();
  const widthPx =
    map.project(truth.getNorthEast(), zoom).x - map.project(truth.getSouthWest(), zoom).x;
  return Math.min(1, Math.max(0, (SHARP_CELL_PX - widthPx) / (SHARP_CELL_PX - MIN_CELL_PX)));
}

/** The cell's true bounds, or a `minPx` square around its centre if that is bigger. */
function displayBounds(
  map: L.Map,
  sample: HeatmapSample,
  cellSize: number,
  minPx: number,
): L.LatLngBounds {
  const truth = L.latLngBounds(cellBounds(sample, cellSize));
  const zoom = map.getZoom();
  const sw = map.project(truth.getSouthWest(), zoom);
  const ne = map.project(truth.getNorthEast(), zoom);
  if (Math.abs(ne.x - sw.x) >= minPx && Math.abs(sw.y - ne.y) >= minPx) return truth;
  const center = map.project(truth.getCenter(), zoom);
  const half = minPx / 2;
  return L.latLngBounds(
    map.unproject(center.add([-half, half]), zoom),
    map.unproject(center.add([half, -half]), zoom),
  );
}

/** `sharp`: exact squares, so risky ones get their dark edge (a blurred edge is a smudge). */
function styleFor(code: RiskCode, own: boolean, sharp: boolean): L.PathOptions {
  return {
    fillColor: RISK_COLORS[code],
    fillOpacity: LEVEL_OPACITY[code] * (own ? 1 : OTHER_ROUTE_FACTOR),
    ...(sharp && isRisky(code) ? RISK_OUTLINE : { stroke: false }),
  };
}

/** Symbol size for this much smoothing. */
function minPx(soft: number): number {
  return MIN_CELL_PX + soft * SMOOTH_GROW_PX;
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
  cells: L.Rectangle[];
  codes: RiskCode[]; // the code each cell is currently painted with
  own: boolean[]; // whether each cell belongs to the selected route's corridor
  sharp: boolean; // zoomed in far enough to show exact squares
};

/** Draw risky cells above Low ones, the selected route's on top. */
function raiseRisky({ cells, codes, own }: Drawn) {
  for (const mine of [false, true]) {
    cells.forEach((cell, i) => {
      if (own[i] === mine && isRisky(codes[i])) cell.bringToFront();
    });
  }
}

/**
 * Corridor heatmap drawn directly with Leaflet, outside React's render cycle.
 *
 * One canvas square per weather cell is created when a heatmap arrives. Moving the
 * slider only repaints cells whose risk code changed, at most once per animation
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

  // Create the cells once per heatmap.
  useEffect(() => {
    const renderer = L.canvas({ pane: PANES.heatmap.name, padding: 0.5 });
    const pane = map.getPane(PANES.heatmap.name);
    const soft = softness(map, heatmap);
    const sharp = soft < 0.5;
    const codes: RiskCode[] = [];
    const cells = heatmap.samples.map((sample) => {
      const code = codeAt(sample, hourRef.current);
      codes.push(code);
      const cell = L.rectangle(displayBounds(map, sample, heatmap.cell_size_degrees, minPx(soft)), {
        renderer,
        bubblingMouseEvents: false,
        ...styleFor(code, true, sharp),
      });
      // Built when opened, so it always shows the current hour.
      cell.bindPopup(() => samplePopup(sample, heatmap, hourRef.current, namesRef.current), {
        className: 'heatmap-popup',
      });
      return cell;
    });
    drawn.current = {
      group: L.layerGroup(cells),
      cells,
      codes,
      own: cells.map(() => true),
      sharp,
    };
    if (pane && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      pane.style.transition = 'filter 200ms ease-out';
    }
    const blur = (amount: number) => {
      if (!pane) return;
      pane.style.filter = amount > 0 ? `blur(${(amount * MAX_BLUR_PX).toFixed(1)}px)` : '';
      pane.style.opacity = String(PANES.heatmap.opacity + amount * SMOOTH_EXTRA_OPACITY);
    };
    blur(soft);
    // Cells switch between symbol size and true size, and smooth and exact, as the zoom changes.
    const resize = () => {
      const current = drawn.current;
      if (!current) return;
      const nextSoft = softness(map, heatmap);
      heatmap.samples.forEach((sample, i) =>
        cells[i].setBounds(displayBounds(map, sample, heatmap.cell_size_degrees, minPx(nextSoft))),
      );
      blur(nextSoft);
      const nextSharp = nextSoft < 0.5;
      if (nextSharp !== current.sharp) {
        current.sharp = nextSharp;
        cells.forEach((cell, i) =>
          cell.setStyle(styleFor(current.codes[i], current.own[i], nextSharp)),
        );
      }
    };
    map.on('zoomend', resize);
    return () => {
      map.off('zoomend', resize);
      blur(0);
      drawn.current?.group.remove();
      drawn.current = null;
      // Leaflet keeps a renderer's canvas on the map after its cells are gone.
      renderer.remove();
    };
  }, [heatmap, map]);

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
      current.cells[i].setStyle(styleFor(current.codes[i], own, current.sharp));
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
        const cell = current.cells[i];
        if (code !== current.codes[i]) {
          riskChanged ||= isRisky(code);
          current.codes[i] = code;
          cell.setStyle(styleFor(code, current.own[i], current.sharp));
        }
        if (cell.isPopupOpen()) {
          cell.setPopupContent(samplePopup(sample, heatmap, shownHour, namesRef.current));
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
    map.flyToBounds(bounds, { padding: [80, 80], maxZoom: 8, duration: 0.8 });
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
  title.textContent = 'Weather cell';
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

  const [tall, wide] = cellSizeMiles(sample, heatmap.cell_size_degrees);
  const area = document.createElement('small');
  area.textContent = `Forecast for this square: about ${Math.round(tall)} × ${Math.round(wide)} mi.`;
  root.append(area);

  const note = document.createElement('small');
  note.textContent = 'Weather at this hour, not at the truck’s arrival time.';
  root.append(note);
  return root;
}
