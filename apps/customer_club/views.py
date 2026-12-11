
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.decorators import method_decorator
from django.views import View
from django.http import JsonResponse
from django.contrib import messages
from django.utils import timezone
from django.db import transaction, IntegrityError
from django.db.models import Sum
from django.shortcuts import get_object_or_404

import logging

import jdatetime

from apps.purchase_credit.services import issue_credit_for_purchase

from .models import (
    Purchase,
    PurchaseItem,
    Discount,
    GlobalDiscount,
    CampaignUsage,
)


logger = logging.getLogger(__name__)


def is_admin(user):
    return user.is_authenticated and user.is_staff


def parse_items(names, quantities, prices, category, label):
    """
    اقلام ارسالی از فرم را اعتبارسنجی می‌کند.
    ردیف کاملاً خالی نادیده گرفته می‌شود.
    خروجی: (فهرست اقلام، مجموع مبلغ)
    """
    if not (len(names) == len(quantities) == len(prices)):
        raise ValueError(f'اطلاعات اقلام {label} ناقص است.')

    parsed = []
    section_total = 0

    for name, quantity, price in zip(names, quantities, prices):
        name = name.strip()
        quantity = quantity.strip()
        price = price.strip()

        if not name and not price:
            continue

        if not name or not quantity or not price:
            raise ValueError(
                f'نام، تعداد و قیمت واحد تمام اقلام {label} را وارد کنید.'
            )

        try:
            quantity = int(quantity)
            price = int(price)
        except (TypeError, ValueError):
            raise ValueError(
                f'تعداد و قیمت اقلام {label} باید عدد صحیح باشند.'
            )

        if quantity <= 0 or price < 0:
            raise ValueError(
                f'تعداد اقلام {label} باید بیشتر از صفر '
                'و قیمت واحد نباید منفی باشد.'
            )

        total = quantity * price

        parsed.append({
            'category': category,
            'name': name[:200],
            'quantity': quantity,
            'unit_price': price,
            'total_price': total,
        })

        section_total += total

    return parsed, section_total


def to_jalali(value):
    if not value:
        return ''

    if timezone.is_aware(value):
        value = timezone.localtime(value)

    return jdatetime.date.fromgregorian(
        date=value.date() if hasattr(value, 'date') else value
    ).strftime('%Y/%m/%d')


# ─────────────────────────────────────────────
# API: اطلاعات تخفیف و مشتری
# ─────────────────────────────────────────────

