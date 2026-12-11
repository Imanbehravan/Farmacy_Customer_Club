from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts import sms
from apps.customer_club.models import Purchase
from apps.notifications.models import Notification

from .models import (
    CustomerCredit,
    LoyaltyCustomer,
    PurchaseCreditCampaign,
    PurchaseCreditTier,
)
from .services import (
    issue_credit_for_purchase,
    issue_purchase_credit,
)

User = get_user_model()


def make_campaign(**kwargs):
    now = timezone.now()
    campaign = PurchaseCreditCampaign.objects.create(
        name=kwargs.get('name', 'کمپین'),
        start_at=now - timedelta(days=1),
        end_at=now + timedelta(days=30),
        validity_days=kwargs.get('validity_days', 30),
        is_active=kwargs.get('is_active', True),
    )
    PurchaseCreditTier.objects.create(
        campaign=campaign, min_amount=1_000_000, max_amount=4_999_999, percentage=10)
    PurchaseCreditTier.objects.create(
        campaign=campaign, min_amount=5_000_000, max_amount=None, percentage=15)
    return campaign


@override_settings(SMS_ASYNC=False)
class InPersonCreditTests(TestCase):
    def setUp(self):
        self.campaign = make_campaign()

    def test_issue_creates_credit_and_sends_sms(self):
        with mock.patch.object(sms, 'send_credit_notice') as send, \
                self.captureOnCommitCallbacks(execute=True):
            credit = issue_purchase_credit('09121234567', 'F-1', 2_000_000)
        self.assertEqual(credit.percentage, 10)
        send.assert_called_once()
        self.assertEqual(send.call_args[0][0], '09121234567')
        credit.refresh_from_db()
        self.assertIsNotNone(credit.sms_sent_at)
        # مشتری حضوری حساب ندارد: اعلان داخلی ساخته نمی‌شود
        self.assertEqual(Notification.objects.count(), 0)

    def test_sms_failure_does_not_break_issue(self):
        with mock.patch.object(sms, 'send_credit_notice', side_effect=sms.SMSError('x')), \
                self.captureOnCommitCallbacks(execute=True):
            credit = issue_purchase_credit('09121234567', 'F-2', 6_000_000)
        credit.refresh_from_db()
        self.assertEqual(credit.percentage, 15)
        self.assertIsNone(credit.sms_sent_at)

    def test_duplicates_and_no_tier(self):
        issue_purchase_credit('09121234567', 'F-3', 2_000_000)
        with self.assertRaises(ValidationError):
            issue_purchase_credit('09121234567', 'F-4', 2_000_000)
        with self.assertRaises(ValidationError):
            issue_purchase_credit('09127654321', 'F-3', 2_000_000)
        with self.assertRaises(ValidationError):
            issue_purchase_credit('09127654322', 'F-5', 100)
        # مشتری‌ای که کمپین نداشته ساخته نشود
        self.assertFalse(LoyaltyCustomer.objects.filter(phone_number='09127654322').exists())

    def test_overlapping_campaigns_pick_best(self):
        c2 = make_campaign(name='دوم')
        c2.tiers.filter(min_amount=1_000_000).update(percentage=20)
        credit = issue_purchase_credit('09121234567', 'F-6', 2_000_000)
        self.assertEqual(credit.percentage, 20)


@override_settings(SMS_ASYNC=False)
class PurchaseCreditFlowTests(TestCase):
    def setUp(self):
        make_campaign()
        self.user = User.objects.create_user('09120000001')

    def _purchase(self, amount, **kw):
        return Purchase.objects.create(user=self.user, amount=amount, original_amount=amount, **kw)

    def test_registered_user_gets_credit_notification_and_sms(self):
        with mock.patch.object(sms, 'send_credit_notice') as send, \
                self.captureOnCommitCallbacks(execute=True):
            credit = issue_credit_for_purchase(self._purchase(1_500_000))
        self.assertEqual(credit.percentage, 10)
        n = Notification.objects.get(user=self.user)
        self.assertEqual(n.notification_type, 'credit')
        self.assertIn(credit.code, n.message)
        send.assert_called_once()

    def test_old_one_million_rule_is_gone(self):
        # قبلاً با ۱ میلیون خرید، Discount ساخته می‌شد؛ حالا فقط اعتبار خرید.
        from apps.customer_club.models import Discount
        self._purchase(1_200_000)
        self.assertEqual(Discount.objects.count(), 0)

    def test_in_person_purchase_without_user_does_not_crash(self):
        lc = LoyaltyCustomer.objects.create(phone_number='09120000002')
        p = Purchase.objects.create(purchase_credit_customer=lc, amount=2_000_000, original_amount=2_000_000)
        self.assertIsNotNone(p.pk)
        self.assertIsNotNone(issue_credit_for_purchase(p))

    def test_one_valid_credit_at_a_time_and_idempotent(self):
        p1 = self._purchase(2_000_000)
        self.assertIsNotNone(issue_credit_for_purchase(p1))
        self.assertIsNone(issue_credit_for_purchase(p1))
        self.assertIsNone(issue_credit_for_purchase(self._purchase(2_000_000)))
        self.assertEqual(CustomerCredit.objects.count(), 1)

    def test_below_range_gets_nothing(self):
        self.assertIsNone(issue_credit_for_purchase(self._purchase(10_000)))

    def test_credit_stays_valid_after_campaign_deactivated(self):
        credit = issue_credit_for_purchase(self._purchase(2_000_000))
        PurchaseCreditCampaign.objects.update(is_active=False)
        staff = User.objects.create_user('09120000009', is_staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse('user_discount_info'), {'phone': self.user.phone_number})
        self.assertEqual([c['code'] for c in r.json()['purchase_credits']], [credit.code])
        self.assertNotIn('threshold', r.json())

    def test_dashboard_and_notifications_render(self):
        issue_credit_for_purchase(self._purchase(2_000_000))
        self.client.force_login(self.user)
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="creditPop"')
        self.assertContains(r, 'اعتبار خرید شما')
        self.assertEqual(self.client.get(reverse('notifications_page')).status_code, 200)

    def test_cashier_purchase_endpoint_issues_next_credit(self):
        staff = User.objects.create_user('09120000009', is_staff=True)
        self.client.force_login(staff)
        with mock.patch.object(sms, 'send_credit_notice'):
            r = self.client.post(reverse('admin_purchases'), {
                'phone_number': self.user.phone_number,
                'item_name[]': ['کرم'], 'item_quantity[]': ['1'], 'item_price[]': ['2000000'],
            }, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Purchase.objects.count(), 1)
        self.assertEqual(CustomerCredit.objects.filter(customer__user=self.user).count(), 1)


