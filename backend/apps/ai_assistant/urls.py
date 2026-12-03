from django.urls import path

from . import views

urlpatterns = [
    path("ai/settings/", views.AISettingsView.as_view(), name="ai-settings"),
    path("ai/settings/test/", views.AITestView.as_view(), name="ai-settings-test"),
]
