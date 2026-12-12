from django.forms import BaseInlineFormSet
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    LoyaltyCustomer,
    PurchaseCreditCampaign,
    PurchaseCreditTier,
)

_DIGITS = str.maketrans(
    '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩',
    '01234567890123456789',
)


def _latin_digits(value):
    """ارقام فارسی/عربی را به انگلیسی تبدیل می‌کند."""
    return str(value or '').translate(_DIGITS).strip()


def _normalize_phone(raw):
    """09123456789 را از فرمت‌هایی مثل +98912… یا 912… می‌سازد."""
    value = ''.join(
        ch for ch in _latin_digits(raw).replace('+', '00')
        if ch.isdigit()
    )

    if value.startswith('0098'):
        value = '0' + value[4:]
    elif value.startswith('98') and len(value) == 12:
        value = '0' + value[2:]
    elif value.startswith('9') and len(value) == 10:
        value = '0' + value

    return value


class LoyaltyCustomerForm(forms.ModelForm):
    class Meta:
        model = LoyaltyCustomer
        fields = (
            'phone_number',
            'first_name',
            'last_name',
        )

    def clean_phone_number(self):
        phone = _normalize_phone(self.cleaned_data['phone_number'])

        if not phone.isdigit() or len(phone) != 11 or not phone.startswith('09'):
            raise ValidationError(
                'شماره موبایل باید ۱۱ رقم و با 09 شروع شود.'
            )

        return phone


class PurchaseCreditCampaignForm(forms.ModelForm):
    class Meta:
        model = PurchaseCreditCampaign
        fields = (
            'name',
            'description',
            'start_at',
            'end_at',
            'validity_days',
            'allow_multiple_active_credits',
            'is_active',
        )
        help_texts = {
            'validity_days': 'اعتبار صادرشده برای خرید بعدی مشتری، این تعداد روز بعد از صدور معتبر است.',
        }
        widgets = {
            'start_at': forms.DateTimeInput(
                attrs={'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M',
            ),
            'end_at': forms.DateTimeInput(
                attrs={'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M',
            ),
        }

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get('start_at')
        end = cleaned_data.get('end_at')
        validity = cleaned_data.get('validity_days')

        if start and end and end <= start:
            self.add_error(
                'end_at',
                'تاریخ پایان باید بعد از تاریخ شروع باشد.'
            )

        if validity is not None and validity < 1:
            self.add_error(
                'validity_days',
                'مدت اعتبار باید حداقل یک روز باشد.'
            )

        return cleaned_data

class PurchaseCreditTierForm(forms.ModelForm):
    class Meta:
        model = PurchaseCreditTier
        fields = (
            'min_amount',
            'max_amount',
            'percentage',
        )
        labels = {
            'min_amount': 'از مبلغ (تومان، شامل)',
            'max_amount': 'تا مبلغ (تومان، کمتر از)',
            'percentage': 'درصد تخفیف',
        }

    def clean(self):
        cleaned_data = super().clean()

        min_amount = cleaned_data.get('min_amount')
        max_amount = cleaned_data.get('max_amount')
        percentage = cleaned_data.get('percentage')

        if (
            min_amount is not None
            and max_amount is not None
            and max_amount <= min_amount
        ):
            self.add_error(
                'max_amount',
                'سقف بازه باید بیشتر از شروع بازه باشد.'
            )

        if percentage is not None and not 1 <= percentage <= 99:
            self.add_error(
                'percentage',
                'درصد تخفیف باید بین ۱ تا ۹۹ باشد.'
            )

        return cleaned_data


class PurchaseCreditTierBaseFormSet(BaseInlineFormSet):

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        tiers = []

        for form in self.forms:
            if not hasattr(form, 'cleaned_data'):
                continue

            data = form.cleaned_data

            if not data or data.get('DELETE'):
                continue

            min_amount = data.get('min_amount')
            max_amount = data.get('max_amount')

            if min_amount is None:
                continue

            tiers.append({
                'min': min_amount,
                'max': max_amount,
            })

        for index, first in enumerate(tiers):
            for second in tiers[index + 1:]:

                first_max = first['max']
                second_max = second['max']

                # بازه‌ها به‌صورت [شروع، سقف) هستند؛ پس «۱ تا ۲» و «۲ تا ۳»
                # تداخل ندارند.
                first_overlaps = (
                    second['min'] < first_max
                    if first_max is not None
                    else True
                )

                second_overlaps = (
                    first['min'] < second_max
                    if second_max is not None
                    else True
                )

                if first_overlaps and second_overlaps:
                    raise ValidationError(
                        'بازه‌های مبلغی نباید با یکدیگر تداخل داشته باشند.'
                    )

    
class PurchaseCreditIssueForm(forms.Form):
    phone_number = forms.CharField(
        label='شماره موبایل مشتری',
        max_length=20,
        widget=forms.TextInput(attrs={
            'placeholder': '09123456789',
            'dir': 'ltr',
            'inputmode': 'numeric',
            'autocomplete': 'off',
        }),
    )

    first_name = forms.CharField(
        label='نام مشتری',
        max_length=50,
        required=False,
    )

    last_name = forms.CharField(
        label='نام خانوادگی مشتری',
        max_length=50,
        required=False,
    )

    invoice_reference = forms.CharField(
        label='شماره فاکتور',
        max_length=100,
        widget=forms.TextInput(attrs={
            'placeholder': 'شماره فاکتور صادرشده',
            'dir': 'ltr',
        }),
    )

    invoice_amount = forms.CharField(
        label='مبلغ فاکتور (تومان)',
        max_length=20,
        widget=forms.TextInput(attrs={
            'placeholder': 'مثلاً 5000000',
            'inputmode': 'numeric',
            'dir': 'ltr',
            'autocomplete': 'off',
        }),
    )

    def clean_phone_number(self):
        phone = _normalize_phone(self.cleaned_data['phone_number'])

        if not phone.isdigit() or len(phone) != 11 or not phone.startswith('09'):
            raise ValidationError(
                'شماره موبایل باید ۱۱ رقم و با 09 شروع شود.'
            )

        return phone

    def clean_invoice_reference(self):
        reference = _latin_digits(self.cleaned_data['invoice_reference'])

        if not reference:
            raise ValidationError('شماره فاکتور الزامی است.')

        return reference

    def clean_invoice_amount(self):
        raw = _latin_digits(self.cleaned_data['invoice_amount'])

        # جداکننده‌های هزارگان (، , ٬ و فاصله) حذف می‌شوند
        for sep in (',', '،', '٬', ' ', '\u200c'):
            raw = raw.replace(sep, '')

        if not raw.isdigit() or int(raw) < 1:
            raise ValidationError(
                'مبلغ فاکتور باید یک عدد صحیح و بیشتر از صفر باشد.'
            )

        return int(raw)

