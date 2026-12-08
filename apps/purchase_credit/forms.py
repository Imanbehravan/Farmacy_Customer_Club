from django.forms import BaseInlineFormSet
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    LoyaltyCustomer,
    PurchaseCreditCampaign,
    PurchaseCreditTier,
)


class LoyaltyCustomerForm(forms.ModelForm):
    class Meta:
        model = LoyaltyCustomer
        fields = (
            'phone_number',
            'first_name',
            'last_name',
        )

    def clean_phone_number(self):
        phone = self.cleaned_data['phone_number'].strip()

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
            'is_active',
        )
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

    def clean(self):
        cleaned_data = super().clean()

        min_amount = cleaned_data.get('min_amount')
        max_amount = cleaned_data.get('max_amount')
        percentage = cleaned_data.get('percentage')

        if (
            min_amount is not None
            and max_amount is not None
            and max_amount < min_amount
        ):
            self.add_error(
                'max_amount',
                'حداکثر مبلغ نمی‌تواند کمتر از حداقل مبلغ باشد.'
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

                first_overlaps = (
                    second['min'] <= first_max
                    if first_max is not None
                    else True
                )

                second_overlaps = (
                    first['min'] <= second_max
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
        max_length=11,
        min_length=11,
        widget=forms.TextInput(attrs={
            'placeholder': '09123456789',
            'dir': 'ltr',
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

    invoice_amount = forms.IntegerField(
        label='مبلغ فاکتور (تومان)',
        min_value=1,
        widget=forms.NumberInput(attrs={
            'placeholder': 'مثلاً 5000000',
        }),
    )

    def clean_phone_number(self):
        phone = self.cleaned_data['phone_number'].strip()

        if not phone.isdigit() or len(phone) != 11 or not phone.startswith('09'):
            raise ValidationError(
                'شماره موبایل باید ۱۱ رقم و با 09 شروع شود.'
            )

        return phone

    def clean_invoice_reference(self):
        reference = self.cleaned_data['invoice_reference'].strip()

        if not reference:
            raise ValidationError('شماره فاکتور الزامی است.')

        return reference

