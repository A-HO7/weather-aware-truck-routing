# Decision log

This file records what was built, the options that were considered, and why each choice was made. It covers the work up to the end of the backend phase (20 December 2026).

## 1. Current status

| Area | Status |
|---|---|
| Risk rules (weather + load) | Done, tested |
| Route risk miles, average risk, recommendation | Done, tested |
| Truck routing (TomTom), 3 route options | Done, tested, verified live |
| Checkpoints every 10 / 25 / 50 miles with ETAs | Done, tested, verified live |
| Weather per checkpoint (Open-Meteo) | Done, tested, verified live |
| `POST /api/v1/route-plans/`, `GET /api/v1/geocode/`, `GET /api/v1/health/` | Done, tested |
| Security hardening and API-quota protection | Done, tested |
| React app shell (theme, header, layout) | Done |
| Trip form, route cards, map, checkpoint details, risk profile | Done, checked in a browser (desktop, tablet, phone) |
| Corridor heatmap with 0–48 h slider (`POST /api/v1/route-plans/heatmap/`) | Done, tested, checked in a browser and live |
| Hosting on Vercel (frontend + backend) with Upstash Redis | Deployed, verified live |

Backend: 289 automated tests, all passing; `ruff` lint clean; `pip-audit` and `npm audit` report no known vulnerabilities.

## 2. Architecture

The app is a React frontend and one Django backend, organized in layers:

| Layer | Folder | Job |
|---|---|---|
| API | `planner/api` | Validate input, map errors to clear HTTP replies, rate limits |
| Services | `planner/services` | `TripPlanningService` runs the steps: routes → checkpoints → weather → risk → ranking |
| Domain | `planner/domain` | Pure logic with no network: risk rules, sampling, ETAs, ranking |
| Integrations | `planner/integrations` | TomTom and Open-Meteo clients: retries, caching, parsing |

**Why:** the logic that is 40% of the grade (risk, ETAs, ranking) has no network code in it, so it is fully unit-tested with exact numbers. Providers sit behind small interfaces (`RoutingProvider`, `WeatherProvider`), so tests use fakes and a provider can be swapped without touching the logic.

**Considered and rejected:**
- **Separate microservices:** too much setup for the scope, with no benefit.
- **A database:** every answer is computed from live forecasts, so there is nothing to store. The backend is stateless. This also removes the risk of SQL injection.

## 3. Risk rules

| Decision | Alternative | Why |
|---|---|---|
| **Ranges that don't overlap.** For example, rain Moderate is 0.10 to < 0.25 and High is 0.25 to < 0.50. | Use the table's ranges as written. | The PDF table shares edge values (0.25 in/hr is listed under both Moderate and High). Every value must map to exactly one level, so each boundary value goes to the higher level, and "> 1.00" / "> 3.0" are kept exactly as written for No Travel. |
| **Load rules use "more than":** > 30,000 lb and > 40,000 lb. | ≥ | This follows the PDF's wording ("> 30,000 lb"). |
| **Load rules only change the wind level.** 45–54 mph with > 30,000 lb becomes No Travel; 35–44 mph with > 40,000 lb becomes Severe. | Apply load to rain and snow too. | The PDF ties the load rules to wind speeds only. |
| **A checkpoint's risk is the worst of wind, rain and snow.** | An average or a combined score. | Safety should not be diluted: one dangerous condition is enough. |
| **Each checkpoint lists its "risk drivers"** (wind, rain, snow, and "load" when the load rule raised the level). | Show only the level. | The driver can see *why* a stretch is risky. |
| **Bad numbers are rejected.** Negative or NaN weather values raise an error. | Treat them as zero. | Hiding bad data could mark a dangerous stretch as safe. |

## 4. Route summary and recommendation

