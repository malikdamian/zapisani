from core.api import TenantScopedModelSerializer

from .models import Note, NoteCategory


class NoteCategorySerializer(TenantScopedModelSerializer):
    class Meta:
        model = NoteCategory
        fields = ["id", "name"]


class NoteSerializer(TenantScopedModelSerializer):
    class Meta:
        model = Note
        fields = ["id", "title", "category", "tags", "tenant"]
