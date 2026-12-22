import ExpandLess from '@mui/icons-material/ExpandLess';
import ExpandMore from '@mui/icons-material/ExpandMore';
import { Box, ButtonBase, Collapse, Paper, Typography } from '@mui/material';
import { useId, useState } from 'react';

import { RISK_CODES, RISK_COLORS, RISK_LABELS } from '../../utils/risk';
import { RiskDot } from '../common/RiskDot';
import { floatingPanelSx } from './floatingPanel';

/**
 * Risk Levels legend, folded into one small button so it does not cover the map.
 * The button shows the five risk colours, so the scale is readable even when closed.
 */
export function MapLegend() {
  const [open, setOpen] = useState(false);
  const contentId = useId();

  return (
    <Paper sx={{ ...floatingPanelSx, position: 'static', overflow: 'hidden' }}>
      <ButtonBase
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls={contentId}
        sx={{ px: 1.25, py: 0.75, gap: 1, width: '100%', justifyContent: 'space-between' }}
      >
        <Typography variant="caption" sx={{ fontWeight: 600 }}>
          Risk levels
        </Typography>
        <Box aria-hidden sx={{ display: 'flex', gap: 0.375 }}>
          {RISK_CODES.map((code) => (
            <RiskDot key={code} code={code} size={8} />
          ))}
        </Box>
        {open ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />}
      </ButtonBase>
      <Collapse in={open}>
        <Box id={contentId} sx={{ px: 1.25, pb: 1.25 }}>
          <LegendContent />
        </Box>
      </Collapse>
    </Paper>
  );
}

function LegendContent() {
  return (
    <Box>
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
              borderRadius: '2px',
              bgcolor: RISK_COLORS[0],
              opacity: 0.7,
            }}
          />
          <Typography variant="caption">Weather cell (~7 × 5 mi)</Typography>
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Box
            aria-hidden
            sx={{
              width: 14,
              height: 14,
              borderRadius: '50%',
              display: 'grid',
              placeItems: 'center',
              fontSize: 9,
              fontWeight: 700,
              bgcolor: 'brand.navy',
              color: 'common.white',
            }}
          >
            A
          </Box>
          <Typography variant="caption">Route letter (click to select)</Typography>
        </Box>
      </Box>
    </Box>
  );
}
