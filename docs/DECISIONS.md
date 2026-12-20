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
| Trip form, route cards, map, checkpoint details | Next (Day 3) |
| Corridor heatmap with 0–48 h slider | Planned (Day 4) |
| Hosting on Vercel (frontend + backend) with Upstash Redis | Configured, not yet deployed |

Backend: 237 automated tests, all passing; `ruff` lint clean; `pip-audit` and `npm audit` report no known vulnerabilities.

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
| **The heatmap will use a coarser grid (0.1°) and at most 150 points.** | 400 points on the checkpoint grid (the first plan). | The heatmap only needs to look right, and each point costs one API call (section 8). |

## 8. Protecting the API and the providers' limits

Open-Meteo's free tier allows about 600 calls a minute, 5,000 an hour and 10,000 a day, and **every location counts as one call**, even inside one request. TomTom's free tier also has a daily limit. The app protects them at several levels:

| Protection | Details |
|---|---|
| Per-user rate limits | 120 requests/min overall, 10 route plans/min, 60 place searches/min per IP address |
| Shared caps for everyone | 400 route plans/day and 1,500 place searches/day in total, so changing IP address doesn't get around the limits |
| Weather call budget | A shared counter of Open-Meteo locations: 500/min, 4,000/h and 8,000/day, kept below the free limits. Only locations not already cached count. When the budget is used up, the request is refused before reaching Open-Meteo with `503 weather_busy` and a `Retry-After` header. Windows are sliding, so a burst across a minute boundary can't double the rate. |
| Per-request cap | At most 450 weather locations per plan. A very long trip at 10-mile spacing gets `422 too_many_checkpoints` and is asked to use 25 or 50 miles. |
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

**Planned for the frontend:**
- Place search waits until typing stops (~300 ms), starts at 3 characters, and cancels the previous search.
- Results are kept in memory, so the same search isn't sent twice.
- The Plan button is disabled while a request runs.
- No automatic refetch when the window regains focus.
- One retry at most, and never after 4xx or 429.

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
- **Errors:** always JSON with a short code and message. No stack traces or provider details are shown to users.
- **HTTP headers:** HTTPS redirect, HSTS, `nosniff`, `X-Frame-Options: DENY`, same-origin referrer and opener policies, and CORS limited to the frontend's address.
- **Server:** Vercel's platform limits (4.5 MB request body, function time limit) plus Django's own 2 MB body limit. Vercel's automatic DDoS protection applies to all plans. `DEBUG` is off by default, and the secret key is required in production. Vercel's deployment addresses are allowed automatically; any other `Host` is refused.
- **Real client IP:** Vercel's edge overwrites `X-Forwarded-For` with the visitor's IP, so rate limits key on the real address and a client can't fake one.
- **Dependencies:** exact versions pinned and checked with `pip-audit` and `npm audit`.
- **By design, no login:** the reviewers open a public demo directly, so the rate limits above protect it instead.

## 11. Testing

- 228 backend tests covering:
  - risk boundaries (every edge value) and load rules;
  - risk miles and ranking ties;
  - ETA interpolation and forecast hour matching;
  - near-duplicate route detection;
  - TomTom and Open-Meteo parsing and error handling, using recorded response shapes;
  - API validation and error codes;
  - rate limits, the weather budget and cache separation;
  - secret redaction.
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
