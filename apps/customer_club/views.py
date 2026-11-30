from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.decorators import method_decorator
from django.views import View
from django.http import JsonResponse
from django.contrib import messages
from django.utils import timezone
from django.db import models as dj_models
from django.db import transaction, IntegrityError
from django.db.models import Sum

import jdatetime
from .models import Purchase, Discount, GlobalDiscount, CampaignUsage


def is_admin(user):
    return user.is_authenticated and user.is_staff


# ─────────────────────────────────────────────
#  API: اطلاعات تخفیف کاربر  (AJAX)
# ─────────────────────────────────────────────

class UserDiscountInfoView(View):
    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin))
    def get(self, request):
        phone = request.GET.get('phone', '').strip()

        from apps.accounts.models import User
        from apps.prescriptions.models import Prescription

        # 1. پیدا کردن مشتری
        try:
            user = User.objects.get(phone_number=phone)
        except User.DoesNotExist:
            return JsonResponse({'found': False})

        # 2. تبدیل تاریخ میلادی به شمسی
        def to_jalali(value):
            if not value:
                return ''

            if timezone.is_aware(value):
                value = timezone.localtime(value)

            return jdatetime.date.fromgregorian(
                date=value.date() if hasattr(value, 'date') else value
            ).strftime('%Y/%m/%d')

        # 3. تخفیف شخصی فعال مشتری
        loyalty = Discount.objects.filter(
            user=user,
            is_used=False,
            expires_at__gt=timezone.now()
        ).order_by('-created_at').first()

        loyalty_data = None

        if loyalty:
            loyalty_data = {
                'id': loyalty.id,
                'percentage': loyalty.percentage,
                'expires_at': to_jalali(loyalty.expires_at),
            }

        # 4. کمپین‌های فعال که مشتری قبلاً استفاده نکرده
        used_ids = CampaignUsage.objects.filter(
            user=user
        ).values_list('campaign_id', flat=True)

        campaigns = GlobalDiscount.objects.filter(
            is_active=True,
            expires_at__gt=timezone.now()
        ).exclude(
            id__in=used_ids
        ).values('id', 'name', 'percentage', 'category')

        # 5. مجموع خریدهای ماه جاری
        now = timezone.localtime(timezone.now())

        month_start = now.replace(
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
            t=dj_models.Sum('amount')
        )['t'] or 0

        # 6. پنج خرید آخر مشتری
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

        for purchase in recent:
            purchase['purchase_date'] = to_jalali(
                purchase['purchase_date']
            )

        # 7. نسخه‌های امروز با وضعیت آماده تحویل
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

        ready_prescriptions = []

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

        # 8. پاسخ نهایی API
        return JsonResponse({
            'found': True,
            'phone': user.phone_number,
            'name': user.full_name,
            'loyalty_discount': loyalty_data,
            'campaigns': list(campaigns),
            'monthly_total': monthly_total,
            'threshold': 1_000_000,
            'recent_purchases': recent,
            'ready_prescriptions': ready_prescriptions,
        })


# ─────────────────────────────────────────────
#  ثبت خرید جدید
# ─────────────────────────────────────────────

