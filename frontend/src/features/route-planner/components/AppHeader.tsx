import CalendarTodayOutlined from '@mui/icons-material/CalendarTodayOutlined';
import { Box, Chip, Typography } from '@mui/material';

type AppHeaderProps = {
  tripDate: Date;
};

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });

export function AppHeader({ tripDate }: AppHeaderProps) {
  return (
    <Box
      component="header"
      sx={{
        bgcolor: 'brand.navy',
        color: '#FFFFFF',
        px: { xs: 2, md: 3 },
        pt: 2.5,
        pb: 7,
        display: 'flex',
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        gap: 2,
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
      <Chip
        icon={<CalendarTodayOutlined sx={{ fontSize: 16 }} />}
        label={dateFormat.format(tripDate)}
        variant="outlined"
        sx={{
          color: '#FFFFFF',
          borderColor: 'rgba(255,255,255,0.3)',
          '& .MuiChip-icon': { color: '#FFFFFF' },
        }}
      />
    </Box>
  );
}
