import { useCallback, useEffect, useState, type Dispatch, type SetStateAction } from 'react';

import { FORECAST_HOURS } from '../utils/heatmap';

const PLAY_STEP_MS = 600;

/**
 * Plays the forecast hour by hour, for both the map's and the timeline's Play
 * buttons. It stops at +48h, and whenever there is no heatmap to show.
 */
export function useForecastPlayback(
  hour: number,
  setHour: Dispatch<SetStateAction<number>>,
  ready: boolean,
) {
  const [playing, setPlaying] = useState(false);
  const isPlaying = playing && ready;

  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(() => {
      setHour((current) => Math.min(current + 1, FORECAST_HOURS));
    }, PLAY_STEP_MS);
    return () => window.clearInterval(timer);
  }, [isPlaying, setHour]);

  // Stop at the end of the forecast.
  if (isPlaying && hour >= FORECAST_HOURS) setPlaying(false);

  const atEnd = hour >= FORECAST_HOURS;
  const toggle = useCallback(() => {
    if (!isPlaying && atEnd) setHour(0);
    setPlaying(!isPlaying);
  }, [isPlaying, atEnd, setHour]);
  const stop = useCallback(() => setPlaying(false), []);

  return { playing: isPlaying, toggle, stop };
}
