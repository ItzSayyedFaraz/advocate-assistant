from django.urls import path

from . import views

urlpatterns = [
    path("chambers/", views.ChamberCreateView.as_view(), name="chamber-create"),
    path("chambers/permission-catalog/", views.PermissionCatalogView.as_view(), name="permission-catalog"),
    path("chambers/current/", views.CurrentChamberView.as_view(), name="chamber-current"),
    path("chambers/current/members/", views.MemberListView.as_view(), name="chamber-members"),
    path(
        "chambers/current/members/<uuid:public_id>/", views.MemberDetailView.as_view(), name="chamber-member"
    ),
    path(
        "chambers/current/members/<uuid:public_id>/remove/",
        views.MemberRemoveView.as_view(),
        name="chamber-member-remove",
    ),
    path("chambers/current/invites/", views.InviteListCreateView.as_view(), name="chamber-invites"),
    path(
        "chambers/current/invites/<uuid:public_id>/revoke/",
        views.InviteRevokeView.as_view(),
        name="chamber-invite-revoke",
    ),
    path("chambers/current/audit/", views.ChamberAuditView.as_view(), name="chamber-audit"),
    path("invites/lookup/", views.InviteLookupView.as_view(), name="invite-lookup"),
    path("invites/accept/", views.InviteAcceptView.as_view(), name="invite-accept"),
]
