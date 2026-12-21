import { Box, Paper, Typography, type SxProps, type Theme } from '@mui/material';
import type { ReactNode } from 'react';

type PanelProps = {
  title?: string;
  action?: ReactNode;
  children: ReactNode;
  sx?: SxProps<Theme>;
  /** Id of the heading, for aria-labelledby on the region. */
  id?: string;
};

/** White card with an optional title row, used by every dashboard region. */
export function Panel({ title, action, children, sx, id }: PanelProps) {
  const headingId = id ? `${id}-title` : undefined;
  return (
    <Paper
      component="section"
      aria-labelledby={headingId}
      sx={[
        { p: 2, display: 'flex', flexDirection: 'column', minWidth: 0 },
        ...(Array.isArray(sx) ? sx : [sx]),
      ]}
    >
      {(title || action) && (
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 1,
            mb: 1.5,
          }}
        >
          {title && (
            <Typography id={headingId} variant="h2" component="h2">
              {title}
            </Typography>
          )}
          {action}
        </Box>
      )}
      {children}
    </Paper>
  );
}
