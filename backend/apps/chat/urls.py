from django.urls import path

from . import views

urlpatterns = [
    path("chats/", views.ThreadsView.as_view(), name="chats"),
    path("chats/<uuid:public_id>/messages/", views.MessagesView.as_view(), name="chat-messages"),
    path(
        "chat-messages/<uuid:public_id>/link/",
        views.AttachmentLinkView.as_view(),
        name="chat-attachment-link",
    ),
    path("client/dashboard/", views.ClientDashboardView.as_view(), name="client-dashboard"),
]