| Decision | Alternative | Why |
|---|---|---|
| **Risk is counted in miles of road, not number of checkpoints.** Each checkpoint covers the stretch closer to it than to any other checkpoint, with boundaries halfway between checkpoints. | Count checkpoints, or let each checkpoint cover the miles ahead of it. | The PDF ranks by "Severe miles". Counting checkpoints gives wrong totals when the last stretch is short. The "halfway" rule makes the stretches add up to exactly the route length, and it lets the destination checkpoint count too. |
| **Strict priority order, no weighted score:** Severe miles → High miles → average risk → travel time. | A weighted score that mixes risk and time. | This is the exact order the PDF lists. A weighted score would need made-up weights and could trade safety for speed. |
| **Values are rounded before comparing** (miles to 0.01, average risk to 4 decimals). | Compare raw floats. | Tiny floating-point noise should never decide between two routes that are really equal. |
| **Average risk is distance-weighted on a 0–3 scale** (Low = 0 … Severe = 3). | Average of checkpoint levels. | It stays consistent with the "miles" approach. |
| **A route with any No Travel miles is never recommended,** but it is still shown, listed after the safer routes and sorted by fewest No Travel miles. | Rank it like the others. | The PDF ranks by Severe and High miles but does not say what to do with No Travel. Recommending a route that crosses "No Travel" weather would be unsafe, so this is a clearly labelled product choice. If every route has No Travel, no route is recommended and the app says why. |
| **The response explains the choice**, for example "Same weather risk; shortest travel time (11h 48m vs 13h 51m)", with a `decided_by` field. | Return only the winning route ID. | The user, and a reviewer, can see which rule decided. |

## 5. Routing

| Decision | Alternatives considered | Why |
|---|---|---|
| **TomTom Routing API with `travelMode=truck` and `vehicleCommercial=true`** | HERE, OpenRouteService `driving-hgv`, Mapbox | TomTom gives truck routes, up to two alternatives in one request, traffic-aware times for the chosen departure, and a free tier. From the documentation we checked: HERE's base-plan terms raise a licensing question for this kind of use; OpenRouteService's hosted service doesn't return alternatives for routes over 100 km; Mapbox has only car profiles, which ignore truck restrictions. |
| **Mapbox is not used as a fallback.** | Keep it as a backup provider. | TomTom works reliably, and a car-only fallback would give routes that may not be legal for trucks. One fewer provider also means less code to maintain. |
| **The cargo weight is not sent as the vehicle weight.** | Send `vehicleWeight`. | The app knows only the cargo weight, not the truck's total or axle weight. Sending cargo weight as vehicle weight would apply the wrong road restrictions. Cargo weight is used in the risk rules, where the PDF puts it. |
| **Three routes:** one request for the fastest route plus 2 alternatives; near-copies removed (≥ 90% shared road); if fewer than 3 different routes remain, one extra "shortest distance" request. That route is labelled in the response. | Make up routes with waypoints, or always show 3 even if they are copies. | Routes that are nearly the same give the driver no real choice, and invented routes could be unrealistic. If only 1 or 2 real routes exist, the app says so instead of pretending. |
| **The departure time is sent to TomTom** (`departAt`). A time in the past (up to 15 minutes allowed) is sent as "now". | Ignore the departure time. | Travel times depend on traffic at that hour. TomTom refuses times in the past. |
| **Route lines are simplified for display**, to about 100 ft of accuracy (12,642 points → ~1,168). | Send every point. | It is far less data for the browser and the map draws faster. All distance and risk calculations still use the full line. |

## 6. Checkpoints and arrival times (ETAs)

| Decision | Alternative | Why |
|---|---|---|
| **Checkpoints at 0, interval, 2 × interval … plus the destination.** The user picks 10, 25 or 50 miles; the default is 25. | Fixed spacing. | The PDF asks for 10 / 25 / 50 miles. 25 is the default because it gives good detail and uses about 100 weather calls per plan, against about 260 at 10 miles (see section 8). All three remain selectable. |
| **ETAs follow TomTom's own travel times.** TomTom returns the running time at each turn instruction (~45 per long route); the ETA is interpolated between them. | Assume an even speed: ETA = departure + (distance ÷ total distance) × total time. | Trucks are slow in cities and fast on highways. On Chicago → New York the even-speed estimate was off by up to 16 minutes, which can pick the wrong forecast hour. The even-speed formula is kept as a fallback if TomTom gives no timing. |
| **Checkpoints sit on the drawn line** at the same fraction of the route as their distance. | Place them by the raw distance on the line. | TomTom's distance and the measured line differ slightly, and this keeps markers exactly on the line. |
| **Rest breaks are not modelled.** | Add US hours-of-service rules (11 h driving limit, 30 min break). | This would be an extra feature, and the PDF asks for "correctness and clarity over extra features". The limit is stated in the README. |

