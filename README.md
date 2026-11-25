# Vedanta.ai

Django plant disease detection application with PostgreSQL, image analysis, per-scan AI treatment storage, diagnostic PDFs and an administrator workspace.

Active accounts use Django sessions. Users access their own scans, reports and feedback. Staff accounts use `/admin/dashboard/`; admin report previews, PDFs and print exports omit private treatment content. The signed profile cookie stores preferences and never grants access.

Scan images live in `.private/uploads`, outside the public static directory. `/scan-images/` checks ownership before serving an image; administrators can inspect annotated images, while original images remain owner-only. Keep this private directory out of web-server static aliases and source control. Run `python manage.py migrate_private_uploads` after upgrading an installation that previously stored images in `static/uploads`; it updates existing database references and removes public copies after copying them to private storage.

Each upload uses a separate temporary directory, validates the actual image contents, and saves database records in one transaction. Failed processing removes temporary and unpublished artifacts. History deletion removes unreferenced scan images after commit.

The privacy setting is saved per account in `UserPreferences`. Disabling image retention applies to future scans: image-specific analysis finishes during upload, then the images are discarded while the diagnosis and AI treatment remain available. Profile photos remain in browser localStorage, keyed by account ID. Old shared photo keys are discarded; select an older browser-only photo again if needed.

## Local development

Set `DJANGO_DEBUG=1` and localhost hosts in the local `.env`, install `requirements.txt`, configure PostgreSQL, run `python manage.py migrate`, then `python manage.py runserver`. Demo-account creation is disabled by default. It requires development mode, `VEDANTA_ENABLE_DEMO_LOGIN=1`, and explicit `VEDANTA_USER_EMAIL` and `VEDANTA_USER_PASSWORD` values.

## Production configuration

Use `.env.production.example` as a deployment environment reference. Export `DJANGO_DEBUG=0`, a unique `DJANGO_SECRET_KEY` of at least 50 characters, explicit `DJANGO_ALLOWED_HOSTS`, and database credentials before starting Django. Existing environment variables take priority over the local `.env`. Missing production secrets or wildcard hosts stop startup.

Production mode enables HTTPS redirects, secure session/CSRF cookies and HSTS. Serve the application through HTTPS and run `python manage.py check --deploy` under the actual production environment before launch. These settings do not deploy the application or provision certificates.

## Account data deletion

“Delete my information” removes the user's scans, reports, treatments, feedback and profile name, and signs them out. It retains their login email and password so the account remains usable. “Delete account” additionally removes the account. Uploads associated with deleted scans are removed after the database transaction commits; files referenced by remaining scans are retained.

## Verification

Run `python manage.py test --noinput`. Frontend unit tests include `node test_admin_photo.cjs`. Templates use Bootstrap, Bootstrap Icons and Chart.js from CDNs.

## Optional Render + Neon deployment

Local settings and the existing database remain unchanged unless deployment environment variables are set. `DATABASE_URL` takes precedence over `DB_*`, accepts PostgreSQL URLs only, requires TLS, and disables persistent connections and server-side cursors for compatibility with Neon's pooled endpoint. Keep the connection URL in Render's secret environment variables, never in GitHub. This config does not copy existing account or scan data to Neon.

`render.yaml` describes one free Singapore web service and does not provision a database or deploy anything by itself. Set `DJANGO_ALLOWED_HOSTS` to the actual service hostname (no scheme) and `DATABASE_URL` to the Neon URL. Render supplies `RENDER_EXTERNAL_HOSTNAME`; its HTTPS origin is added to the CSRF trusted origins. The blueprint enables `SERVE_STATIC_FILES=1` for WhiteNoise and `TRUST_HTTPS_PROXY=1` for Render's HTTPS proxy. Leave those switches off for ordinary local development. Only enable proxy trust behind a proxy that overwrites the forwarded protocol header.

The build installs `requirements-render.txt` (ONNX Runtime and headless OpenCV, without PyTorch/Ultralytics) and collects static assets. Startup applies migrations and launches one Gunicorn worker. Migrations can change the configured database: back it up before deployment. Do not use this startup migration pattern with multiple simultaneous instances. Never add `.private` to static-file directories.

