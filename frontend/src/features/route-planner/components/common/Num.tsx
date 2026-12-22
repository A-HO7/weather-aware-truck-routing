import { Typography, type TypographyProps } from '@mui/material';

/** Distances, durations and times, with evenly spaced digits so columns line up. */
export function Num(props: TypographyProps) {
  return <Typography variant="numeric" {...props} />;
}
