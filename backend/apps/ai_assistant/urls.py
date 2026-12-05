from django.urls import path

from . import feedback_views as fv
from . import research_views as rv
from . import views

urlpatterns = [
    path("ai/settings/", views.AISettingsView.as_view(), name="ai-settings"),
    path("ai/settings/test/", views.AITestView.as_view(), name="ai-settings-test"),
    path("ai/eval/", views.EvalListView.as_view(), name="ai-eval"),
    path("ai/eval/<uuid:public_id>/", views.EvalDetailView.as_view(), name="ai-eval-detail"),
    path("ai/assistant/status/", rv.AssistantStatusView.as_view(), name="ai-status"),
    path("ai/sessions/", rv.SessionListView.as_view(), name="ai-sessions"),
    path("ai/sessions/<uuid:public_id>/", rv.SessionDetailView.as_view(), name="ai-session"),
    path("ai/sessions/<uuid:public_id>/messages/", rv.FollowUpView.as_view(), name="ai-session-messages"),
    path("ai/sessions/<uuid:public_id>/save-to-case/", rv.SaveToCaseView.as_view(), name="ai-session-save"),
    path("ai/sessions/<uuid:public_id>/export/", rv.ExportView.as_view(), name="ai-session-export"),
    path(
        "ai/messages/<uuid:public_id>/feedback/", fv.MessageFeedbackView.as_view(), name="ai-message-feedback"
    ),
    path("ai/feedback/<uuid:public_id>/", fv.FeedbackDetailView.as_view(), name="ai-feedback"),
    path("ai/feedback-sharing/", fv.FeedbackSharingView.as_view(), name="ai-feedback-sharing"),
]
