"""Test URLconf: every real URL plus the test-only endpoints."""

from django.urls import include, path
from rest_framework.routers import SimpleRouter

from config.urls import urlpatterns as project_urlpatterns

from .views import NoteCategoryViewSet, NoteViewSet

router = SimpleRouter()
router.register("notes", NoteViewSet)
router.register("note-categories", NoteCategoryViewSet)

urlpatterns = [
    *project_urlpatterns,
    path("api/tests-support/", include(router.urls)),
]