class UserDiscountInfoView(View):

    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin))
    def get(self, request):

        phone = request.GET.get('phone', '').strip()

        from apps.accounts.models import User
        from apps.prescriptions.models import Prescription
        from apps.purchase_credit.models import (
            LoyaltyCustomer,
            CustomerCredit,
        )

        user = User.objects.filter(
            phone_number=phone
        ).first()

        customer = LoyaltyCustomer.objects.filter(
            phone_number=phone,
            is_active=True
        ).first()

        if not user and not customer:
            return JsonResponse({'found': False})

        now = timezone.now()

        # اعتبارهای خرید مشتری حضوری
        purchase_credits = []

        if customer:
            # اعتبار صادرشده تا انقضای خودش معتبر است، حتی اگر کمپین تمام شده یا
            # غیرفعال شده باشد؛ فقط صدور اعتبار جدید به وضعیت کمپین بستگی دارد.
            credits = CustomerCredit.objects.filter(
                customer=customer,
                is_active=True,
                is_used=False,
                expires_at__gt=now,
            ).select_related(
                'campaign'
            ).order_by('expires_at')

            purchase_credits = [
                {
                    'id': credit.id,
                    'code': credit.code,
                    'percentage': credit.percentage,
                    'expires_at': to_jalali(credit.expires_at),
                    'campaign_name': credit.campaign.name,
                }
                for credit in credits
            ]

        if user:
            name = user.full_name
        else:
            name = f'{customer.first_name} {customer.last_name}'.strip()

        loyalty_data = None
        campaigns = []
        monthly_total = 0
        recent = []
        ready_prescriptions = []

        # اطلاعات مشتری ثبت‌نام‌شده
        if user:

            loyalty = Discount.objects.filter(
                user=user,
                is_used=False,
                expires_at__gt=now
            ).order_by('-created_at').first()

            if loyalty:
                loyalty_data = {
                    'id': loyalty.id,
                    'percentage': loyalty.percentage,
                    'expires_at': to_jalali(loyalty.expires_at),
                }

            used_ids = CampaignUsage.objects.filter(
                user=user
            ).values_list('campaign_id', flat=True)

            campaigns = list(
                GlobalDiscount.objects.filter(
                    is_active=True,
                    expires_at__gt=now
                ).exclude(
                    id__in=used_ids
                ).values(
                    'id',
                    'name',
                    'percentage',
                    'category'
                )
            )

            local_now = timezone.localtime(now)

            month_start = local_now.replace(
                day=1,
                hour=0,
                minute=0,
                second=0,
                microsecond=0
            )

            monthly_total = Purchase.objects.filter(
                user=user,
                purchase_date__gte=month_start
            ).aggregate(
                t=Sum('amount')
            )['t'] or 0

            recent = list(
                Purchase.objects.filter(
                    user=user
                ).order_by('-purchase_date')[:5].values(
                    'amount',
                    'original_amount',
                    'discount_percentage',
                    'is_cosmetic',
                    'description',
                    'purchase_date'
                )
            )

            today = timezone.localdate()

            prescriptions = (
                Prescription.objects.filter(
                    user=user,
                    status='ready',
                    created_at__date=today,
                    purchases__isnull=True
                )
                .prefetch_related('items')
                .order_by('-created_at')
                .distinct()
            )

            for prescription in prescriptions:
                items = []

                for item in prescription.items.all():
                    items.append({
                        'drug_name': item.drug_name,
                        'quantity': item.quantity,
                        'dosage': item.dosage,
                        'item_type': item.item_type,
                        'is_available': item.is_available,
                    })

                ready_prescriptions.append({
                    'id': prescription.id,
                    'tracking_code': prescription.tracking_code,
                    'original_amount': prescription.original_amount,
                    'amount': prescription.amount,
                    'created_at': to_jalali(prescription.created_at),
                    'items': items,
                })

        # اطلاعات مشتری حضوری
        elif customer:

            local_now = timezone.localtime(now)

            monthly_total = Purchase.objects.filter(
                purchase_credit_customer=customer,
                purchase_date__year=local_now.year,
                purchase_date__month=local_now.month
            ).aggregate(
                t=Sum('amount')
            )['t'] or 0

            recent = list(
                Purchase.objects.filter(
                    purchase_credit_customer=customer
                ).order_by('-purchase_date')[:5].values(
                    'amount',
                    'original_amount',
                    'discount_percentage',
                    'is_cosmetic',
                    'description',
                    'purchase_date'
                )
            )

        return JsonResponse({
            'found': True,
            'phone': phone,
            'name': name,
            'is_registered': user is not None,
            'loyalty_discount': loyalty_data,
            'campaigns': campaigns,
            'purchase_credits': purchase_credits,
            'monthly_total': monthly_total,
            'recent_purchases': recent,
            'ready_prescriptions': ready_prescriptions,
        })


# ─────────────────────────────────────────────
# ثبت فاکتور
# ─────────────────────────────────────────────