Deployment is not yet approved for the complete app on Render Free:

- The original PyTorch path measured 563.6 MiB sampled peak RSS on Windows, exceeding Render Free's 512 MiB limit; the live instance also reported an out-of-memory failure. The optional ONNX path is described below and still needs live Linux scan verification.
- Private uploads still use local disk. Render Free local storage is ephemeral; permanent image retention requires a private storage provider and integration. Existing local upload behavior is preserved.
- Password recovery defaults to the existing SMTP backend locally. For Render Free, set `EMAIL_BACKEND=vedanta.brevo_email.EmailBackend`, `BREVO_API_KEY` to a private Brevo API key, and `DEFAULT_FROM_EMAIL` to your verified sender address. This sends through HTTPS without SMTP ports. Brevo must approve transactional sending and the sender; API acceptance is not proof of inbox delivery. Request a fresh OTP after configuration and check Brevo transactional logs for delivery. Never commit API keys. Existing OTP expiry, throttling, encrypted outbox, and password checks are unchanged.
- YouTube's local SQLite cache and counters reset when ephemeral storage is replaced.

Verify with `python manage.py check --deploy` under real production settings, and test static assets, authentication, a real scan, retained images, and email delivery before launch. No live Neon connection has been verified by this configuration alone.

## ONNX inference for Render Free

Render automatically selects ONNX when `RENDER_EXTERNAL_HOSTNAME` is present. `VEDANTA_INFERENCE_BACKEND=onnx` selects it explicitly; local development continues using PyTorch unless opted in. The Render requirements intentionally omit torch, torchvision, and Ultralytics. Use a fresh dependency environment when comparing deployment memory. Keep one synchronous Gunicorn worker; extra workers duplicate model memory. `OMP_NUM_THREADS=1` and `OPENBLAS_NUM_THREADS=1` are included in the blueprint and should also be entered in an existing manually configured Render service.

The committed `models/plant_disease_best.onnx` was exported from the existing checkpoint without retraining or quantization. It uses FP32, opset 17, dynamic rectangular inputs, and the checkpoint's existing 512px prediction size. The standalone adapter implements letterboxing, RGB normalization, class-aware NMS, and coordinate restoration without importing PyTorch. ONNX errors propagate as scan failures instead of becoming inconclusive diagnoses; a missing ONNX file does not fall back to the memory-heavy backend. Existing postprocessing, crop resolution, guidance, privacy, and persistence remain in place. The `.pt` weights remain available locally and for offline model-inspection commands, which require the development dependencies.

Offline validation on November 25, 2026:

- `python scripts/compare_onnx.py`: all eight bundled samples matched PyTorch detection counts and classes; maximum confidence difference was 0.0000015 and maximum coordinate difference was 0.000123 pixels. This is a regression sample, not a new model-accuracy evaluation.
- `VEDANTA_INFERENCE_BACKEND=onnx python scripts/measure_yolo_memory.py --full --large`: Windows sampled peak RSS 296.6 MiB across synthetic inference, Django initialization, eight sample annotations, and a 16-megapixel synthetic image. No torch module was imported. HTTP upload/response buffers, database persistence, PDF generation, and external guidance are excluded; this does not guarantee the Linux service stays under 512 MiB for every request.
- Reproduce exports offline with `python scripts/export_onnx.py` after installing development requirements plus `onnx`, `onnxruntime`, and their dependencies. Keep exports off the Render startup path. For local ONNX use, install `onnxruntime` in your development environment.

After uploading this change, set `VEDANTA_INFERENCE_BACKEND=onnx` on Render, clear its build cache once to ensure the old PyTorch environment is removed, and deploy. Test small and large real uploads, watch memory metrics, and confirm that scans return results without restarts. Do not increase the plan or assume the memory issue is resolved until that live check passes. If still above 512 MiB, inference needs further optimization or a separate host. To revert the backend on a host with enough memory, restore the development/PyTorch dependencies and set `VEDANTA_INFERENCE_BACKEND=pytorch`; changing the variable alone is insufficient on the lean Render install.
