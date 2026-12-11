from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts import sms
from apps.customer_club.models import Discount, Purchase
from apps.customer_club.services import grant_discount
from apps.notifications.models import Notification

User = get_user_model()


@override_settings(SMS_ASYNC=False, KAVENEGAR_API_KEY='k', KAVENEGAR_DISCOUNT_TEMPLATE='club-discount')
class DiscountSmsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('09120000001')

    def test_grant_discount_sends_sms_and_notification(self):
        with mock.patch.object(sms, 'send_discount_notice') as send, \
                self.captureOnCommitCallbacks(execute=True):
            discount, reason = grant_discount(self.user.pk, 15, 7)
        self.assertIsNotNone(discount)
        send.assert_called_once()
        phone, pct, expires = send.call_args[0]
        self.assertEqual((phone, pct), ('09120000001', 15))
        self.assertRegex(expires, r'^\d{4}/\d{2}/\d{2}$')
        self.assertEqual(Notification.objects.filter(user=self.user, notification_type='discount').count(), 1)

    def test_active_discount_blocks_second_grant_and_sms(self):
        grant_discount(self.user.pk, 10, 7)
        with mock.patch.object(sms, 'send_discount_notice') as send, \
                self.captureOnCommitCallbacks(execute=True):
            discount, reason = grant_discount(self.user.pk, 10, 7)
        self.assertEqual(reason, 'already_active')
        send.assert_not_called()

    def test_sms_failure_keeps_discount(self):
        with mock.patch.object(sms, 'send_discount_notice', side_effect=sms.SMSError('down')), \
                self.captureOnCommitCallbacks(execute=True):
            discount, _ = grant_discount(self.user.pk, 10, 7)
        self.assertTrue(Discount.objects.filter(pk=discount.pk).exists())

    def test_lookup_payload_uses_template_tokens(self):
        with mock.patch('apps.accounts.sms._call') as call:
            sms.send_discount_notice('09120000001', 15, '1405/09/20')
        url, data, key = call.call_args[0]
        self.assertIn('verify/lookup.json', url)
        self.assertEqual(data, {'receptor': '09120000001', 'template': 'club-discount',
                                'token': '15', 'token2': '1405/09/20'})

    def test_ranking_page_grants_and_sends(self):
        staff = User.objects.create_user('09120000009', is_staff=True)
        Purchase.objects.create(user=self.user, amount=2_000_000, original_amount=2_000_000)
        self.client.force_login(staff)
        with mock.patch.object(sms, 'send_discount_notice') as send, \
                self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('customer_ranking:ranking'), {
                'action': 'apply', 'user_ids': [self.user.pk], 'percentage': '10', 'days': '7',
            }, follow=True)
        send.assert_called_once()
