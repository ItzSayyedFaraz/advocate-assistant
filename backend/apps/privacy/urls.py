from django.urls import path

from . import views

urlpatterns = [
    path("privacy/exports/", views.ExportsView.as_view(), name="privacy-exports"),
    path(
        "privacy/exports/<uuid:public_id>/download/",
        views.ExportDownloadView.as_view(),
        name="privacy-export-download",
    ),
    path("privacy/deletion/", views.DeletionView.as_view(), name="privacy-deletion"),
    path("privacy/deletion/cancel/", views.DeletionCancelView.as_view(), name="privacy-deletion-cancel"),
]
