import type { SxProps, Theme } from '@mui/material';

/**
 * Shared look of everything floating over the map (toolbar, legend, hour label,
 * status): frosted white, so the map stays faintly visible behind it.
 */
export const floatingPanelSx: SxProps<Theme> = {
  position: 'absolute',
  zIndex: 1000,
  bgcolor: 'rgba(255, 255, 255, 0.86)',
  backdropFilter: 'blur(8px)',
  border: '1px solid rgba(255, 255, 255, 0.7)',
  borderRadius: '10px',
  boxShadow: '0 4px 16px rgba(20, 47, 56, 0.12)',
};
