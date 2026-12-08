from rest_framework import viewsets

from core.api import TenantScopedViewSetMixin

from .models import Note, NoteCategory
from .serializers import NoteCategorySerializer, NoteSerializer


class NoteCategoryViewSet(
    TenantScopedViewSetMixin[NoteCategory], viewsets.ModelViewSet[NoteCategory]
):
    queryset = NoteCategory.objects.all()
    serializer_class = NoteCategorySerializer


class NoteViewSet(TenantScopedViewSetMixin[Note], viewsets.ModelViewSet[Note]):
    queryset = Note.objects.all()
    serializer_class = NoteSerializer
