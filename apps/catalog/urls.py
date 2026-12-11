from django.urls import path
from . import views as v

urlpatterns = [
    # مشتری
    path('categories/', v.categories, name='catalog_categories'),
    path('categories/<slug:slug>/', v.category_detail, name='catalog_category'),
    path('products/<int:pk>/', v.product_detail, name='catalog_product'),
    path('search/', v.search, name='catalog_search'),
    # مدیریت
    path('admin-panel/catalog/products/', v.admin_products, name='admin_products'),
    path('admin-panel/catalog/products/new/', v.admin_product_new, name='admin_product_new'),
    path('admin-panel/catalog/products/<int:pk>/edit/', v.admin_product_edit, name='admin_product_edit'),
    path('admin-panel/catalog/products/<int:pk>/toggle/', v.admin_product_toggle, name='admin_product_toggle'),
    path('admin-panel/catalog/products/<int:pk>/delete/', v.admin_product_delete, name='admin_product_delete'),
    path('admin-panel/catalog/categories/', v.admin_categories, name='admin_categories'),
    path('admin-panel/catalog/categories/new/', v.admin_category_new, name='admin_category_new'),
    path('admin-panel/catalog/categories/<int:pk>/edit/', v.admin_category_edit, name='admin_category_edit'),
    path('admin-panel/catalog/categories/<int:pk>/delete/', v.admin_category_delete, name='admin_category_delete'),
    path('admin-panel/catalog/banners/', v.admin_banners, name='admin_banners'),
    path('admin-panel/catalog/banners/new/', v.admin_banner_new, name='admin_banner_new'),
    path('admin-panel/catalog/banners/<int:pk>/edit/', v.admin_banner_edit, name='admin_banner_edit'),
    path('admin-panel/catalog/banners/<int:pk>/delete/', v.admin_banner_delete, name='admin_banner_delete'),
]
