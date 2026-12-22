import L from 'leaflet';

/**
 * Start and destination icons. The SVG is static (no user data), so building it as
 * a string is safe; place names are shown in React tooltips, never in HTML strings.
 */

export function startIcon(color: string): L.DivIcon {
  return L.divIcon({
    className: 'map-endpoint-icon',
    iconSize: [26, 34],
    iconAnchor: [13, 33],
    tooltipAnchor: [0, -30],
    html: `<svg width="26" height="34" viewBox="0 0 26 34" aria-hidden="true">
      <path d="M13 1C6.4 1 1 6.3 1 12.8 1 22 13 33 13 33s12-11 12-20.2C25 6.3 19.6 1 13 1z"
        fill="${color}" stroke="#FFFFFF" stroke-width="2"/>
      <circle cx="13" cy="12.5" r="4.5" fill="#FFFFFF"/>
    </svg>`,
  });
}

export function destinationIcon(color: string): L.DivIcon {
  return L.divIcon({
    className: 'map-endpoint-icon',
    iconSize: [28, 32],
    iconAnchor: [5, 31],
    tooltipAnchor: [8, -28],
    html: `<svg width="28" height="32" viewBox="0 0 28 32" aria-hidden="true">
      <rect x="3.5" y="2" width="3" height="29" rx="1.5" fill="${color}" stroke="#FFFFFF" stroke-width="1"/>
      <path d="M6.5 3h18l-4.5 6 4.5 6h-18z" fill="${color}" stroke="#FFFFFF" stroke-width="1.5"
        stroke-linejoin="round"/>
    </svg>`,
  });
}

export type BadgeLook = { fill: string; text: string; ring: string };

/**
 * Round route-letter badge ("A", "B", "C") drawn on each route line. Only a single
 * capital letter is ever put into the HTML (see routeLetter), never server text.
 */
export function routeBadgeIcon(letter: string, look: BadgeLook): L.DivIcon {
  return L.divIcon({
    className: 'map-route-badge',
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    tooltipAnchor: [0, -14],
    html: `<span style="background:${look.fill};color:${look.text};box-shadow:0 0 0 2px ${look.ring},0 2px 6px rgba(20,47,56,.3)">${letter}</span>`,
  });
}

/** "Route B" → "B"; anything unexpected falls back to the route's position. */
export function routeLetter(name: string, index: number): string {
  return /^Route ([A-Z])$/.exec(name)?.[1] ?? String.fromCharCode(65 + (index % 26));
}
