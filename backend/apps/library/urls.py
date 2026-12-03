from django.urls import path

from . import admin_views, views

urlpatterns = [
    path("library/search/", views.SearchView.as_view(), name="library-search"),
    path("library/about/", views.AboutDataView.as_view(), name="library-about"),
    path("library/judgments/<uuid:public_id>/", views.JudgmentDetailView.as_view(), name="library-judgment"),
    path("library/acts/", views.ActListView.as_view(), name="library-acts"),
    path("library/acts/<slug:code>/", views.ActDetailView.as_view(), name="library-act"),
    path(
        "library/acts/<slug:code>/sections/<str:number>/",
        views.SectionDetailView.as_view(),
        name="library-section",
    ),
    path("library/folders/", views.FolderListView.as_view(), name="library-folders"),
    path("library/folders/<uuid:public_id>/", views.FolderDetailView.as_view(), name="library-folder"),
    path("library/bookmarks/", views.BookmarkListView.as_view(), name="library-bookmarks"),
    path("library/bookmarks/<uuid:public_id>/", views.BookmarkDetailView.as_view(), name="library-bookmark"),
    path("library/follows/", views.FollowListView.as_view(), name="library-follows"),
    path("library/follows/<uuid:public_id>/", views.FollowDetailView.as_view(), name="library-follow"),
    path("library/ingest-runs/", views.IngestRunListView.as_view(), name="library-ingest-runs"),
    path("library/documents/<uuid:public_id>/", views.DocumentDetailView.as_view(), name="library-document"),
    path(
        "library/documents/<uuid:public_id>/file/",
        views.DocumentFileView.as_view(),
        name="library-document-file",
    ),
    path("library/admin/feeds/", admin_views.FeedListView.as_view(), name="library-admin-feeds"),
    path(
        "library/admin/feeds/<uuid:public_id>/",
        admin_views.FeedDetailView.as_view(),
        name="library-admin-feed",
    ),
    path(
        "library/admin/feeds/<uuid:public_id>/sync/",
        admin_views.FeedSyncView.as_view(),
        name="library-admin-sync",
    ),
    path("library/admin/courts/", admin_views.CourtsView.as_view(), name="library-admin-courts"),
    path("library/admin/benches/", admin_views.BenchesView.as_view(), name="library-admin-benches"),
    path("library/admin/settings/", admin_views.SyncSettingsView.as_view(), name="library-admin-settings"),
    path("library/admin/uploads/", admin_views.UploadView.as_view(), name="library-admin-uploads"),
    path("library/admin/runs/", admin_views.RunsView.as_view(), name="library-admin-runs"),
]
