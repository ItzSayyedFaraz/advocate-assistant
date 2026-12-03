"""Public advocate directory (feature-flagged) and "describe your problem".

The directory itself has no table: it lists AdvocateProfile rows whose owner opted in
(`listed_in_directory`). Order is neutral (see ordering.py) and never uses any plan.

ProblemDescription: what a client wrote about their problem and the suggested practice areas /
district. Private to the client; shared only with an advocate the client sends it to with an
appointment request (A6.6, B2.2).
"""

from django.conf import settings
from django.db import models

from apps.core.models import PublicIdModel, TimeStampedModel


class ProblemDescription(PublicIdModel, TimeStampedModel):
    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="problems")
    text = models.TextField()
    language = models.CharField(max_length=5, default="mr")
    suggested_practice_areas = models.JSONField(default=list, blank=True)  # PracticeArea codes
    district = models.CharField(max_length=100, blank=True)
    answers = models.JSONField(default=dict, blank=True)  # follow-up answers: where / when / what type
    source = models.CharField(max_length=20, default="rules")  # rules | ollama

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Problem {self.public_id} of {self.client_id}"
