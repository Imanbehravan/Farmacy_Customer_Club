from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from django.utils import timezone


class GlobalDiscount(models.Model):
    """کمپین تخفیف همگانی — ادمین ایجاد می‌کند"""
    CATEGORY_CHOICES = [
        ('cosmetic', 'اقلام آرایشی-بهداشتی'),
        ('all', 'همه اقلام'),
    ]
    name = models.CharField(max_length=200, verbose_name='نام کمپین')
    description = models.TextField(blank=True, verbose_name='توضیحات')
    percentage = models.IntegerField(verbose_name='درصد تخفیف')
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES,
                                default='cosmetic', verbose_name='دسته‌بندی')
    is_active = models.BooleanField(default=True, verbose_name='فعال')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ایجاد')
    expires_at = models.DateTimeField(verbose_name='تاریخ انقضا')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name='created_campaigns', verbose_name='ایجادکننده'
    )

    class Meta:
        verbose_name = 'کمپین تخفیف'
        verbose_name_plural = 'کمپین‌های تخفیف'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} — {self.percentage}٪"

    def is_valid(self):
        return self.is_active and self.expires_at > timezone.now()



class Purchase(models.Model):
    user = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    on_delete=models.SET_NULL,
    null=True,
    blank=True,
    related_name='purchases',
    verbose_name='کاربر'
)
    purchase_credit_customer = models.ForeignKey(
    'purchase_credit.LoyaltyCustomer',
    on_delete=models.SET_NULL,
    null=True,
    blank=True,
    related_name='purchases',
    verbose_name='مشتری حضوری'
    )

    # مجموع مبلغ دارو و اقلام آرایشی قبل از تخفیف
    original_amount = models.BigIntegerField(
        default=0,
        verbose_name='مبلغ کل قبل از تخفیف'
    )

    # مبلغ نهایی پرداختی
    amount = models.BigIntegerField(
        default=0,
        verbose_name='مبلغ نهایی پرداختی (تومان)'
    )

    # مبلغ نهایی دارو پس از بیمه
    medicine_amount = models.BigIntegerField(
        default=0,
        verbose_name='مبلغ دارو پس از بیمه'
    )

    # مجموع اقلام آرایشی و بهداشتی قبل از تخفیف
    cosmetic_amount = models.BigIntegerField(
        default=0,
        verbose_name='مبلغ بخش آرایشی و بهداشتی'
    )

    # مبلغ واقعی تخفیف
    discount_amount = models.BigIntegerField(
        default=0,
        verbose_name='مبلغ تخفیف'
    )

    discount_percentage = models.IntegerField(
        default=0,
        verbose_name='درصد تخفیف اعمال‌شده'
    )

    discount_source = models.CharField(
        max_length=50,
        blank=True,
        verbose_name='منبع تخفیف',
        help_text='loyalty=باشگاه مشتریان / campaign=کمپین همگانی'
    )

    is_cosmetic = models.BooleanField(
        default=False,
        verbose_name='دارای اقلام آرایشی و بهداشتی'
    )

    prescription = models.ForeignKey(
        'prescriptions.Prescription',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='purchases',
        verbose_name='نسخه'
    )

    description = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='توضیحات'
    )

    purchase_date = models.DateTimeField(
        auto_now_add=True,
        verbose_name='تاریخ خرید'
    )

    class Meta:
        verbose_name = 'خرید'
        verbose_name_plural = 'خریدها'
        ordering = ['-purchase_date']

        constraints = [
            models.UniqueConstraint(
                fields=['prescription'],
                condition=models.Q(prescription__isnull=False),
                name='unique_purchase_per_prescription'
            )
        ]

    def __str__(self):
        if self.user_id:
            phone = self.user.phone_number
        elif self.purchase_credit_customer_id:
            phone = self.purchase_credit_customer.phone_number
        else:
            phone = 'مشتری نامشخص'

        return f"{phone} — {self.amount:,} تومان"


class PurchaseItem(models.Model):
    CATEGORY_CHOICES = [
        ('medicine', 'دارویی'),
        ('cosmetic', 'آرایشی و بهداشتی'),
    ]

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='فاکتور'
    )

    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default='cosmetic',
        verbose_name='دسته‌بندی کالا'
    )

    name = models.CharField(
        max_length=200,
        verbose_name='نام کالا'
    )

    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name='تعداد'
    )

    unit_price = models.PositiveBigIntegerField(
        verbose_name='قیمت واحد (تومان)'
    )

    total_price = models.PositiveBigIntegerField(
        verbose_name='قیمت کل (تومان)'
    )

    class Meta:
        verbose_name = 'قلم فاکتور'
        verbose_name_plural = 'اقلام فاکتور'

    def __str__(self):
        return f'{self.name} × {self.quantity}'



class Discount(models.Model):
    """تخفیف شخصی باشگاه مشتریان"""
    DISCOUNT_TYPES = [
        ('cosmetic', 'اقلام آرایشی-بهداشتی'),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='discounts', verbose_name='کاربر'
    )
    discount_type = models.CharField(max_length=20, choices=DISCOUNT_TYPES,
                                     verbose_name='نوع تخفیف')
    percentage = models.IntegerField(default=10, verbose_name='درصد تخفیف')
    is_used = models.BooleanField(default=False, verbose_name='استفاده شده')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ایجاد')
    used_at = models.DateTimeField(null=True, blank=True, verbose_name='تاریخ استفاده')
    expires_at = models.DateTimeField(verbose_name='تاریخ انقضا')

    class Meta:
        verbose_name = 'تخفیف وفاداری'
        verbose_name_plural = 'تخفیف‌های وفاداری'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.phone_number} — {self.percentage}٪ — {'استفاده شده' if self.is_used else 'فعال'}"

    def is_active(self):
        return not self.is_used and self.expires_at > timezone.now()

    def use(self):
        self.is_used = True
        self.used_at = timezone.now()
        self.save(update_fields=['is_used', 'used_at'])


class CampaignUsage(models.Model):
    """ردیابی استفاده هر کاربر از هر کمپین — فقط یک‌بار"""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='campaign_usages', verbose_name='کاربر'
    )
    campaign = models.ForeignKey(
        GlobalDiscount, on_delete=models.CASCADE,
        related_name='usages', verbose_name='کمپین'
    )
    used_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ استفاده')

    class Meta:
        verbose_name = 'استفاده از کمپین'
        verbose_name_plural = 'استفاده‌های کمپین'
        unique_together = ('user', 'campaign')  # هر کاربر فقط یک‌بار

    def __str__(self):
        return f"{self.user.phone_number} — {self.campaign.name}"