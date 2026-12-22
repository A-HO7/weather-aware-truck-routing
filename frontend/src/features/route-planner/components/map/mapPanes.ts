/**
 * Leaflet panes with a fixed stacking order (Leaflet's own overlay pane is 400,
 * markers 600, tooltips 650, popups 700):
 * heatmap → place labels → route casings → risk segments → selected route → checkpoints → endpoints.
 */
export const PANES = {
  heatmap: { name: 'heatmap', zIndex: 405, opacity: 0.5 },
  labels: { name: 'place-labels', zIndex: 407 },
  casings: { name: 'route-casings', zIndex: 410 },
  segments: { name: 'route-segments', zIndex: 420 },
  selected: { name: 'selected-route', zIndex: 430 },
  checkpoints: { name: 'checkpoints', zIndex: 440 },
  endpoints: { name: 'endpoints', zIndex: 450 },
} as const;

/** Continental US, shown before any trip is analyzed. */
export const US_CENTER: [number, number] = [39.5, -98.35];
export const US_ZOOM = 4;

const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services';

const link = (href: string, text: string) =>
  `<a href="${href}" target="_blank" rel="noopener noreferrer">${text}</a>`;

/** Static text (no user data). Weather is credited on every basemap. */
const WEATHER_CREDIT =
  `Weather ${link('https://open-meteo.com/', 'Open-Meteo')} ` +
  `(${link('https://creativecommons.org/licenses/by/4.0/', 'CC BY 4.0')}, modified)`;
const ESRI_LINK = link('https://www.esri.com/', 'Esri');

export type BasemapId = 'map' | 'satellite';

type Basemap = {
  label: string;
  url: string;
  /** Place names drawn above the heatmap and below the routes, if not part of the tiles. */
  labelsUrl?: string;
  attribution: string;
};

/**
 * Esri basemaps, no key needed. "Map" is World Topographic: normal colours that stay
 * soft (light roads, no red or orange highways at country zoom), so the risk colours
 * still stand out. "Satellite" is World Imagery with Esri's place-name layer on top.
 */
export const BASEMAPS: Record<BasemapId, Basemap> = {
  map: {
    label: 'Map',
    url: `${ESRI}/World_Topo_Map/MapServer/tile/{z}/{y}/{x}`,
    attribution:
      `Tiles &copy; ${ESRI_LINK}, HERE, Garmin, USGS, NOAA, ` +
      `&copy; ${link('https://www.openstreetmap.org/copyright', 'OpenStreetMap')} | ${WEATHER_CREDIT}`,
  },
  satellite: {
    label: 'Satellite',
    url: `${ESRI}/World_Imagery/MapServer/tile/{z}/{y}/{x}`,
    labelsUrl: `${ESRI}/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}`,
    attribution: `Imagery &copy; ${ESRI_LINK}, Maxar, Earthstar Geographics | ${WEATHER_CREDIT}`,
  },
};

const BASEMAP_KEY = 'basemap';

/** The basemap picked last time on this device, if it is one we know. */
export function savedBasemap(): BasemapId {
  try {
    const saved = window.localStorage.getItem(BASEMAP_KEY);
    return saved === 'satellite' ? 'satellite' : 'map';
  } catch {
    return 'map'; // storage blocked (private mode, settings)
  }
}

export function saveBasemap(id: BasemapId): void {
  try {
    window.localStorage.setItem(BASEMAP_KEY, id);
  } catch {
    // Not saved; the switch still works for this visit.
  }
}
