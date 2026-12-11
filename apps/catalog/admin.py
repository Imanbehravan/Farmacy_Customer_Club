from django.contrib import admin
from .models import Banner, Category, Product, ProductImage


class ImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'is_active', 'order')
    list_filter = ('category', 'is_active')
    search_fields = ('name', 'name_fa')
    inlines = [ImageInline]


admin.site.register(Category)
admin.site.register(Banner)
