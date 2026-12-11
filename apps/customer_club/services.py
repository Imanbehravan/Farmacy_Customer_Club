import logging
import threading
from datetime import timedelta

import jdatetime
from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from .models import Discount

logger = logging.getLogger(__name__)


def _send_discount_sms(phone, percentage, expires_text):
    """پیامک تخفیف؛ هیچ‌وقت استثنا بیرون نمی‌دهد (ثبت تخفیف نباید خراب شود)."""
    from apps.accounts import sms

    try:
        sms.send_discount_notice(phone, percentage, expires_text)
    except sms.SMSError as exc:
        logger.error('ارسال پیامک تخفیف به %s ناموفق بود: %s', phone[:4] + '***' + phone[-4:], exc)
    except Exception:
        logger.exception('خطای پیش‌بینی‌نشده هنگام ارسال پیامک تخفیف')
    finally:
        if getattr(settings, 'SMS_ASYNC', True):
            close_old_connections()


def _dispatch_discount_sms(phone, percentage, expires_text):
    if getattr(settings, 'SMS_ASYNC', True):
        threading.Thread(
            target=_send_discount_sms,
            args=(phone, percentage, expires_text),
            daemon=True,
        ).start()
    else:
        _send_discount_sms(phone, percentage, expires_text)


def grant_discount(user_id, percentage, days, discount_type='cosmetic'):
    """
    یک تخفیف شخصی برای کاربر می‌سازد، اعلان داخلی می‌فرستد و بعد از commit پیامک می‌کند.
    خروجی: (discount, None) یا (None, 'already_active') اگر تخفیف فعال دارد.
    """
    from apps.notifications.models import Notification

    now = timezone.now()
    expires_at = timezone.localtime(now + timedelta(days=days)).replace(
        hour=23, minute=59, second=59, microsecond=0
    )

    with transaction.atomic():
        # قفل ردیف کاربر تا دوبار کلیک دو تخفیف نسازد
        user = get_user_model().objects.select_for_update().get(pk=user_id)
        if Discount.objects.filter(
            user_id=user_id, is_used=False, expires_at__gt=now
        ).exists():
            return None, 'already_active'

        discount = Discount.objects.create(
            user_id=user_id,
            discount_type=discount_type,
            percentage=percentage,
            expires_at=expires_at,
        )

        expires_j = jdatetime.datetime.fromgregorian(datetime=expires_at).strftime('%Y/%m/%d')
        Notification.objects.create(
            user_id=user_id,
            title=f'🎁 تخفیف {percentage}٪ مخصوص شما',
            message=(
                f'یک تخفیف {percentage}٪ برای خرید اقلام آرایشی-بهداشتی برای شما فعال شد.\n'
                f'اعتبار: تا {expires_j}\n'
                f'هنگام خرید در داروخانه، تخفیف به‌صورت خودکار اعمال می‌شود و یک‌بار مصرف است.'
            ),
            notification_type='discount',
        )

        phone = user.phone_number
        transaction.on_commit(
            lambda: _dispatch_discount_sms(phone, percentage, expires_j)
        )
    return discount, None