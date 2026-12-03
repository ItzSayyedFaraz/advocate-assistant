from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:public_id>/folders/", views.CaseFoldersView.as_view(), name="case-folders"),
    path("folders/<uuid:public_id>/", views.FolderDetailView.as_view(), name="folder-detail"),
    path("cases/<uuid:public_id>/documents/", views.CaseDocumentsView.as_view(), name="case-documents"),
    path("documents/<uuid:public_id>/", views.DocumentDetailView.as_view(), name="document-detail"),
    path(
        "documents/<uuid:public_id>/versions/",
        views.DocumentVersionUploadView.as_view(),
        name="document-versions",
    ),
    path("documents/<uuid:public_id>/archive/", views.DocumentArchiveView.as_view(), name="document-archive"),
    path("document-versions/<uuid:public_id>/link/", views.VersionLinkView.as_view(), name="version-link"),
    path("document-versions/<uuid:public_id>/text/", views.VersionTextView.as_view(), name="version-text"),
    path("files/<str:token>/", views.SignedFileView.as_view(), name="signed-file"),
    path("downloads/", views.DownloadsView.as_view(), name="downloads"),
    path("downloads/<uuid:public_id>/", views.DownloadDetailView.as_view(), name="download-detail"),
    path("downloads/<uuid:public_id>/link/", views.DownloadLinkView.as_view(), name="download-link"),
]
