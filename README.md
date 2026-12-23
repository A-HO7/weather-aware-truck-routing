# weather-aware-truck-routing
React + Django app that recommends the safest truck route using weather forecasts, load weight and travel time.

## Assumptions and limits

- **Arrival times follow TomTom's truck travel times.** Each checkpoint's ETA is interpolated between the timed steps TomTom returns, so the truck is slower in cities and faster on highways. If a route has no timed steps, the ETA falls back to an even speed over the whole trip.
- **No rest breaks.** Travel times are continuous driving time. US hours-of-service rules (an 11-hour driving limit and a 30-minute break after 8 hours) are not modelled, so ETAs on long trips are earlier than a real driver would arrive.
- **Truck routing only.** Routes come from TomTom with `travelMode=truck`. Mapbox was considered as a fallback but not used, because its standard profiles are for cars and do not respect truck restrictions.
- **Weather API limits.** Open-Meteo's free tier counts every location as one call. The backend keeps a shared budget below the free limits (per minute, hour and day) and returns a clear "try again shortly" message when it is used up. Very long trips at 10-mile spacing are refused with a request to choose 25 or 50 miles.
- **Weather grid.** Route checkpoints are snapped to a ~1 km grid, finer than the ~3 km weather model used for the US, so nearby requests can share forecasts without changing the result. The corridor heatmap uses a coarser grid to save calls.
- **Two different weather times.** Route risk uses the weather at each checkpoint at the truck's estimated arrival time. The heatmap slider shows the whole corridor at one moment (departure + 0–48 hours) and never changes the recommendation.
- **Heatmap cells and gaps.** The heatmap draws each forecast as the exact weather cell it applies to (0.1°, about 7 × 5 miles), never a bigger shape. It uses at most 150 cells per trip to stay inside Open-Meteo's free limits. Short trips get every cell along the road (and one cell to each side on very short ones), so there are no gaps. Long trips cannot: a cross-country trip spreads its 150 cells about 70 miles apart, and the space between them is shown empty because it was not sampled. Zoomed out, cells are drawn at least 24 px wide and softly blurred so they blend into a smooth band along the route; zoom in and the blur fades away, showing each true cell and the gaps. See [docs/DECISIONS.md](docs/DECISIONS.md#why-the-heatmap-has-gaps-on-long-trips).

Weather data by [Open-Meteo](https://open-meteo.com) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

## Ideas for later (not built)

- **Send the chosen route to navigation.** A "Download GPX" button for truck GPS units (TomTom MyDrive and GO Expert, Garmin dēzl, Rand McNally can import GPX routes), and an "Open in Google Maps" link with the start, destination and a few points along the route. Google Maps routes for cars, so that link would need a clear "check truck restrictions" warning. Left out because the assessment asks for correctness and clarity over extra features. Details in [docs/DECISIONS.md](docs/DECISIONS.md#15-ideas-for-later-not-built).

## Deployment (Vercel)

The React app and the Django API are deployed as one Vercel project (`vercel.json`): requests to `/api/*` go to Django, everything else to the React app, so both share one address.

1. Import the GitHub repository into Vercel (project root: the repository root).
2. Add **Upstash Redis** from the Vercel Marketplace (free plan, region US East). It sets `REDIS_URL`, which the backend uses for rate limits and the weather-call budget shared by all backend copies.
3. In the project's environment variables, set `DJANGO_SECRET_KEY` (a long random value) and `TOMTOM_API_KEY`.
4. Deploy and open `/api/v1/health/`.
5. Optional but recommended: in **Firewall → Rules**, add one rate-limit rule for paths starting with `/api/` (for example 60 requests per 60 seconds per IP, action 429). It blocks floods before they reach the backend.

Local development: run `python manage.py runserver` in `backend/` and `npm run dev` in `frontend/`; Vite forwards `/api` to Django on port 8000. Without `REDIS_URL`, limits are kept in memory.