class AdminPurchasesView(View):

    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin))
    def get(self, request):

        purchases = Purchase.objects.select_related(
            'user',
            'purchase_credit_customer',
            'prescription'
        ).order_by('-purchase_date')[:50]

        return render(
            request,
            'admin_panel/purchases.html',
            {
                'purchases': purchases,
            }
        )

    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin))
    def post(self, request):

        from apps.accounts.models import User
        from apps.prescriptions.models import Prescription
        from apps.purchase_credit.models import (
            LoyaltyCustomer,
            CustomerCredit,
        )

        phone = request.POST.get('phone_number', '').strip()
        prescription_id = request.POST.get('prescription_id', '').strip()
        description = request.POST.get('description', '').strip()

        discount_source = request.POST.get(
            'discount_source', ''
        ).strip()

        loyalty_discount_id = request.POST.get(
            'loyalty_discount_id', ''
        ).strip()

        campaign_id = request.POST.get(
            'campaign_id', ''
        ).strip()

        purchase_credit_id = request.POST.get(
            'purchase_credit_id', ''
        ).strip()

        new_first_name = request.POST.get('new_first_name', '').strip()[:100]
        new_last_name = request.POST.get('new_last_name', '').strip()[:100]

        if (
            len(phone) != 11
            or not phone.isdigit()
            or not phone.startswith('09')
        ):
            messages.error(request, 'شماره موبایل معتبر نیست.')
            return redirect('admin_purchases')

        # شناسایی مشتری؛ بدون ساخت User جدید
        user = User.objects.filter(
            phone_number=phone
        ).first()

        customer = LoyaltyCustomer.objects.filter(
            phone_number=phone
        ).first()

        if customer and not customer.is_active:
            messages.error(
                request,
                'این مشتری در باشگاه غیرفعال شده است.'
            )
            return redirect('admin_purchases')

        # مشتری کاملاً جدید: همراه با ثبت فاکتور به‌عنوان مشتری حضوری
        # ذخیره می‌شود (پایین‌تر و داخل همان تراکنش).
        is_new_customer = not user and not customer

        # مشتری حضوری حساب کاربری ندارد و نسخه آنلاین هم ندارد.
        if not user and prescription_id:
            messages.error(
                request,
                'برای مشتری حضوری امکان ثبت نسخه وجود ندارد.'
            )
            return redirect('admin_purchases')

        # اقلام آرایشی و دارویی (دارویی: فقط وقتی نسخه‌ای انتخاب نشده)
        try:
            items, cosmetic_amount = parse_items(
                request.POST.getlist('item_name[]'),
                request.POST.getlist('item_quantity[]'),
                request.POST.getlist('item_price[]'),
                'cosmetic',
                'آرایشی',
            )

            medicine_items, manual_medicine_amount = parse_items(
                request.POST.getlist('medicine_item_name[]'),
                request.POST.getlist('medicine_item_quantity[]'),
                request.POST.getlist('medicine_item_price[]'),
                'medicine',
                'دارویی',
            )
        except ValueError as error:
            messages.error(request, str(error))
            return redirect('admin_purchases')

        if prescription_id and medicine_items:
            messages.error(
                request,
                'برای یک فاکتور یا نسخه انتخاب کنید یا اقلام دارویی را '
                'دستی وارد کنید؛ هر دو هم‌زمان ممکن نیست.'
            )
            return redirect('admin_purchases')

        # دریافت نسخه
        prescription = None
        medicine_amount = manual_medicine_amount

        if prescription_id:
            try:
                prescription = Prescription.objects.get(
                    id=prescription_id,
                    user=user,
                    status='ready',
                    created_at__date=timezone.localdate(),
                    purchases__isnull=True
                )
            except Prescription.DoesNotExist:
                messages.error(
                    request,
                    'نسخه انتخاب‌شده معتبر نیست یا قبلاً ثبت شده است.'
                )
                return redirect('admin_purchases')

            medicine_amount = prescription.amount

            if medicine_amount < 0:
                messages.error(request, 'مبلغ نسخه نامعتبر است.')
                return redirect('admin_purchases')

        if medicine_amount <= 0 and cosmetic_amount <= 0:
            messages.error(
                request,
                'برای ثبت فاکتور باید نسخه، یک قلم دارویی '
                'یا حداقل یک کالای آرایشی داشته باشید.'
            )
            return redirect('admin_purchases')

        original_amount = medicine_amount + cosmetic_amount

        discount_percentage = 0
        discount_amount = 0
        discount_object = None
        campaign_object = None
        credit_object = None

        now = timezone.now()

        # تمام محاسبات و ذخیره‌سازی در یک تراکنش
        try:
            with transaction.atomic():

                # قفل نسخه برای جلوگیری از ثبت هم‌زمان
                if prescription:
                    prescription = Prescription.objects.select_for_update().get(
                        pk=prescription.pk
                    )

                    if Purchase.objects.filter(
                        prescription=prescription
                    ).exists():
                        raise ValueError(
                            'برای این نسخه قبلاً فاکتور ثبت شده است.'
                        )

                # ثبت مشتری حضوری جدید همراه با اولین فاکتور
                if is_new_customer:
                    customer = LoyaltyCustomer.objects.create(
                        phone_number=phone,
                        first_name=new_first_name,
                        last_name=new_last_name,
                    )

                # تخفیف فقط روی اقلام آرایشی
                if cosmetic_amount > 0:

                    if discount_source == 'loyalty':

                        if not user or not loyalty_discount_id:
                            raise ValueError('تخفیف وفاداری معتبر نیست.')

                        discount_object = Discount.objects.select_for_update().get(
                            pk=loyalty_discount_id,
                            user=user,
                            is_used=False,
                            expires_at__gt=now
                        )

                        discount_percentage = discount_object.percentage

                    elif discount_source == 'campaign':

                        if not user or not campaign_id:
                            raise ValueError('کمپین انتخاب‌شده معتبر نیست.')

                        campaign_object = GlobalDiscount.objects.select_for_update().get(
                            pk=campaign_id,
                            is_active=True,
                            expires_at__gt=now,
                            category__in=['cosmetic', 'all']
                        )

                        if CampaignUsage.objects.filter(
                            user=user,
                            campaign=campaign_object
                        ).exists():
                            raise ValueError(
                                'این کمپین قبلاً توسط مشتری استفاده شده است.'
                            )

                        discount_percentage = campaign_object.percentage

                    elif discount_source == 'purchase_credit':

                        if not customer or not purchase_credit_id:
                            raise ValueError('اعتبار خرید انتخاب‌شده معتبر نیست.')

                        credit_object = CustomerCredit.objects.select_for_update().select_related(
                            'campaign'
                        ).get(
                            pk=purchase_credit_id,
                            customer=customer,
                            is_active=True,
                            is_used=False,
                            expires_at__gt=now,
                        )

                        discount_percentage = credit_object.percentage

                    elif discount_source:
                        raise ValueError('نوع تخفیف انتخاب‌شده معتبر نیست.')

                discount_amount = (
                    cosmetic_amount * discount_percentage // 100
                )

                final_amount = (
                    medicine_amount
                    + cosmetic_amount
                    - discount_amount
                )

                # ثبت فاکتور
                purchase = Purchase.objects.create(
                    user=user,
                    purchase_credit_customer=customer,
                    prescription=prescription,
                    original_amount=original_amount,
                    amount=final_amount,
                    medicine_amount=medicine_amount,
                    cosmetic_amount=cosmetic_amount,
                    discount_amount=discount_amount,
                    discount_percentage=discount_percentage,
                    discount_source=(
                        discount_source if discount_percentage else ''
                    ),
                    is_cosmetic=cosmetic_amount > 0,
                    description=description,
                )

                # ثبت اقلام فاکتور
                PurchaseItem.objects.bulk_create([
                    PurchaseItem(
                        purchase=purchase,
                        category=item['category'],
                        name=item['name'],
                        quantity=item['quantity'],
                        unit_price=item['unit_price'],
                        total_price=item['total_price'],
                    )
                    for item in medicine_items + items
                ])

                # مصرف تخفیف وفاداری
                if discount_object:
                    discount_object.is_used = True
                    discount_object.used_at = now
                    discount_object.save(
                        update_fields=['is_used', 'used_at']
                    )

                # ثبت استفاده از کمپین
                if campaign_object:
                    CampaignUsage.objects.create(
                        user=user,
                        campaign=campaign_object
                    )

                # مصرف اعتبار خرید
                if credit_object:
                    credit_object.is_used = True
                    credit_object.used_at = now
                    credit_object.save(
                        update_fields=['is_used', 'used_at']
                    )

                # اعتبار جدید بر اساس مبلغ همین فاکتور (جایگزین قانون
                # قدیمی «خرید یک میلیون ← ۱۰٪»). شکست در این مرحله نباید
                # ثبت فاکتور را خراب کند.
                new_credit = None

                try:
                    with transaction.atomic():
                        new_credit = issue_credit_for_purchase(purchase)
                except Exception:
                    logger.exception(
                        'صدور اعتبار برای فاکتور %s ناموفق بود', purchase.pk
                    )

            success_message = (
                f'فاکتور با موفقیت ثبت شد. مبلغ نهایی: {final_amount:,} تومان'
            )

            if is_new_customer:
                success_message += ' | مشتری جدید در باشگاه ثبت شد.'

            if new_credit:
                success_message += (
                    f' | اعتبار خرید {new_credit.percentage}٪ برای مشتری '
                    f'صادر شد (کد {new_credit.code}) و پیامک ارسال می‌شود.'
                )

            messages.success(request, success_message)

        except (
            Discount.DoesNotExist,
            GlobalDiscount.DoesNotExist,
            CustomerCredit.DoesNotExist,
        ):
            messages.error(
                request,
                'تخفیف یا اعتبار انتخاب‌شده دیگر معتبر نیست یا قبلاً مصرف شده است.'
            )

        except IntegrityError:
            messages.error(
                request,
                'این فاکتور قبلاً ثبت شده یا اطلاعات با محدودیت دیتابیس مغایرت دارد.'
            )

        except ValueError as error:
            messages.error(request, str(error))

        return redirect('admin_purchases')

    
