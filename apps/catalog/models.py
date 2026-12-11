from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

MAX_IMAGE_MB = 5


def validate_image_size(f):
    if f.size > MAX_IMAGE_MB * 1024 * 1024:
        raise ValidationError(f'حجم عکس باید کمتر از {MAX_IMAGE_MB} مگابایت باشد.')


class Category(models.Model):
    name = models.CharField('نام دسته', max_length=80)
    slug = models.SlugField('شناسه (انگلیسی)', max_length=80, unique=True, allow_unicode=False)
    icon = models.CharField('آیکن (Font Awesome)', max_length=60, default='fa-pills',
                            help_text='مثلاً fa-dumbbell یا fa-droplet')
    order = models.PositiveSmallIntegerField('ترتیب', default=0)
    is_active = models.BooleanField('نمایش داده شود', default=True)
    # بنر بالای صفحه‌ی دسته
    banner_title = models.CharField('تیتر بنر', max_length=140, blank=True)
    banner_subtitle = models.CharField('زیرتیتر بنر', max_length=140, blank=True)
    banner_note = models.CharField('متن کوچک انگلیسی بنر', max_length=60, blank=True)
    detail_tagline = models.CharField('شعار صفحه‌ی محصول', max_length=80, blank=True,
                                      help_text='در کادر کنار عکس صفحه‌ی محصول نمایش داده می‌شود')

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'دسته‌بندی'
        verbose_name_plural = 'دسته‌بندی‌ها'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('catalog_category', args=[self.slug])


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='products', verbose_name='دسته')
    name = models.CharField('نام محصول', max_length=140)
    name_fa = models.CharField('توضیح کوتاه / نام فارسی', max_length=200, blank=True)
    description = models.TextField('توضیحات', blank=True)
    tag = models.CharField('برچسب فیلتر', max_length=40, blank=True,
                           help_text='مثلاً «پروتئین» — در صفحه‌ی دسته به‌صورت دکمه‌ی فیلتر دیده می‌شود')
    image = models.ImageField('عکس اصلی (کارت محصول)', upload_to='products/', validators=[validate_image_size])
    hero_image = models.ImageField('عکس بزرگ صفحه‌ی محصول (اختیاری)', upload_to='products/hero/', blank=True,
                                   validators=[validate_image_size])
    order = models.PositiveSmallIntegerField('ترتیب', default=0)
    is_active = models.BooleanField('نمایش داده شود', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', '-id']
        verbose_name = 'محصول'
        verbose_name_plural = 'محصولات'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('catalog_product', args=[self.pk])

    def gallery(self):
        """فهرست (عکس کوچک، عکس بزرگ) برای صفحه‌ی محصول؛ اولی پیش‌فرض نمایش داده می‌شود."""
        first_big = self.hero_image or self.image
        items = [(self.image, first_big)]
        items += [(i.image, i.image) for i in self.images.all()]
        return items


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField('عکس', upload_to='products/gallery/', validators=[validate_image_size])
    order = models.PositiveSmallIntegerField('ترتیب', default=0)

    class Meta:
        ordering = ['order', 'id']


class Banner(models.Model):
    POSITIONS = [('home_hero', 'بنر اصلی صفحه‌ی خانه'), ('home_promo', 'بنر پیام (زیر دسته‌ها)')]
    position = models.CharField('جایگاه', max_length=20, choices=POSITIONS)
    title = models.CharField('تیتر', max_length=140)
    subtitle = models.CharField('زیرتیتر', max_length=200, blank=True)
    button_text = models.CharField('متن دکمه', max_length=40, blank=True)
    link = models.CharField('لینک دکمه', max_length=200, blank=True, help_text='مثلاً /categories/sports/')
    image = models.ImageField('عکس', upload_to='banners/', validators=[validate_image_size])
    order = models.PositiveSmallIntegerField('ترتیب', default=0)
    is_active = models.BooleanField('نمایش داده شود', default=True)

    class Meta:
        ordering = ['position', 'order', 'id']
        verbose_name = 'بنر'
        verbose_name_plural = 'بنرها'

    def __str__(self):
        return f'{self.get_position_display()} — {self.title}'
