# YouTube recommendation integration

## Result

Added a separate, asynchronously loaded Recommended YouTube Videos card after the existing Prevention Checklist/treatment card and before the existing action buttons. The original Django/Bootstrap navigation, diagnosis markup, treatments, model inference, confidence calculation and guidance flow are unchanged. There is no React build in this project.

YOLO returns `species`, `disease_name`, and percentage `confidence_score` from `vedanta/ai_engine.py`; `vedanta/views.py` saves the analysis JSON and renders `templates/user/result.html`. Guidance later replaces `result_content.html`. A MutationObserver restarts video loading for the replacement and aborts/ignores the old request. Both requests reuse the server cache.

## Files

Modified:
- `templates/user/result_content.html`: one include after the prevention/treatment card.
- `templates/user/result.html`: load the new scoped stylesheet and deferred controller.
- `vedanta/settings.py`: backend environment settings and result-page security middleware.
- `vedanta/urls.py`: one new endpoint; existing routes unchanged.
- `.gitignore`: ignore runtime `.cache/`; `.env` was already ignored.
- `.env`: supplied key configured locally; never reproduced in this report.

New:
- `vedanta/youtube.py`: validation, queries, upstream requests, filtering, ranking, endpoint and scoped CSP.
- `vedanta/youtube_cache.py`: persistent SQLite cache, atomic counters and request claims.
- `templates/user/youtube_section.html`: isolated section using existing Bootstrap classes.
- `static/css/youtube.css`: selectors scoped to the new section only.
- `static/js/youtube.js`: independent loader, safe card rendering, retry, polling and cancellation.
- `.env.example`: placeholder and optional backend settings.
- `test_youtube.py`: 14 mocked backend/template tests.
- `test_youtube_frontend.cjs`: 5 controller tests.
- `YOUTUBE_INTEGRATION.md`: this report and configuration instructions.

## Endpoint

`GET /api/youtube/recommendations?crop=bell-pepper&disease=bacterial-spot&language=en`

Crop is optional (maximum 80 characters); disease/condition is required (maximum 120). Supported languages: en, hi, gu. Supported crop names come from an explicit crop alias map, including Bell Pepper/Pepper Bell/Capsicum/Sweet Pepper. An omitted/unknown placeholder crop selects general disease mode; arbitrary unrecognized crop names and missing/inconclusive diseases return 400. Input cannot specify arbitrary URLs or unrestricted search syntax.

Response includes normalized crop/condition, language, `diagnosisConfirmed: false`, optional English search fallback and real upstream video metadata. Scores are metadata relevance heuristics, never scientific accuracy. Failure codes are sanitized; pending requests return 202, throttling 429, upstream/configuration failures 503.

## Queries, ranking and content limits

When a crop is identified or selected, focused search uses the crop and condition with treatment/management terms. When crop is unknown, general disease searches use the required condition and optional scientific-name hint, without inferring a crop from either. The diagnosis card offers a crop selector to narrow general results. Hindi and Gujarati queries use known translations for supported examples; untranslated names remain as supplied English names. `relevanceLanguage` is a preference, not a spoken-language guarantee. The page reads the document language.

Healthy predictions use crop-care/nutrition/prevention queries and exclude disease/chemical categories. Unknown predictions do not invent a condition. AI-generated scientific names are not treated as verified evidence; in crop-unknown mode an optional scientific-name field is used only as a plain YouTube query hint. Symptoms are not sent upstream.

Search requests use `part=snippet`, `type=video`, `maxResults=10`, `safeSearch=strict`, `order=relevance`, and `videoEmbeddable=true`. Candidate IDs are deduplicated and checked using `videos.list` for snippet, duration and status. Public, processed, embeddable videos are required; region-restricted videos are conservatively excluded. Thumbnails must be HTTPS URLs on official YouTube thumbnail hosts.

