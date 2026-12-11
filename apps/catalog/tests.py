import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Banner, Category, Product

User = get_user_model()


def png(name='x.png', color=(80, 120, 50)):
    buf = io.BytesIO()
    Image.new('RGB', (40, 40), color).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class CatalogTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('09120000011')
        self.staff = User.objects.create_user('09120000012', is_staff=True)

    def test_seed_data_from_design(self):
        self.assertEqual(Category.objects.count(), 4)
        self.assertEqual(Product.objects.filter(category__slug='sports').count(), 3)
        cerave = Product.objects.get(name__startswith='CeraVe')
        self.assertEqual(len(cerave.gallery()), 3)
        self.assertEqual(Banner.objects.count(), 2)

    def test_customer_pages(self):
        self.assertEqual(self.client.get(reverse('catalog_categories')).status_code, 302)  # login required
        self.client.force_login(self.user)
        home = self.client.get(reverse('dashboard'))
        self.assertContains(home, 'مکمل ورزشی')
        self.assertContains(home, 'ارسال در شهر بیرجند رایگان')
        r = self.client.get('/categories/sports/')
        self.assertContains(r, 'Gold Standard 100% Whey')
        self.assertContains(r, 'data-tag="کراتین"')
        p = Product.objects.get(name__startswith='CeraVe')
        self.assertContains(self.client.get(p.get_absolute_url()), 'pdBig')
        self.assertContains(self.client.get(reverse('catalog_search'), {'q': 'کراتین'}), 'Creatine')
        self.assertEqual(self.client.get('/categories/nope/').status_code, 404)
        self.assertContains(self.client.get(reverse('user_chat') + f'?ask={p.pk}'), 'CeraVe Foaming')

    def test_hidden_product_not_shown(self):
        self.client.force_login(self.user)
        p = Product.objects.get(name__icontains='BCAA')
        p.is_active = False
        p.save()
        self.assertNotContains(self.client.get('/categories/sports/'), 'BCAA 1000')
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 404)

    def test_admin_crud(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('admin_products')).status_code, 302)   # not staff
        self.client.force_login(self.staff)
        cat = Category.objects.get(slug='skin-care')
        r = self.client.post(reverse('admin_product_new'), {
            'name': 'Test Cream', 'name_fa': 'کرم تست', 'category': cat.pk, 'tag': '', 'description': 'd',
            'order': 5, 'is_active': 'on', 'image': png('a.png'), 'extra_images': [png('b.png'), png('c.png')]})
        self.assertEqual(r.status_code, 302, getattr(r, 'context', None) and r.context['form'].errors)
        p = Product.objects.get(name='Test Cream')
        self.assertEqual(p.images.count(), 2)
        self.assertEqual(self.client.get(reverse('admin_products')).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin_product_edit', args=[p.pk])).status_code, 200)
        self.client.post(reverse('admin_product_toggle', args=[p.pk]))
        p.refresh_from_db()
        self.assertFalse(p.is_active)
        # عکس نامعتبر رد می‌شود
        bad = SimpleUploadedFile('x.png', b'not-an-image', content_type='image/png')
        r = self.client.post(reverse('admin_product_new'), {
            'name': 'Bad', 'category': cat.pk, 'order': 1, 'image': bad})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Product.objects.filter(name='Bad').exists())
        self.client.post(reverse('admin_product_delete', args=[p.pk]))
        self.assertFalse(Product.objects.filter(pk=p.pk).exists())

    def test_category_with_products_cannot_be_deleted(self):
        self.client.force_login(self.staff)
        cat = Category.objects.get(slug='sports')
        self.client.post(reverse('admin_category_delete', args=[cat.pk]))
        self.assertTrue(Category.objects.filter(pk=cat.pk).exists())

    def test_admin_other_pages(self):
        self.client.force_login(self.staff)
        for name in ('admin_categories', 'admin_category_new', 'admin_banners', 'admin_banner_new', 'admin_product_new'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
