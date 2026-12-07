from rest_framework import viewsets

from core.api import TenantScopedViewSetMixin

from .models import Note, NoteCategory
from .serializers import NoteCategorySerializer, NoteSerializer


class NoteCategoryViewSet(TenantScopedViewSetMixin, viewsets.ModelViewSet):
    queryset = NoteCategory.objects.all()
    serializer_class = NoteCategorySerializer


class NoteViewSet(TenantScopedViewSetMixin, viewsets.ModelViewSet):
    queryset = Note.objects.all()
    serializer_class = NoteSerializer
