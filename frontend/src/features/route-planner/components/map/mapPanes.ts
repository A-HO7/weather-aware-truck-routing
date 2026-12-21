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

/**
 * Esri World Light Gray Canvas: a neutral, keyless basemap made to sit behind
 * colored data, so the risk colors stay easy to read. The place labels are a
 * separate layer drawn above the heatmap and below the routes.
 */
const ESRI_TILES = 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas';
export const BASE_TILE_URL = `${ESRI_TILES}/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}`;
export const LABEL_TILE_URL = `${ESRI_TILES}/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}`;

const link = (href: string, text: string) =>
  `<a href="${href}" target="_blank" rel="noopener noreferrer">${text}</a>`;

/** Static attribution (no user data): basemap, its map data, and the weather source. */
export const TILE_ATTRIBUTION = [
  `Tiles &copy; ${link('https://www.esri.com/', 'Esri')}, HERE, Garmin, ` +
    `&copy; ${link('https://www.openstreetmap.org/copyright', 'OpenStreetMap')}`,
  `Weather ${link('https://open-meteo.com/', 'Open-Meteo')} ` +
    `(${link('https://creativecommons.org/licenses/by/4.0/', 'CC BY 4.0')}, modified)`,
].join(' | ');
