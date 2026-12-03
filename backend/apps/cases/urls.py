from django.urls import path

from apps.clients import views as cv
from apps.hearings import views as hv
from apps.notifications import views as nv
from apps.reminders import views as rv

from . import views

urlpatterns = [
    path("cases/", views.CaseListCreateView.as_view(), name="cases"),
    path("cases/<uuid:public_id>/", views.CaseDetailView.as_view(), name="case"),
    path("cases/<uuid:public_id>/timeline/", views.CaseTimelineView.as_view(), name="case-timeline"),
    path("cases/<uuid:public_id>/notes/", views.CaseNoteListCreateView.as_view(), name="case-notes"),
    path("cases/<uuid:public_id>/hearings/", hv.CaseHearingsView.as_view(), name="case-hearings"),
    path("notes/<uuid:public_id>/", views.CaseNoteDetailView.as_view(), name="note"),
    path("case-types/", views.CaseTypeListCreateView.as_view(), name="case-types"),
    path("case-types/<int:pk>/", views.CaseTypeDetailView.as_view(), name="case-type"),
    path("tags/", views.TagListView.as_view(), name="tags"),
    path("saved-filters/", views.SavedFilterListCreateView.as_view(), name="saved-filters"),
    path("saved-filters/<uuid:public_id>/", views.SavedFilterDeleteView.as_view(), name="saved-filter"),
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("calendar/", hv.CalendarView.as_view(), name="calendar"),
    path("hearings/<uuid:public_id>/", hv.HearingDetailView.as_view(), name="hearing"),
    path("hearings/<uuid:public_id>/versions/", hv.HearingVersionsView.as_view(), name="hearing-versions"),
    path("hearings/<uuid:public_id>/order-copy/", hv.OrderCopyView.as_view(), name="hearing-order-copy"),
    path(
        "hearings/<uuid:public_id>/client-message/",
        hv.HearingClientMessageView.as_view(),
        name="hearing-client-message",
    ),
    path("clients/", cv.ClientListCreateView.as_view(), name="clients"),
    path("clients/<uuid:public_id>/", cv.ClientDetailView.as_view(), name="client"),
    path("clients/<uuid:public_id>/ledger/", cv.ClientLedgerView.as_view(), name="client-ledger"),
    path("clients/<uuid:public_id>/payments/", cv.PaymentCreateView.as_view(), name="client-payments"),
    path("clients/<uuid:public_id>/expenses/", cv.ExpenseCreateView.as_view(), name="client-expenses"),
    path(
        "clients/<uuid:public_id>/payment-reminder/",
        cv.PaymentReminderView.as_view(),
        name="client-payment-reminder",
    ),
    path("payments/<uuid:public_id>/void/", cv.VoidEntryView.as_view(), name="payment-void"),
    path("payments/<uuid:public_id>/receipt/", cv.ReceiptPdfView.as_view(), name="payment-receipt"),
    path("expenses/<uuid:public_id>/void/", cv.ExpenseVoidView.as_view(), name="expense-void"),
    path("reminder-settings/", rv.ReminderSettingsView.as_view(), name="reminder-settings"),
    path("message-templates/", rv.MessageTemplateView.as_view(), name="message-templates"),
    path("notifications/", nv.NotificationListView.as_view(), name="notifications"),
    path("notifications/unread-count/", nv.UnreadCountView.as_view(), name="notifications-unread"),
    path("notifications/read-all/", nv.MarkAllReadView.as_view(), name="notifications-read-all"),
    path("notifications/preferences/", nv.PreferenceView.as_view(), name="notification-preferences"),
    path("notifications/<int:pk>/read/", nv.MarkReadView.as_view(), name="notification-read"),
]
