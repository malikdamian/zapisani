from django.db import models

from core.models import TenantScopedModel


class NoteCategory(TenantScopedModel):
    name = models.CharField(max_length=100)


class Note(TenantScopedModel):
    title = models.CharField(max_length=100)
    category = models.ForeignKey(NoteCategory, null=True, blank=True, on_delete=models.PROTECT)
    tags = models.ManyToManyField(NoteCategory, blank=True, related_name="tagged_notes")