Crop matching requires a specific crop alias in title/description. Different-crop titles with only a passing target-crop mention in the description and known competing diseases are excluded. Disease aliases must match metadata. Generic pepper metadata is accepted for Bell Pepper when the disease matches, while black pepper and explicitly chili-only titles are excluded. Educational titles naming the target crop alongside other crops are allowed. Award-promotion title signals are excluded. Metadata filtering cannot prove that an entire video is correct or that a description is truthful; this limitation is displayed to users.

Specific categories require matching metadata terms; a crop/condition match without category keywords is placed in Disease Overview. Cards appear once in their most suitable category; empty categories are absent. All predictions are treated as unconfirmed, identification cards are placed first, and all users see an uncertainty/expert-confirmation notice. No separate diagnosis certainty threshold exists in the app: existing 0.25 disease and 0.45 healthy thresholds are inference filtering thresholds and remain unchanged. Chemical videos are educational links, never personalized instructions. Fertilizer is not described as a disease cure. No alternative-diagnosis UI exists in the current app.

Heuristic score, maximum 100:
- crop metadata match: 30
- condition match (or healthy-care eligibility): 35
- category term match: 15
- manually recognized channel ID: 10; otherwise institutional name hint: 5; otherwise 0
- explicitly matching language metadata: 5
- nonempty description: 5

Publication date breaks score ties. Channel-name hints are unverified. `sourceRecognized` is true only for IDs explicitly configured after manual identity verification. No IDs are preloaded or fabricated. Views and likes do not influence ranking. At most nine cards are returned.

## Caching and quota

The dedicated `.cache/youtube.sqlite3` database caches by normalized crop, condition, language and service version for 24 hours by default. SQLite transactions provide atomic concurrent claims and counters across local Django workers. Claims expire after 90 seconds. Followers receive 202 and the UI polls with a bound. The service releases claims on success/failure. Short failure caching prevents repeated upstream requests during outages; quota/configuration errors cache for five minutes, transient failures for 30 seconds. Empty results cache like successful responses.

Up to two focused searches per cache miss are enabled by default, with the second skipped once at least three matches exist. The second search uses a pepper alias for Bell Pepper or an English-language fallback for regional queries when needed; results are merged and deduplicated. No per-category searches occur. Search calls are not retried because an unsuccessful response may already have consumed allocation; a videos metadata HTTP 5xx response may retry once. Network failures/timeouts are not retried. Each upstream attempt has a bounded timeout.

A configurable daily search-call budget (default 80) and per-address limit (default 20 requests/minute) bound usage. Search counts persist by UTC day, and a sanitized logger event records search issuance without keys or queries. Check actual Google Cloud quotas and usage; do not assume unlimited free access or fixed allocations. The official documentation checked during this work currently describes a separate Search Queries bucket; use the project's actual console allocation rather than assuming the older 100-units/search model.

For multiple deployment hosts, replace the dedicated SQLite cache with a shared service providing atomic claims/counters, or enforce shared limits at the gateway. A trusted reverse proxy must supply a trustworthy client address if per-user rather than per-proxy throttling is needed; untrusted forwarding headers are intentionally ignored.

## Security and privacy

The key is read from `YOUTUBE_API_KEY` on the backend and sent upstream using `X-Goog-Api-Key`, keeping it out of URLs. It is absent from browser JS, templates, JSON responses, examples and logs. No new dependencies were added. Exceptions at the endpoint boundary are sanitized even with Django debug enabled. Keys and response bodies are not logged.

Only public crop/condition search terms and supported language preferences go upstream. No uploads, user identifiers, session tokens, private records or generated treatment instructions are sent to YouTube. Frontend cards use DOM textContent, constructed YouTube watch URLs, validated official thumbnails, lazy-loaded images with no-referrer, and noopener/noreferrer external links. No embedded player, autoplay, downloads or rehosting is used.

