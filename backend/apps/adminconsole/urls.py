from django.urls import path

from . import support as s
from . import views as v

urlpatterns = [
    # platform admins
    path("admin/overview/", v.OverviewView.as_view(), name="admin-overview"),
    path("admin/verifications/", v.VerificationListView.as_view(), name="admin-verifications"),
    path(
        "admin/verifications/<uuid:public_id>/decide/",
        v.VerificationDecideView.as_view(),
        name="admin-verification-decide",
    ),
    path("admin/users/", v.UserListView.as_view(), name="admin-users"),
    path("admin/users/<uuid:public_id>/", v.UserDetailView.as_view(), name="admin-user"),
    path("admin/users/<uuid:public_id>/active/", v.UserActiveView.as_view(), name="admin-user-active"),
    path("admin/chambers/", v.ChamberListView.as_view(), name="admin-chambers"),
    path("admin/chambers/<uuid:public_id>/", v.ChamberDetailView.as_view(), name="admin-chamber"),
    path("admin/plans/", v.PlanListView.as_view(), name="admin-plans"),
    path("admin/plans/<slug:code>/", v.PlanDetailView.as_view(), name="admin-plan"),
    path("admin/billing-settings/", v.BillingSettingsView.as_view(), name="admin-billing-settings"),
    path("admin/payment-events/", v.PaymentEventsView.as_view(), name="admin-payment-events"),
    path("admin/tickets/", v.TicketListView.as_view(), name="admin-tickets"),
    path("admin/tickets/<uuid:public_id>/", v.TicketDetailView.as_view(), name="admin-ticket"),
    path("admin/templates/", v.TemplateReviewListView.as_view(), name="admin-templates"),
    path(
        "admin/templates/<uuid:public_id>/review/",
        v.TemplateReviewView.as_view(),
        name="admin-template-review",
    ),
    path("admin/email-templates/", v.EmailTemplateListView.as_view(), name="admin-email-templates"),
    path(
        "admin/email-templates/<slug:key>/<slug:language>/",
        v.EmailTemplateDetailView.as_view(),
        name="admin-email-template",
    ),
    path("admin/jobs/", v.JobsView.as_view(), name="admin-jobs"),
    path("admin/audit/", v.AuditSearchView.as_view(), name="admin-audit"),
    path("admin/support-grants/", v.SupportGrantListView.as_view(), name="admin-support-grants"),
    path("admin/support/<uuid:public_id>/cases/", s.SupportCasesView.as_view(), name="admin-support-cases"),
    path(
        "admin/support/<uuid:public_id>/cases/<uuid:case_id>/",
        s.SupportCaseDetailView.as_view(),
        name="admin-support-case",
    ),
    path("admin/feedback/", v.FeedbackQueueView.as_view(), name="admin-feedback"),
    path(
        "admin/feedback/<uuid:public_id>/review/",
        v.FeedbackReviewView.as_view(),
        name="admin-feedback-review",
    ),
    # any signed-in user
    path("support/tickets/", s.MyTicketsView.as_view(), name="support-tickets"),
    path("support/tickets/<uuid:public_id>/", s.MyTicketDetailView.as_view(), name="support-ticket"),
    # chamber owner
    path("chamber/support-access/", s.ChamberGrantsView.as_view(), name="chamber-support-access"),
    path(
        "chamber/support-access/<uuid:public_id>/revoke/",
        s.ChamberGrantRevokeView.as_view(),
        name="chamber-support-access-revoke",
    ),
]
