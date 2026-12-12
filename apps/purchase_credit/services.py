import logging
import threading
from datetime import timedelta

import jdatetime
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    LoyaltyCustomer,
    PurchaseCreditCampaign,
    PurchaseCreditTier,
    CustomerCredit,
)

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# کمکی‌ها
# ─────────────────────────────────────────────

def jalali_date(value):
    """تاریخ شمسی به‌صورت 1405/03/21 (بدون فاصله؛ مناسب توکن پیامک)."""
    if not value:
        return ''

    if timezone.is_aware(value):
        value = timezone.localtime(value)

    return jdatetime.date.fromgregorian(
        date=value.date()
    ).strftime('%Y/%m/%d')


def pick_tier(invoice_amount, now=None, campaign_id=None):
    """
    بازه‌ی تخفیف مناسب مبلغ فاکتور را از بین کمپین‌های در حال اجرا پیدا می‌کند.
    هر بازه به‌صورت [شروع، سقف) است: «۱ تا ۲ میلیون» شامل ۱ میلیون و کمتر از
    ۲ میلیون می‌شود.
    اگر چند کمپین هم‌زمان فعال باشند، بازه‌ی با بیشترین درصد انتخاب می‌شود
    (به‌جای اینکه صندوق‌دار با خطا روبه‌رو شود).
    """
    now = now or timezone.now()

    campaigns = PurchaseCreditCampaign.objects.filter(
        is_active=True,
        start_at__lte=now,
        end_at__gte=now,
    )

    if campaign_id is not None:
        campaigns = campaigns.filter(id=campaign_id)

    return (
        PurchaseCreditTier.objects
        .filter(
            campaign__in=campaigns,
            min_amount__lte=invoice_amount,
        )
        .filter(
            Q(max_amount__isnull=True)
            | Q(max_amount__gt=invoice_amount)
        )
        .select_related('campaign')
        .order_by('-percentage', '-campaign__created_at')
        .first()
    )


def _create_credit(customer, tier, invoice_amount, invoice_reference, now):
    campaign = tier.campaign

    return CustomerCredit.objects.create(
        customer=customer,
        campaign=campaign,
        tier=tier,
        invoice_amount=invoice_amount,
        invoice_reference=invoice_reference,
        percentage=tier.percentage,
        issued_at=now,
        expires_at=now + timedelta(days=campaign.validity_days),
    )


# ─────────────────────────────────────────────
# اطلاع‌رسانی: اعلان داخل داشبورد + پیامک
# ─────────────────────────────────────────────

def _credit_message(credit):
    expires = jalali_date(credit.expires_at)

    return (
        f'یک اعتبار خرید {credit.percentage}٪ برای اقلام آرایشی-بهداشتی '
        f'به حساب شما اضافه شد.\n'
        f'کد اعتبار: {credit.code}\n'
        f'اعتبار تا: {expires}\n'
        f'هنگام خرید بعدی از داروخانه، کد را به صندوق‌دار بگویید؛ '
        f'اعتبار یک‌بار مصرف است.'
    )


def create_inapp_notification(credit):
    """
    اعلان داخل داشبورد (و Push) برای مشتری دارای حساب کاربری.
    مشتری حضوری حساب ندارد و فقط پیامک می‌گیرد.
    """
    user_id = credit.customer.user_id

    if not user_id:
        return None

    from apps.notifications.models import Notification

    return Notification.objects.create(
        user_id=user_id,
        title=f'🎁 اعتبار خرید {credit.percentage}٪ برای شما فعال شد',
        message=_credit_message(credit),
        notification_type='credit',
    )


def _send_credit_sms(credit_id):
    """ارسال پیامک و ثبت زمان ارسال؛ هیچ‌وقت استثنا بیرون نمی‌دهد."""
    from apps.accounts import sms

    try:
        credit = CustomerCredit.objects.select_related('customer').get(
            pk=credit_id
        )

        if credit.sms_sent_at:
            return False

        sms.send_credit_notice(
            credit.customer.phone_number,
            credit.percentage,
            credit.code,
            jalali_date(credit.expires_at),
        )

        CustomerCredit.objects.filter(pk=credit_id).update(
            sms_sent_at=timezone.now()
        )
        return True

    except sms.SMSError as exc:
        logger.error(
            'ارسال پیامک اعتبار %s ناموفق بود: %s', credit_id, exc
        )
    except Exception:
        logger.exception(
            'خطای پیش‌بینی‌نشده هنگام ارسال پیامک اعتبار %s', credit_id
        )
    finally:
        if getattr(settings, 'SMS_ASYNC', True):
            close_old_connections()

    return False