The result page receives a scoped CSP denying objects, foreign base URLs and framing, preserving existing inline/template assets. If deployment already supplies a stricter CSP, permit image loading from `https://i.ytimg.com` and `https://img.youtube.com`; no YouTube iframe allowance is needed. Existing site security settings remain in effect.

## Exact configuration steps

1. In Google Cloud Console, select the deployment project and enable **YouTube Data API v3** under APIs & Services > Library.
2. Under APIs & Services > Credentials, create or select a server API key.
3. Under API restrictions, restrict it to **YouTube Data API v3**. Under application restrictions, restrict it to the deployment server's stable public outbound IP addresses when available. Browser HTTP-referrer restrictions are inappropriate for this backend integration. Configure restrictions in Google Cloud; this local implementation cannot apply account settings.
4. Set `YOUTUBE_API_KEY=your_server_api_key` in the existing local `.env` or deployment secret environment. The supplied key is already configured in this workspace's ignored `.env`; it is not in `.env.example`. Rotate the key shared in chat before production and replace its local/deployment value.
5. Keep `.env` out of version control. `.gitignore` already includes it. Configure the production environment without committing secrets.
6. Optionally copy individual tuning variables from `.env.example`: `YOUTUBE_CACHE_TTL=86400`, `YOUTUBE_MAX_SEARCHES=2`, `YOUTUBE_TIMEOUT_SECONDS=6`, `YOUTUBE_DAILY_SEARCH_LIMIT=80`, `YOUTUBE_RATE_LIMIT=20`, `YOUTUBE_EDUCATIONAL_CHANNEL_IDS=`. The last variable accepts manually identity-checked channel IDs separated by commas.
7. Restart Django. Open an existing result or upload a new leaf image. Videos load independently below the treatment/prevention card. After correcting configuration, wait up to five minutes for a cached configuration error to expire.
8. Review actual API quotas and usage in Google Cloud and tune the daily budget to that project's allocation. Review applicable YouTube API policies before production.

## Verification performed

- `python -m unittest test_youtube test_progressive_guidance test_desktop_protection test_responsive_templates test_static_asset_delivery test_image_guidance -q`: 41 tests passed.
- `node --test --experimental-test-isolation=none test_youtube_frontend.cjs test_mobile_responsive.cjs test_theme.cjs test_leaf_camera.cjs`: 38 tests passed. Default Node test process isolation was blocked by this sandbox (spawn EPERM); rerunning without process isolation passed.
- `python manage.py check`: no issues.
- `python -m compileall -q vedanta`: passed.
- `node --check static/js/youtube.js`: passed.
- `python -m pip check`: no broken requirements. This checks dependency consistency, not security vulnerability databases.
- Real network calls successfully exercised search.list and videos.list with the configured credential. Final Bell Pepper Bacterial Spot validation selected zero videos after conservative filtering; final Tomato Early Blight validation selected four videos, including an extension result. Immediate repeat calls matched the persistent cache for both diagnoses. Strict filtering and empty-state behavior were retained. No live metadata is hardcoded into production code.

Tests cover the five requested crop/condition examples, healthy and unknown/missing predictions, aliases and three query languages, unconfirmed 43.4% rendering, wrong-crop/wrong-disease rejection, deduplication, private/nonembeddable videos, invalid thumbnail hosts, empty results, quota/credentials/API-disabled/timeouts, persistent caching, concurrent claims and counters, failure caching, rate limits, endpoint method, section ordering, safe text output, retry, pending polling and switching diagnoses.

## Unverified and remaining limitations