## 7. Weather

| Decision | Alternative | Why |
|---|---|---|
| **Open-Meteo** for forecasts | Paid weather APIs | Free, no key, hourly forecasts, many locations per request, and the units we need (mph, inches). It is credited as CC BY 4.0. |
| **Each value is read at the right hour.** Wind uses the nearest hourly reading. Rain and snow use the hour-long total for the hour the truck is in (Open-Meteo labels each total with the hour it ends). | Use the nearest hour for everything. | Open-Meteo's wind is a reading at that moment, but rain and snow are totals for the hour *ending* at the timestamp. Using the nearest hour would sometimes take the rain from the hour before the truck arrives. |
| **Rain = rain + showers.** | Rain only. | Open-Meteo reports showers separately; leaving them out would under-count rain. |
| **If the forecast doesn't cover a checkpoint's time, or a value is missing, the request fails with a clear message.** | Guess or treat it as zero. | A guessed "Low" on missing data could hide real danger. |
| **Departure must allow a 48-hour forecast window** inside the forecast range. | Allow any date. | The heatmap slider needs 0–48 hours of forecast after departure. |
| **Checkpoint locations are snapped to a ~1 km grid (0.01°)**, so nearby checkpoints share one forecast. | No snapping; or a ~5 km grid (0.05°), which was the first version. | The 5 km grid could move a point into a neighbouring weather-model cell, which matters in mountains. 1 km is finer than the ~3 km model Open-Meteo uses for the US, so results don't change, but repeat and overlapping requests can still share forecasts. |
| **The heatmap uses a coarser grid (0.1°) and at most 150 points.** | 400 points on the checkpoint grid (the first plan). | The heatmap only needs to look right, and each point costs one API call (section 8). |

### Corridor heatmap

| Decision | Alternative | Why |
|---|---|---|
| **A separate request after the routes are shown** (`POST /api/v1/route-plans/heatmap/`) | Put the heatmap in the route-plan response | The route cards never wait for it, and if it fails the routes stay on screen with a "Heatmap unavailable" message and a Retry button. |
| **The browser sends the route lines back** (thinned to at most 300 points each) | Keep the routes on the server, or plan the routes again | The backend has no database, and planning again would cost TomTom calls. The lines are checked strictly: at most 3 routes, 500 points each, 1,500 in total, finite numbers in range, unique ids, and a 64 KB body limit. |
| **The slider shows every sample at the same moment, departure + N hours** | Each sample at the truck's arrival time | That is what route risk already does. The heatmap answers a different question: where is the bad weather at a given time? It never changes the ranking. Both use the same hour-matching and risk rules, including the load rules. |
| **Stations every 3 miles along each route when the budget allows; side rows one cell (6 miles) from the road only while the road row stays gap-free** | Use the route checkpoints; or a fixed grid | 3 miles is less than the narrowest weather cell, so the road row reaches every cell it passes through. Side cells sit right next to the road cells. The service picks the closest spacing that fits the 150-call budget; if three gap-free rows don't fit, it keeps only the road row, so detail along the road wins over width. |
| **One sample per 0.1° weather cell, shared by overlapping routes, reported at the cell's centre** | One sample per route point | Points in the same cell would repeat the same forecast and waste calls. The forecast is fetched for the cell centre and the response gives the cell size, so the map can draw exactly the area the forecast applies to. Each sample lists every route that uses it. |
| **49 small numbers per sample** (risk codes for hours 0–48; 5 = Unknown) | Full wind/rain/snow values per hour | About 28 KB for 140 samples instead of hundreds of KB. A sample with missing data shows Unknown (grey), never Low. |
| **Cells are drawn once on a canvas; the slider only repaints cells whose risk changed, at most once per frame** | Re-create the layer for each hour | Moving the slider never calls the API or re-creates map layers. In the browser test, sweeping all 48 hours, even with a test storm changing colours every hour, caused no frame longer than 50 ms. |
| **Each sample drawn as its true weather cell (a square), on a 70% layer** | Circles sized to overlap into a band; a blurred heatmap | Accuracy first: a square shows exactly the ground the forecast covers. The earlier circles spread one value over up to 36 miles; a density heatmap would add neighbouring values together and blend Low and Severe into colours that are not in the data (zoomed out, a light blur now softens the edges; see section 14). Zoomed out, a cell is drawn at least 24 px wide (a map symbol) so it does not vanish under the route line; on a long trip these symbols touch, and zooming in shows the true cells and the gaps between them. |
| **Heatmap made easy to see** | Faint Low cells under full-width route lines | Low cells are lighter than risky ones but clearly visible (about 50%), so the corridor reads as a band. Moderate and worse get a thin dark edge. While the heatmap is on, route lines are drawn thinner (7 px instead of 11) so the cells under them show. While the slider moves or Play runs, routes and checkpoints fade to 25% ("weather mode") and come back 1.5 s after it stops; the checkpoints use the truck's arrival times, not the slider's hour, so this also keeps the two apart. |
| **The selected route's corridor is drawn on top and stronger; the others are faded** | Show all routes the same | Keeps the map readable where routes overlap, and matches the route cards. |

