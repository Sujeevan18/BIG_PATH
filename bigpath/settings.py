import os
import ipaddress
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("BIGPATH_DEV") == "1"
SECRET_KEY = os.getenv("BIGPATH_SECRET_KEY", "django-insecure-local-development-key" if DEBUG else "")
if not DEBUG and (len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 15 or SECRET_KEY.startswith("django-insecure-")):
    raise ImproperlyConfigured("Set BIGPATH_SECRET_KEY to a unique random value with at least 50 characters.")

ALLOWED_HOSTS = [host.strip() for host in os.getenv("BIGPATH_HOSTS", "localhost,127.0.0.1,[::1]" if DEBUG else "").split(",") if host.strip()]
if not DEBUG and (not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS):
    raise ImproperlyConfigured("Set BIGPATH_HOSTS to the exact deployment hostname(s).")

try:
    ACCESS_CIDRS = tuple(ipaddress.ip_network(value.strip(), strict=False)
                         for value in os.getenv("BIGPATH_ACCESS_CIDRS", "").split(",") if value.strip())
except ValueError as error:
    raise ImproperlyConfigured("BIGPATH_ACCESS_CIDRS must contain valid comma-separated IP networks.") from error
if DEBUG and not ACCESS_CIDRS:
    ACCESS_CIDRS = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))
if not DEBUG and (not ACCESS_CIDRS or any(network.prefixlen == 0 for network in ACCESS_CIDRS)):
    raise ImproperlyConfigured("Set BIGPATH_ACCESS_CIDRS to the actual private office or VPN networks allowed to use the portal.")

PASSWORD_RESET_CODE_TTL_SECONDS = 600
PASSWORD_RESET_CODE_MAX_ATTEMPTS = 5
PASSWORD_RESET_RESEND_SECONDS = 60
if DEBUG:
    EMAIL_BACKEND = os.getenv("BIGPATH_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
else:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.getenv("BIGPATH_EMAIL_HOST", "")
    EMAIL_PORT = int(os.getenv("BIGPATH_EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.getenv("BIGPATH_EMAIL_USER", "")
    EMAIL_HOST_PASSWORD = os.getenv("BIGPATH_EMAIL_PASSWORD", "")
    EMAIL_USE_TLS = True
    EMAIL_USE_SSL = False
    EMAIL_TIMEOUT = 10
    DEFAULT_FROM_EMAIL = os.getenv("BIGPATH_EMAIL_FROM", "")
    if not all((EMAIL_HOST, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, DEFAULT_FROM_EMAIL)):
        raise ImproperlyConfigured("Configure BIGPATH_EMAIL_HOST, BIGPATH_EMAIL_USER, BIGPATH_EMAIL_PASSWORD, and BIGPATH_EMAIL_FROM for recovery email.")

ROOT_URLCONF = "bigpath.urls"
WSGI_APPLICATION = "bigpath.wsgi.application"
INSTALLED_APPS = [
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.staticfiles", "bigpath",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "bigpath.views.private_headers",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": ["django.template.context_processors.request", "django.contrib.auth.context_processors.auth"]},
}]
DATA_DIR = Path(os.getenv("BIGPATH_DATA_DIR", BASE_DIR / "data")).resolve()
DATA_DIR.mkdir(mode=0o700, exist_ok=True, parents=True)
DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": DATA_DIR / "bigpath.sqlite3",
    "OPTIONS": {"timeout": 15, "transaction_mode": "IMMEDIATE"},
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "static-build"
TIME_ZONE = "Asia/Colombo"
USE_TZ = True

PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher", "django.contrib.auth.hashers.PBKDF2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 15}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
SESSION_COOKIE_NAME = "bigpath_session" if DEBUG else "__Host-bigpath_session"
CSRF_COOKIE_NAME = "bigpath_csrf" if DEBUG else "__Host-bigpath_csrf"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_PRELOAD = not DEBUG
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_FAILURE_VIEW = "bigpath.views.csrf_failure"
DATA_UPLOAD_MAX_MEMORY_SIZE = 64 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 100
DATA_UPLOAD_MAX_NUMBER_FILES = 1
FILE_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

TRUST_HTTPS_PROXY = os.getenv("BIGPATH_TRUST_HTTPS_PROXY") == "1"
if TRUST_HTTPS_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
