import logging
from datetime import timedelta
from django.db import transaction
from django.shortcuts import render, redirect
from django.contrib.auth import login, logout
from django.contrib import messages
from django.views import View
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from .models import User, OTPCode
from . import sms
import re

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- کمکی‌ها
_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')


def normalize_digits(value):
    """ارقام فارسی/عربی را به انگلیسی تبدیل می‌کند."""
    return (value or '').translate(_DIGITS).strip()


def normalize_phone(raw):
    """09123456789 را از فرمت‌هایی مثل +98912…، 0098912… و 912… می‌سازد."""
    v = re.sub(r'[\s\-()]', '', normalize_digits(raw))
    if v.startswith('+98'):
        v = '0' + v[3:]
    elif v.startswith('0098'):
        v = '0' + v[4:]
    elif v.startswith('98') and len(v) == 12:
        v = '0' + v[2:]
    elif v.startswith('9') and len(v) == 10:
        v = '0' + v
    return v


def is_valid_phone(value):
    return re.fullmatch(r'09\d{9}', value) is not None


def mask_phone(phone):
    return f'{phone[:4]}***{phone[-4:]}' if phone and len(phone) == 11 else phone


def client_ip(request):
    # پشت nginx: آخرین مقدار X-Forwarded-For همانی است که nginx اضافه کرده
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[-1].strip()
    return request.META.get('REMOTE_ADDR', 'unknown')


def _count_hit(key, ttl):
    cache.add(key, 0, ttl)
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, ttl)
        return 1


def resend_wait_seconds(phone):
    """چند ثانیه تا مجاز شدن ارسال مجدد کد باقی مانده است."""
    last = OTPCode.objects.filter(phone_number=phone).order_by('-created_at').first()
    if not last:
        return 0
    passed = int((timezone.now() - last.created_at).total_seconds())
    return max(0, settings.OTP_COOLDOWN_SECONDS - passed)


SENT, COOLDOWN, LIMITED, FAILED = 'sent', 'cooldown', 'limited', 'failed'


def screen_mode():
    """حالت موقت: نمایش کد روی صفحه، فقط وقتی کلید پیامک ثبت نشده باشد."""
    return bool(getattr(settings, 'OTP_SHOW_ON_SCREEN', False)) and not sms.is_configured()


def issue_otp(request, phone):
    """
    یک کد جدید می‌سازد و پیامک می‌کند.
    خروجی: (وضعیت، پیام برای کاربر)
    """
    wait = resend_wait_seconds(phone)
    if wait > 0:
        return COOLDOWN, f'کد قبلاً برایتان ارسال شده است. {wait} ثانیه‌ی دیگر می‌توانید کد جدید بگیرید.'

    too_many = 'تعداد درخواست‌ها بیش از حد مجاز است. لطفاً کمی بعد دوباره تلاش کنید.'
    hour_ago = timezone.now() - timedelta(hours=1)
    if OTPCode.objects.filter(phone_number=phone, created_at__gte=hour_ago).count() >= settings.OTP_MAX_PER_HOUR:
        return LIMITED, too_many
    if _count_hit(f'otp:ip:{client_ip(request)}', 3600) > settings.OTP_MAX_PER_IP_HOUR:
        return LIMITED, too_many

    OTPCode.objects.filter(phone_number=phone, is_used=False).update(is_used=True)
    code = OTPCode.generate_code()
    otp = OTPCode.objects.create(phone_number=phone, code=code)
    cache.delete(f'otp:fail:{phone}')

    if screen_mode():
        request.session['otp_display_code'] = code
        return SENT, 'کد تایید ساخته شد و در صفحه‌ی بعد نمایش داده می‌شود.'
    request.session.pop('otp_display_code', None)

    try:
        sms.send_otp(phone, code)
    except sms.SMSError as exc:
        logger.error('ارسال پیامک به %s ناموفق بود: %s', phone, exc)
        otp.delete()  # ارسال ناموفق نباید در محدودیت‌ها حساب شود
        return FAILED, 'ارسال پیامک با مشکل مواجه شد. چند لحظه بعد دوباره تلاش کنید.'

    return SENT, f'کد تایید به شماره {mask_phone(phone)} پیامک شد.'


