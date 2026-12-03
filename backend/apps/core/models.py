"""Shared base models and reference data used across modules."""

import uuid

from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class PublicIdModel(models.Model):
    """Exposes a random UUID in URLs instead of the sequential primary key."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        abstract = True


class PracticeArea(models.Model):
    code = models.SlugField(max_length=40, unique=True)
    name_en = models.CharField(max_length=100)
    name_mr = models.CharField(max_length=100)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name_en"]

    def __str__(self) -> str:
        return self.name_en


class Court(models.Model):
    class Level(models.TextChoices):
        SUPREME = "supreme", "Supreme Court"
        HIGH = "high", "High Court"
        DISTRICT = "district", "District Court"
        OTHER = "other", "Other court / tribunal"

    code = models.SlugField(max_length=80, unique=True)
    name_en = models.CharField(max_length=200)
    name_mr = models.CharField(max_length=200)
    level = models.CharField(max_length=20, choices=Level.choices)
    state = models.CharField(max_length=80, blank=True)
    district = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["level", "name_en"]

    def __str__(self) -> str:
        return self.name_en
