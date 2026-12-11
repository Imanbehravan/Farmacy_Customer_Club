from django import forms

from .models import Banner, Category, Product


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        return [super(MultipleImageField, self).clean(f, initial) for f in files]


def _style(form):
    for f in form.fields.values():
        w = f.widget
        if isinstance(w, forms.CheckboxInput):
            continue
        if isinstance(w, forms.Select):
            w.attrs['class'] = 'form-select'
        elif isinstance(w, forms.Textarea):
            w.attrs['class'] = 'form-textarea'
            w.attrs['rows'] = 3
        elif isinstance(w, forms.FileInput):
            w.attrs['class'] = 'form-input'
            w.attrs['accept'] = 'image/*'
        else:
            w.attrs['class'] = 'form-input'


class ProductForm(forms.ModelForm):
    extra_images = MultipleImageField(label='عکس‌های بیشتر (گالری)', required=False)

    class Meta:
        model = Product
        fields = ['name', 'name_fa', 'category', 'tag', 'description', 'image', 'hero_image',
                  'extra_images', 'order', 'is_active']
        widgets = {'image': forms.FileInput, 'hero_image': forms.FileInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = Category.objects.all()
        self.fields['name'].widget.attrs['placeholder'] = 'مثلاً Optimum Nutrition Gold Standard 100% Whey'
        self.fields['name_fa'].widget.attrs['placeholder'] = 'مثلاً پروتئین وی'
        _style(self)
        self.fields['extra_images'].widget.attrs['multiple'] = True


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'slug', 'icon', 'order', 'is_active', 'banner_title', 'banner_subtitle',
                  'banner_note', 'detail_tagline']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['slug'].widget.attrs['dir'] = 'ltr'
        self.fields['icon'].widget.attrs['dir'] = 'ltr'
        _style(self)


class BannerForm(forms.ModelForm):
    class Meta:
        model = Banner
        fields = ['position', 'title', 'subtitle', 'button_text', 'link', 'image', 'order', 'is_active']
        widgets = {'image': forms.FileInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['link'].widget.attrs['dir'] = 'ltr'
        _style(self)
