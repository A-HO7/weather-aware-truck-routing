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

/** Squared distance in degrees, good enough to compare nearby points. */
function gap2(a: LonLat, b: LonLat): number {
  const dx = a[0] - b[0];
  const dy = a[1] - b[1];
  return dx * dx + dy * dy;
}

const BADGE_CANDIDATES = 40;

/**
 * Where to put each route's letter badge: the point in the middle 70% of the route
 * that is farthest from every other route, so badges sit on the part of the road
 * that is only that route's and never stack on top of each other.
 */
export function badgePositions(routes: RouteOption[]): Record<string, L.LatLngTuple> {
  const stride = (line: LonLat[]) => Math.max(1, Math.floor(line.length / 200));
  const thinned = routes.map(({ geometry: { coordinates: line } }) =>
    line.filter((_, i) => i % stride(line) === 0),
  );
  return Object.fromEntries(
    routes.map((route, index) => {
      const line = route.geometry.coordinates;
      let best = line[Math.floor(line.length / 2)];
      let bestGap = -1;
      for (let k = 0; k <= BADGE_CANDIDATES; k += 1) {
        const point = line[Math.floor((line.length - 1) * (0.15 + (0.7 * k) / BADGE_CANDIDATES))];
        let nearest = Infinity;
        thinned.forEach((other, j) => {
          if (j === index) return;
          for (const p of other) nearest = Math.min(nearest, gap2(point, p));
        });
        if (nearest > bestGap) {
          bestGap = nearest;
          best = point;
        }
      }
      return [route.id, toLatLng(best)];
    }),
  );
}
