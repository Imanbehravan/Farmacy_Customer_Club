from django.urls import path
from . import views

app_name = 'purchase_credit'

urlpatterns = [
    path(
        '',
        views.PurchaseCreditIssueView.as_view(),
        name='issue'
    ),
]