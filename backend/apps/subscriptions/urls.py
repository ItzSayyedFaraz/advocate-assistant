from django.urls import path

from . import views as v

urlpatterns = [
    path("subscription/", v.OverviewView.as_view(), name="subscription-overview"),
    path("subscription/billing/", v.BillingView.as_view(), name="subscription-billing"),
    path("subscription/checkout/", v.CheckoutView.as_view(), name="subscription-checkout"),
    path("subscription/invoices/", v.InvoicesView.as_view(), name="subscription-invoices"),
    path(
        "subscription/invoices/<uuid:public_id>/pdf/",
        v.InvoicePdfView.as_view(),
        name="subscription-invoice-pdf",
    ),
    path(
        "subscription/items/<uuid:public_id>/", v.SubscriptionDetailView.as_view(), name="subscription-detail"
    ),
    path("subscription/items/<uuid:public_id>/cancel/", v.CancelView.as_view(), name="subscription-cancel"),
    path(
        "subscription/items/<uuid:public_id>/simulate/",
        v.SimulatedPayView.as_view(),
        name="subscription-simulate",
    ),
    path("payments/webhook/razorpay/", v.RazorpayWebhookView.as_view(), name="razorpay-webhook"),
]
