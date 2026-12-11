from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import BannerForm, CategoryForm, ProductForm
from .models import Banner, Category, Product, ProductImage


# ═════════════════════════ صفحات مشتری ═════════════════════════
@login_required
def categories(request):
    return render(request, 'catalog/categories.html', {
        'categories': Category.objects.filter(is_active=True),
    })


@login_required
def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug, is_active=True)
    products = category.products.filter(is_active=True)
    tags = []
    for t in products.exclude(tag='').values_list('tag', flat=True):
        if t not in tags:
            tags.append(t)
    return render(request, 'catalog/category.html', {
        'category': category, 'products': products, 'tags': tags,
    })


@login_required
def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related('category'), pk=pk, is_active=True)
    return render(request, 'catalog/product.html', {
        'product': product, 'category': product.category, 'gallery': product.gallery(),
    })


@login_required
def search(request):
    q = request.GET.get('q', '').strip()
    products = Product.objects.none()
    if q:
        products = Product.objects.filter(is_active=True, category__is_active=True).filter(
            Q(name__icontains=q) | Q(name_fa__icontains=q) | Q(tag__icontains=q) | Q(description__icontains=q)
        ).select_related('category')
    return render(request, 'catalog/search.html', {'q': q, 'products': products})


def home_context():
    return {
        'home_categories': Category.objects.filter(is_active=True),
        'hero_banner': Banner.objects.filter(position='home_hero', is_active=True).first(),
        'promo_banner': Banner.objects.filter(position='home_promo', is_active=True).first(),
    }


# ═════════════════════════ پنل مدیریت ═════════════════════════
def staff_required(view):
    return user_passes_test(lambda u: u.is_authenticated and u.is_staff, login_url='/login/')(view)


@staff_required
def admin_products(request):
    qs = Product.objects.select_related('category')
    cat = request.GET.get('category')
    if cat:
        qs = qs.filter(category_id=cat)
    return render(request, 'admin_panel/catalog/products.html', {
        'products': qs, 'categories': Category.objects.all(), 'current_cat': cat or '',
    })


def _save_product(request, instance=None):
    form = ProductForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        product = form.save()
        for pid in request.POST.getlist('delete_images'):
            ProductImage.objects.filter(pk=pid, product=product).delete()
        start = product.images.count()
        for i, f in enumerate(form.cleaned_data.get('extra_images') or []):
            ProductImage.objects.create(product=product, image=f, order=start + i)
        return product, form
    return None, form


@staff_required
def admin_product_new(request):
    product, form = _save_product(request)
    if product:
        messages.success(request, f'محصول «{product.name}» اضافه شد.')
        return redirect('admin_products')
    return render(request, 'admin_panel/catalog/product_form.html', {'form': form, 'product': None})


@staff_required
def admin_product_edit(request, pk):
    instance = get_object_or_404(Product, pk=pk)
    product, form = _save_product(request, instance)
    if product:
        messages.success(request, 'تغییرات محصول ذخیره شد.')
        return redirect('admin_products')
    return render(request, 'admin_panel/catalog/product_form.html', {
        'form': form, 'product': instance, 'gallery': instance.images.all()})


@staff_required
@require_POST
def admin_product_toggle(request, pk):
    p = get_object_or_404(Product, pk=pk)
    p.is_active = not p.is_active
    p.save(update_fields=['is_active'])
    return redirect(request.META.get('HTTP_REFERER') or 'admin_products')


@staff_required
@require_POST
def admin_product_delete(request, pk):
    p = get_object_or_404(Product, pk=pk)
    name = p.name
    p.delete()
    messages.success(request, f'محصول «{name}» حذف شد.')
    return redirect('admin_products')


# ---- دسته‌بندی‌ها
@staff_required
def admin_categories(request):
    return render(request, 'admin_panel/catalog/categories.html', {'categories': Category.objects.all()})


def _simple_form(request, form_class, instance, title, redirect_name, ok_msg):
    form = form_class(request.POST or None, request.FILES or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, ok_msg)
        return redirect(redirect_name)
    return render(request, 'admin_panel/catalog/simple_form.html', {
        'form': form, 'title': title, 'back': redirect_name})


@staff_required
def admin_category_new(request):
    return _simple_form(request, CategoryForm, None, 'دسته‌بندی جدید', 'admin_categories', 'دسته‌بندی اضافه شد.')


@staff_required
def admin_category_edit(request, pk):
    return _simple_form(request, CategoryForm, get_object_or_404(Category, pk=pk), 'ویرایش دسته‌بندی',
                        'admin_categories', 'دسته‌بندی ذخیره شد.')


@staff_required
@require_POST
def admin_category_delete(request, pk):
    c = get_object_or_404(Category, pk=pk)
    if c.products.exists():
        messages.error(request, 'این دسته محصول دارد؛ ابتدا محصولاتش را حذف یا به دسته‌ی دیگری منتقل کنید.')
    else:
        c.delete()
        messages.success(request, 'دسته‌بندی حذف شد.')
    return redirect('admin_categories')


# ---- بنرها
@staff_required
def admin_banners(request):
    return render(request, 'admin_panel/catalog/banners.html', {'banners': Banner.objects.all()})


@staff_required
def admin_banner_new(request):
    return _simple_form(request, BannerForm, None, 'بنر جدید', 'admin_banners', 'بنر اضافه شد.')


@staff_required
def admin_banner_edit(request, pk):
    return _simple_form(request, BannerForm, get_object_or_404(Banner, pk=pk), 'ویرایش بنر',
                        'admin_banners', 'بنر ذخیره شد.')


@staff_required
@require_POST
def admin_banner_delete(request, pk):
    get_object_or_404(Banner, pk=pk).delete()
    messages.success(request, 'بنر حذف شد.')
    return redirect('admin_banners')
