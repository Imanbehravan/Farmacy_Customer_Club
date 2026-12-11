
from django.contrib import admin
from django.utils import timezone

from .models import (
    LoyaltyCustomer,
    PurchaseCreditCampaign,
    PurchaseCreditTier,
    CustomerCredit,
)


class PurchaseCreditTierInline(admin.TabularInline):
    model = PurchaseCreditTier
    extra = 1
    fields = (
        'min_amount',
        'max_amount',
        'percentage',
    )


@admin.register(PurchaseCreditCampaign)
class PurchaseCreditCampaignAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'start_at',
        'end_at',
        'validity_days',
        'is_active',
        'created_at',
    )

    list_filter = (
        'is_active',
        'start_at',
        'end_at',
    )

    search_fields = (
        'name',
        'description',
    )

    inlines = [PurchaseCreditTierInline]

    readonly_fields = ('created_at',)

    fieldsets = (
        ('اطلاعات کمپین', {
            'fields': (
                'name',
                'description',
                'is_active',
            )
        }),
        ('زمان‌بندی کمپین', {
            'fields': (
                'start_at',
                'end_at',
                'validity_days',
            )
        }),
        ('اطلاعات ثبت', {
            'fields': (
                'created_by',
                'created_at',
            )
        }),
    )


@admin.register(LoyaltyCustomer)
class LoyaltyCustomerAdmin(admin.ModelAdmin):
    list_display = (
        'phone_number',
        'first_name',
        'last_name',
        'user',
        'is_active',
        'created_at',
    )

    search_fields = (
        'phone_number',
        'first_name',
        'last_name',
        'user__phone_number',
    )

    list_filter = ('is_active',)

    readonly_fields = ('created_at',)


@admin.register(PurchaseCreditTier)
class PurchaseCreditTierAdmin(admin.ModelAdmin):
    list_display = (
        'campaign',
        'min_amount',
        'max_amount',
        'percentage',
    )

    list_filter = ('campaign',)


@admin.action(description='غیرفعال کردن اعتبارهای انتخاب‌شده')
def deactivate_credits(modeladmin, request, queryset):
    queryset.update(is_active=False)


@admin.action(description='فعال کردن اعتبارهای انتخاب‌شده')
def activate_credits(modeladmin, request, queryset):
    queryset.filter(
        is_used=False,
        expires_at__gt=timezone.now()
    ).update(is_active=True)


@admin.register(CustomerCredit)
class CustomerCreditAdmin(admin.ModelAdmin):
    list_display = (
        'code',
        'customer',
        'campaign',
        'invoice_amount',
        'percentage',
        'issued_at',
        'expires_at',
        'is_used',
        'is_active',
        'sms_sent_at',
    )

    list_filter = (
        'is_active',
        'is_used',
        'campaign',
        'issued_at',
        'expires_at',
    )

    search_fields = (
        'code',
        'customer__phone_number',
        'customer__first_name',
        'customer__last_name',
    )

    readonly_fields = (
        'code',
        'issued_at',
        'used_at',
        'sms_sent_at',
    )

    actions = (
        deactivate_credits,
        activate_credits,
    )

    def has_delete_permission(self, request, obj=None):
        return False
