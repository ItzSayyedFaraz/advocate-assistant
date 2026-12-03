from django.urls import path

from . import views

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
]