- No browser is connected: runtime browser discovery returned an empty list. Visual screenshots, actual layout/overflow measurements at 320, 360, 390, 430, 768, 1024, 1280 and 1440 px, and a full interactive upload-to-video run could not be performed. Existing responsive regression tests passed; these do not substitute for browser layout validation. New CSS defines one column below 768px, two from 768px, three from 1200px, with minmax(0,1fr) and scoped selectors.
- There is no project lint configuration or application build script. Python compilation, Django checks and JS syntax validation passed; no full lint or vulnerability audit tool was available.
- `test_auth_database.py` and `test_ai_detection_pipeline.py` are executable scripts that mutate the configured database rather than unittest test cases. They were inspected; unittest discovery ran zero cases for them. Their mutating end-to-end routines were not executed. The original real YOLO/database workflow was not independently revalidated end to end.
- This workspace has no Git repository metadata, so a Git diff/status verification was unavailable. File changes were kept to the feature files listed above.
- Strict filtering can yield no results, especially for regional languages and ambiguous crop labels. No unrelated recommendations are substituted. Language metadata may be absent; cards explicitly say when it is unspecified.
- Scientific content and channel identities are not automatically verified. No claim of approved treatments is made. Institutional ranking preference is a metadata heuristic until channel IDs are manually verified/configured.

## Empty-result fix

The initial matcher rejected generic peppers, plural aliases and multi-crop educational titles and also required category keywords. Matching now accepts relevant pepper disease videos, preserves exclusions for black pepper/chili-only content, and assigns Disease Overview when appropriate. Queries are shorter, a bounded second search finds more candidates, and the cache version changed so old empty results are not reused. The section now displays one short unconfirmed-diagnosis note instead of lengthy explanatory paragraphs. Live validation returned relevant pepper disease videos and six Tomato Early Blight videos; mocked regressions cover these matching changes.

## Apple Rust Leaf label fix

Model labels such as Apple Rust Leaf previously became a literal rust leaf metadata requirement. Normalization now removes trailing leaf/leaves organ labels for search only, while preserving the displayed diagnosis and disease names such as leaf rust. Rust aliases support common Apple rust metadata without claiming a confirmed rust subtype. The second English query uses different symptoms/treatment terms instead of repeating the first query. Cache version v5 bypasses previous empty entries. UI state messages now say videos rather than educational videos. A live test of Apple Rust Leaf returned six real videos, including an OSU Extension result. Added normalization, rust matching and distinct-query regression tests.

## Treatment Video page search integration

Renamed the page heading and title from Treatment video center to Treatment Video. The old page contained six generated placeholder lesson cards, a placeholder modal and a local title filter; none called YouTube. These were replaced with the existing secure YouTube API service and shared real-video renderer. Existing navigation paths remain unchanged.

`/user/videos/` now uses `user_videos_view`, supplies the backend-supported crop choices, and initializes from the latest session diagnosis or an explicit `?q=` query. Searches submit explicitly through a form to avoid an API call for every keystroke. A crop selector supports disease-only input without guessing the crop. Crop-only input requests care/prevention videos. No matching crop, conflicting crops, excessive length and search operators produce safe validation messages. Queries are not forwarded as unrestricted raw YouTube queries.

The existing endpoint additionally supports `GET /api/youtube/recommendations?q=Apple+Rust+Leaf+treatment&language=en`, with optional `crop=apple`. The parser normalizes this to the same crop/condition cache keys used by diagnosis recommendations. Real searches use backend-only credentials, metadata filtering, rate limits and caching already implemented. Editing the query or crop aborts pending requests and clears old results; submitting a new search ignores stale responses. Empty and failure states have no fabricated substitute cards.

Updated files: `templates/user/videos.html`, `vedanta/views.py`, `vedanta/urls.py`, `vedanta/youtube.py`, `static/js/youtube.js`, `test_youtube.py`, `test_youtube_frontend.cjs` and this report. Added no dependencies. Shared diagnosis rendering remains covered by regression tests.

Executed verification: 45 Python tests passed, 42 JavaScript tests passed, Django system check passed, Python compilation and JS syntax checks passed. Real endpoint checks returned HTTP 200 with six Apple rust videos and eight Potato late-blight videos. Browser visual checks remain unavailable as documented above. Relevance is based on crop/condition metadata; full video scientific content is not verified.

## Simplified search controls

