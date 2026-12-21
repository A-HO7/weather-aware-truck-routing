import L from 'leaflet';

import type { LonLat, RouteOption } from '../../types/route';

/** GeoJSON [lon, lat] → Leaflet [lat, lon]. */
export function toLatLng([lon, lat]: LonLat): L.LatLngTuple {
  return [lat, lon];
}

export function toLatLngs(coordinates: LonLat[]): L.LatLngTuple[] {
  return coordinates.map(toLatLng);
}

/** Bounds covering every route, or null when there are none. */
export function routesBounds(routes: RouteOption[]): L.LatLngBounds | null {
  const points = routes.flatMap((route) => route.geometry.coordinates.map(toLatLng));
  return points.length > 0 ? L.latLngBounds(points) : null;
}
