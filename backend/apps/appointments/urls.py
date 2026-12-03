from django.urls import path

from . import views

urlpatterns = [
    path("me/availability/", views.AvailabilityView.as_view(), name="my-availability"),
    path("appointments/", views.AppointmentListView.as_view(), name="appointments"),
    path("appointments/hold/", views.HoldView.as_view(), name="appointment-hold"),
    path("appointments/<uuid:public_id>/", views.AppointmentDetailView.as_view(), name="appointment-detail"),
    path(
        "appointments/<uuid:public_id>/<str:action>/",
        views.ActionView.as_view(),
        name="appointment-action",
    ),
]