Removed the optional crop dropdown, its label, Detect crop from search option and helper paragraph as requested. Treatment Video now uses only the search input and Search button. The shared controller tolerates an absent crop control, and initial queries include the latest detected crop when needed. Nine frontend tests and eighteen backend tests passed after this change.

## Default newest-video feed

Treatment Video now leaves the search input blank and loads Latest Plant Disease Videos below the search card. `GET /api/youtube/recommendations?feed=latest&language=en` runs a fixed plant-disease search using official `order=date`, validates candidate metadata with videos.list, excludes unavailable and unrelated/human-health videos, deduplicates, and returns up to twelve videos sorted newest first. No previous diagnosis is inserted into the search input. Submitting a query replaces the feed with crop/condition results; submitting an empty search restores the default feed.

The feed shares existing server-side credentials, quota limits, atomic concurrency claims and error handling. Its separate cache refreshes on the next request after a one-hour TTL, configurable with `YOUTUBE_FEED_CACHE_TTL=3600`; this is not a continuous YouTube stream or a claim to include every new upload. No new dependencies. Updated files: `vedanta/youtube.py`, `vedanta/settings.py`, `.env.example`, `templates/user/videos.html`, `static/js/youtube.js`, backend/frontend tests and this report.

Executed verification: 47 Python tests and 43 JavaScript tests passed. Live feed endpoint returned HTTP 200 and twelve real results; newest-first dates, human-health exclusion and identical cached repeats were verified. Visual browser verification remains unavailable as noted above.

## Treatment Video live search and autocomplete

This update applies only to Treatment Video search and its shared video helpers. Diagnosis-specific calls keep their previous behavior; YOLO inference, image uploads, confidence, affected area, treatment guidance, authentication, navigation and database models were not changed.

The existing search card now has an accessible combobox/listbox with at most eight local suggestions, highlighted matching words, pointer/touch selection, Arrow Up/Down navigation, Enter selection, Escape/outside-click dismissal and a clear button. Suggestions come from Vedanta's curated plant vocabulary, including existing model class names such as Tomato Early Blight, Tomato Late Blight, Corn Common Rust and Groundnut Late Leaf Spot. They are not official YouTube suggestions. The vocabulary is delivered with the page using Django json_script; autocomplete does not fetch suggestions, scrape undocumented endpoints or consume YouTube quota. Because suggestions are computed synchronously, there is no suggestion-fetch loading phase. Video loading uses a nonblocking status message.

Typing updates suggestions immediately. Video requests wait 500 ms and begin at three characters by default. Partial crop/condition prefixes return locally generated incomplete-query responses without making a YouTube call. New input immediately clears old results and aborts/invalidates previous requests; stale responses cannot overwrite the current query. Keyboard composition waits until completion. Manual Search remains available, clear restores the default newest-video feed, and the search input stays empty on ordinary page entry.

Added `GET /api/youtube/search?q=tomato%20blight&language=en`. The new parser distinguishes crop-only disease exploration from healthy-care predictions. Generic blight includes matching blight types; early blight requires matching early-blight metadata. Leaf/disease filler terms normalize to the same cache key. Disease-only or treatment-keyword queries can search across crops without inventing a crop or disease diagnosis. Conflicting crop/condition inputs produce validation messages. Crop aliases include pepper/capsicum, corn/maize and groundnut/peanut; known Hindi/Gujarati names and disease aliases are recognized without changing the application's language configuration.

The endpoint reuses the existing backend-only key, upstream request timeouts, sanitized error handling, per-address rate limit, persistent daily budget, atomic cache claims and metadata validation. Each complete uncached live query makes at most one search.list call with order=relevance/type=video/safeSearch=strict/maxResults=15, followed by one videos.list metadata lookup. Up to nine unique available videos are returned. Query normalization, server caching (24 hours by default), in-page response caching, local suggestions and incomplete-query suppression reduce quota use. Frontend cancellation does not guarantee cancellation of an already issued server-to-YouTube request. Actual Google Cloud quotas still apply.

