"""داده‌ی اولیه‌ی فروشگاه از روی طرح کارفرما (فقط وقتی هیچ محصولی وجود ندارد)."""
from pathlib import Path

from django.conf import settings
from django.core.files import File

SEED_DIR = Path(settings.BASE_DIR) / 'static' / 'seed'


def _img(name):
    return File(open(SEED_DIR / f'{name}.jpg', 'rb'), name=f'{name}.jpg')


def seed_catalog():
    from .models import Banner, Category, Product, ProductImage
    try:
        if Product.objects.exists() or Category.objects.exists() or not SEED_DIR.exists():
            return
    except Exception:       # جدول‌ها هنوز ساخته نشده‌اند
        return

    sports = Category.objects.create(
        name='مکمل ورزشی', slug='sports', icon='fa-dumbbell', order=1,
        banner_title='برای عملکرد بهتر، انتخاب دقیق‌تر.', banner_subtitle='انرژی امروز، توان فردا',
        banner_note='FUEL YOUR PROGRESS', detail_tagline='انرژی امروز توان فردا')
    Category.objects.create(name='مکمل‌های تقویتی', slug='vitamins', icon='fa-capsules', order=2,
                            banner_title='مراقبت از بدن، از مکمل مناسب شروع می‌شود.',
                            banner_subtitle='ویتامین و مواد معدنی', banner_note='DAILY WELLNESS',
                            detail_tagline='سلامت هر روزه')
    skin = Category.objects.create(
        name='مراقبت پوستی', slug='skin-care', icon='fa-droplet', order=3,
        banner_title='پوست سالم‌تر، زندگی بهتر', banner_subtitle='محصولات تأییدشده‌ی مراقبتی',
        banner_note='HEALTHY SKIN BRIGHTER DAYS', detail_tagline='پوست سالم‌تر زندگی بهتر')
    Category.objects.create(name='سلامت و دارو', slug='health', icon='fa-shield-heart', order=4,
                            banner_title='سلامتی، با انتخاب درست شروع می‌شود.',
                            banner_subtitle='مشاوره‌ی تخصصی با داروساز', banner_note='HEALTH FIRST',
                            detail_tagline='انتخاب آگاهانه')

    items = [
        (sports, 'Optimum Nutrition Gold Standard 100% Whey', 'پروتئین وی', 'پروتئین', 'whey', 1,
         'پروتئین وی با کیفیت بالا برای ریکاوری و حفظ توده‌ی عضلانی.'),
        (sports, 'Optimum Nutrition Creatine Monohydrate', 'کراتین مونوهیدرات', 'کراتین', 'creatine', 2,
         'کراتین مونوهیدرات برای افزایش قدرت و توان در تمرین.'),
        (sports, 'Optimum Nutrition BCAA 1000 Caps', 'آمینو اسیدهای شاخه‌دار', 'BCAA', 'bcaa', 3,
         'آمینواسیدهای شاخه‌دار برای کمک به ریکاوری عضلات.'),
    ]
    for cat, name, fa, tag, img, order, desc in items:
        Product.objects.create(category=cat, name=name, name_fa=fa, tag=tag, order=order,
                               description=desc, image=_img(img))

    cerave = Product.objects.create(
        category=skin, name='CeraVe Foaming Facial Cleanser',
        name_fa='پاکسازی ملایم، بدون آسیب به سد دفاعی پوست',
        description='مناسب پوست‌های نرمال تا چرب\nحاوی سرامیدهای ضروری، نیاسینامید و هیالورونیک اسید',
        image=_img('cerave'), hero_image=_img('cerave-hero'), order=1)
    for i, n in enumerate(['skin-2', 'skin-3']):
        ProductImage.objects.create(product=cerave, image=_img(n), order=i)

    Banner.objects.create(position='home_hero', title='قوی‌تر شدن، از انتخاب درست شروع می‌شود.',
                          subtitle='مکمل‌های ورزشی برای نسخه بهتر شما', button_text='مشاهده محصولات',
                          link='/categories/sports/', image=_img('hero-sports'))
    Banner.objects.create(position='home_promo', title='ارسال در شهر بیرجند رایگان',
                          subtitle='سلامتی، سریع‌تر به دست شما', image=_img('promo-delivery'))
