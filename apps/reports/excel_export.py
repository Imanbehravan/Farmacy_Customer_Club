
from datetime import date, datetime

import jdatetime

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse
from django.utils import timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .filters import PurchaseFilter
from .services import base_queryset


def to_jalali(value, with_time=False):
    """تبدیل تاریخ میلادی به تاریخ شمسی"""
    if not value:
        return ""

    fmt = "%Y/%m/%d %H:%M" if with_time else "%Y/%m/%d"

    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)

        return jdatetime.datetime.fromgregorian(
            datetime=value
        ).strftime(fmt)

    if isinstance(value, date):
        return jdatetime.date.fromgregorian(
            date=value
        ).strftime("%Y/%m/%d")

    return str(value)


@staff_member_required
def sales_report_excel(request):

    # اعمال تمام فیلترهای صفحه گزارش
    purchase_filter = PurchaseFilter(
        request.GET,
        queryset=base_queryset()
    )

    qs = purchase_filter.qs.order_by("-purchase_date")

    wb = Workbook()
    ws = wb.active
    ws.title = "گزارش مالی"
    ws.sheet_view.rightToLeft = True

    thin = Side(style="thin", color="BBBBBB")

    border = Border(
        left=thin,
        right=thin,
        top=thin,
        bottom=thin
    )

    header_fill = PatternFill(
        "solid",
        fgColor="1F6F5C"
    )

    headers = [
        "ردیف",
        "شماره فاکتور",
        "نام مشتری",
        "شماره موبایل",
        "تاریخ ثبت فاکتور",
        "شماره نسخه",
        "مبلغ دارو پس از بیمه (تومان)",
        "مبلغ آرایشی قبل از تخفیف (تومان)",
        "مبلغ کل قبل از تخفیف (تومان)",
        "درصد تخفیف",
        "مبلغ تخفیف کلی (تومان)",
        "مبلغ نهایی فاکتور (تومان)",
        "مبلغ بر اساس فیلتر انتخاب‌شده (تومان)",
        "توضیحات",
        "اقلام فاکتور",
    ]

    ws.append(headers)

    for cell in ws[1]:
        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )
        cell.fill = header_fill
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True
        )
        cell.border = border

    ws.row_dimensions[1].height = 45

    for index, purchase in enumerate(qs, start=1):

        customer = purchase.user or purchase.purchase_credit_customer

        phone = getattr(customer, "phone_number", "") or ""

        if purchase.user_id:
            customer_name = customer.full_name
        elif customer is not None:
            customer_name = (
                f"{customer.first_name} {customer.last_name}".strip()
                or customer.phone_number
            )
        else:
            customer_name = "مشتری نامشخص"

        items = "، ".join(
            f"{item.name} × {item.quantity}"
            for item in purchase.items.all()
        )

        ws.append([
            index,
            purchase.id,
            customer_name,
            phone,
            to_jalali(
                purchase.purchase_date,
                with_time=True
            ),
            purchase.prescription_id or "",
            purchase.medicine_amount or 0,
            purchase.cosmetic_amount or 0,
            purchase.original_amount or 0,
            purchase.discount_percentage or 0,
            purchase.discount_amount or 0,
            purchase.amount or 0,
            purchase.report_amount or 0,
            purchase.description or "",
            items,
        ])

        row_num = ws.max_row

        for col in range(1, len(headers) + 1):
            cell = ws.cell(
                row=row_num,
                column=col
            )

            cell.border = border
            cell.alignment = Alignment(
                horizontal="center",
                vertical="center",
                wrap_text=True
            )

        # قالب‌بندی ستون‌های مبلغ
        for col in [7, 8, 9, 11, 12, 13]:
            ws.cell(
                row=row_num,
                column=col
            ).number_format = "#,##0"

        # قالب‌بندی درصد تخفیف
        ws.cell(
            row=row_num,
            column=10
        ).number_format = '0"%"'

    # تعداد ردیف‌های اطلاعات
    last_data_row = ws.max_row

    # ردیف جمع کل
    if last_data_row > 1:

        total_row = last_data_row + 1

        ws.cell(
            row=total_row,
            column=6,
            value="جمع کل"
        )

        # جمع ستون‌های مالی
        for col in [7, 8, 9, 11, 12, 13]:

            letter = get_column_letter(col)

            cell = ws.cell(
                row=total_row,
                column=col,
                value=f"=SUM({letter}2:{letter}{last_data_row})"
            )

            cell.number_format = "#,##0"

        for col in range(1, len(headers) + 1):

            cell = ws.cell(
                row=total_row,
                column=col
            )

            cell.font = Font(bold=True)
            cell.border = border
            cell.alignment = Alignment(
                horizontal="center",
                vertical="center"
            )

    # عرض ستون‌ها
    widths = [
        8, 15, 24, 16, 22,
        14, 25, 28, 25, 15,
        24, 25, 30, 35, 45
    ]

    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[
            get_column_letter(i)
        ].width = width

    ws.freeze_panes = "A2"

    # فیلتر فقط روی ردیف‌های اطلاعات
    ws.auto_filter.ref = f"A1:O{last_data_row}"

    stamp = jdatetime.datetime.now().strftime("%Y%m%d")

    response = HttpResponse(
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )

    response["Content-Disposition"] = (
        f'attachment; filename="financial_report_{stamp}.xlsx"'
    )

    wb.save(response)

    return response
