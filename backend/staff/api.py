"""The people who work in the salon (FIN-3, extended later by the staff module)."""

from django.utils.translation import gettext_lazy as _
from rest_framework import mixins, serializers, viewsets
from rest_framework.permissions import IsAuthenticated

from core.api import (
    HistoryViewSetMixin,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Membership, Perm
from core.permissions import HasPerm

from .models import StaffMember


class StaffMemberSerializer(TenantScopedModelSerializer[StaffMember]):
    class Meta:
        model = StaffMember
        fields = ["id", "first_name", "last_name", "is_active", "membership"]
        extra_kwargs = {
            "membership": {
                "validators": [],
                "help_text": "The person's account in the app, if they have one.",
            },
        }

    def validate_membership(self, membership: Membership | None) -> Membership | None:
        if membership is None:
            return None
        unchanged = self.instance is not None and self.instance.membership_id == membership.pk
        if not unchanged and not (membership.is_active and membership.user.has_usable_password()):
            raise serializers.ValidationError(
                _("Only active accounts of people who accepted the invitation can be linked.")
            )
        linked = StaffMember.objects.filter(membership=membership)
        if self.instance is not None:
            linked = linked.exclude(pk=self.instance.pk)
        if linked.exists():
            raise serializers.ValidationError(
                _("This account is already linked to another person.")
            )
        return membership


class StaffMemberViewSet(
    TenantScopedViewSetMixin[StaffMember],
    HistoryViewSetMixin[StaffMember],
    PartialUpdateMixin[StaffMember],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[StaffMember],
):
    """``PATCH`` with ``is_active`` deactivates or reactivates a person."""

    queryset = StaffMember.objects.all()
    serializer_class = StaffMemberSerializer
    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_STAFF)]