@override_settings(SMS_ASYNC=False)
class CashierNewCustomerTests(TestCase):
    def setUp(self):
        make_campaign()
        self.staff = User.objects.create_user('09120000009', is_staff=True)
        self.client.force_login(self.staff)

    def _post(self, **extra):
        data = {'phone_number': '09125550000'}
        data.update(extra)
        with mock.patch.object(sms, 'send_credit_notice') as send, \
                self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('admin_purchases'), data, follow=True)
        return send

    def test_unknown_phone_is_registered_with_first_invoice(self):
        send = self._post(
            new_first_name='سارا', new_last_name='احمدی',
            medicine_item_name=['', ''],  # نام کلیدهای اشتباه نادیده گرفته می‌شود
            **{'medicine_item_name[]': ['استامینوفن'], 'medicine_item_quantity[]': ['2'],
               'medicine_item_price[]': ['400000'],
               'item_name[]': ['کرم'], 'item_quantity[]': ['1'], 'item_price[]': ['1500000']},
        )
        customer = LoyaltyCustomer.objects.get(phone_number='09125550000')
        self.assertEqual((customer.first_name, customer.last_name), ('سارا', 'احمدی'))
        purchase = Purchase.objects.get()
        self.assertEqual(purchase.medicine_amount, 800_000)
        self.assertEqual(purchase.cosmetic_amount, 1_500_000)
        self.assertEqual(purchase.amount, 2_300_000)
        self.assertEqual(purchase.purchase_credit_customer, customer)
        self.assertEqual(purchase.items.filter(category='medicine').count(), 1)
        self.assertEqual(CustomerCredit.objects.filter(customer=customer).count(), 1)
        send.assert_called_once()

    def test_medicine_only_invoice_is_allowed(self):
        self._post(**{'medicine_item_name[]': ['سرم'], 'medicine_item_quantity[]': ['1'],
                      'medicine_item_price[]': ['1200000']})
        self.assertEqual(Purchase.objects.get().medicine_amount, 1_200_000)

    def test_bad_phone_and_empty_invoice_create_nothing(self):
        self.client.post(reverse('admin_purchases'), {'phone_number': '0912'}, follow=True)
        self._post()
        self.assertEqual(LoyaltyCustomer.objects.count(), 0)
        self.assertEqual(Purchase.objects.count(), 0)

    def test_inactive_customer_blocked(self):
        LoyaltyCustomer.objects.create(phone_number='09125550000', is_active=False)
        self._post(**{'item_name[]': ['کرم'], 'item_quantity[]': ['1'], 'item_price[]': ['100000']})
        self.assertEqual(Purchase.objects.count(), 0)


class LinkOnLoginTests(TestCase):
    def test_existing_credit_announced_when_customer_registers(self):
        make_campaign()
        with override_settings(SMS_ASYNC=False), mock.patch.object(sms, 'send_credit_notice'):
            issue_purchase_credit('09123334444', 'F-9', 2_000_000, first_name='علی')
        from apps.accounts.models import OTPCode
        OTPCode.objects.create(phone_number='09123334444', code='123456')
        s = self.client.session
        s['otp_phone'] = '09123334444'
        s.save()
        self.client.post(reverse('verify_otp'), {'code': '123456'})
        user = User.objects.get(phone_number='09123334444')
        self.assertEqual(user.first_name, 'علی')
        self.assertEqual(Notification.objects.filter(user=user, notification_type='credit').count(), 1)


class LandingTests(TestCase):
    def test_landing_renders(self):
        r = self.client.get('/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'lp-hero')