Matching requires the target crop when supplied and the target condition when specific; broad searches require plant-disease metadata. Explicit matching crop and disease in titles receive priority, with secondary category/intent, configured institutional source and language signals. Metadata heuristics do not establish scientific accuracy or independently verify full video content. Cards use only returned metadata, validated official thumbnail URLs and constructed official watch URLs. New highlighting uses text nodes, not innerHTML.

Configuration: `.env.example` now documents `YOUTUBE_SEARCH_MIN_LENGTH=3` and `YOUTUBE_SEARCH_DEBOUNCE_MS=500`; existing `YOUTUBE_CACHE_TTL=86400` controls server success caching. No dependencies or migrations were added. Credentials remain in the backend environment.

Modified files for this update:
- `templates/user/videos.html`: combobox, dropdown, clear button, safe local vocabulary and new script loading.
- `static/css/youtube.css`: dropdown styles scoped to the Treatment Video live-search section.
- `static/js/youtube.js`: live endpoint dispatch, response cache and controller attachment; diagnosis path retained.
- `vedanta/youtube.py`: optional live-search matching branch and endpoint dispatch through existing limits/errors; repaired previously damaged regional rust aliases.
- `vedanta/views.py`: Treatment Video vocabulary and debounce/minimum configuration context only.
- `vedanta/urls.py`: new search route.
- `vedanta/settings.py` and `.env.example`: live-search configuration.
- `test_youtube.py` and `test_youtube_frontend.cjs`: rendering and cache regression checks.
- `YOUTUBE_INTEGRATION.md`: this report.

New files:
- `vedanta/video_search.py`: curated vocabulary, live query parser and cached search service.
- `static/js/treatment-search.js`: local autocomplete and debounced input handling.
- `test_video_live_search.py`: eight backend search tests.
- `test_treatment_autocomplete.cjs`: eight interaction tests using controlled DOM/timers/network responses.

Executed validation:
- Python regression command covering youtube, video_live_search, progressive_guidance, desktop_protection, responsive_templates, static_asset_delivery and image_guidance: 55 tests passed.
- Node tests covering treatment_autocomplete, youtube_frontend, mobile_responsive, theme and leaf_camera (without process isolation): 51 tests passed.
- Django system check: no issues. Python compilation and both JS syntax checks passed. pip check: no broken requirements.
- Live API endpoint tests: tomato returned 9 videos; tomato blight returned 9; tomato blight leaf disease returned the same 9 from the normalized cache; tomato early blight returned 9; pepper bacterial spot returned 7; banana Panama disease returned 9. Counts describe that execution, not guaranteed future results.
- Tests exercise t/to/tom/tomato, progressive blight phrases, exact early blight, pepper bacterial spot, banana Panama disease, empty input/default feed, rapid typing, backspace, selection, keyboard, touch events, clear, IME, no results, quota/network errors, retry, deduplication, concurrent claims and out-of-order responses. A rendered-template check confirms the actual page contains its vocabulary JSON, combobox, listbox and specified placeholder.
- A targeted credential scan found no backend key value in frontend assets, templates, examples or new search files.

Limitations: browser discovery returned no connected browser, so actual rendered mobile/desktop sizing, screenshot comparison and real touchscreen behavior remain unverified. DOM interaction tests and existing responsive regression tests passed; they do not replace visual QA. The new dropdown uses container-width positioning, bounded height, scrolling, 44px touch targets and scoped selectors. No project application build or lint pipeline is configured, and a lint tool was not available; compilation/syntax and Django checks were executed instead. No Git metadata is available for a repository diff. Full scientific video content and publisher identity are not automatically verified.

## Diagnosis recommendation empty-result correction

