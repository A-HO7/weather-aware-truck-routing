import { Chip } from '@mui/material';

import { STATUS_LABELS, type RouteStatus } from '../../utils/routeInsights';
import { RISK_COLORS } from '../../utils/risk';

const NO_TRAVEL_COLOR = RISK_COLORS[4];

/** Route status only (never mixed with risk): Recommended / Alternative / Ineligible. */
export function StatusBadge({ status }: { status: RouteStatus }) {
  const label = STATUS_LABELS[status];
  if (status === 'recommended') {
    return <Chip size="small" color="primary" label={label} sx={{ height: 22, fontSize: 11 }} />;
  }
  if (status === 'ineligible') {
    return (
      <Chip
        size="small"
        label={label}
        sx={{ height: 22, fontSize: 11, bgcolor: NO_TRAVEL_COLOR, color: 'common.white' }}
      />
    );
  }
  return <Chip size="small" variant="outlined" label={label} sx={{ height: 22, fontSize: 11 }} />;
}
