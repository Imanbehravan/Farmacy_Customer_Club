
from functools import wraps

import jdatetime

from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.template.loader import render_to_string

from .filters import PurchaseFilter
from .services import base_queryset, jalali_monthly, summary


def _customer_name(purchase):
    """نام مشتری؛ مشتری حضوری حساب کاربری ندارد."""
    if purchase.user_id:
        return purchase.user.full_name
    lc = purchase.purchase_credit_customer
    if lc:
        return f"{lc.first_name} {lc.last_name}".strip() or lc.phone_number
    return "مشتری نامشخص"


def _customer_phone(purchase):
    if purchase.user_id:
        return purchase.user.phone_number
    lc = purchase.purchase_credit_customer
    return lc.phone_number if lc else ""


def staff_only(view):
    """دسترسی فقط برای کاربران واردشده با سطح دسترسی staff"""

    @login_required(login_url="login")
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def _filtered(request):
    f = PurchaseFilter(
        request.GET,
        queryset=base_queryset()
    )
    return f, f.qs


def _jalali_datetime(value):
    """تبدیل تاریخ به تاریخ و ساعت شمسی"""
    if not value:
        return ""

    return jdatetime.datetime.fromgregorian(
        datetime=timezone.localtime(value)
    ).strftime("%Y/%m/%d %H:%M")


@staff_only
def sales_report(request):
    f, qs = _filtered(request)

    months = jalali_monthly(qs)

    chart_labels = []
    chart_values = []
    chart_counts = []

    prev_total = None

    for row in months:
        total = float(row["total"] or 0)

        if prev_total is not None and prev_total != 0:
            row["change"] = round(
                (total - prev_total) / prev_total * 100, 1
            )
            row["direction"] = (
                "up" if row["change"] >= 0 else "down"
            )
            row["change_abs"] = abs(row["change"])
        else:
            row["direction"] = ""

        prev_total = total

        chart_labels.append(row["label"])
        chart_values.append(total)
        chart_counts.append(row["count"])

    context = {
        "filter": f,
        "summary": summary(qs),
        "months": months,
        "chart_labels": chart_labels,
        "chart_values": chart_values,
        "chart_counts": chart_counts,
    }

    return render(
        request,
        "reports/admin/sales_report.html",
        context
    )


@staff_only
def sales_feed(request):
    f, qs = _filtered(request)

    group = request.GET.get("group", "month")

    buckets = {}

    for purchase in qs.order_by("purchase_date"):
        jalali_date = jdatetime.datetime.fromgregorian(
            datetime=timezone.localtime(purchase.purchase_date)
        )

        if group == "year":
            label = jalali_date.strftime("%Y")

        elif group == "day":
            label = jalali_date.strftime("%Y/%m/%d")

        else:
            label = jalali_date.strftime("%Y/%m")

        buckets[label] = (
            buckets.get(label, 0)
            + float(purchase.report_amount or 0)
        )

    rows = [
        {
            "label": label,
            "amount": amount
        }
        for label, amount in buckets.items()
    ]

    if group == "day":
        rows = rows[-30:]

    elif group == "month":
        rows = rows[-12:]

    return JsonResponse({
        "rows": rows,
        "summary": summary(qs),
    })


@staff_only
def sales_pdf(request):
    from weasyprint import HTML

    f, qs = _filtered(request)

    rows = []

    for purchase in qs.select_related(
        "user", "prescription", "purchase_credit_customer"
    ).prefetch_related(
        "items"
    ).order_by("-purchase_date"):

        prescription = purchase.prescription

        items = [
            {
                "name": item.name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "total_price": item.total_price,
            }
            for item in purchase.items.all()
        ]

        rows.append({
            "id": purchase.id,
            "date": _jalali_datetime(purchase.purchase_date),
            "customer": _customer_name(purchase),
            "phone": _customer_phone(purchase),
            "prescription_id": (
                prescription.id if prescription else ""
            ),
            "tracking_code": (
                prescription.tracking_code if prescription else ""
            ),
            "medicine_amount": purchase.medicine_amount,
            "cosmetic_amount": purchase.cosmetic_amount,
            "original_amount": purchase.original_amount,
            "discount": purchase.discount_amount,
            "discount_percentage": purchase.discount_percentage,
            "amount": purchase.amount,
            "description": purchase.description,
            "items": items,
        })

    now = _jalali_datetime(timezone.now())

    html = render_to_string(
        "reports/admin/sales_pdf.html",
        {
            "rows": rows,
            "summary": summary(qs),
            "months": jalali_monthly(qs),
            "now": now,
        },
        request=request
    )

    pdf = HTML(
        string=html,
        base_url=request.build_absolute_uri("/")
    ).write_pdf()

    response = HttpResponse(
        pdf,
        content_type="application/pdf"
    )

    response["Content-Disposition"] = (
        'attachment; filename="sales_report.pdf"'
    )

    return response
