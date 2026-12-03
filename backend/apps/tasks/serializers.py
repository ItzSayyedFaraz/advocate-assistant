from rest_framework import serializers

from apps.chambers.models import Membership

from .models import Priority, Task, TaskComment, TaskStatusChange


def member_brief(m: Membership | None) -> dict | None:
    if m is None:
        return None
    return {"public_id": str(m.public_id), "full_name": m.user.full_name, "role": m.role}


class TaskSerializer(serializers.ModelSerializer):
    case = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    assignee = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    priority = serializers.ChoiceField(choices=Priority.choices, required=False)

    class Meta:
        model = Task
        fields = [
            "public_id",
            "title",
            "description",
            "case",
            "assignee",
            "deadline",
            "priority",
            "status",
            "requires_review",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["public_id", "status", "completed_at", "created_at", "updated_at"]

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Give the task a title.")
        return value

    def to_representation(self, task):
        data = super().to_representation(task)
        data["case"] = (
            {
                "public_id": str(task.case.public_id),
                "title": task.case.title,
                "internal_ref": task.case.internal_ref,
            }
            if task.case_id
            else None
        )
        data["assignee"] = member_brief(task.assignee)
        data["created_by_name"] = task.created_by.full_name
        data["is_overdue"] = bool(
            task.deadline
            and task.status != "done"
            and task.deadline < self.context.get("today", task.deadline)
        )
        return data


class TaskCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = TaskComment
        fields = ["public_id", "body", "author_name", "created_at"]
        read_only_fields = ["public_id", "author_name", "created_at"]

    def validate_body(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Write a comment.")
        return value.strip()


class TaskStatusChangeSerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source="changed_by.full_name", read_only=True)

    class Meta:
        model = TaskStatusChange
        fields = ["from_status", "to_status", "changed_by_name", "note", "created_at"]


class MoveSerializer(serializers.Serializer):
    status = serializers.CharField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=300, default="")


class SubmitSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class ReassignSerializer(serializers.Serializer):
    from_member = serializers.UUIDField()
    to_member = serializers.UUIDField()
    include_cases = serializers.BooleanField(default=True)
