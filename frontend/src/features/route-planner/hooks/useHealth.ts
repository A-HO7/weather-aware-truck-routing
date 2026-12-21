import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { getHealth } from '../api/routePlannerApi';

export type ApiStatus = 'checking' | 'waking' | 'connected' | 'unreachable';

/** A first check slower than this means the server was starting up. */
const WAKING_AFTER_MS = 3000;

/** Real API status from `GET /api/v1/health/`, checked once on load. */
export function useApiStatus(): ApiStatus {
  const query = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
    retry: 1,
    staleTime: Infinity,
  });
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    if (!query.isPending) return;
    const timer = window.setTimeout(() => setSlow(true), WAKING_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, [query.isPending]);

  if (query.isSuccess) return 'connected';
  if (query.isError) return 'unreachable';
  return slow ? 'waking' : 'checking';
}
