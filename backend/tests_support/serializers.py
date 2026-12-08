from core.api import TenantScopedModelSerializer

from .models import Note, NoteCategory


class NoteCategorySerializer(TenantScopedModelSerializer[NoteCategory]):
    class Meta:
        model = NoteCategory
        fields = ["id", "name"]


class NoteSerializer(TenantScopedModelSerializer[Note]):
    class Meta:
        model = Note
        fields = ["id", "title", "category", "tags", "tenant"]
