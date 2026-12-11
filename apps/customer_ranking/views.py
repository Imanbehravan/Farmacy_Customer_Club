import jdatetime
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.customer_club.services import grant_discount
from apps.reports.views import staff_only  
from .services import get_monthly_ranking

JALALI_MONTHS = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور',
                 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند']

MIN_PERCENTAGE = 1
MAX_PERCENTAGE = 99  
SUGGESTED_PERCENTAGES = [5, 10, 15, 20]  # فقط پیشنهاد در فرم
VALID_DAYS = [3, 7, 14, 30]


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_month(params):
    """سال و ماه را از GET یا POST می‌خواند؛ اگر نامعتبر بود ماه جاری."""
    today = jdatetime.date.today()
    try:
        year = int(params.get('year', today.year))
        month = int(params.get('month', today.month))
        if not 1 <= month <= 12:
            raise ValueError
        jdatetime.date(year, month, 1)
    except ValueError:
        year, month = today.year, today.month
    return year, month


def _apply(request, selected, percentage, days, year, month):
    """برای مشتریان انتخاب‌شده تخفیف واقعی می‌سازد و به صفحه برمی‌گردد."""
    granted, skipped = [], []
    for r in selected:
        discount, reason = grant_discount(r['user_id'], percentage, days)
        (granted if discount else skipped).append(r)

    if granted:
        messages.success(
            request,
            f'تخفیف {percentage}٪ با اعتبار {days} روز برای {len(granted)} مشتری ثبت شد؛ '
            'اعلان داخل برنامه و پیامک برای آن‌ها ارسال می‌شود.'
        )
    if skipped:
        names = '، '.join(r['name'] for r in skipped)
        messages.warning(
            request,
            f'برای {len(skipped)} مشتری ثبت نشد، چون تخفیف فعال دارند: {names}'
        )
    url = reverse('customer_ranking:ranking')
    return redirect(f'{url}?year={year}&month={month}')


@staff_only
def ranking_page(request):
    is_post = request.method == 'POST'
    year, month = _parse_month(request.POST if is_post else request.GET)
    ranking = get_monthly_ranking(year, month)

    context = {
        'ranking': ranking,
        'year': year,
        'month': month,
        'month_name': JALALI_MONTHS[month - 1],
        'months': list(enumerate(JALALI_MONTHS, start=1)),
        'customer_count': len(ranking),
        'suggested_percentages': SUGGESTED_PERCENTAGES,
        'min_percentage': MIN_PERCENTAGE,
        'max_percentage': MAX_PERCENTAGE,
        'valid_days': VALID_DAYS,
        'percentage': 10,
        'days': 7,
        'selected_ids': set(),
    }

    if is_post:
        selected_ids = {int(v) for v in request.POST.getlist('user_ids') if v.isdigit()}
        # فقط کسانی که واقعاً در رتبه‌بندی همین ماه هستند قبول می‌شوند
        selected = [r for r in ranking if r['user_id'] in selected_ids]

        percentage = _to_int(request.POST.get('percentage'))
        days = _to_int(request.POST.get('days'))

        errors = []
        if not selected:
            errors.append('هیچ مشتری‌ای انتخاب نشده است.')
        if percentage is None or not MIN_PERCENTAGE <= percentage <= MAX_PERCENTAGE:
            errors.append(
                f'درصد تخفیف باید عددی صحیح بین {MIN_PERCENTAGE} تا {MAX_PERCENTAGE} باشد.'
            )
        if days not in VALID_DAYS:
            errors.append('مدت اعتبار معتبر نیست.')

        context['selected_ids'] = {r['user_id'] for r in selected}
        if errors:
            context['errors'] = errors
        elif request.POST.get('action') == 'apply':
            return _apply(request, selected, percentage, days, year, month)
        else:
            context['percentage'] = percentage
            context['days'] = days
            context['confirm'] = {
                'count': len(selected),
                'percentage': percentage,
                'days': days,
                'customers': selected,
            }

    return render(request, 'customer_ranking/ranking.html', context)