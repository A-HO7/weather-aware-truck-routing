import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { ApiError } from '../api/client';
import { searchPlaces } from '../api/routePlannerApi';

export const MIN_QUERY_LENGTH = 3;
const DEBOUNCE_MS = 300;

/**
 * Place suggestions for the text typed so far.
 *
 * Requests start 300 ms after typing stops and only from 3 characters. When the
 * text changes, the previous request is cancelled (TanStack Query aborts it once no
 * component needs it), and results are kept per query so repeats cost nothing.
 */
export function useGeocode(text: string) {
  const query = useDebouncedValue(text.trim(), DEBOUNCE_MS);
  const enabled = query.length >= MIN_QUERY_LENGTH;

  const result = useQuery({
    queryKey: ['geocode', query.toLowerCase()],
    queryFn: ({ signal }) => searchPlaces(query, signal),
    enabled,
    staleTime: 10 * 60 * 1000,
    placeholderData: keepPreviousData,
    retry: (failures, error) => failures < 1 && error instanceof ApiError && error.isTransient,
  });

  return {
    results: enabled ? (result.data ?? []) : [],
    isSearching: enabled && result.isFetching,
    error: enabled ? result.error : null,
    /** True while the typed text has not been searched yet (debounce pending). */
    isWaiting: text.trim() !== query,
    canSearch: enabled,
  };
}

function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}
