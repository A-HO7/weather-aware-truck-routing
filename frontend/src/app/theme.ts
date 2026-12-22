import { createTheme } from '@mui/material/styles';
import type { CSSProperties } from 'react';

import { RISK_COLORS } from '../features/route-planner/utils/risk';

const brand = {
  navy: '#183547',
  ink: '#142F38',
  mutedTeal: '#245C60',
  teal: '#398A72',
  background: '#F2F4F3',
  surface: '#FFFFFF',
  border: '#E3E8E6',
  /** Neutral line under every route's risk colours on the map. */
  routeCasing: '#4F5F66',
  /** Soft wash behind the selected route card. */
  selectedWash: '#EAF3F0',
};

declare module '@mui/material/styles' {
  interface Palette {
    brand: typeof brand;
    risk: typeof RISK_COLORS;
  }
  interface PaletteOptions {
    brand?: typeof brand;
    risk?: typeof RISK_COLORS;
  }
  interface TypographyVariants {
    numeric: CSSProperties;
  }
  interface TypographyVariantsOptions {
    numeric?: CSSProperties;
  }
}

declare module '@mui/material/Typography' {
  interface TypographyPropsVariantOverrides {
    numeric: true;
  }
}

export const theme = createTheme({
  palette: {
    primary: { main: brand.teal, dark: brand.mutedTeal, contrastText: '#FFFFFF' },
    secondary: { main: brand.navy },
    background: { default: brand.background, paper: brand.surface },
    text: { primary: brand.ink, secondary: '#4E636B' },
    divider: brand.border,
    brand,
    risk: RISK_COLORS,
  },
  shape: { borderRadius: 12 },
  // Desktop layout from 1280 px, tablet from 900 px (see the UI prompt).
  breakpoints: { values: { xs: 0, sm: 600, md: 900, lg: 1280, xl: 1600 } },
  spacing: 8,
  typography: {
    fontFamily: '"Inter", system-ui, -apple-system, "Segoe UI", sans-serif',
    h1: { fontSize: '1.5rem', fontWeight: 700, letterSpacing: '-0.01em' },
    h2: { fontSize: '1.0625rem', fontWeight: 600, letterSpacing: '-0.005em' },
    h3: { fontSize: '0.9375rem', fontWeight: 600 },
    body2: { fontSize: '0.8125rem' },
    caption: { fontSize: '0.75rem' },
    button: { textTransform: 'none', fontWeight: 600 },
    // Same font as the text, with equal-width digits so numbers line up in columns.
    numeric: { fontSize: '0.8125rem', fontWeight: 500, fontVariantNumeric: 'tabular-nums' },
  },
  components: {
    MuiPaper: {
      defaultProps: { elevation: 0 },
      styleOverrides: {
        // Hairline border plus a very soft shadow: panels lift off the page without heavy boxes.
        root: {
          border: `1px solid ${brand.border}`,
          boxShadow: '0 1px 2px rgba(20, 47, 56, 0.04), 0 4px 12px rgba(20, 47, 56, 0.04)',
        },
      },
    },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: { root: { borderRadius: 8 } },
    },
    MuiChip: {
      styleOverrides: { root: { fontWeight: 600 } },
    },
    MuiTypography: {
      defaultProps: { variantMapping: { numeric: 'span' } },
    },
  },
});
