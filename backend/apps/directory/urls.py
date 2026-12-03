from django.urls import path

from . import views

urlpatterns = [
    path("site/config/", views.SiteConfigView.as_view(), name="site-config"),
    path("directory/advocates/", views.AdvocateListView.as_view(), name="directory-advocates"),
    path(
        "directory/advocates/<uuid:public_id>/", views.AdvocateDetailView.as_view(), name="directory-advocate"
    ),
    path(
        "directory/advocates/<uuid:public_id>/slots/",
        views.AdvocateSlotsView.as_view(),
        name="directory-slots",
    ),
    path("directory/triage/", views.TriageView.as_view(), name="directory-triage"),
    path("me/problems/", views.ProblemsView.as_view(), name="my-problems"),
    path("me/problems/<uuid:public_id>/", views.ProblemDetailView.as_view(), name="my-problem"),
]
