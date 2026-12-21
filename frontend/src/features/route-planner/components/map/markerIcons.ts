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