### Why the heatmap has gaps on long trips

**Short version: a gap means "not sampled", never "safe". Filling the gaps would need several times more weather calls than the free plan allows.**

- Each forecast belongs to one weather cell of 0.1° (about 7 miles north-south and 5 miles east-west in the US). The map draws exactly that cell, so it never shows weather for ground that was not checked.
- One heatmap may use at most **150 cells**. That keeps one trip at a few percent of Open-Meteo's free daily allowance, shared by every user of the app (section 8).
- **Short trips have no gaps.** New York → Washington (three routes, ~770 route-miles) uses 116 cells: every cell along every road.
- **Long trips do.** Key West → Seattle (three routes, ~10,700 route-miles) would need about 2,000 cells for an unbroken line. With 150, the cells are about 67 miles apart. The status line under the slider says so: "150 weather cells · one every 67 mi along the road; gaps are not sampled".
- **Route safety is not affected.** The recommendation uses the route checkpoints (every 10, 25 or 50 miles, at the truck's arrival time), not the heatmap. The heatmap is an extra view of how the weather moves over 48 hours.
- **The trade-off was chosen on purpose.** Bigger circles would hide the gaps but claim weather for up to 36 miles around each point. A smooth blurred picture would invent risk levels between samples. Both look nicer and are less true.
- **How to remove the gaps later:** a paid weather plan (or a higher daily limit) and a larger `HEATMAP_SAMPLE_BUDGET`. The code needs no other change: spacing already shrinks to 3 miles whenever the budget allows.

## 8. Protecting the API and the providers' limits

Open-Meteo's free tier allows about 600 calls a minute, 5,000 an hour and 10,000 a day, and **every location counts as one call**, even inside one request. TomTom's free tier also has a daily limit. The app protects them at several levels:

| Protection | Details |
|---|---|
| Per-user rate limits | 120 requests/min overall, 10 route plans/min, 10 heatmaps/min, 60 place searches/min per IP address |
| Shared caps for everyone | 400 route plans/day, 400 heatmaps/day and 1,500 place searches/day in total, so changing IP address doesn't get around the limits |
| Weather call budget | A shared counter of Open-Meteo locations: 500/min, 4,000/h and 8,000/day, kept below the free limits. Only locations not already cached count. When the budget is used up, the request is refused before reaching Open-Meteo with `503 weather_busy` and a `Retry-After` header. Windows are sliding, so a burst across a minute boundary can't double the rate. |
| Per-request cap | At most 450 weather locations per plan. A very long trip at 10-mile spacing gets `422 too_many_checkpoints` and is asked to use 25 or 50 miles. A heatmap never uses more than 150. |
| Caching | Routes 10 min, weather 15 min, place search 24 h |
| Bounded retries | Only for network errors, 429 and 5xx, with growing waits; 2–3 attempts at most |

**A problem found and fixed:** Django's in-memory cache holds 300 entries by default and silently deletes a third of them when full. One 10-mile plan stores about 260 forecasts, and the rate-limit counters were in the same cache, so heavy use could have erased them. The fix is three separate caches: provider data, per-user rate-limit history, and shared counters (which have fixed keys, so outside traffic can't fill them). A test checks this.

