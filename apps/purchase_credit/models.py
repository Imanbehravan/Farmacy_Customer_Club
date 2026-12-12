
import secrets
import string

from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone


def generate_credit_code():
    """تولید کد تخفیف یکتا"""
    alphabet = string.ascii_uppercase + string.digits

    return ''.join(
        secrets.choice(alphabet) for _ in range(10)
    )


class LoyaltyCustomer(models.Model):
    phone_number = models.CharField(
        max_length=11,
        unique=True,
        verbose_name='شماره موبایل'
    )

    first_name = models.CharField(
        max_length=50,
        blank=True,
        verbose_name='نام'
    )

    last_name = models.CharField(
        max_length=50,
        blank=True,
        verbose_name='نام خانوادگی'
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='loyalty_customer',
        verbose_name='حساب کاربری'
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name='فعال'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='تاریخ ثبت'
    )

    class Meta:
        verbose_name = 'مشتری حضوری'
        verbose_name_plural = 'مشتریان حضوری'

    def __str__(self):
        return self.phone_number


class PurchaseCreditCampaign(models.Model):
    name = models.CharField(
        max_length=150,
        verbose_name='نام کمپین'
    )

    description = models.TextField(
        blank=True,
        verbose_name='توضیحات'
    )

    start_at = models.DateTimeField(
        verbose_name='تاریخ شروع'
    )

    end_at = models.DateTimeField(
        verbose_name='تاریخ پایان'
    )

    validity_days = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(1)],
        verbose_name='مدت اعتبار کد (روز)'
    )

    allow_multiple_active_credits = models.BooleanField(
        default=False,
        verbose_name='صدور اعتبار جدید حتی اگر مشتری اعتبار استفاده‌نشده دارد'
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name='فعال'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='تاریخ ایجاد'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='ایجادکننده'
    )

    class Meta:
        verbose_name = 'کمپین اعتبار خرید'
        verbose_name_plural = 'کمپین‌های اعتبار خرید'

    def __str__(self):
        return self.name

    @property
    def is_running(self):
        now = timezone.now()
        return (
            self.is_active
            and self.start_at <= now <= self.end_at
        )


class PurchaseCreditTier(models.Model):
    campaign = models.ForeignKey(
        PurchaseCreditCampaign,
        on_delete=models.CASCADE,
        related_name='tiers',
        verbose_name='کمپین'
    )

    min_amount = models.PositiveBigIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name='حداقل مبلغ فاکتور'
    )

    max_amount = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        verbose_name='تا مبلغ فاکتور (کمتر از)'
    )

    percentage = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(99)
        ],
        verbose_name='درصد تخفیف'
    )

    class Meta:
        ordering = ['min_amount']
        verbose_name = 'بازه اعتبار خرید'
        verbose_name_plural = 'بازه‌های اعتبار خرید'
        constraints = [
            models.UniqueConstraint(
                fields=['campaign', 'min_amount'],
                name='unique_campaign_tier_min_amount'
            )
        ]

    def __str__(self):
        return (
            f'از {self.min_amount} تا {self.max_amount or "بدون سقف"} '
            f'| {self.percentage}%'
        )

    def clean(self):
        from django.core.exceptions import ValidationError

        if (
            self.max_amount is not None
            and self.max_amount <= self.min_amount
        ):
            raise ValidationError(
                'سقف بازه باید بیشتر از شروع بازه باشد.'
            )


class CustomerCredit(models.Model):
    customer = models.ForeignKey(
        LoyaltyCustomer,
        on_delete=models.PROTECT,
        related_name='credits',
        verbose_name='مشتری'
    )

    campaign = models.ForeignKey(
        PurchaseCreditCampaign,
        on_delete=models.PROTECT,
        related_name='issued_credits',
        verbose_name='کمپین'
    )

    tier = models.ForeignKey(
        PurchaseCreditTier,
        on_delete=models.PROTECT,
        related_name='issued_credits',
        verbose_name='بازه تخفیف'
    )

    invoice_amount = models.PositiveBigIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name='مبلغ فاکتور مبنا'
    )

    invoice_reference = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
        verbose_name='شماره فاکتور مرجع'
    )
    code = models.CharField(
        max_length=10,
        unique=True,
        default=generate_credit_code,
        editable=False,
        verbose_name='کد تخفیف'
    )

    percentage = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(99)
        ],
        verbose_name='درصد تخفیف'
    )

    issued_at = models.DateTimeField(
        default=timezone.now,
        verbose_name='تاریخ صدور'
    )

    expires_at = models.DateTimeField(
        verbose_name='تاریخ انقضا'
    )

    is_used = models.BooleanField(
        default=False,
        verbose_name='استفاده شده'
    )

    used_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='تاریخ استفاده'
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name='فعال'
    )

    sms_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name='زمان ارسال پیامک'
    )

    class Meta:
        ordering = ['-issued_at']
        verbose_name = 'اعتبار مشتری'
        verbose_name_plural = 'اعتبارهای مشتری'

    def __str__(self):
        return f'{self.customer.phone_number} - {self.code}'

    @property
    def is_valid(self):
        now = timezone.now()

        return (
            self.is_active
            and not self.is_used
            and self.expires_at > now
        )

    @property
    def days_left(self):
        """تعداد روزهای باقی‌مانده (حداقل ۰)."""
        seconds = (self.expires_at - timezone.now()).total_seconds()
        return max(0, int(-(-seconds // 86400)))