Inspection of the public recommendation cache found empty entries for Groundnut Early Rust and older Apple Rust Leaf labels. The diagnosis matcher lacked groundnut/peanut and corn/maize aliases, used literal condition wording and retained empty successes for the full positive-cache TTL. Added same-crop aliases and known equivalent disease spellings (leafspot/leaf spot, early/late tikka, Septoria and gray/grey leaf spot). Empty diagnosis results now cache for five minutes, and cache-version changes bypass old empties.

The existing bounded second search can use an explicitly marked broader Rust topic for the model labels Early Rust/Late Rust when no exact videos exist. The original diagnosis label remains unchanged; matchScope=broader_condition and matchedDisease identify the broader topic, and the UI displays this distinction. Early/late blight and early/late leaf spot are not silently broadened. Exact plant matches are still required. Added agricultural-context checks and title exclusions for gaming/clinical/food overlaps involving Peanut and Rust.

Empty recommendations now expose Retry and a direct, safely constructed YouTube search link for that condition. Retry bypasses an empty server cache entry under existing rate/daily limits; positive and configuration-error caches are retained. The in-page cache uses a five-minute TTL for empty responses, and explicit Retry invalidates that local entry. No fabricated fallback videos or generic default feed is inserted into a diagnosis result.

Live verification returned three related Groundnut rust videos for Groundnut Early Rust, with the broader topic explicitly marked, and nine Apple rust videos for Apple Rust Leaf. Relevant new tests cover peanut aliases, gaming/medical rejection, explicit broader scope, cache duration, retry refresh, and direct-search construction. The standard unconfirmed-diagnosis notice remains separate from video availability.

## Direct diagnosis-card rendering and crop-unknown mode

The diagnosis card resolves crop only from explicit species/crop detection metadata. It does not derive crop from the disease or scientific name. A missing crop starts general disease-based recommendations and offers a dynamically populated optional crop selector. A selected or detected crop switches to crop-specific queries. Disease remains mandatory; `Unknown` disease returns a clear validation error. When supplied, a validated scientific-name string can supplement general searches as a query hint, but is never used to infer crop.

General-mode cards are filtered for the disease term or supplied scientific-name hint, then explicitly labeled as general disease videos because the crop was not identified. Crop-specific cards continue to require matching crop and disease metadata. Both modes use the same backend key, quota budget, rate limit, persistent cache, safe thumbnails, public/embeddable video checks and safe YouTube links. Empty results and upstream failures now have separate status messages; no placeholder videos are fabricated.

Added `vedanta/templatetags/youtube_videos.py` and `templates/user/youtube_cached_cards.html`. The result template now renders cached real video cards on the server with no upstream requests during page rendering. JavaScript still loads/refreshes recommendations and handles progressive guidance replacement, while cached cards and their general-management notice survive a later network failure. The standalone redirect, Retry videos control and direct-condition-search control remain absent from diagnosis recommendations.

Live API and actual HTML verification: Healthy Leaf produced nine general-care video cards; Banana Pestalotiopsis produced five general banana-management video cards. Both rendered directly in the result-content HTML. The generic-management videos are not claimed as exact scientific treatment for Pestalotiopsis. A first check against the newest database record encountered a newly added Healthy Leaf scan; the missing-crop case was then fixed and both cases rechecked successfully.

Verification for the original implementation: 62 Python regression tests and 57 JavaScript tests passed. Django system check, Python compilation and JS syntax checks passed. Static MIME checks now include youtube.js and treatment-search.js. Added tests for server-rendered cached cards without network/JS, same-crop general-management fallback and healthy unknown-crop handling. Browser visual verification remains unavailable; no screenshots or actual-device playback checks are claimed.

Latest two-mode verification: 38 Python tests, 20 frontend tests, Python compilation and Django system checks passed. These tests cover crop-specific Tomato/Pepper/Potato requests, general disease requests with no crop, optional scientific-name query hints, crop selection, and missing/unknown disease validation. Live YouTube API results depend on the configured server key and quota and were not used for these mock-based checks.
