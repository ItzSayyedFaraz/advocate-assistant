from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:public_id>/records/", views.CaseRecordsView.as_view(), name="case-records"),
    path("records/<uuid:public_id>/", views.RecordDetailView.as_view(), name="record-detail"),
    path("records/<uuid:public_id>/commits/", views.RecordCommitView.as_view(), name="record-commit"),
    path("records/<uuid:public_id>/copies/", views.StartCopyView.as_view(), name="record-copy"),
    path("commits/<uuid:public_id>/", views.CommitDetailView.as_view(), name="commit-detail"),
    path("copies/<uuid:public_id>/", views.CopyDetailView.as_view(), name="copy-detail"),
    path("copies/<uuid:public_id>/commits/", views.CopyCommitView.as_view(), name="copy-commit"),
    path("copies/<uuid:public_id>/update/", views.CopyUpdateView.as_view(), name="copy-update"),
    path("copies/<uuid:public_id>/submit/", views.CopySubmitView.as_view(), name="copy-submit"),
    path("copies/<uuid:public_id>/diff/", views.CopyDiffView.as_view(), name="copy-diff"),
    path("copies/<uuid:public_id>/autosave/", views.CopyAutosaveView.as_view(), name="copy-autosave"),
    path("copies/<uuid:public_id>/publish/", views.CopyPublishView.as_view(), name="copy-publish"),
    path("records/<uuid:public_id>/compare/", views.RecordCompareView.as_view(), name="record-compare"),
    path("reviews/", views.ReviewListView.as_view(), name="reviews"),
    path("reviews/<uuid:public_id>/", views.ReviewDetailView.as_view(), name="review-detail"),
    path("reviews/<uuid:public_id>/decide/", views.ReviewDecideView.as_view(), name="review-decide"),
    path("reviews/<uuid:public_id>/withdraw/", views.ReviewWithdrawView.as_view(), name="review-withdraw"),
    path("reviews/<uuid:public_id>/comments/", views.ReviewCommentsView.as_view(), name="review-comments"),
    path(
        "review-comments/<uuid:public_id>/resolve/",
        views.ReviewCommentResolveView.as_view(),
        name="review-comment-resolve",
    ),
    path("chamber/approval-rules/", views.ApprovalRulesView.as_view(), name="approval-rules"),
]