class AdminPurchasesView(View):

    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def get(self, request):
        purchases = Purchase.objects.select_related(
            'user', 'prescription'
        ).prefetch_related(
            'items'
        ).order_by('-purchase_date')[:100]

        active_campaigns = GlobalDiscount.objects.filter(
            is_active=True,
            expires_at__gt=timezone.now()
        )

        return render(
            request,
            'admin_panel/purchases.html',
            {
                'purchases': purchases,
                'active_campaigns': active_campaigns,
            }
        )

    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def post(self, request):
        from apps.accounts.models import User
        from apps.prescriptions.models import Prescription
        from apps.notifications.models import Notification

        phone = request.POST.get('phone_number', '').strip()
        prescription_id = request.POST.get('prescription_id', '').strip()
        description = request.POST.get('description', '').strip()

        # تبدیل و اعتبارسنجی مبالغ
        def parse_money(value):
            value = str(value or '0').replace(',', '').strip()
            amount = int(value)

            if amount < 0:
                raise ValueError

            return amount

        # اعتبارسنجی تعداد
        def parse_quantity(value):
            quantity = int(str(value or '').strip())

            if quantity <= 0:
                raise ValueError

            return quantity

        try:
            user = User.objects.get(phone_number=phone)
        except User.DoesNotExist:
            messages.error(request, 'مشتری با این شماره موبایل پیدا نشد.')
            return redirect('admin_purchases')

        # دریافت اقلام آرایشی از فرم
        names = request.POST.getlist('item_name[]')
        quantities = request.POST.getlist('item_quantity[]')
        prices = request.POST.getlist('item_price[]')

        if not (len(names) == len(quantities) == len(prices)):
            messages.error(request, 'اطلاعات اقلام فاکتور ناقص است.')
            return redirect('admin_purchases')

        cosmetic_items = []

        try:
            for name, quantity, price in zip(names, quantities, prices):
                name = name.strip()

                # ردیف کاملاً خالی نادیده گرفته می‌شود
                if not name and not quantity and not price:
                    continue

                if not name:
                    raise ValueError

                quantity = parse_quantity(quantity)
                price = parse_money(price)

                total_price = quantity * price

                cosmetic_items.append({
                    'name': name,
                    'quantity': quantity,
                    'unit_price': price,
                    'total_price': total_price,
                })

        except (ValueError, TypeError):
            messages.error(
                request,
                'نام، تعداد یا قیمت یکی از اقلام معتبر نیست.'
            )
            return redirect('admin_purchases')

        cosmetic_amount = sum(
            item['total_price'] for item in cosmetic_items
        )

        if not prescription_id and not cosmetic_items:
            messages.error(
                request,
                'برای ثبت فاکتور باید نسخه یا حداقل یک کالای آرایشی وارد کنید.'
            )
            return redirect('admin_purchases')

        try:
            with transaction.atomic():

                # قفل مشتری برای جلوگیری از تداخل ثبت هم‌زمان
                user = User.objects.select_for_update().get(pk=user.pk)

                # دریافت نسخه و بررسی شرایط آن
                prescription = None
                medicine_amount = 0

                if prescription_id:
                    try:
                        prescription = Prescription.objects.select_for_update().get(
                            id=prescription_id,
                            user=user
                        )
                    except Prescription.DoesNotExist:
                        raise ValueError(
                            'نسخه انتخاب‌شده متعلق به این مشتری نیست یا وجود ندارد.'
                        )

                    if prescription.status != 'ready':
                        raise ValueError(
                            'این نسخه دیگر آماده تحویل نیست.'
                        )

                    if timezone.localtime(
                        prescription.created_at
                    ).date() != timezone.localdate():
                        raise ValueError(
                            'فقط نسخه‌های ثبت‌شده امروز قابل انتخاب هستند.'
                        )

                    if Purchase.objects.filter(
                        prescription=prescription
                    ).exists():
                        raise ValueError(
                            'برای این نسخه قبلاً فاکتور ثبت شده است.'
                        )

                    medicine_amount = prescription.amount

                # مبلغ اولیه فاکتور
                original_amount = medicine_amount + cosmetic_amount

                # تخفیف فقط روی اقلام آرایشی
                
                # مدیریت تخفیف‌ها
                discount_amount = 0
                discount_percentage = 0
                discount_source = ''
                discount_base = 0
                loyalty_disc = None
                campaign_obj = None

                discount_type = request.POST.get(
                    'discount_source', ''
                ).strip()

                # تخفیف وفاداری: فقط اقلام آرایشی و بهداشتی
                if discount_type == 'loyalty':

                    if cosmetic_amount <= 0:
                        raise ValueError(
                            'تخفیف وفاداری فقط برای خرید اقلام آرایشی و بهداشتی قابل استفاده است.'
                        )

                    loyalty_id = request.POST.get(
                        'loyalty_discount_id', ''
                    ).strip()

                    loyalty_disc = Discount.objects.select_for_update().filter(
                        id=loyalty_id,
                        user=user,
                        is_used=False,
                        expires_at__gt=timezone.now()
                    ).first()

                    if not loyalty_disc:
                        raise ValueError(
                            'تخفیف وفاداری معتبر نیست یا قبلاً استفاده شده است.'
                        )

                    discount_percentage = loyalty_disc.percentage
                    discount_source = 'loyalty'
                    discount_base = cosmetic_amount

                # کمپین تخفیف همگانی
                elif discount_type == 'campaign':

                    campaign_id = request.POST.get(
                        'campaign_id', ''
                    ).strip()

                    campaign_obj = GlobalDiscount.objects.select_for_update().filter(
                        id=campaign_id,
                        is_active=True,
                        expires_at__gt=timezone.now(),
                        category__in=['cosmetic', 'all']
                    ).first()

                    if not campaign_obj:
                        raise ValueError(
                            'کمپین انتخاب‌شده معتبر یا فعال نیست.'
                        )

                    if CampaignUsage.objects.filter(
                        user=user,
                        campaign=campaign_obj
                    ).exists():
                        raise ValueError(
                            'این مشتری قبلاً از این کمپین استفاده کرده است.'
                        )

                    # کمپین آرایشی فقط روی اقلام آرایشی
                    if campaign_obj.category == 'cosmetic':

                        if cosmetic_amount <= 0:
                            raise ValueError(
                                'این کمپین فقط برای خرید اقلام آرایشی و بهداشتی قابل استفاده است.'
                            )

                        discount_base = cosmetic_amount

                    # کمپین همه اقلام روی کل فاکتور
                    elif campaign_obj.category == 'all':

                        discount_base = medicine_amount + cosmetic_amount

                    discount_percentage = campaign_obj.percentage
                    discount_source = 'campaign'

                # اعتبارسنجی درصد تخفیف
                if not 0 <= discount_percentage <= 100:
                    raise ValueError(
                        'درصد تخفیف معتبر نیست.'
                    )

                # محاسبه مبلغ تخفیف
                discount_amount = (
                    discount_base * discount_percentage // 100
                )

                # محاسبه مبلغ نهایی فاکتور
                final_amount = original_amount - discount_amount

                # مبلغ نهایی: دارو بدون تخفیف
                final_amount = (
                    medicine_amount
                    + cosmetic_amount
                    - discount_amount
                )

                # ثبت فاکتور
                purchase = Purchase.objects.create(
                    user=user,
                    prescription=prescription,
                    medicine_amount=medicine_amount,
                    cosmetic_amount=cosmetic_amount,
                    original_amount=original_amount,
                    discount_amount=discount_amount,
                    discount_percentage=discount_percentage,
                    discount_source=discount_source,
                    amount=final_amount,
                    is_cosmetic=cosmetic_amount > 0,
                    description=description,
                )

                # ثبت ردیف‌های اقلام آرایشی
                for item in cosmetic_items:
                    purchase.items.create(**item)

                # تحویل نسخه پس از ثبت موفق فاکتور
                if prescription:
                    prescription.status = 'delivered'
                    prescription.delivered_at = timezone.now()
                    prescription.save(
                        update_fields=['status', 'delivered_at']
                    )

                # مصرف تخفیف وفاداری
                if loyalty_disc:
                    loyalty_disc.use()

                    Notification.objects.create(
                        user=user,
                        title='تخفیف باشگاه مشتریان استفاده شد',
                        message=(
                                f'تخفیف وفاداری {discount_percentage}٪ روی اقلام آرایشی و بهداشتی اعمال شد.\n'
                                f'مبلغ اقلام آرایشی: {cosmetic_amount:,} تومان\n'
                                f'مبلغ تخفیف: {discount_amount:,} تومان\n'
                                f'مبلغ نهایی فاکتور: {final_amount:,} تومان'
                        ),
                        notification_type='discount'
                    )

                # ثبت استفاده از کمپین
                elif campaign_obj:
                    CampaignUsage.objects.create(
                        user=user,
                        campaign=campaign_obj
                    )

                    Notification.objects.create(
                        user=user,
                        title='تخفیف کمپین اعمال شد',
                        message=(
                                f'کمپین «{campaign_obj.name}» با تخفیف {discount_percentage}٪ اعمال شد.\n'
                                f'مبنای محاسبه تخفیف: {discount_base:,} تومان\n'
                                f'مبلغ تخفیف: {discount_amount:,} تومان\n'
                                f'مبلغ نهایی فاکتور: {final_amount:,} تومان'
                        ),
                        notification_type='discount'
                    )

        except ValueError as error:
            messages.error(request, str(error))
            return redirect('admin_purchases')

        except IntegrityError:
            messages.error(
                request,
                'این نسخه قبلاً برای مشتری فاکتور شده است.'
            )
            return redirect('admin_purchases')

        except Exception:
            messages.error(
                request,
                'هنگام ثبت فاکتور خطایی رخ داد. اطلاعات ثبت نشده‌اند.'
            )
            raise

        messages.success(
            request,
            f'فاکتور با مبلغ {final_amount:,} تومان برای {phone} ثبت شد.'
        )

        return redirect('admin_purchases')