**Shared across backend copies (Redis):** on Vercel the backend runs as several short-lived copies, each with its own memory (section 13). Per-copy counters would let one user get the limit once per copy, so the rate-limit history and the weather budget live in Redis (Upstash), which every copy reads and updates. To keep Redis use low:
- Each limit is first checked in the copy's own memory. A user already over the limit there is refused without any Redis command, so a flood costs nothing.
- Checking stops at the first limit that refuses a request.
- Cached weather and routes stay in each copy's memory, since they only save time.
- If Redis fails (outage, or the free plan's monthly command allowance runs out), the app switches to each copy's own counters for 30 seconds instead of failing, and logs a warning.

**Known limits, accepted for this project:**
- Fallback counters are per copy, so limits are looser while Redis is unavailable.
- Django REST framework's rate limits read and then write their history, so a few requests arriving at exactly the same moment on different copies can slip past a limit. The weather budget uses Redis's atomic counter and has no such gap.
- The host's outgoing IP may be shared with other apps whose Open-Meteo use counts against the same limit.
- Vercel's firewall can add one rate-limit rule on the free plan, which blocks floods before they reach the backend. It is set in the Vercel dashboard (see the README).

**In the frontend:**
- Place search waits until typing stops (~300 ms), starts at 3 characters, and cancels the previous search.
- Results are kept in memory, so the same search isn't sent twice.
- The Analyze button is disabled while a request runs.
- No automatic refetch when the window regains focus.
- Route plans are never retried automatically. Place search and the heatmap retry once at most, only after network or server errors, never after 4xx or 429.
- A heatmap is loaded once per plan and kept; the slider works only on data already loaded.

## 9. Place search (geocoding)

| Decision | Alternative | Why |
|---|---|---|
| **TomTom Search, called only through the backend** (`GET /api/v1/geocode/`) | Call it from the browser; use Nominatim | The API key never reaches the browser. One provider means one key and one set of terms. |
| **US results only; 3–100 printable characters; 5 suggestions** | No limits | It matches the use case (US trucking) and keeps abuse cheap to block. |
| **The user must pick a suggestion** | Accept free text | The backend always gets exact coordinates, so the route starts where the user meant. |

## 10. Security

- **Secrets:** keys only in environment variables; `.env` is git-ignored. Keys never appear in error messages, debug output (`repr`) or logs: a log filter hides any `key=…`, and the HTTP library's request logging, which includes URLs, is turned down. A live run confirmed the key is not in the server log. Tests blank the key, so they can never call a real provider.
- **Input validation:**
  - Only JSON is accepted, with a 2 MB body limit.
  - Numbers must be finite (NaN and Infinity are rejected).
  - Coordinates must be in range, text lengths are limited, and departure times must include a time zone.
  - Origin and destination must be at least 1 mile apart.
  - Cargo load must be above 0 and at most 200,000 lb (far above any legal US load; it only stops typos and nonsense values).
  - Heatmap route lines: at most 3 routes, 500 points each and 1,500 in total; each point a `[lon, lat]` pair of real numbers in range (true/false and text are refused); unique ids; positive length; a 64 KB body limit.
- **Map popups** are built from text nodes, not HTML strings, so no data can inject markup.
- **Errors:** always JSON with a short code and message. No stack traces or provider details are shown to users.
- **HTTP headers:** HTTPS redirect, HSTS, `nosniff`, `X-Frame-Options: DENY`, same-origin referrer and opener policies, and CORS limited to the frontend's address.
- **Page headers (`vercel.json`):** every response, including the React page, gets a Content Security Policy:
  - scripts, fonts and API calls only from the site itself;
  - images only from the site and Esri's map tiles;
  - no plugins, no framing, no other form targets.

  Inline styles are allowed because MUI and Leaflet set them; inline scripts are not. It also sends `nosniff`, `X-Frame-Options: DENY`, a same-origin referrer policy, and a Permissions-Policy that turns off the camera, microphone, location, payment and USB features. A production build was tested in Chrome with these headers: map, satellite view, fonts and heatmap all loaded, with no policy violations.
- **Server:** Vercel's platform limits (4.5 MB request body, function time limit) plus Django's own 2 MB body limit. Vercel's automatic DDoS protection applies to all plans. `DEBUG` is off by default, and the secret key is required in production. Vercel's deployment addresses are allowed automatically; any other `Host` is refused.
- **Real client IP:** Vercel's edge overwrites `X-Forwarded-For` with the visitor's IP, so rate limits key on the real address and a client can't fake one.
- **Dependencies:** exact versions pinned and checked with `pip-audit` and `npm audit`.
- **By design, no login:** the reviewers open a public demo directly, so the rate limits above protect it instead.

## 11. Testing

- 298 backend tests covering:
  - risk boundaries (every edge value) and load rules;
  - risk miles and ranking ties;
  - ETA interpolation and forecast hour matching;
  - near-duplicate route detection;
  - TomTom and Open-Meteo parsing and error handling, using recorded response shapes;
  - API validation and error codes;
  - rate limits, the weather budget and cache separation;
  - secret redaction;
  - corridor geometry (side offsets, bearings), the heatmap budget, shared cells, the 49 risk codes, Unknown for missing data, and heatmap request validation and limits.
- A scripted Chrome run (desktop, tablet and phone sizes) checks the whole flow: place search, form errors, results, route selection, checkpoint and heatmap popups, the slider, layout overflow, console errors, and slow frames while sweeping the slider.
- Tests never call real services. Live checks were run separately and are below.

## 12. Live checks (20 December 2026)

Chicago → New York, departing the next morning, 32,000 lb:

| | Route A (recommended) | Route B | Route C |
|---|---|---|---|
| Main roads | I-80 E · I-90 E | I-70 E · I-76 E | I-90 E · I-94 E |
| Distance | 799 mi | 908 mi | 947 mi |
| Drive time | 11 h 48 m | 13 h 51 m | 14 h 36 m |

- **Recommendation:** all routes were Low risk, so travel time decided (Route A).
- **Speed:** first request about 5 s (mostly waiting for TomTom and Open-Meteo); the same request again 0.3 s (cached); the backend's own processing about 0.25 s.
- **Size:** about 200 KB at 10-mile spacing.
- **Place search:** 0.3–0.7 s.
- **Point cap:** Los Angeles → New York at 10-mile spacing needed 861 weather locations and was refused with the "choose 25 or 50 miles" message, as designed.
- **Heatmap (21 December):** same trip, three routes. 139 samples along the roads every 17.7 miles (three rows would have been too sparse), 6 shared by overlapping routes; 28 KB; 0.4 s, or 0.1 s from cache. The request body was 19 KB.
- **Long trips (22 December):** Key West → Seattle, the longest trip in the lower 48 states, took 34 s in total (TomTom 23 s for the main routes and 8 s for the extra shortest route, weather 2 s), with 287 weather points at 25-mile spacing. Its heatmap used 150 samples, 45 miles apart. The same trip again took 0.3 s from cache.
- **A lesson from testing:** restarting the local server twice within a minute reset its in-memory weather budget, and Open-Meteo itself answered "too many requests". On Vercel the budget lives in Redis and survives restarts.

## 13. Hosting

| Decision | Alternative | Why |
|---|---|---|
| **Frontend and backend in one Vercel project** (Vercel Services): `/api/*` goes to Django, everything else to the React app | Vercel for the frontend and Render for the backend | Render's free server sleeps after 15 idle minutes and takes about a minute to wake, so a reviewer's first click would hang. Vercel starts the backend in about 1–2 s, needs no second account, and serves both from one address, so no cross-site (CORS) setup is needed. Services is a Beta feature; if it causes problems, the fallback is two Vercel projects. |
| **Redis (Upstash, free plan) only for counters** | Everything in Redis, or no Redis | Counters must be shared by all copies (section 8). Cached data only saves time, and putting it in Redis would use up the free plan's 500,000 monthly commands. |
| **Fallback to memory when Redis fails** | Fail the request | The app keeps working; limits are temporarily per copy. |
| **Redis in the same region as the backend** (US East, next to Vercel's default `iad1`) | Any region | Each Redis call crosses the network; the same region keeps it to a few milliseconds. |

## 14. Decisions changed during the work

| First version | Changed to | Reason |
|---|---|---|
| Even-speed ETAs | ETAs from TomTom's timed steps | More accurate in cities and traffic; the data was already in the response |
| 5 km weather grid for checkpoints | 1 km grid (heatmap keeps a coarse grid) | Avoids shifting checkpoint weather, especially in mountains |
| Heatmap budget of 400 points | 150 points | Each point is one Open-Meteo call |
| Rate limits counted requests only | Plus a shared budget of weather calls | One route plan can cost hundreds of weather calls |
| One shared memory cache | Three separate caches | A full cache could erase rate-limit counters |
| Checkpoint spacing required in API | Default 25 miles | Good detail at about 40% of the API cost of 10 miles |
| Mapbox as backup routing | Not used | Car-only routing; TomTom truck routing works |
| Render for the backend, counters in memory | Vercel for everything, counters in Redis | No slow wake-up for reviewers; one account and one address. Several backend copies need shared counters. |
| One extra shortest-distance request when TomTom gave fewer than 3 routes | Extra requests tried in order (eco, shortest, toll-free), stopping at 3 distinct routes; a failed extra request is skipped | Key West → Seattle showed only 2 routes: the shortest route was a near-copy. Asking TomTom for 5 alternatives instead of 2 found no new routes and was up to twice as slow. In live tests eco added a new route for Key West → Seattle and Denver → Phoenix, shortest for Denver → Phoenix, and toll-free for Key West → Seattle. Each extra route is labelled on its card and in the note. Trips where TomTom already gives 3 (Chicago → New York, Dallas → Houston) make no extra requests. |
| Heatmap errors shown only in the timeline panel | Also on the map: "Loading corridor weather…" and "Heatmap unavailable · Retry"; Open-Meteo's own "too many requests" becomes `weather_busy` with a 60 s retry time | A heatmap failure on the live site was easy to miss below the map. The automatic retry now waits the full time the server asks (up to 60 s). |
| Waited 10 s for TomTom, and sent a slow request again | Wait up to 45 s for TomTom routes, and never resend a request that timed out | Long truck routes with alternatives take TomTom longer: New York → Miami 14 s, Key West → Seattle (the longest trip in the lower 48 states) 23 s. New York → Miami was failing with "routing service unavailable". Resending a timed-out request only doubles the wait before the same error. The app now shows "Still working…" after 8 s. Other providers keep the 10 s wait. |
| Every heatmap circle drawn at the same strength | Low circles are faint; Moderate and worse are strong and drawn on top. A label on the map names the hour shown ("Corridor weather at +31h · Dec 23, 09:00") | On a long trip in fair weather the map looked like a band of big green circles, and the few risky spots were easy to miss. A cap on circle size was tried and dropped: with the whole country in view the circles became too small to see behind the route lines. |
| Every checkpoint dot drawn at every zoom | Zoomed out, a Low checkpoint is skipped only if it would sit within 9 px of the last dot drawn; every checkpoint above Low, the first, the last and a focused one are always drawn. Dots are a little smaller below zoom 6 | On a cross-country trip about 140 dots merged into one thick line that hid the route and the heatmap. Zooming in shows them all again, so no data is lost. |
| Forecast slider below the whole page grid | The map and the slider share one column, so the slider always sits right under the map. Clicking an hour on the risk strip also moves the map to that hour's worst spot | The tall risk panel on the right pushed the slider far below the map, so you could not watch the map while dragging. |
| Plain dashboard styling | A summary bar with the recommended route's key numbers; letter badges (A, B, C) on the map lines, placed where each route is farthest from the others; numbers in Inter with equal-width digits instead of a monospace font; frosted floating map panels; the legend folded into a small button showing the five risk colours; a Play button on the map that shares its state with the timeline's | Ideas taken from fleet tools such as Samsara (distinct routes, forecast playback on the map) and common map-dashboard layouts. Each one makes the answer quicker to read, with no new data or API calls. Dropping the monospace font also removes one font download. |
| Esri Light Gray Canvas as the only basemap | A **Map / Satellite** switch. Map is Esri World Topographic (normal colours); Satellite is Esri World Imagery with place names on top, and route lines get a white outline there. The choice is remembered on the device | A plain gray map looked flat. World Topographic keeps natural colours but draws roads lightly and has no red or orange highways at country zoom, so the risk colours still stand out (World Street Map was compared and rejected for its red highway lines). Both are keyless Esri layers, like before, so no new secret goes into the browser. TomTom also offers map and satellite tiles, but they would need an API key visible in the page. |
| Heatmap barely visible after the switch to cells (faint Low, cells under 11 px route lines) | Stronger Low, dark edge on risky cells, thinner route lines with the heatmap on, "weather mode" while the forecast moves, 24 px minimum cell size | Accurate but hard to see is not useful. None of these changes what is drawn: cells stay true-size when zoomed in and gaps stay gaps. |
| Cell squares looked blocky at country zoom | **Smooth when zoomed out, exact when zoomed in:** while cells are drawn as symbols, the heatmap layer is blurred (6 px), with symbols a little bigger (up to 32 px) and the layer a little stronger so the blur does not fade it; from zoom 9 to 10 the blur fades out and the exact squares, with their dark edges, appear | A smooth band reads better in the overview, and the exact cells stay one zoom away. Unlike a density heatmap, colours come only from real forecasts and stay inside the corridor: overlapping Moderate cells never add up to look High, and nothing is drawn far from the roads. A 48-hour slider sweep had no slow frames. |
| Heatmap circles sized to overlap (radius up to ~18 miles on short trips, ~70 on long ones) | Each sample drawn as its true 0.1° weather cell; short trips sampled every 3 miles so cells join with no gaps; long trips show real cells with gaps, explained in section 7 | On a short trip one Moderate sample became an orange disk 36 miles wide over Washington, while the forecast covers about 7 miles. Accuracy comes first, so the map now shows only what was sampled. |
| CARTO light basemap | Esri World Light Gray Canvas, with place labels as a separate layer below the routes | In December 2026 CARTO's free tiles started showing "API KEY REQUIRED". OpenStreetMap's volunteer tile servers block automated use and draw main roads in orange and red, too close to the risk colors. Esri's gray canvas needs no key and is made to sit behind colored data. |

## 15. Ideas for later (not built)

### Send the chosen route to a navigation app

Once a route is chosen, the driver still has to follow it. Two small additions would hand it over, both built in the browser from data the app already has, with no new API keys or calls:

| Option | How it would work | Follows our exact route? | Truck-safe? |
|---|---|---|---|
| **Download GPX** (preferred) | A GPX file of the selected route's line, saved from the browser. TomTom MyDrive and GO Expert, Garmin dēzl and Rand McNally truck GPS units can import it. | Yes, it is the same line. | Yes on truck GPS units. The route already comes from TomTom's truck routing with the load weight. |
| **Open in Google Maps** | A `google.com/maps/dir/?api=1` link with the start, the destination and about 8 points taken from the route as stops, so Google keeps to the same roads. Opens the app on phones. | Mostly. The number of stops is limited, so short parts can differ. | **No.** Google Maps is car navigation (no weight or height limits), so the button would carry a "check truck restrictions" warning. |

Not considered: Waze and Apple Maps links, which take only a destination and pick their own route. TomTom has no public "open this route in the app" link; GPX import is its supported path.

What would not carry over in either case: the departure time and the weather plan. If the driver leaves later than planned, the risk numbers no longer apply; the app would say so next to the buttons.

**Why not built now:** the assessment asks for correctness and clarity over extra features, and this changes nothing in the routing, weather or recommendation logic. It is a small, low-risk next step: the link would contain only coordinates (never typed place names), and the GPX file is made from the route the server already returned.

