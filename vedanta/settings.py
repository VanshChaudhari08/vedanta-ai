from pathlib import Path
import os
import mimetypes

# Windows registry MIME mappings can label .js as text/plain. Dev tunnels add
# nosniff, so browsers reject those scripts. Register the correct static types.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")

BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file automatically if present
env_path = BASE_DIR / ".env"
if env_path.exists():
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))

from django.core.exceptions import ImproperlyConfigured

DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
configured_secret = os.environ.get("DJANGO_SECRET_KEY", "")
if not DEBUG and (len(configured_secret) < 50 or configured_secret.startswith(('replace-', 'change-', 'django-insecure-'))):
    raise ImproperlyConfigured('Production requires a unique DJANGO_SECRET_KEY of at least 50 characters.')
SECRET_KEY = configured_secret or "vedanta-development-only-key-change-before-production-8f2c9a17d4e6"
ALLOWED_HOSTS = [host.strip() for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost,[::1]" if DEBUG else "").split(",") if host.strip()]
if not DEBUG and (not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS):
    raise ImproperlyConfigured('Production requires explicit DJANGO_ALLOWED_HOSTS.')
ENABLE_DEMO_LOGIN = DEBUG and os.environ.get('VEDANTA_ENABLE_DEMO_LOGIN', '0') == '1'
RENDER_HOSTNAME = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
if RENDER_HOSTNAME and RENDER_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_HOSTNAME)

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "vedanta",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "vedanta.platform_config.PlatformSettingsMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "vedanta.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "vedanta.views.auth_context",
        "vedanta.platform_config.platform_context",
    ]},
}]
WSGI_APPLICATION = "vedanta.wsgi.application"

# Opt in on hosting; local runserver keeps its existing middleware behavior.
if os.environ.get('SERVE_STATIC_FILES', '0') == '1':
    MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')

# PostgreSQL Database Configuration
DB_ENGINE = os.environ.get("DB_ENGINE", "postgresql")
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()

if DATABASE_URL:
    import dj_database_url
    if not DATABASE_URL.startswith(('postgres://', 'postgresql://')):
        raise ImproperlyConfigured('DATABASE_URL must be a PostgreSQL connection URL.')
    DATABASES = {'default': dj_database_url.parse(
        DATABASE_URL, conn_max_age=0, ssl_require=True,
    )}
    DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
elif DB_ENGINE == "postgresql":
    try:
        import psycopg2  # noqa: F401
        HAS_PSYCOPG2 = True
    except ImportError:
        HAS_PSYCOPG2 = False

    if HAS_PSYCOPG2:
        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": os.environ.get("DB_NAME", "plant_disease_db"),
                "USER": os.environ.get("DB_USER", "postgres"),
                "PASSWORD": os.environ.get("DB_PASSWORD", "1234"),
                "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
                "PORT": os.environ.get("DB_PORT", "5433"),
            }
        }
    else:
        if not DEBUG:
            raise ImproperlyConfigured('The configured PostgreSQL driver is missing.')
        # Local development fallback when the driver is unavailable.
        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": BASE_DIR / "db.sqlite3",
            }
        }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "vedanta.password_validation.PasswordComplexityValidator"},
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / 'staticfiles'
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.environ.get(
    'DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if origin.strip()]
if RENDER_HOSTNAME:
    CSRF_TRUSTED_ORIGINS.append('https://' + RENDER_HOSTNAME)
# Enable only behind a trusted proxy that overwrites this header (such as Render).
if os.environ.get('TRUST_HTTPS_PROXY', '0') == '1':
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/admin-login/"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"

# Production security is enabled automatically when DJANGO_DEBUG=0.
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"


# YouTube uses a dedicated SQLite cache with atomic counters and claims.
YOUTUBE_API_KEY = os.environ.get('YOUTUBE_API_KEY', '')
YOUTUBE_CACHE_TTL = min(86400 * 30, max(60, int(os.environ.get('YOUTUBE_CACHE_TTL', '86400'))))
YOUTUBE_TIMEOUT_SECONDS = min(15, max(1, int(os.environ.get('YOUTUBE_TIMEOUT_SECONDS', '6'))))
YOUTUBE_MAX_SEARCHES = min(2, max(1, int(os.environ.get('YOUTUBE_MAX_SEARCHES', '2'))))
YOUTUBE_DAILY_SEARCH_LIMIT = max(1, int(os.environ.get('YOUTUBE_DAILY_SEARCH_LIMIT', '80')))
YOUTUBE_RATE_LIMIT = max(1, int(os.environ.get('YOUTUBE_RATE_LIMIT', '20')))
YOUTUBE_EDUCATIONAL_CHANNEL_IDS = [s.strip() for s in os.environ.get('YOUTUBE_EDUCATIONAL_CHANNEL_IDS', '').split(',') if s.strip()]

MIDDLEWARE.append('vedanta.youtube.YouTubeResultSecurityMiddleware')

YOUTUBE_FEED_CACHE_TTL = min(86400, max(60, int(os.environ.get("YOUTUBE_FEED_CACHE_TTL", "3600"))))

YOUTUBE_SEARCH_MIN_LENGTH = max(3, min(20, int(os.environ.get("YOUTUBE_SEARCH_MIN_LENGTH", "3"))))
YOUTUBE_SEARCH_DEBOUNCE_MS = max(400, min(1000, int(os.environ.get("YOUTUBE_SEARCH_DEBOUNCE_MS", "500"))))

# A user's website language is independent of diagnosis labels and model data.
LANGUAGES = [('en', 'English'), ('hi', '\u0939\u093f\u0928\u094d\u0926\u0940'), ('gu', '\u0a97\u0ac1\u0a9c\u0ab0\u0abe\u0aa4\u0ac0')]
LANGUAGE_COOKIE_NAME = 'vedanta_language'
LANGUAGE_COOKIE_AGE = 31536000
LANGUAGE_COOKIE_HTTPONLY = True
LANGUAGE_COOKIE_SAMESITE = 'Lax'
LANGUAGE_COOKIE_SECURE = not DEBUG

LOCALE_PATHS = [BASE_DIR / 'locale']

# Optional deployment font covering the languages used in saved reports.
REPORT_PDF_FONT = os.environ.get("REPORT_PDF_FONT", "")

# Password-reset email credentials remain on the server.
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '').strip()
EMAIL_HOST = os.environ.get('SMTP_HOST','smtp.gmail.com')
EMAIL_PORT = int(os.environ.get('SMTP_PORT','465'))
EMAIL_USE_SSL = EMAIL_PORT == 465
EMAIL_USE_TLS = not EMAIL_USE_SSL
EMAIL_HOST_USER = os.environ.get('SMTP_USER','')
EMAIL_HOST_PASSWORD = os.environ.get('SMTP_PASS',os.environ.get('SMTP_APP_PASSWORD','')).replace(' ','')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER)
EMAIL_TIMEOUT = 15
PASSWORD_RESET_TIMEOUT = 3600

# Run process_recovery_emails as a supervised worker in production.
RECOVERY_INLINE_WORKER = os.environ.get("RECOVERY_INLINE_WORKER", "1") == "1"

RECOVERY_SECRET = os.environ.get("RECOVERY_SECRET", SECRET_KEY)
