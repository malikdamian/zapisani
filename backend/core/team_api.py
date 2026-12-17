"""Team management: invite people, change roles and permissions, deactivate and reactivate."""

from collections.abc import Iterable
from typing import Any

from django.db import models, transaction
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from . import emails
from .api import HistoryViewSetMixin, TenantScopedModelSerializer, TenantScopedViewSetMixin
from .models import ROLE_PERMISSIONS, Membership, Perm, Role, User
from .permissions import HasPerm, current_membership

# The owner is set up with the business and is never invited.
INVITABLE_ROLES = [choice for choice in Role.choices if choice[0] != Role.OWNER]


class MembershipStatus(models.TextChoices):
    INVITED = "invited"
    ACTIVE = "active"
    INACTIVE = "inactive"


class MembershipSerializer(TenantScopedModelSerializer[Membership]):
    email = serializers.EmailField(source="user.email", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    permissions = serializers.ListField(
        child=serializers.ChoiceField(choices=Perm.choices), read_only=True
    )
    status = serializers.SerializerMethodField()
    staff_member = serializers.SerializerMethodField(
        help_text="The staff profile linked to this account, if there is one."
    )

    class Meta:
        model = Membership
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "permissions",
            "is_active",
            "status",
            "staff_member",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=MembershipStatus.choices))
    def get_status(self, membership: Membership) -> str:
        if not membership.is_active:
            return MembershipStatus.INACTIVE
        if membership.user.has_usable_password():
            return MembershipStatus.ACTIVE
        return MembershipStatus.INVITED

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_staff_member(self, membership: Membership) -> int | None:
        # Without a linked person the reverse one-to-one raises instead of returning None.
        staff_member = getattr(membership, "staff_member", None)
        return staff_member.pk if staff_member is not None else None


class InvitationSerializer(serializers.Serializer[None]):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=INVITABLE_ROLES)

    def validate_email(self, value: str) -> str:
        email = User.objects.normalize_email(value)
        tenant = current_membership(self.context["request"]).tenant
        if Membership.objects.for_tenant(tenant).filter(user__email=email).exists():
            raise serializers.ValidationError(_("This person is already in the team."))
        return email


class MembershipUpdateSerializer(serializers.Serializer[None]):
    """A new role resets the permissions to its defaults, unless ``permissions`` is also sent."""

    role = serializers.ChoiceField(choices=INVITABLE_ROLES, required=False)
    permissions = serializers.ListField(
        child=serializers.ChoiceField(choices=Perm.choices), required=False
    )


class RoleDefaultsSerializer(serializers.Serializer[dict[str, Any]]):
    role = serializers.ChoiceField(choices=INVITABLE_ROLES)
    permissions = serializers.ListField(child=serializers.ChoiceField(choices=Perm.choices))


class RoleDefaultsView(APIView):
    """The roles a person can be given, with the permissions each role gives by default.

    The team form shows these when the role changes, so the defaults live only in the backend.
    """

    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_STAFF)]

    @extend_schema(responses=RoleDefaultsSerializer(many=True))
    def get(self, request: Request) -> Response:
        roles = [
            {"role": role, "permissions": [perm for perm in Perm if perm in ROLE_PERMISSIONS[role]]}
            for role, _label in INVITABLE_ROLES
        ]
        return Response([RoleDefaultsSerializer(role).data for role in roles])


def ensure_can_change_permissions(actor: Membership, permissions: Iterable[str]) -> None:
    """A person may give or take away only the permissions they have themselves."""
    if not set(permissions) <= set(actor.permissions):
        raise PermissionDenied(_("You cannot change permissions that you do not have."))


def add_to_team(
    actor: Membership, email: str, role: str, first_name: str = "", last_name: str = ""
) -> Membership:
    """Gives the person an account in ``actor``'s business. The caller sends the invitation.

    A user who already works for another business keeps their login and password.
    """
    ensure_can_change_permissions(actor, ROLE_PERMISSIONS[role])
    user = User.objects.filter(email=email).first()
    if user is None:
        user = User.objects.create_user(email=email, first_name=first_name, last_name=last_name)
    return Membership.objects.create(tenant=actor.tenant, user=user, role=role)


class MembershipViewSet(
    TenantScopedViewSetMixin[Membership],
    HistoryViewSetMixin[Membership],
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Membership],
):
    """``POST`` invites a person. Memberships are never deleted, only deactivated."""

    queryset = Membership.objects.select_related("user", "tenant", "staff_member")
    serializer_class = MembershipSerializer
    permission_classes = [IsAuthenticated, HasPerm(Perm.MANAGE_STAFF)]

    def get_object_to_change(self) -> Membership:
        membership = self.get_object()
        if membership.role == Role.OWNER:
            raise PermissionDenied(_("The owner's account cannot be changed."))
        if membership.pk == current_membership(self.request).pk:
            raise PermissionDenied(_("You cannot change your own account."))
        return membership

    @extend_schema(request=InvitationSerializer, responses={201: MembershipSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        invitation = InvitationSerializer(data=request.data, context={"request": request})
        invitation.is_valid(raise_exception=True)
        data = invitation.validated_data
        actor = current_membership(request)
        with transaction.atomic():
            membership = add_to_team(
                actor,
                data["email"],
                data["role"],
                data.get("first_name", ""),
                data.get("last_name", ""),
            )
        emails.send_invitation(membership, inviter=actor.user)
        return Response(self.get_serializer(membership).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=MembershipUpdateSerializer, responses={200: MembershipSerializer})
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        membership = self.get_object_to_change()
        changes = MembershipUpdateSerializer(data=request.data)
        changes.is_valid(raise_exception=True)
        data = changes.validated_data

        before = set(membership.permissions)
        if "role" in data:
            membership.role = data["role"]
            membership.permission_overrides = {}
        if "permissions" in data:
            membership.set_permissions(data["permissions"])
        ensure_can_change_permissions(
            current_membership(request), before ^ set(membership.permissions)
        )

        membership.save(update_fields=["role", "permission_overrides", "updated_at"])
        return Response(self.get_serializer(membership).data)

    @extend_schema(request=None, responses={202: None})
    @action(detail=True, methods=["post"], url_path="resend-invitation")
    def resend_invitation(self, request: Request, pk: str | None = None) -> Response:
        membership = self.get_object()
        if not membership.is_active or membership.user.has_usable_password():
            raise serializers.ValidationError(
                {"detail": _("Only pending invitations can be sent again.")}
            )
        emails.send_invitation(membership, inviter=current_membership(request).user)
        return Response(status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=None, responses={200: MembershipSerializer})
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        membership = self.get_object_to_change()
        membership.is_active = False
        membership.save(update_fields=["is_active", "updated_at"])
        return Response(self.get_serializer(membership).data)

    @extend_schema(request=None, responses={200: MembershipSerializer})
    @action(detail=True, methods=["post"])
    def activate(self, request: Request, pk: str | None = None) -> Response:
        membership = self.get_object_to_change()
        membership.is_active = True
        membership.save(update_fields=["is_active", "updated_at"])
        return Response(self.get_serializer(membership).data)
