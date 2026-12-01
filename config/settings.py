from pathlib import Path
from decouple import config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SECRET_KEY', default='django-insecure-change-me-in-production')
DEBUG = config('DEBUG', default=True, cast=bool)
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='*').split(',')

INSTALLED_APPS = [
    'jazzmin',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'channels',
    'apps.accounts',
    'apps.prescriptions',
    'apps.customer_club',
    'apps.notifications',
    'apps.chat',
    'apps.blog',
    'django_filters',
    "apps.reports",
    "jalali_date",
    'apps.customer_ranking',
    'apps.purchase_credit.apps.PurchaseCreditConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'config.middleware.TimezoneMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
             "builtins": ["apps.reports.templatetags.reports_jalali"],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('POSTGRES_DB', default='pharmacy_club'),
        'USER': config('POSTGRES_USER', default='pharmacy_user'),
        'PASSWORD': config('POSTGRES_PASSWORD', default='pharmacy_pass_2024'),
        'HOST': config('DB_HOST', default='db'),
        'PORT': config('DB_PORT', default='5432'),
    }
}

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [config('REDIS_URL', default='redis://redis:6379/0')],
        },
    },
}

AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'fa-ir'
TIME_ZONE = 'Asia/Tehran'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATICFILES_STORAGE = 'whitenoise.storage.CompressedStaticFilesStorage'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/'

# Customer Club Settings
MONTHLY_PURCHASE_THRESHOLD = 1_000_000  # 1 million Toman
DISCOUNT_PERCENTAGE = 10
DISCOUNT_CATEGORY = 'cosmetic'

# Jazzmin Admin Config
JAZZMIN_SETTINGS = {
    "site_title": "باشگاه مشتریان داروخانه",
    "site_header": "داروخانه",
    "site_brand": "باشگاه مشتریان",
    "welcome_sign": "خوش آمدید",
    "language_chooser": False,
    "show_sidebar": True,
    "navigation_expanded": True,
    "icons": {
        "accounts.User": "fas fa-user",
        "prescriptions.Prescription": "fas fa-file-prescription",
        "customer_club.Purchase": "fas fa-shopping-cart",
        "customer_club.Discount": "fas fa-percent",
        "notifications.Notification": "fas fa-bell",
        "chat.ChatRoom": "fas fa-comments",
    },
    "custom_css": "css/admin.css",
}

# ---------------------------------------------------------------------------
# پیامک کد تایید (کاوه‌نگار)
# ---------------------------------------------------------------------------
KAVENEGAR_API_KEY = config('KAVENEGAR_API_KEY', default='')
KAVENEGAR_TEMPLATE = config('KAVENEGAR_TEMPLATE', default='verify')
KAVENEGAR_TIMEOUT = config('KAVENEGAR_TIMEOUT', default=10, cast=int)

# نمایش کد روی صفحه فقط وقتی مجاز است که کلید پیامک تنظیم نشده باشد (حالت موقت/توسعه).
# به‌محض تنظیم KAVENEGAR_API_KEY به‌صورت خودکار خاموش می‌شود.
OTP_SHOW_ON_SCREEN = config('OTP_SHOW_ON_SCREEN', default=not bool(KAVENEGAR_API_KEY), cast=bool)
OTP_COOLDOWN_SECONDS = config('OTP_COOLDOWN_SECONDS', default=120, cast=int)
OTP_MAX_PER_HOUR = config('OTP_MAX_PER_HOUR', default=5, cast=int)
OTP_MAX_PER_IP_HOUR = config('OTP_MAX_PER_IP_HOUR', default=30, cast=int)
OTP_MAX_ATTEMPTS = config('OTP_MAX_ATTEMPTS', default=5, cast=int)

# ---------------------------------------------------------------------------
# پشت nginx / HTTPS
# ---------------------------------------------------------------------------
# مثال: CSRF_TRUSTED_ORIGINS=https://example.ir,https://www.example.ir
CSRF_TRUSTED_ORIGINS = [o.strip() for o in config('CSRF_TRUSTED_ORIGINS', default='').split(',') if o.strip()]
if config('USE_X_FORWARDED_PROTO', default=False, cast=bool):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {'apps': {'handlers': ['console'], 'level': 'INFO'}},
}
CSRF_COOKIE_SECURE = config('SECURE_COOKIES', default=False, cast=bool)
SESSION_COOKIE_SECURE = config('SECURE_COOKIES', default=False, cast=bool)
