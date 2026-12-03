import os
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url
from django.core.exceptions import ImproperlyConfigured

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

BASE_DIR = Path(__file__).resolve().parent.parent

# Fail loudly if SECRET_KEY is missing or is the dev placeholder in production
_SECRET_KEY = os.environ.get("SECRET_KEY", "")
DEBUG = os.environ.get("DEBUG", "false").lower() == "true"
# Scope survey responses to the active cohort through the respondent's person (#99).
# Off: it hid every respondent who is not a patient.
SURVEY_COHORT_SCOPING = os.environ.get("SURVEY_COHORT_SCOPING", "false").lower() == "true"
# Thin-cohort thresholds: a Kaplan-Meier curve or comparison with fewer events,
# or a rate with a smaller denominator, is flagged as unreliable in the UI.
def _env_threshold(name, default):
    """Positive int from the environment; blank or invalid values fall back to
    the default rather than taking the app down over a display threshold."""
    try:
        return max(1, int(os.environ.get(name) or default))
    except ValueError:
        return default


KM_MIN_EVENTS = _env_threshold("KM_MIN_EVENTS", 10)
RATE_MIN_N = _env_threshold("RATE_MIN_N", 10)
# Censoring tick marks are drawn on a KM curve only up to this many distinct
# censoring times; beyond it they are withheld rather than clutter the chart.
KM_MAX_CENSOR_MARKS = _env_threshold("KM_MAX_CENSOR_MARKS", 100)

if not _SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("SECRET_KEY environment variable is required in production.")
    _SECRET_KEY = "dev-secret-key-only-for-local-do-not-use-in-production"

SECRET_KEY = _SECRET_KEY

ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,.onrender.com,prism.healthkey.ai").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "rest_framework",
    "anymail",
    "corsheaders",
    "accounts",
    "patients",
    "cohorts",
    "metrics",
    "surveys",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "analytics_project.urls"
WSGI_APPLICATION = "analytics_project.wsgi.application"

_db_url = os.environ.get("DATABASE_URL", "")
_ssl_require = bool(_db_url) and "localhost" not in _db_url and "127.0.0.1" not in _db_url

DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL",
        conn_max_age=600,
        ssl_require=_ssl_require,
        conn_health_checks=True,
    )
}

# PROMOP renamed this column in migration 0222. Environments migrate
# independently, so retain the legacy default until their database is upgraded.
CYTOGENETIC_MARKERS_DB_COLUMN = os.environ.get(
    "CYTOGENETIC_MARKERS_DB_COLUMN", "cytogenic_markers"
)
if CYTOGENETIC_MARKERS_DB_COLUMN not in {"cytogenic_markers", "cytogenetic_markers"}:
    raise ImproperlyConfigured("Invalid CYTOGENETIC_MARKERS_DB_COLUMN.")

AUTH_USER_MODEL = "accounts.Identity"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
AUTHENTICATION_BACKENDS = ["accounts.backends.EmailBackend"]

# Session config — shared with promop via same SECRET_KEY + DB
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_DOMAIN = os.environ.get("SESSION_COOKIE_DOMAIN")  # set to .healthkey.ai on Render
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_HTTPONLY = True
# CSRF cookie must be readable by JS so the frontend can send X-CSRFToken
CSRF_COOKIE_HTTPONLY = False

CORS_ALLOW_CREDENTIALS = True

if not DEBUG:
    CSRF_COOKIE_SECURE = True

_extra_csrf = os.environ.get("CSRF_TRUSTED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS = [o for o in _extra_csrf.split(",") if o]
if not DEBUG:
    CSRF_TRUSTED_ORIGINS += ["https://prism.healthkey.ai"]
else:
    CSRF_TRUSTED_ORIGINS += ["http://localhost:5173", "http://127.0.0.1:5173"]

# Email — Mailgun via anymail when API key is present, console otherwise
_mailgun_configured = bool(
    os.environ.get("MAILGUN_API_KEY") and os.environ.get("MAILGUN_SENDER_DOMAIN")
)
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    (
        "anymail.backends.mailgun.EmailBackend"
        if _mailgun_configured
        else "django.core.mail.backends.console.EmailBackend"
    ),
)
ANYMAIL = {}
if os.environ.get("MAILGUN_API_KEY"):
    ANYMAIL["MAILGUN_API_KEY"] = os.environ["MAILGUN_API_KEY"]
if os.environ.get("MAILGUN_SENDER_DOMAIN"):
    ANYMAIL["MAILGUN_SENDER_DOMAIN"] = os.environ["MAILGUN_SENDER_DOMAIN"]
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "noreply@healthkey.ai")
FRONTEND_URL = os.environ.get("FRONTEND_URL", "https://prism.healthkey.ai")

# Self-service sign-up. Set SIGNUP_ENABLED=false on deployments where accounts
# are created only by an operator.
SIGNUP_ENABLED = os.environ.get("SIGNUP_ENABLED", "true").lower() in ("1", "true", "yes")

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"
WHITENOISE_ROOT = BASE_DIR.parent / "frontend" / "dist"
WHITENOISE_INDEX_FILE = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": "20/min", "cohort_export": "10/hour"},
}

CORS_ALLOW_ALL_ORIGINS = DEBUG
_extra_origins = os.environ.get("CORS_ALLOWED_ORIGINS", "")
CORS_ALLOWED_ORIGINS = [*([o for o in _extra_origins.split(",") if o])]
if DEBUG:
    CORS_ALLOWED_ORIGINS += ["http://localhost:5173", "http://127.0.0.1:5173"]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
