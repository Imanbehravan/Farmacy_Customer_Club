
from collections import OrderedDict

import jdatetime
from django.db.models import Count, F, Sum
from django.utils import timezone

from apps.customer_club.models import Purchase


def base_queryset():
    """دریافت فاکتورها برای گزارش مالی"""
    return (
        Purchase.objects
        .select_related('user', 'prescription', 'purchase_credit_customer')
        .prefetch_related('items')
        .annotate(report_amount=F('amount'))
    )


def jalali_monthly(qs):
    """جمع فروش و تعداد فاکتورها در هر ماه شمسی"""
    buckets = OrderedDict()

    for purchase in qs.order_by('purchase_date'):
        local_date = timezone.localtime(purchase.purchase_date)

        jalali_date = jdatetime.datetime.fromgregorian(
            datetime=local_date
        )

        key = (jalali_date.year, jalali_date.month)

        bucket = buckets.setdefault(
            key,
            {
                'label': f'{jalali_date.year}/{jalali_date.month:02d}',
                'total': 0,
                'count': 0,
            }
        )

        bucket['total'] += purchase.report_amount or 0
        bucket['count'] += 1

    return list(buckets.values())


def summary(qs):
    """خلاصه مالی فاکتورها"""
    return qs.aggregate(
        total=Sum('report_amount'),
        before_discount=Sum('original_amount'),
        discount=Sum('discount_amount'),
        medicine_total=Sum('medicine_amount'),
        cosmetic_total=Sum('cosmetic_amount'),
        count=Count('id'),
    )


def monthly_totals(qs):
    """جمع فروش ماهانه بر اساس نوع فروش انتخاب‌شده"""
    buckets = OrderedDict()

    for purchase in qs.order_by('purchase_date').only(
        'id', 'purchase_date'
    ):
        local_date = timezone.localtime(purchase.purchase_date)

        jalali_date = jdatetime.datetime.fromgregorian(
            datetime=local_date
        )

        key = (jalali_date.year, jalali_date.month)

        bucket = buckets.setdefault(
            key,
            {
                'year': jalali_date.year,
                'month': jalali_date.month,
                'total': 0,
                'count': 0,
            }
        )

        bucket['total'] += purchase.report_amount or 0
        bucket['count'] += 1

    return list(buckets.values())
