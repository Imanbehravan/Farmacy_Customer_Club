
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    LoyaltyCustomer,
    PurchaseCreditCampaign,
    PurchaseCreditTier,
    CustomerCredit,
)


def issue_purchase_credit(
    phone_number,
    invoice_reference,
    invoice_amount,
    first_name='',
    last_name='',
    campaign_id=None,
):
    """
    ثبت مشتری جدید حضوری و صدور اعتبار اولیه.
    برای مشتری حساب کاربری ساخته نمی‌شود.
    هر شماره موبایل فقط یک بار امکان دریافت اعتبار اولیه دارد.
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

            # جلوگیری از صدور مجدد برای شماره فاکتور
            if CustomerCredit.objects.filter(
                invoice_reference=invoice_reference
            ).exists():
                raise ValidationError(
                    'برای این شماره فاکتور قبلاً اعتبار صادر شده است.'
                )

            # مشتری دارای حساب کاربری نباید اعتبار اولیه حضوری بگیرد
            if User.objects.filter(phone_number=phone_number).exists():
                raise ValidationError(
                    'این شماره موبایل متعلق به مشتری ثبت‌نام‌شده است '
                    'و امکان صدور اعتبار اولیه حضوری ندارد.'
                )

            # جلوگیری از ثبت مجدد مشتری حضوری
            customer, created = LoyaltyCustomer.objects.get_or_create(
                phone_number=phone_number,
                defaults={
                    'first_name': first_name,
                    'last_name': last_name,
                }
            )

            if not created:
                raise ValidationError(
                    'این مشتری قبلاً در سیستم ثبت شده است '
                    'و امکان صدور اعتبار اولیه مجدد ندارد.'
                )

            if not customer.is_active:
                raise ValidationError('این مشتری غیرفعال است.')

            # پیدا کردن کمپین فعال
            campaigns = PurchaseCreditCampaign.objects.filter(
                is_active=True,
                start_at__lte=now,
                end_at__gte=now,
            )

            if campaign_id is not None:
                campaigns = campaigns.filter(id=campaign_id)

            # پیدا کردن بازه تخفیف متناسب با مبلغ فاکتور
            matching_tiers = PurchaseCreditTier.objects.filter(
                campaign__in=campaigns,
                min_amount__lte=invoice_amount,
            ).filter(
                Q(max_amount__isnull=True)
                | Q(max_amount__gte=invoice_amount)
            ).select_related('campaign')

            tiers = list(matching_tiers)

            if not tiers:
                raise ValidationError(
                    'هیچ کمپین و بازه تخفیف فعالی برای این مبلغ پیدا نشد.'
                )

            if len(tiers) > 1:
                raise ValidationError(
                    'چند بازه تخفیف برای این مبلغ پیدا شد. '
                    'بازه‌های کمپین را بررسی کنید.'
                )

            tier = tiers[0]
            campaign = tier.campaign

            # محاسبه تاریخ انقضای اعتبار
            expires_at = now + timedelta(
                days=campaign.validity_days
            )

            # صدور اعتبار اولیه
            credit = CustomerCredit.objects.create(
                customer=customer,
                campaign=campaign,
                tier=tier,
                invoice_amount=invoice_amount,
                invoice_reference=invoice_reference,
                percentage=tier.percentage,
                issued_at=now,
                expires_at=expires_at,
            )

            return credit

    except IntegrityError:
        if CustomerCredit.objects.filter(
            invoice_reference=invoice_reference
        ).exists():
            raise ValidationError(
                'برای این شماره فاکتور قبلاً اعتبار صادر شده است.'
            )

        if LoyaltyCustomer.objects.filter(
            phone_number=phone_number
        ).exists():
            raise ValidationError(
                'این مشتری قبلاً در سیستم ثبت شده است.'
            )

        raise ValidationError(
            'خطایی هنگام ثبت مشتری یا صدور اعتبار رخ داد. '
            'دوباره تلاش کنید.'
        )
