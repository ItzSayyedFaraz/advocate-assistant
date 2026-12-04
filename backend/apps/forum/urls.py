from django.urls import path

from . import views as v

urlpatterns = [
    path("forum/me/", v.ForumMeView.as_view(), name="forum-me"),
    path("forum/settings/", v.ForumSettingsView.as_view(), name="forum-settings"),
    path("forum/members/", v.MembersView.as_view(), name="forum-members"),
    path("forum/headlines/", v.HeadlinesView.as_view(), name="forum-headlines"),
    path("forum/headlines/<uuid:public_id>/", v.HeadlineDetailView.as_view(), name="forum-headline"),
    path("forum/feeds/", v.FeedsView.as_view(), name="forum-feeds"),
    path("forum/feeds/<uuid:public_id>/", v.FeedDetailView.as_view(), name="forum-feed"),
    path("forum/feeds/<uuid:public_id>/refresh/", v.FeedRefreshView.as_view(), name="forum-feed-refresh"),
    path("forum/discussions/", v.DiscussionsView.as_view(), name="forum-discussions"),
    path("forum/discussions/<uuid:public_id>/", v.DiscussionDetailView.as_view(), name="forum-discussion"),
    path(
        "forum/discussions/<uuid:public_id>/history/",
        v.DiscussionHistoryView.as_view(),
        name="forum-discussion-history",
    ),
    path(
        "forum/discussions/<uuid:public_id>/attachments/",
        v.AttachmentsView.as_view(),
        name="forum-attachments",
    ),
    path("forum/discussions/<uuid:public_id>/comments/", v.CommentsView.as_view(), name="forum-comments"),
    path("forum/discussions/<uuid:public_id>/stance/", v.StanceView.as_view(), name="forum-stance"),
    path("forum/discussions/<uuid:public_id>/poll/vote/", v.PollVoteView.as_view(), name="forum-poll-vote"),
    path("forum/discussions/<uuid:public_id>/pin/", v.PinView.as_view(), name="forum-pin"),
    path("forum/discussions/<uuid:public_id>/bookmark/", v.BookmarkView.as_view(), name="forum-bookmark"),
    path(
        "forum/attachments/<uuid:public_id>/link/",
        v.AttachmentLinkView.as_view(),
        name="forum-attachment-link",
    ),
    path("forum/comments/<uuid:public_id>/", v.CommentDetailView.as_view(), name="forum-comment"),
    path(
        "forum/comments/<uuid:public_id>/history/",
        v.CommentHistoryView.as_view(),
        name="forum-comment-history",
    ),
    path("forum/follows/", v.FollowsView.as_view(), name="forum-follows"),
    path("forum/reports/", v.ReportsView.as_view(), name="forum-reports"),
    path("forum/appeals/", v.AppealsView.as_view(), name="forum-appeals"),
    path("forum/moderation/queue/", v.ModerationQueueView.as_view(), name="forum-moderation-queue"),
    path("forum/moderation/actions/", v.ModerationActionsView.as_view(), name="forum-moderation-actions"),
    path(
        "forum/moderation/appeals/<uuid:public_id>/decide/",
        v.AppealDecideView.as_view(),
        name="forum-appeal-decide",
    ),
]
