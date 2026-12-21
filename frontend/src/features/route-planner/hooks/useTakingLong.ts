import { useEffect, useState } from 'react';

/** True once `active` has stayed true for `afterMs` (used to explain long waits). */
export function useTakingLong(active: boolean, afterMs = 8000): boolean {
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (!active) return;
    const timer = window.setTimeout(() => setLate(true), afterMs);
    return () => {
      window.clearTimeout(timer);
      setLate(false);
    };
  }, [active, afterMs]);
  return active && late;
}
