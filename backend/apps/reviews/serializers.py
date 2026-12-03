from rest_framework import serializers

from .models import (
    ApprovalAction,
    Commit,
    ReviewComment,
    ReviewDecision,
    ReviewRequest,
    VersionedRecord,
    WorkingCopy,
)


class CommitBriefSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)
    approved_by_name = serializers.CharField(source="approved_by.full_name", default="", read_only=True)
    on_main = serializers.SerializerMethodField()

    class Meta:
        model = Commit
        fields = [
            "public_id",
            "message",
            "author_name",
            "approved_by_name",
            "is_locked",
            "on_main",
            "created_at",
        ]

    def get_on_main(self, c) -> bool:
        return c.working_copy_id is None


class CommitSerializer(CommitBriefSerializer):
    class Meta(CommitBriefSerializer.Meta):
        fields = [*CommitBriefSerializer.Meta.fields, "content"]


class WorkingCopySerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.user.full_name", read_only=True)
    record = serializers.UUIDField(source="record.public_id", read_only=True)
    record_title = serializers.CharField(source="record.title", read_only=True)
    task = serializers.UUIDField(source="task.public_id", default=None, read_only=True)
    base_commit = serializers.UUIDField(source="base_commit.public_id", read_only=True)
    head = serializers.SerializerMethodField()
    is_behind = serializers.SerializerMethodField()
    open_review = serializers.SerializerMethodField()

    class Meta:
        model = WorkingCopy
        fields = [
            "public_id",
            "record",
            "record_title",
            "owner_name",
            "task",
            "status",
            "base_commit",
            "head",
            "is_behind",
            "open_review",
            "autosave",
            "autosaved_at",
            "created_at",
            "updated_at",
        ]

    def get_head(self, c) -> dict:
        return CommitSerializer(c.head_commit).data

    def get_is_behind(self, c) -> bool:
        return c.record.main_commit_id != c.base_commit_id

    def get_open_review(self, c) -> str | None:
        r = c.reviews.exclude(status__in=["approved", "rejected", "withdrawn"]).first()
        return str(r.public_id) if r else None


class RecordSerializer(serializers.ModelSerializer):
    case = serializers.SerializerMethodField()
    main = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)

    class Meta:
        model = VersionedRecord
        fields = ["public_id", "title", "kind", "case", "main", "created_by_name", "created_at", "updated_at"]

    def get_case(self, r) -> dict:
        return {"public_id": str(r.case.public_id), "title": r.case.title}

    def get_main(self, r) -> dict:
        return CommitSerializer(r.main_commit).data


class RecordCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    content = serializers.JSONField(default=dict)
    task = serializers.UUIDField(required=False, allow_null=True)


class CommitCreateSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=200)
    content = serializers.JSONField()
    expected_head = serializers.UUIDField(required=False, allow_null=True)

    def validate_message(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Write a short message about what you changed.")
        return value.strip()


class UpdateCopySerializer(serializers.Serializer):
    choices = serializers.DictField(child=serializers.ChoiceField(choices=["mine", "theirs"]), required=False)


class DecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=ReviewDecision.Decision.choices)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")


class ReviewDecisionSerializer(serializers.ModelSerializer):
    decided_by_name = serializers.CharField(source="decided_by.full_name", read_only=True)

    class Meta:
        model = ReviewDecision
        fields = ["decision", "reason", "decided_by_name", "created_at"]


class ReviewCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = ReviewComment
        fields = ["public_id", "block_id", "body", "author_name", "resolved", "created_at"]
        read_only_fields = ["public_id", "author_name", "created_at"]

    def validate_body(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Write a comment.")
        return value.strip()


class ReviewListSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)
    decided_by_name = serializers.CharField(source="decided_by.full_name", default="", read_only=True)
    case = serializers.SerializerMethodField()
    task = serializers.SerializerMethodField()
    title = serializers.SerializerMethodField()

    class Meta:
        model = ReviewRequest
        fields = [
            "public_id",
            "kind",
            "status",
            "action",
            "title",
            "note",
            "author_name",
            "decided_by_name",
            "case",
            "task",
            "summary",
            "created_at",
            "updated_at",
            "decided_at",
        ]

    def get_case(self, r) -> dict | None:
        return {"public_id": str(r.case.public_id), "title": r.case.title} if r.case_id else None

    def get_task(self, r) -> dict | None:
        return {"public_id": str(r.task.public_id), "title": r.task.title} if r.task_id else None

    def get_title(self, r) -> str:
        from .services import describe

        return describe(r)


class ApprovalRuleSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=ApprovalAction.choices)
    requires_approval = serializers.BooleanField()
    exempt = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
