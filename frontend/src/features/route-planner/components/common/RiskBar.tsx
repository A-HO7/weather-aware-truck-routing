import { Box, Tooltip } from '@mui/material';

import { formatPercent, formatRiskMiles } from '../../utils/format';
import { RISK_COLORS, riskCode, riskLabel, type RiskLevel } from '../../utils/risk';

export type RiskBarPart = { level: RiskLevel; value: number; key?: string };

type RiskBarProps = {
  parts: RiskBarPart[];
  height?: number;
  /** Accessible summary of what the bar shows. */
  label: string;
};

/** Horizontal bar split into risk-coloured parts proportional to `value` (miles). */
export function RiskBar({ parts, height = 8, label }: RiskBarProps) {
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  return (
    <Box
      role="img"
      aria-label={label}
      sx={{
        display: 'flex',
        height,
        borderRadius: height / 2,
        overflow: 'hidden',
        bgcolor: 'divider',
      }}
    >
      {total > 0 &&
        parts
          .filter((part) => part.value > 0)
          .map((part, i) => (
            <Tooltip
              key={part.key ?? `${part.level}-${i}`}
              title={`${riskLabel(part.level)}: ${formatRiskMiles(part.value)} (${formatPercent(part.value / total)})`}
              disableInteractive
            >
              <Box sx={{ flexGrow: part.value, bgcolor: RISK_COLORS[riskCode(part.level)] }} />
            </Tooltip>
          ))}
    </Box>
  );
}
