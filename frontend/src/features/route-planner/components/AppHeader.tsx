import CalendarTodayOutlined from '@mui/icons-material/CalendarTodayOutlined';
import { Box, Chip, CircularProgress, Typography } from '@mui/material';

import type { ApiStatus } from '../hooks/useHealth';
import { formatDate } from '../utils/time';

type AppHeaderProps = {
  apiStatus: ApiStatus;
  /** Departure date once a plan exists, otherwise today. */
  tripDate: Date | string;
};

const STATUS_TEXT: Record<ApiStatus, string> = {
  checking: 'API: checking…',
  waking: 'API: waking up…',
  connected: 'API: connected',
  unreachable: 'API: unreachable',
};

const STATUS_DOT: Record<ApiStatus, string> = {
  checking: 'grey.400',
  waking: 'warning.light',
  connected: 'success.light',
  unreachable: 'error.light',
};

const headerChipSx = {
  color: 'common.white',
  borderColor: 'rgba(255,255,255,0.3)',
  '& .MuiChip-icon': { color: 'common.white' },
};

export function AppHeader({ apiStatus, tripDate }: AppHeaderProps) {
  return (
    <Box
      component="header"
      sx={{
        bgcolor: 'brand.navy',
        color: 'common.white',
        px: { xs: 2, md: 3 },
        pt: 2.5,
        pb: 7,
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        gap: 1.5,
      }}
    >
      <Box>
        <Typography variant="h1" component="h1">
          Weather-Aware Truck Routing System
        </Typography>
        <Typography variant="body2" sx={{ opacity: 0.8, mt: 0.5 }}>
          Weather intelligence for smarter route decisions
        </Typography>
      </Box>
      <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
        <Chip
          variant="outlined"
          role="status"
          aria-live="polite"
          icon={
            apiStatus === 'checking' || apiStatus === 'waking' ? (
              <CircularProgress size={12} sx={{ color: 'common.white', ml: '8px !important' }} />
            ) : (
              <Box
                component="span"
                sx={{
                  width: 8,
                  height: 8,
                  borderRadius: '50%',
                  bgcolor: STATUS_DOT[apiStatus],
                  ml: '10px !important',
                }}
              />
            )
          }
          label={STATUS_TEXT[apiStatus]}
          sx={headerChipSx}
        />
        <Chip
          variant="outlined"
          icon={<CalendarTodayOutlined sx={{ fontSize: 16 }} />}
          label={formatDate(tripDate)}
          sx={headerChipSx}
        />
      </Box>
    </Box>
  );
}