# ─────────────────────────────────────────────
#  کمپین‌های تخفیف همگانی
# ─────────────────────────────────────────────
class AdminCampaignsView(View):
    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def get(self, request):
        campaigns = GlobalDiscount.objects.order_by('-created_at')
        return render(request, 'admin_panel/campaigns.html', {'campaigns': campaigns})

    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def post(self, request):
        name        = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        percentage  = request.POST.get('percentage', '').strip()
        category    = request.POST.get('category', 'cosmetic')
        expires_at  = request.POST.get('expires_at', '').strip()

        if not name or not percentage or not expires_at:
            messages.error(request, 'نام، درصد و تاریخ انقضا الزامی هستند.')
            return redirect('admin_campaigns')

        from datetime import datetime
        try:
            expire_dt = datetime.strptime(expires_at, '%Y-%m-%d')
            expire_dt = timezone.make_aware(expire_dt)
        except ValueError:
            messages.error(request, 'فرمت تاریخ اشتباه است.')
            return redirect('admin_campaigns')

        campaign = GlobalDiscount.objects.create(
            name=name,
            description=description,
            percentage=int(percentage),
            category=category,
            expires_at=expire_dt,
            created_by=request.user,
        )
        messages.success(request, f'کمپین «{name}» با تخفیف {percentage}٪ ایجاد شد.')
        return redirect('admin_campaigns')


class ToggleCampaignView(View):
    @method_decorator(login_required)
    @method_decorator(user_passes_test(is_admin, login_url='/login/'))
    def post(self, request, pk):
        campaign = get_object_or_404(GlobalDiscount, pk=pk)
        campaign.is_active = not campaign.is_active
        campaign.save(update_fields=['is_active'])
        status = 'فعال' if campaign.is_active else 'غیرفعال'
        messages.success(request, f'کمپین «{campaign.name}» {status} شد.')
        return redirect('admin_campaigns')