from django.conf import settings


def pwa(request):
    return {
        'VAPID_PUBLIC_KEY': settings.VAPID_PUBLIC_KEY,
        'PWA_VERSION': settings.PWA_VERSION,
        'SITE_NAME': settings.SITE_NAME,
        'PWA_SHORT_NAME': settings.PWA_SHORT_NAME,
        'PHARMACY_NAME': settings.PHARMACY_NAME,
        'PHARMACY_ADDRESS': settings.PHARMACY_ADDRESS,
        'PHARMACY_ADDRESS_SHORT': settings.PHARMACY_ADDRESS_SHORT,
    }
