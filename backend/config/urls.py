from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.chambers.urls")),
    path("api/v1/", include("apps.cases.urls")),
    path("api/v1/", include("apps.tasks.urls")),
    path("api/v1/", include("apps.reviews.urls")),
    path("api/v1/", include("apps.documents.urls")),
    path("api/v1/", include("apps.drafting.urls")),
    path("api/v1/", include("apps.utilities.urls")),
    path("api/v1/", include("apps.directory.urls")),
    path("api/v1/", include("apps.appointments.urls")),
    path("api/v1/", include("apps.chat.urls")),
    path("api/v1/", include("apps.library.urls")),
    path("api/v1/", include("apps.ai_assistant.urls")),
    path("api/v1/", include("apps.forum.urls")),
    path("api/v1/", include("apps.subscriptions.urls")),
    path("api/v1/", include("apps.adminconsole.urls")),
    path("api/v1/", include("apps.privacy.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="api-docs"),
]
