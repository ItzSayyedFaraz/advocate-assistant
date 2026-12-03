from django.urls import path

from . import views

urlpatterns = [
    path("tasks/", views.TaskListCreateView.as_view(), name="tasks"),
    path("tasks/workload/", views.WorkloadView.as_view(), name="tasks-workload"),
    path("tasks/reassign/", views.ReassignView.as_view(), name="tasks-reassign"),
    path("tasks/<uuid:public_id>/", views.TaskDetailView.as_view(), name="task-detail"),
    path("tasks/<uuid:public_id>/move/", views.TaskMoveView.as_view(), name="task-move"),
    path("tasks/<uuid:public_id>/submit/", views.TaskSubmitView.as_view(), name="task-submit"),
    path("tasks/<uuid:public_id>/comments/", views.TaskCommentsView.as_view(), name="task-comments"),
]
