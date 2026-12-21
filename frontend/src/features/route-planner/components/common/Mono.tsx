import { Typography, type TypographyProps } from '@mui/material';

/** Monospace text for distances, ETAs, and measurements. */
export function Mono(props: TypographyProps) {
  return <Typography variant="mono" {...props} />;
}