def _dispatch_sms(credit_id):
    if getattr(settings, 'SMS_ASYNC', True):
        threading.Thread(
            target=_send_credit_sms,
            args=(credit_id,),
            daemon=True,
        ).start()
    else:
        _send_credit_sms(credit_id)


def announce_credit(credit):
    """
    بعد از صدور اعتبار صدا زده می‌شود:
      ۱) اعلان داخل داشبورد همین‌جا (هم‌تراکنش با صدور اعتبار) ساخته می‌شود؛
      ۲) پیامک بعد از commit ارسال می‌شود تا خطای شبکه چیزی را خراب نکند.
    """
    try:
        with transaction.atomic():
            create_inapp_notification(credit)
    except Exception:
        logger.exception('ساخت اعلان اعتبار %s ناموفق بود', credit.pk)

    transaction.on_commit(lambda: _dispatch_sms(credit.pk))


def announce_existing_credits(customer, user):
    """
    وقتی مشتری حضوری برای اولین بار ثبت‌نام می‌کند، اعتبارهای معتبرش
    در داشبورد اعلان می‌شوند (پیامک قبلاً رفته است).
    """
    from apps.notifications.models import Notification

    now = timezone.now()

    credits = CustomerCredit.objects.filter(
        customer=customer,
        is_active=True,
        is_used=False,
        expires_at__gt=now,
    )

    for credit in credits:
        Notification.objects.create(
            user=user,
            title=f'🎁 اعتبار خرید {credit.percentage}٪ در انتظار شماست',
            message=_credit_message(credit),
            notification_type='credit',
        )


# ─────────────────────────────────────────────
# صدور اعتبار اولیه برای مشتری حضوری جدید
# ─────────────────────────────────────────────

def issue_purchase_credit(
    phone_number,
    invoice_reference,
    invoice_amount,
    first_name='',
    last_name='',
    campaign_id=None,
):
    """
    صدور دستی اعتبار برای هر مشتری (جدید، حضوری قبلی یا ثبت‌نام‌شده) بر اساس
    مبلغ یک فاکتور. محدودیت «فقط بار اول» وجود ندارد؛ فقط هر شماره‌ی فاکتور
    یک‌بار اعتبار می‌گیرد. بعد از صدور، پیامک و اعلان خودکار ارسال می‌شود.
    """

    User = get_user_model()

    phone_number = str(phone_number).strip()
    invoice_reference = str(invoice_reference).strip()
    first_name = str(first_name or '').strip()
    last_name = str(last_name or '').strip()

    if (
        len(phone_number) != 11
        or not phone_number.isdigit()
        or not phone_number.startswith('09')
    ):
        raise ValidationError('شماره موبایل معتبر نیست.')

    if not invoice_reference:
        raise ValidationError('شماره فاکتور الزامی است.')

    try:
        invoice_amount = int(invoice_amount)
    except (TypeError, ValueError):
        raise ValidationError('مبلغ فاکتور معتبر نیست.')

    if invoice_amount <= 0:
        raise ValidationError('مبلغ فاکتور باید بیشتر از صفر باشد.')

    now = timezone.now()

    try:
        with transaction.atomic():

            # جلوگیری از صدور مجدد برای یک شماره فاکتور
            if CustomerCredit.objects.filter(
                invoice_reference=invoice_reference
            ).exists():
                raise ValidationError(
                    'برای این شماره فاکتور قبلاً اعتبار صادر شده است.'
                )

            # بازه‌ی تخفیف را قبل از ساخت مشتری پیدا می‌کنیم تا در صورت
            # نبودن کمپین، مشتری بی‌اعتبار ساخته نشود
            tier = pick_tier(invoice_amount, now, campaign_id)

            if tier is None:
                raise ValidationError(
                    'هیچ کمپین و بازه تخفیف فعالی برای این مبلغ پیدا نشد.'
                )

            user = User.objects.filter(phone_number=phone_number).first()

            if user:
                customer = get_or_create_customer_for_user(user)
            else:
                customer, created = LoyaltyCustomer.objects.get_or_create(
                    phone_number=phone_number,
                    defaults={
                        'first_name': first_name,
                        'last_name': last_name,
                    }
                )

                if (
                    not created
                    and not customer.first_name
                    and not customer.last_name
                    and (first_name or last_name)
                ):
                    customer.first_name = first_name
                    customer.last_name = last_name
                    customer.save(update_fields=['first_name', 'last_name'])

            if not customer.is_active:
                raise ValidationError('این مشتری در باشگاه غیرفعال شده است.')

            credit = _create_credit(
                customer, tier, invoice_amount, invoice_reference, now
            )

            announce_credit(credit)

            return credit

    except IntegrityError:
        if CustomerCredit.objects.filter(
            invoice_reference=invoice_reference
        ).exists():
            raise ValidationError(
                'برای این شماره فاکتور قبلاً اعتبار صادر شده است.'
            )

        raise ValidationError(
            'خطایی هنگام ثبت مشتری یا صدور اعتبار رخ داد. '
            'دوباره تلاش کنید.'
        )