def _on_customer_linked(loyalty_customer, user):
    """
    مشتری حضوری برای اولین بار وارد شد: تاریخچه‌ی خریدش به حساب او منتقل
    می‌شود و اعتبارهای معتبرش در داشبورد اعلان می‌شوند.
    """
    from apps.customer_club.models import Purchase
    from apps.purchase_credit.services import announce_existing_credits

    Purchase.objects.filter(
        purchase_credit_customer=loyalty_customer,
        user__isnull=True,
    ).update(user=user)

    if (
        (loyalty_customer.first_name or loyalty_customer.last_name)
        and not user.first_name
        and not user.last_name
    ):
        user.first_name = loyalty_customer.first_name
        user.last_name = loyalty_customer.last_name
        user.save(update_fields=['first_name', 'last_name'])

    announce_existing_credits(loyalty_customer, user)


# -------------------------------------------------------------------- ویوها
class LoginView(View):
    template_name = 'accounts/login.html'

    def get(self, request):
        if request.user.is_authenticated:
            return redirect('dashboard')
        return render(request, self.template_name)

    def post(self, request):
        phone_number = normalize_phone(request.POST.get('phone_number', ''))
        if not is_valid_phone(phone_number):
            messages.error(request, 'شماره موبایل معتبر نیست. مثال: 09123456789')
            return render(request, self.template_name)

        status, message = issue_otp(request, phone_number)

        if status in (SENT, COOLDOWN):
            request.session['otp_phone'] = phone_number
            (messages.success if status == SENT else messages.info)(request, message)
            return redirect('verify_otp')

        messages.error(request, message)
        return render(request, self.template_name, {'phone_value': phone_number})


class VerifyOTPView(View):
    template_name = 'accounts/verify_otp.html'

    def _context(self, request):
        phone = request.session.get('otp_phone')
        return {
            'phone': phone,
            'phone_masked': mask_phone(phone),
            'resend_in': resend_wait_seconds(phone) if phone else 0,
            'resend_total': settings.OTP_COOLDOWN_SECONDS,
            'otp_code': request.session.get('otp_display_code') if screen_mode() else None,
        }

    def get(self, request):
        if request.user.is_authenticated:
            return redirect('dashboard')
        if not request.session.get('otp_phone'):
            return redirect('login')
        return render(request, self.template_name, self._context(request))

    def post(self, request):
        phone_number = request.session.get('otp_phone')
        code = normalize_digits(request.POST.get('code', ''))

        if not phone_number:
            return redirect('login')

        fail_key = f'otp:fail:{phone_number}'

        try:
            otp = OTPCode.objects.filter(
                phone_number=phone_number,
                code=code,
                is_used=False
            ).latest('created_at')
        except OTPCode.DoesNotExist:
            fails = _count_hit(fail_key, 600)
            if fails >= settings.OTP_MAX_ATTEMPTS:
                # جلوگیری از حدس زدن کد: کد فعلی باطل می‌شود
                OTPCode.objects.filter(phone_number=phone_number, is_used=False).update(is_used=True)
                cache.delete(fail_key)
                messages.error(request, 'چند بار کد اشتباه وارد شد. برای امنیت شما کد باطل شد؛ کد جدید دریافت کنید.')
            else:
                messages.error(request, 'کد تایید اشتباه است.')
            return render(request, self.template_name, self._context(request))

        if not otp.is_valid():
            messages.error(request, 'کد تایید منقضی شده است. کد جدید دریافت کنید.')
            return render(request, self.template_name, self._context(request))

        otp.is_used = True
        otp.save()
        cache.delete(fail_key)

        # ایجاد یا بازیابی حساب کاربری و اتصال مشتری حضوری
        from apps.purchase_credit.models import LoyaltyCustomer

        with transaction.atomic():
            user, created = User.objects.get_or_create(phone_number=phone_number)

            loyalty_customer = (
                LoyaltyCustomer.objects
                .select_for_update()
                .filter(phone_number=phone_number)
                .first()
            )

            if loyalty_customer:
                if loyalty_customer.user_id is None:
                    already_linked = LoyaltyCustomer.objects.filter(
                        user=user
                    ).exclude(pk=loyalty_customer.pk).exists()

                    if not already_linked:
                        loyalty_customer.user = user
                        loyalty_customer.save(update_fields=['user'])
                        _on_customer_linked(loyalty_customer, user)
                    else:
                        logger.error(
                            'User %s is already linked to another LoyaltyCustomer.',
                            user.pk
                        )
                elif loyalty_customer.user_id != user.pk:
                    logger.error(
                        'LoyaltyCustomer %s is linked to another user.',
                        loyalty_customer.pk
                    )

        if not user.is_active:
            messages.error(request, 'حساب کاربری شما غیرفعال است.')
            return redirect('login')

        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        request.session.pop('otp_phone', None)
        request.session.pop('otp_display_code', None)

        if created:
            messages.success(request, 'ثبت نام شما با موفقیت انجام شد!')
        else:
            messages.success(request, 'ورود موفقیت آمیز بود!')

        return redirect('dashboard')
