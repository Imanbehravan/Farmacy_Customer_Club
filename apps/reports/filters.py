
import django_filters as df
import jdatetime

from django import forms
from django.db.models import F

from apps.customer_club.models import Purchase


class JalaliDateField(forms.Field):
    """ورودی شمسی مثل 1405/07/25 را به تاریخ میلادی تبدیل می‌کند."""

    def to_python(self, value):
        if not value:
            return None

        try:
            y, m, d = [
                int(x)
                for x in str(value).strip().replace("-", "/").split("/")
            ]
            return jdatetime.date(y, m, d).togregorian()

        except (ValueError, TypeError):
            raise forms.ValidationError(
                "تاریخ شمسی نامعتبر است. مثال: 1405/07/25"
            )


class JalaliDateFilter(df.Filter):
    field_class = JalaliDateField


class PurchaseFilter(df.FilterSet):

    date_from = JalaliDateFilter(
        field_name="purchase_date",
        lookup_expr="date__gte",
        label="از تاریخ",
        widget=forms.TextInput(
            attrs={"placeholder": "1405/07/01"}
        ),
    )

    date_to = JalaliDateFilter(
        field_name="purchase_date",
        lookup_expr="date__lte",
        label="تا تاریخ",
        widget=forms.TextInput(
            attrs={"placeholder": "1405/07/30"}
        ),
    )

    min_amount = df.NumberFilter(
        field_name="amount",
        lookup_expr="gte",
        label="حداقل مبلغ"
    )

    max_amount = df.NumberFilter(
        field_name="amount",
        lookup_expr="lte",
        label="حداکثر مبلغ"
    )

    phone = df.CharFilter(
        method="filter_phone",
        label="شماره موبایل"
    )

    sales_type = df.ChoiceFilter(
        method="filter_sales_type",
        label="نوع فروش",
        choices=[
            ("all", "همه فروش‌ها"),
            ("medicine", "فقط دارو"),
            ("cosmetic", "فقط آرایشی و بهداشتی"),
        ],
    )

    year = df.NumberFilter(method="noop", label="سال")
    month = df.NumberFilter(method="noop", label="ماه")
    day = df.NumberFilter(method="noop", label="روز")

    class Meta:
        model = Purchase
        fields = []

    def noop(self, queryset, name, value):
        return queryset

    def filter_phone(self, queryset, name, value):
        # تبدیل ارقام فارسی و عربی به انگلیسی
        v = value.translate(
            str.maketrans(
                "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
                "01234567890123456789"
            )
        )

        v = "".join(ch for ch in v if ch.isdigit())

        if v.startswith("98"):
            v = v[2:]

        v = v.lstrip("0")

        if not v:
            return queryset

        from django.db.models import Q

        return queryset.filter(
            Q(user__phone_number__contains=v)
            | Q(purchase_credit_customer__phone_number__contains=v)
        )

    def filter_sales_type(self, queryset, name, value):

        if value == "medicine":
            return queryset.filter(medicine_amount__gt=0)

        if value == "cosmetic":
            return queryset.filter(cosmetic_amount__gt=0)

        return queryset

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        sales_type = self.form.cleaned_data.get("sales_type")

        if sales_type == "medicine":
                queryset = queryset.annotate(
                    report_amount=F("medicine_amount")
                )
        elif sales_type == "cosmetic":
                queryset = queryset.annotate(
                    report_amount=F("cosmetic_amount")
                )
        else:
                queryset = queryset.annotate(
                    report_amount=F("amount")
                )

        data = self.form.cleaned_data

        y = data.get("year")
        m = data.get("month")
        d = data.get("day")

        if not y:
            return queryset

        y = int(y)

        try:
            if m and d:
                start = jdatetime.date(y, int(m), int(d))
                end = start + jdatetime.timedelta(days=1)

            elif m:
                start = jdatetime.date(y, int(m), 1)

                end = (
                    jdatetime.date(y + 1, 1, 1)
                    if int(m) == 12
                    else jdatetime.date(y, int(m) + 1, 1)
                )

            else:
                start = jdatetime.date(y, 1, 1)
                end = jdatetime.date(y + 1, 1, 1)

        except ValueError:
            return queryset.none()

        return queryset.filter(
            purchase_date__date__gte=start.togregorian(),
            purchase_date__date__lt=end.togregorian(),
        )
