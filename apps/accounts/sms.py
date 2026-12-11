"""
ارسال پیامک کد تایید با «Verify Lookup» کاوه‌نگار.

تنظیمات (از .env):
    KAVENEGAR_API_KEY   کلید API پنل کاوه‌نگار
    KAVENEGAR_TEMPLATE  نام قالب تایید (مثلاً verify) — متن قالب باید %token داشته باشد
    KAVENEGAR_SENDER    (اختیاری) فقط اگر قالب ندارید و پیامک ساده می‌فرستید
    KAVENEGAR_CREDIT_TEMPLATE  (اختیاری) نام قالب پیامک «اعتبار خرید» (token, token2, token3)
    KAVENEGAR_DISCOUNT_TEMPLATE (اختیاری) نام قالب پیامک «تخفیف مشتریان وفادار» (token, token2)
"""
import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

API_BASE = 'https://api.kavenegar.com/v1'


class SMSError(Exception):
    """خطا در ارسال پیامک (متن خطا فقط برای لاگ است، نه نمایش به کاربر)."""


def _api_key():
    return (getattr(settings, 'KAVENEGAR_API_KEY', '') or '').strip()


def is_configured():
    return bool(_api_key())


def _call(url, data, api_key):
    """درخواست به کاوه‌نگار؛ در هر خطا SMSError پرتاب می‌شود."""
    try:
        resp = requests.post(url, data=data, timeout=getattr(settings, 'SMS_TIMEOUT', 10))
    except requests.RequestException as exc:
        # کلید API داخل آدرس است؛ نباید وارد لاگ شود
        raise SMSError(f'خطای شبکه: {str(exc).replace(api_key, "***")}') from exc

    try:
        body = resp.json()
    except ValueError as exc:
        raise SMSError(f'پاسخ نامعتبر از کاوه‌نگار (HTTP {resp.status_code})') from exc

    result = body.get('return') or {}
    if resp.status_code != 200 or result.get('status') != 200:
        raise SMSError(f'کاوه‌نگار (HTTP {resp.status_code}): {result}')


def send_otp(phone, code):
    """
    کد تایید را به شماره‌ی موبایل پیامک می‌کند.
    در صورت هر خطا SMSError پرتاب می‌شود.
    """
    api_key = _api_key()
    if not api_key:
        raise SMSError('KAVENEGAR_API_KEY در .env تنظیم نشده است.')

    template = (getattr(settings, 'KAVENEGAR_TEMPLATE', '') or '').strip()
    if template:
        url = f'{API_BASE}/{api_key}/verify/lookup.json'
        data = {'receptor': phone, 'token': code, 'template': template}
    else:
        sender = (getattr(settings, 'KAVENEGAR_SENDER', '') or '').strip()
        if not sender:
            raise SMSError('KAVENEGAR_TEMPLATE یا KAVENEGAR_SENDER باید در .env تنظیم شود.')
        url = f'{API_BASE}/{api_key}/sms/send.json'
        data = {'receptor': phone, 'sender': sender,
                'message': f'کد تایید باشگاه مشتریان: {code}'}

    _call(url, data, api_key)


def _send_notice(phone, template, tokens, plain_message, config_hint):
    """
    ارسال یک پیامک اطلاع‌رسانی:
      * اگر نام قالب داده شده باشد، با Verify Lookup (token, token2, token3)؛
      * وگرنه، در صورت وجود KAVENEGAR_SENDER، پیامک ساده.
    """
    api_key = _api_key()
    if not api_key:
        raise SMSError('KAVENEGAR_API_KEY در .env تنظیم نشده است.')

    template = (template or '').strip()
    if template:
        url = f'{API_BASE}/{api_key}/verify/lookup.json'
        data = {'receptor': phone, 'template': template}
        for index, value in enumerate(tokens, start=1):
            data['token' if index == 1 else f'token{index}'] = str(value)
    else:
        sender = (getattr(settings, 'KAVENEGAR_SENDER', '') or '').strip()
        if not sender:
            raise SMSError(f'{config_hint} یا KAVENEGAR_SENDER باید در .env تنظیم شود.')
        url = f'{API_BASE}/{api_key}/sms/send.json'
        data = {'receptor': phone, 'sender': sender, 'message': plain_message}

    _call(url, data, api_key)


def send_credit_notice(phone, percentage, code, expires_text):
    """
    پیامک «اعتبار خرید برای شما فعال شد».
    قالب کاوه‌نگار (KAVENEGAR_CREDIT_TEMPLATE) با %token درصد، %token2 کد، %token3 تاریخ انقضا.
    """
    pharmacy = getattr(settings, 'PHARMACY_NAME', 'داروخانه')
    _send_notice(
        phone,
        getattr(settings, 'KAVENEGAR_CREDIT_TEMPLATE', ''),
        [percentage, code, expires_text],
        (
            f'اعتبار خرید {percentage} درصدی {pharmacy} برای شما فعال شد.\n'
            f'کد: {code}\n'
            f'اعتبار تا {expires_text}\n'
            f'هنگام خرید اقلام آرایشی-بهداشتی در داروخانه اعمال می‌شود.'
        ),
        'KAVENEGAR_CREDIT_TEMPLATE',
    )


def send_discount_notice(phone, percentage, expires_text):
    """
    پیامک «تخفیف ویژه‌ی مشتریان وفادار برای شما فعال شد».
    قالب کاوه‌نگار (KAVENEGAR_DISCOUNT_TEMPLATE) با %token درصد و %token2 تاریخ انقضا.
    """
    pharmacy = getattr(settings, 'PHARMACY_NAME', 'داروخانه')
    _send_notice(
        phone,
        getattr(settings, 'KAVENEGAR_DISCOUNT_TEMPLATE', ''),
        [percentage, expires_text],
        (
            f'تخفیف {percentage} درصدی ویژه‌ی شما در {pharmacy} فعال شد.\n'
            f'اعتبار تا {expires_text}\n'
            f'هنگام خرید اقلام آرایشی-بهداشتی به‌صورت خودکار اعمال می‌شود.'
        ),
        'KAVENEGAR_DISCOUNT_TEMPLATE',
    )
