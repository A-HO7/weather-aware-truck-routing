import { Box } from '@mui/material';

import { RISK_COLORS, type RiskCode } from '../../utils/risk';

type RiskDotProps = { code: RiskCode; size?: number };

/** Small risk-coloured dot. Always shown next to a text label, never alone. */
export function RiskDot({ code, size = 10 }: RiskDotProps) {
  return (
    <Box
      component="span"
      aria-hidden
      sx={{
        display: 'inline-block',
        flexShrink: 0,
        width: size,
        height: size,
        borderRadius: '50%',
        bgcolor: RISK_COLORS[code],
      }}
    />
  );
}
