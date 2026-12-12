from django.utils import timezone
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.decorators import method_decorator
from django.views import View
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.forms import inlineformset_factory

from .forms import (
    PurchaseCreditIssueForm,
    PurchaseCreditCampaignForm,
    PurchaseCreditTierForm,
    PurchaseCreditTierBaseFormSet,
)
from .models import (
    CustomerCredit,
    PurchaseCreditCampaign,
    PurchaseCreditTier,
)
from .services import issue_purchase_credit


def is_admin(user):
    return user.is_authenticated and user.is_staff


PurchaseCreditTierFormSet = inlineformset_factory(
    PurchaseCreditCampaign,
    PurchaseCreditTier,
    form=PurchaseCreditTierForm,
    formset=PurchaseCreditTierBaseFormSet,
    extra=1,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


@method_decorator(login_required, name='dispatch')
@method_decorator(
    user_passes_test(is_admin, login_url='/login/'),
    name='dispatch'
)
class PurchaseCreditIssueView(View):

    template_name = 'purchase_credit/issue.html'

    def get_editing_campaign(self, request):
        """کمپینی که ادمین در حال ویرایش آن است (?edit=<id>) یا None."""
        raw = request.POST.get('campaign_id') or request.GET.get('edit')

        if not raw:
            return None

        return PurchaseCreditCampaign.objects.filter(pk=raw).first()

    def get_context(
        self,
        issue_form=None,
        campaign_form=None,
        tier_formset=None,
        editing=None,
    ):
        if issue_form is None:
            issue_form = PurchaseCreditIssueForm()

        if campaign_form is None:
            campaign_form = PurchaseCreditCampaignForm(instance=editing)

        if tier_formset is None:
            tier_formset = PurchaseCreditTierFormSet(
                instance=editing,
                prefix='tiers'
            )

        recent_credits = (
            CustomerCredit.objects
            .select_related('customer', 'campaign', 'tier')
            .order_by('-issued_at')[:50]
        )

        campaigns = (
            PurchaseCreditCampaign.objects
            .prefetch_related('tiers')
            .order_by('-created_at')
        )

        return {
            'form': issue_form,
            'campaign_form': campaign_form,
            'tier_formset': tier_formset,
            'campaigns': campaigns,
            'recent_credits': recent_credits,
            'editing': editing,
            'now': timezone.now(),
        }

    def get(self, request):
        return render(
            request,
            self.template_name,
            self.get_context(editing=self.get_editing_campaign(request))
        )

    def post(self, request):
        action = request.POST.get('action')

        if action in ('create_campaign', 'save_campaign'):
            return self.save_campaign(request)

        if action == 'toggle_campaign':
            return self.toggle_campaign(request)

        return self.issue_credit(request)

    def save_campaign(self, request):
        """ساخت کمپین جدید یا ذخیره‌ی ویرایش کمپین موجود (با campaign_id)."""
        editing = self.get_editing_campaign(request)

        campaign_form = PurchaseCreditCampaignForm(
            request.POST,
            instance=editing
        )

        tier_formset = PurchaseCreditTierFormSet(
            request.POST,
            instance=editing or PurchaseCreditCampaign(),
            prefix='tiers'
        )

        if campaign_form.is_valid() and tier_formset.is_valid():
            try:
                with transaction.atomic():
                    campaign = campaign_form.save(commit=False)

                    if editing is None:
                        campaign.created_by = request.user

                    campaign.save()

                    tier_formset.instance = campaign
                    tier_formset.save()

                messages.success(
                    request,
                    'تغییرات کمپین ذخیره شد.'
                    if editing else
                    'کمپین تخفیف و بازه‌های قیمتی با موفقیت ثبت شدند.'
                )
                return redirect('purchase_credit:issue')

            except ProtectedError:
                messages.error(
                    request,
                    'برای یکی از بازه‌های حذف‌شده قبلاً اعتبار صادر شده و '
                    'حذف آن ممکن نیست. به‌جای حذف، درصد یا محدوده‌اش را '
                    'ویرایش کنید.'
                )
            except Exception:
                messages.error(
                    request,
                    'هنگام ذخیره کمپین خطایی رخ داد. اطلاعات را بررسی کنید.'
                )

        return render(
            request,
            self.template_name,
            self.get_context(
                campaign_form=campaign_form,
                tier_formset=tier_formset,
                editing=editing,
            )
        )

    def toggle_campaign(self, request):
        campaign_id = request.POST.get('campaign_id')

        campaign = get_object_or_404(
            PurchaseCreditCampaign,
            pk=campaign_id
        )

        campaign.is_active = not campaign.is_active
        campaign.save(update_fields=['is_active'])

        if campaign.is_active:
            messages.success(request, 'کمپین فعال شد.')
        else:
            messages.success(request, 'کمپین غیرفعال شد.')

        return redirect('purchase_credit:issue')

    def issue_credit(self, request):
        form = PurchaseCreditIssueForm(request.POST)

        if not form.is_valid():
            return render(
                request,
                self.template_name,
                self.get_context(issue_form=form)
            )

        data = form.cleaned_data

        try:
            credit = issue_purchase_credit(
                phone_number=data['phone_number'],
                first_name=data['first_name'],
                last_name=data['last_name'],
                invoice_reference=data['invoice_reference'],
                invoice_amount=data['invoice_amount'],
            )

        except ValidationError as error:
            for error_message in error.messages:
                messages.error(request, error_message)

            return redirect('purchase_credit:issue')

        messages.success(
            request,
            (
                f'اعتبار با موفقیت صادر شد. '
                f'کد تخفیف: {credit.code} '
                f'| درصد تخفیف: {credit.percentage}٪ '
                f'| پیامک اطلاع‌رسانی برای مشتری ارسال می‌شود.'
            )
        )

        return redirect('purchase_credit:issue')