class AdminCampaignsView(View):
    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def get(self, request):
        campaigns = GlobalDiscount.objects.order_by('-created_at')
        return render(
            request,
            'admin_panel/campaigns.html',
            {'campaigns': campaigns}
        )

    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def post(self, request):
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        percentage = request.POST.get('percentage', '').strip()
        category = request.POST.get('category', 'cosmetic')
        expires_at = request.POST.get('expires_at', '').strip()

        if not name or not percentage or not expires_at:
            messages.error(
                request,
                'نام، درصد و تاریخ انقضا الزامی هستند.'
            )
            return redirect('admin_campaigns')

        from datetime import datetime

        try:
            percentage_value = int(percentage)

            if not 1 <= percentage_value <= 100:
                raise ValueError

            expire_dt = datetime.strptime(expires_at, '%Y-%m-%d')
            expire_dt = timezone.make_aware(expire_dt)

        except ValueError:
            messages.error(
                request,
                'درصد تخفیف یا فرمت تاریخ واردشده معتبر نیست.'
            )
            return redirect('admin_campaigns')

        if category not in ('cosmetic', 'all'):
            messages.error(request, 'دسته‌بندی کمپین معتبر نیست.')
            return redirect('admin_campaigns')

        campaign = GlobalDiscount.objects.create(
            name=name,
            description=description,
            percentage=percentage_value,
            category=category,
            expires_at=expire_dt,
            created_by=request.user,
        )

        messages.success(
            request,
            f'کمپین «{campaign.name}» با موفقیت ایجاد شد.'
        )
        return redirect('admin_campaigns')


class ToggleCampaignView(View):
    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def post(self, request, pk):
        campaign = get_object_or_404(GlobalDiscount, pk=pk)

        campaign.is_active = not campaign.is_active
        campaign.save(update_fields=['is_active'])

        status = 'فعال' if campaign.is_active else 'غیرفعال'

        messages.success(
            request,
            f'کمپین «{campaign.name}» {status} شد.'
        )

        return redirect('admin_campaigns')

