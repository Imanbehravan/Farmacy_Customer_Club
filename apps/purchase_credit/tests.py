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
        campaign=campaign, min_amount=1_000_000, max_amount=5_000_000, percentage=10)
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
        # مشتری تکراری با فاکتور تازه مشکلی ندارد (دیگر «فقط بار اول» نیست)
        self.assertIsNotNone(issue_purchase_credit('09121234567', 'F-4', 2_000_000))
        # فقط شماره فاکتور تکراری رد می‌شود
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


class TierAndCampaignAdminTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('09120000009', is_staff=True)
        self.client.force_login(self.staff)

    def test_tier_boundaries_do_not_overlap(self):
        now = timezone.now()
        c = PurchaseCreditCampaign.objects.create(
            name='x', start_at=now - timedelta(days=1), end_at=now + timedelta(days=9), validity_days=10)
        for lo, hi, pct in ((1_000_000, 2_000_000, 5), (2_000_000, 3_000_000, 10), (4_000_000, 5_000_000, 20)):
            PurchaseCreditTier.objects.create(campaign=c, min_amount=lo, max_amount=hi, percentage=pct)
        from .services import pick_tier
        self.assertEqual(pick_tier(999_999).percentage if pick_tier(999_999) else None, None)
        self.assertEqual(pick_tier(1_000_000).percentage, 5)
        self.assertEqual(pick_tier(1_999_999).percentage, 5)
        self.assertEqual(pick_tier(2_000_000).percentage, 10)
        self.assertIsNone(pick_tier(3_000_000))      # بین دو بازه: اعتبار ندارد
        self.assertEqual(pick_tier(4_500_000).percentage, 20)
        self.assertIsNone(pick_tier(5_000_000))

    def _payload(self, **kw):
        data = {
            'action': 'save_campaign', 'name': 'پاییز', 'description': '',
            'start_at': '2026-12-01T00:00', 'end_at': '2027-02-01T00:00',
            'validity_days': '14', 'is_active': 'on',
            'tiers-TOTAL_FORMS': '3', 'tiers-INITIAL_FORMS': '0',
            'tiers-MIN_NUM_FORMS': '1', 'tiers-MAX_NUM_FORMS': '1000',
            'tiers-0-min_amount': '1000000', 'tiers-0-max_amount': '2000000', 'tiers-0-percentage': '5',
            'tiers-1-min_amount': '2000000', 'tiers-1-max_amount': '3000000', 'tiers-1-percentage': '10',
            'tiers-2-min_amount': '4000000', 'tiers-2-max_amount': '5000000', 'tiers-2-percentage': '20',
        }
        data.update(kw)
        return data

    def test_admin_creates_then_edits_campaign(self):
        r = self.client.post(reverse('purchase_credit:issue'), self._payload(), follow=True)
        campaign = PurchaseCreditCampaign.objects.get()
        self.assertEqual(campaign.tiers.count(), 3)
        self.assertEqual(campaign.validity_days, 14)
        # ویرایش: تغییر مدت اعتبار و درصد اولین بازه
        tiers = list(campaign.tiers.order_by('min_amount'))
        edit = {
            'action': 'save_campaign', 'campaign_id': campaign.pk, 'name': 'پاییز ۲', 'description': '',
            'start_at': '2026-12-01T00:00', 'end_at': '2027-03-01T00:00', 'validity_days': '45',
            'allow_multiple_active_credits': 'on', 'is_active': 'on',
            'tiers-TOTAL_FORMS': '4', 'tiers-INITIAL_FORMS': '3',
            'tiers-MIN_NUM_FORMS': '1', 'tiers-MAX_NUM_FORMS': '1000',
        }
        for i, t in enumerate(tiers):
            edit.update({f'tiers-{i}-id': t.pk, f'tiers-{i}-campaign': campaign.pk,
                         f'tiers-{i}-min_amount': t.min_amount, f'tiers-{i}-max_amount': t.max_amount,
                         f'tiers-{i}-percentage': 7 if i == 0 else t.percentage})
        edit.update({'tiers-3-min_amount': '5000000', 'tiers-3-max_amount': '', 'tiers-3-percentage': '25'})
        self.client.post(reverse('purchase_credit:issue') + f'?edit={campaign.pk}', edit, follow=True)
        campaign.refresh_from_db()
        self.assertEqual((campaign.name, campaign.validity_days, campaign.allow_multiple_active_credits), ('پاییز ۲', 45, True))
        self.assertEqual(PurchaseCreditCampaign.objects.count(), 1)
        self.assertEqual(sorted(campaign.tiers.values_list('percentage', flat=True)), [7, 10, 20, 25])
        self.assertEqual(self.client.get(reverse('purchase_credit:issue') + f'?edit={campaign.pk}').status_code, 200)

    def test_overlapping_tiers_rejected(self):
        bad = self._payload(**{'tiers-1-min_amount': '1500000'})
        self.client.post(reverse('purchase_credit:issue'), bad, follow=True)
        self.assertEqual(PurchaseCreditCampaign.objects.count(), 0)


@override_settings(SMS_ASYNC=False)
class NextPurchaseFlowTests(TestCase):
    """اعتبار صادرشده برای خرید بعدی قابل استفاده است و مشتری را باخبر می‌کند."""

    def setUp(self):
        make_campaign()
        self.user = User.objects.create_user('09120000001')
        self.staff = User.objects.create_user('09120000009', is_staff=True)
        self.client.force_login(self.staff)

    def _buy(self, price, credit_id=None):
        data = {'phone_number': self.user.phone_number,
                'item_name[]': ['کرم'], 'item_quantity[]': ['1'], 'item_price[]': [str(price)]}
        if credit_id:
            data.update({'discount_source': 'purchase_credit', 'purchase_credit_id': credit_id})
        with mock.patch.object(sms, 'send_credit_notice') as send, \
                self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('admin_purchases'), data, follow=True)
        return send

    def test_credit_from_first_invoice_applies_to_next(self):
        send = self._buy(2_000_000)
        send.assert_called_once()
        credit = CustomerCredit.objects.get()
        self.assertEqual(credit.percentage, 10)
        self.assertTrue(Notification.objects.filter(user=self.user, notification_type='credit').exists())

        send = self._buy(1_200_000, credit_id=credit.pk)
        credit.refresh_from_db()
        self.assertTrue(credit.is_used)
        last = Purchase.objects.order_by('-id').first()
        self.assertEqual(last.discount_percentage, 10)
        self.assertEqual(last.amount, 1_080_000)
        # مبلغ پرداخت‌شده‌ی فاکتور دوم هم در بازه است: اعتبار تازه برای خرید بعدی
        self.assertEqual(CustomerCredit.objects.filter(is_used=False).count(), 1)

    def test_no_new_credit_while_one_is_open_unless_allowed(self):
        self._buy(2_000_000)
        self._buy(2_000_000)
        self.assertEqual(CustomerCredit.objects.count(), 1)
        PurchaseCreditCampaign.objects.update(allow_multiple_active_credits=True)
        self._buy(2_000_000)
        self.assertEqual(CustomerCredit.objects.count(), 2)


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