class ResendOTPView(View):
    """ارسال مجدد کد برای شماره‌ای که در session است."""

    def post(self, request):
        phone_number = request.session.get('otp_phone')
        if not phone_number:
            return redirect('login')
        status, message = issue_otp(request, phone_number)
        if status == SENT:
            messages.success(request, message)
        elif status == COOLDOWN:
            messages.info(request, message)
        else:
            messages.error(request, message)
        return redirect('verify_otp')

    def get(self, request):
        return redirect('verify_otp')


class LogoutView(View):
    def get(self, request):
        logout(request)
        return redirect('login')


class DashboardView(View):
    template_name = 'dashboard/index.html'

    def get(self, request):
        if not request.user.is_authenticated:
            return redirect('login')

        from apps.notifications.models import Notification
        from apps.customer_club.models import Discount
        from apps.purchase_credit.models import CustomerCredit

        now = timezone.now()

        notifications = Notification.objects.filter(
            user=request.user, is_read=False
        ).order_by('-created_at')[:5]

        # تخفیف شخصی (مثلاً جایزه‌ی رتبه‌بندی ماهانه)
        active_discount = Discount.objects.filter(
            user=request.user,
            is_used=False,
            expires_at__gt=now
        ).first()

        # کیف «اعتبار خرید» مشتری
        credits = list(
            CustomerCredit.objects.filter(
                customer__user=request.user,
                is_active=True,
                is_used=False,
                expires_at__gt=now,
            ).select_related('campaign').order_by('expires_at')
        )

        credit_history = list(
            CustomerCredit.objects.filter(
                customer__user=request.user,
            ).exclude(
                pk__in=[credit.pk for credit in credits]
            ).order_by('-issued_at')[:3]
        )

        # جشن اعتبار تازه: آخرین اعلان خوانده‌نشده‌ی نوع «اعتبار»
        credit_popup = Notification.objects.filter(
            user=request.user,
            is_read=False,
            notification_type='credit',
        ).order_by('-created_at').first()

        context = {
            'notifications': notifications,
            'active_discount': active_discount,
            'credits': credits,
            'credit_history': credit_history,
            'credit_popup': credit_popup,
            'credit_popup_credit': credits[0] if credit_popup and credits else None,
        }
        from apps.catalog.views import home_context
        context.update(home_context())
        return render(request, self.template_name, context)


class ProfileView(View):
    """پروفایل، نصب اپلیکیشن و تنظیم اعلان‌ها."""
    template_name = 'accounts/profile.html'

    def get(self, request):
        if not request.user.is_authenticated:
            return redirect('login')
        return render(request, self.template_name, {
            'devices': request.user.push_subscriptions.count(),
        })

    def post(self, request):
        if not request.user.is_authenticated:
            return redirect('login')
        user = request.user
        user.first_name = request.POST.get('first_name', '').strip()[:50]
        user.last_name = request.POST.get('last_name', '').strip()[:50]
        user.save(update_fields=['first_name', 'last_name'])
        messages.success(request, 'اطلاعات شما ذخیره شد.')
        return redirect('profile')

