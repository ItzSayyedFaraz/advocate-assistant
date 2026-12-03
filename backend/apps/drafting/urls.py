from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:public_id>/drafts/", views.CaseDraftsView.as_view(), name="case-drafts"),
    path("drafts/<uuid:public_id>/", views.DraftDetailView.as_view(), name="draft-detail"),
    path("drafts/<uuid:public_id>/my-copy/", views.DraftCopyDocView.as_view(), name="draft-my-copy"),
    path("drafts/<uuid:public_id>/fill/", views.DraftFillView.as_view(), name="draft-fill"),
    path(
        "drafts/<uuid:public_id>/preset-blocks/",
        views.DraftPresetBlocksView.as_view(),
        name="draft-preset-blocks",
    ),
    path("drafts/<uuid:public_id>/export/", views.DraftExportView.as_view(), name="draft-export"),
    path(
        "drafts/<uuid:public_id>/save-to-downloads/",
        views.DraftSaveToDownloadsView.as_view(),
        name="draft-save-dl",
    ),
    path(
        "drafts/<uuid:public_id>/save-as-template/",
        views.DraftSaveAsTemplateView.as_view(),
        name="draft-save-tpl",
    ),
    path("copies/<uuid:public_id>/doc/", views.CopyDocSaveView.as_view(), name="copy-doc"),
    path("templates/", views.TemplateListView.as_view(), name="templates"),
    path("templates/placeholders/", views.TemplatePlaceholdersView.as_view(), name="template-placeholders"),
    path("templates/<uuid:public_id>/", views.TemplateDetailView.as_view(), name="template-detail"),
    path("templates/<uuid:public_id>/approve/", views.TemplateApproveView.as_view(), name="template-approve"),
    path("presets/", views.PresetListView.as_view(), name="presets"),
    path("presets/<uuid:public_id>/", views.PresetDetailView.as_view(), name="preset-detail"),
    path("presets/<uuid:public_id>/copy/", views.PresetCopyView.as_view(), name="preset-copy"),
    path("presets/<uuid:public_id>/approve/", views.PresetApproveView.as_view(), name="preset-approve"),
    path("me/letterhead/", views.LetterheadView.as_view(), name="letterhead"),
]
