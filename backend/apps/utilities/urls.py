from django.urls import path

from . import views

urlpatterns = [
    path("tools/capabilities/", views.CapabilitiesView.as_view(), name="tool-capabilities"),
    path("tools/jobs/", views.JobsView.as_view(), name="tool-jobs"),
    path("tools/jobs/<uuid:public_id>/", views.JobDetailView.as_view(), name="tool-job-detail"),
    path("tools/jobs/<uuid:public_id>/link/", views.JobLinkView.as_view(), name="tool-job-link"),
    path("tools/jobs/<uuid:public_id>/save/", views.JobSaveView.as_view(), name="tool-job-save"),
]
