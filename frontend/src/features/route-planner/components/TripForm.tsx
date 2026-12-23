import {
  Box,
  Button,
  CircularProgress,
  InputAdornment,
  MenuItem,
  Paper,
  TextField,
} from '@mui/material';
import { type FormEvent, memo, useState } from 'react';

import type { FieldErrors } from '../api/client';
import type { CheckpointInterval, Place, RoutePlanRequest } from '../types/route';
import {
  fromLocalInputValue,
  nextFullHour,
  toIsoWithOffset,
  toLocalInputValue,
  zoneAbbreviation,
} from '../utils/time';
import { LocationAutocomplete } from './LocationAutocomplete';

type TripFormProps = {
  onSubmit: (request: RoutePlanRequest) => void;
  submitting: boolean;
  /** Validation messages from the backend, by field. */
  serverErrors?: FieldErrors;
};

type FormErrors = Partial<Record<'origin' | 'destination' | 'departure' | 'load', string>>;

const INTERVALS: CheckpointInterval[] = [10, 25, 50];
const DEFAULT_INTERVAL: CheckpointInterval = 25;
const PAST_TOLERANCE_MS = 15 * 60 * 1000;
/** Same cap as the backend: well above any legal load, only stops typos. */
const MAX_LOAD_LB = 200_000;

export const TripForm = memo(function TripForm({
  onSubmit,
  submitting,
  serverErrors = {},
}: TripFormProps) {
  const [origin, setOrigin] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const [departure, setDeparture] = useState(() => toLocalInputValue(nextFullHour()));
  const [load, setLoad] = useState('');
  const [interval, setSamplingInterval] = useState<CheckpointInterval>(DEFAULT_INTERVAL);
  const [errors, setErrors] = useState<FormErrors>({});
  const [openedAt] = useState(() => new Date());

  const departureDate = fromLocalInputValue(departure);
  const zone = zoneAbbreviation(departureDate ?? openedAt);
  const server = (field: string) => serverErrors[field]?.[0];
  const sameEnds = serverErrors.non_field_errors?.[0];

  function validate(): FormErrors {
    const found: FormErrors = {};
    if (!origin) found.origin = 'Choose a location from the list';
    if (!destination) found.destination = 'Choose a location from the list';
    if (origin && destination && origin.lat === destination.lat && origin.lon === destination.lon) {
      found.destination = 'Destination must be different from the origin';
    }
    if (!departureDate) found.departure = 'Enter a departure date and time';
    else if (departureDate.getTime() < Date.now() - PAST_TOLERANCE_MS) {
      found.departure = "Departure can't be more than 15 minutes in the past";
    }
    const pounds = Number(load);
    if (!load.trim() || !Number.isFinite(pounds) || pounds <= 0) {
      found.load = 'Enter a cargo load greater than 0 lb';
    } else if (pounds > MAX_LOAD_LB) {
      found.load = `Cargo load can't be more than ${MAX_LOAD_LB.toLocaleString('en-US')} lb`;
    }
    return found;
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const found = validate();
    setErrors(found);
    if (Object.keys(found).length > 0 || !origin || !destination || !departureDate) return;
    onSubmit({
      origin,
      destination,
      departure_time: toIsoWithOffset(departureDate),
      load_weight_lb: Number(load),
      checkpoint_interval_miles: interval,
    });
  }

  return (
    <Paper
      component="form"
      noValidate
      onSubmit={handleSubmit}
      aria-label="Trip details"
      sx={{
        p: 2,
        display: 'grid',
        gap: 2,
        alignItems: 'start',
        gridTemplateColumns: {
          xs: '1fr',
          sm: '1fr 1fr',
          md: '1fr 1fr 1fr',
          lg: 'minmax(0,1.35fr) minmax(0,1.35fr) minmax(0,1.15fr) minmax(0,0.8fr) minmax(0,0.6fr) auto',
        },
      }}
    >
      <LocationAutocomplete
        id="origin"
        label="Origin"
        value={origin}
        onChange={(place) => {
          setOrigin(place);
          setErrors((e) => ({ ...e, origin: undefined }));
        }}
        error={errors.origin ?? server('origin')}
      />
      <LocationAutocomplete
        id="destination"
        label="Destination"
        value={destination}
        onChange={(place) => {
          setDestination(place);
          setErrors((e) => ({ ...e, destination: undefined }));
        }}
        error={errors.destination ?? server('destination') ?? sameEnds}
      />
      <TextField
        id="departure"
        label={`Departure (${zone})`}
        type="datetime-local"
        size="small"
        required
        value={departure}
        onChange={(event) => {
          setDeparture(event.target.value);
          setErrors((e) => ({ ...e, departure: undefined }));
        }}
        error={Boolean(errors.departure ?? server('departure_time'))}
        helperText={errors.departure ?? server('departure_time')}
        slotProps={{ inputLabel: { shrink: true } }}
      />
      <TextField
        id="load"
        label="Cargo load"
        type="number"
        size="small"
        required
        placeholder="32000"
        value={load}
        onChange={(event) => {
          setLoad(event.target.value);
          setErrors((e) => ({ ...e, load: undefined }));
        }}
        error={Boolean(errors.load ?? server('load_weight_lb'))}
        helperText={errors.load ?? server('load_weight_lb')}
        slotProps={{
          input: { endAdornment: <InputAdornment position="end">lb</InputAdornment> },
          htmlInput: { min: 1, max: MAX_LOAD_LB, step: 100, inputMode: 'numeric' },
        }}
      />
      <TextField
        id="sampling"
        select
        label="Sampling"
        size="small"
        value={interval}
        onChange={(event) => setSamplingInterval(Number(event.target.value) as CheckpointInterval)}
        helperText={server('checkpoint_interval_miles')}
      >
        {INTERVALS.map((miles) => (
          <MenuItem key={miles} value={miles}>
            Every {miles} mi
          </MenuItem>
        ))}
      </TextField>
      <Box
        sx={{ display: 'flex', alignItems: 'flex-start', gridColumn: { sm: 'span 2', md: 'auto' } }}
      >
        <Button
          type="submit"
          variant="contained"
          disabled={submitting}
          fullWidth
          sx={{ height: 40, px: 3, whiteSpace: 'nowrap' }}
          startIcon={submitting ? <CircularProgress size={16} color="inherit" /> : undefined}
        >
          {submitting ? 'Analyzing…' : 'Analyze Routes'}
        </Button>
      </Box>
    </Paper>
  );
});
