import PlaceOutlined from '@mui/icons-material/PlaceOutlined';
import { Autocomplete, Box, CircularProgress, TextField, Typography } from '@mui/material';
import { useState } from 'react';

import { MIN_QUERY_LENGTH, useGeocode } from '../hooks/useGeocode';
import type { GeocodeResult, Place } from '../types/route';

type LocationAutocompleteProps = {
  id: string;
  label: string;
  value: Place | null;
  onChange: (place: Place | null) => void;
  error?: string;
  disabled?: boolean;
};

/**
 * Place search backed by `GET /api/v1/geocode/`. Only a chosen suggestion counts as
 * a value, so the backend always receives exact coordinates.
 */
export function LocationAutocomplete({
  id,
  label,
  value,
  onChange,
  error,
  disabled,
}: LocationAutocompleteProps) {
  const [inputValue, setInputValue] = useState(value?.label ?? '');
  // While a chosen place's label is shown, don't search for it again.
  const searchText = value && inputValue === value.label ? '' : inputValue;
  const { results, isSearching, isWaiting, canSearch, error: searchError } = useGeocode(searchText);

  const options: Place[] =
    value && !results.some((r) => sameLabel(r, value)) ? [value, ...results] : results;

  let noOptionsText = `Type at least ${MIN_QUERY_LENGTH} characters`;
  if (searchError) noOptionsText = 'Place search is unavailable. Try again shortly.';
  else if (canSearch && (isSearching || isWaiting)) noOptionsText = 'Searching…';
  else if (canSearch) noOptionsText = 'No matching location';

  return (
    <Autocomplete<Place>
      id={id}
      options={options}
      value={value}
      inputValue={inputValue}
      onInputChange={(_event, text) => setInputValue(text)}
      onChange={(_event, place) => onChange(place)}
      getOptionLabel={(option) => option.label}
      isOptionEqualToValue={(option, selected) => sameLabel(option, selected)}
      filterOptions={(x) => x} // the server already filtered
      noOptionsText={noOptionsText}
      loading={canSearch && isSearching}
      disabled={disabled}
      autoHighlight
      renderOption={(props, option) => {
        const { key, ...rest } = props;
        return (
          <Box
            component="li"
            key={key}
            {...rest}
            sx={{ display: 'flex', gap: 1, alignItems: 'center' }}
          >
            <PlaceOutlined fontSize="small" color="action" />
            <Box>
              <Typography variant="body2">{option.label}</Typography>
              {'kind' in option && (
                <Typography variant="caption" color="text.secondary">
                  {kindLabel((option as GeocodeResult).kind)}
                </Typography>
              )}
            </Box>
          </Box>
        );
      }}
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          required
          size="small"
          placeholder="City or address"
          error={Boolean(error)}
          helperText={error}
          slotProps={{
            ...params.slotProps,
            input: {
              ...params.slotProps.input,
              endAdornment: (
                <>
                  {canSearch && isSearching ? <CircularProgress color="inherit" size={16} /> : null}
                  {params.slotProps.input.endAdornment}
                </>
              ),
            },
          }}
        />
      )}
    />
  );
}

function sameLabel(a: Place, b: Place): boolean {
  return a.label === b.label && a.lat === b.lat && a.lon === b.lon;
}

const KIND_LABELS: Record<GeocodeResult['kind'], string> = {
  region: 'City or region',
  address: 'Address',
  street: 'Street',
  place: 'Place',
};

function kindLabel(kind: GeocodeResult['kind']): string {
  return KIND_LABELS[kind] ?? '';
}
