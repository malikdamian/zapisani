"""Team management: invite people, resend invitations, deactivate and reactivate.

Only the owner may do this for now; FND-5 (#6) replaces the role check with permission flags.
"""

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from . import emails
from .api import TenantScopedModelSerializer, TenantScopedViewSetMixin
from .models import Membership, Role, User


class IsOwner(BasePermission):
    message = _("Only the owner can manage the team.")

    def has_permission(self, request, view) -> bool:
        membership = getattr(request, "membership", None)
        return membership is not None and membership.role == Role.OWNER


class MembershipSerializer(TenantScopedModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ["id", "email", "first_name", "last_name", "role", "is_active", "status"]
        read_only_fields = fields

    def get_status(self, membership: Membership) -> str:
        if not membership.is_active:
            return "inactive"
        return "active" if membership.user.has_usable_password() else "invited"


class InvitationSerializer(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=[role for role in Role.choices if role[0] != Role.OWNER])

    def validate_email(self, value: str) -> str:
        email = User.objects.normalize_email(value)
        tenant = self.context["request"].tenant
        if Membership.objects.for_tenant(tenant).filter(user__email=email).exists():
            raise serializers.ValidationError(_("This person is already in the team."))
        return email


class MembershipViewSet(
    TenantScopedViewSetMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """``POST`` invites a person. Memberships are never deleted, only deactivated."""

    queryset = Membership.objects.select_related("user", "tenant")
    serializer_class = MembershipSerializer
    permission_classes = [IsAuthenticated, IsOwner]

    def create(self, request, *args, **kwargs):
        invitation = InvitationSerializer(data=request.data, context={"request": request})
        invitation.is_valid(raise_exception=True)
        data = invitation.validated_data
        with transaction.atomic():
            user = User.objects.filter(email=data["email"]).first()
            if user is None:
                user = User.objects.create_user(
                    email=data["email"],
                    first_name=data.get("first_name", ""),
                    last_name=data.get("last_name", ""),
                )
            membership = Membership.objects.create(
                tenant=request.tenant, user=user, role=data["role"]
            )
        emails.send_invitation(membership, inviter=request.user)
        return Response(self.get_serializer(membership).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="resend-invitation")
    def resend_invitation(self, request, pk=None):
        membership = self.get_object()
        if not membership.is_active or membership.user.has_usable_password():
            raise serializers.ValidationError(
                {"detail": _("Only pending invitations can be sent again.")}
            )
        emails.send_invitation(membership, inviter=request.user)
        return Response(status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        membership = self.get_object()
        if membership.role == Role.OWNER:
            raise serializers.ValidationError({"detail": _("The owner cannot be deactivated.")})
        membership.is_active = False
        membership.save(update_fields=["is_active", "updated_at"])
        return Response(self.get_serializer(membership).data)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        membership = self.get_object()
        membership.is_active = True
        membership.save(update_fields=["is_active", "updated_at"])
        return Response(self.get_serializer(membership).data)