# ─────────────────────────────────────────────
# اعتبار بعد از هر فاکتور (جایگزین قانون قدیمی «خرید یک میلیون»)
# ─────────────────────────────────────────────

def get_or_create_customer_for_user(user):
    """مشتری باشگاه مرتبط با کاربر ثبت‌نام‌شده (در صورت نبودن ساخته می‌شود)."""
    customer = LoyaltyCustomer.objects.filter(
        phone_number=user.phone_number
    ).first()

    if customer is None:
        return LoyaltyCustomer.objects.create(
            phone_number=user.phone_number,
            first_name=user.first_name,
            last_name=user.last_name,
            user=user,
        )

    if customer.user_id is None and not LoyaltyCustomer.objects.filter(
        user=user
    ).exists():
        customer.user = user
        customer.save(update_fields=['user'])

    return customer


def issue_credit_for_purchase(purchase):
    """
    بعد از ثبت هر فاکتور، اگر مبلغ پرداختی در یکی از بازه‌های کمپین فعال
    بیفتد، یک اعتبار خرید برای مشتری صادر و به او اطلاع داده می‌شود.

    قوانین:
      * به‌طور پیش‌فرض مشتری هم‌زمان بیش از یک اعتبار معتبر و مصرف‌نشده
        نمی‌گیرد؛ ادمین در تنظیمات کمپین می‌تواند این را تغییر دهد.
      * برای هر فاکتور فقط یک‌بار صادر می‌شود.
      * خروجی: CustomerCredit یا None.
    """
    amount = purchase.amount or 0

    if amount <= 0:
        return None

    if purchase.purchase_credit_customer_id:
        customer = purchase.purchase_credit_customer
    elif purchase.user_id:
        customer = get_or_create_customer_for_user(purchase.user)
    else:
        return None

    if not customer.is_active:
        return None

    reference = f'PUR-{purchase.pk}'

    if CustomerCredit.objects.filter(invoice_reference=reference).exists():
        return None

    now = timezone.now()

    tier = pick_tier(amount, now)

    if tier is None:
        return None

    # طبق تنظیم کمپین، تا وقتی مشتری اعتبار استفاده‌نشده دارد اعتبار تازه
    # صادر نمی‌شود (مگر ادمین اجازه‌ی چند اعتبار هم‌زمان را فعال کرده باشد).
    if not tier.campaign.allow_multiple_active_credits and (
        CustomerCredit.objects.filter(
            customer=customer,
            is_active=True,
            is_used=False,
            expires_at__gt=now,
        ).exists()
    ):
        return None

    credit = _create_credit(customer, tier, amount, reference, now)
    announce_credit(credit)

    return credit
