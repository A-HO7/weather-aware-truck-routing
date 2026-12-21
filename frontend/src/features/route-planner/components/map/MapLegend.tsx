import { Box, Button, Collapse, Paper, Typography } from '@mui/material';
import { useState } from 'react';

import { RISK_CODES, RISK_COLORS, RISK_LABELS } from '../../utils/risk';
import { RiskDot } from '../common/RiskDot';

/** Risk Levels legend; on small screens it collapses behind one button. */
export function MapLegend({ compact }: { compact: boolean }) {
  const [open, setOpen] = useState(false);
  const content = <LegendContent />;

  if (!compact) {
    return <Paper sx={{ p: 1.25, minWidth: 150 }}>{content}</Paper>;
  }
  return (
    <Paper sx={{ p: 0.5 }}>
      <Button size="small" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        Legend
      </Button>
      <Collapse in={open}>
        <Box sx={{ p: 0.75 }}>{content}</Box>
      </Collapse>
    </Paper>
  );
}

function LegendContent() {
  return (
    <Box>
      <Typography variant="h3" component="h3" sx={{ mb: 0.75 }}>
        Risk levels
      </Typography>
      <Box component="ul" sx={{ listStyle: 'none', m: 0, p: 0, display: 'grid', gap: 0.5 }}>
        {RISK_CODES.map((code) => (
          <Box component="li" key={code} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <RiskDot code={code} />
            <Typography variant="caption">{RISK_LABELS[code]}</Typography>
          </Box>
        ))}
      </Box>
      <Box sx={{ borderTop: 1, borderColor: 'divider', mt: 1, pt: 1, display: 'grid', gap: 0.5 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Box
            aria-hidden
            sx={{
              width: 11,
              height: 11,
              borderRadius: '50%',
              bgcolor: RISK_COLORS[0],
              border: '2px solid',
              borderColor: 'common.white',
              boxShadow: (t) => `0 0 0 1px ${t.palette.divider}`,
            }}
          />
          <Typography variant="caption">Checkpoint (truck ETA)</Typography>
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Box
            aria-hidden
            sx={{
              width: 12,
              height: 12,
              borderRadius: '50%',
              bgcolor: RISK_COLORS[0],
              opacity: 0.35,
            }}
          />
          <Typography variant="caption">Corridor heatmap sample</Typography>
        </Box>
      </Box>
    </Box>
  );
}
