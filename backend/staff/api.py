"""The people who work in the salon (FIN-3, extended by SVC-4).

Every member with a flag reads the people, their colours and who performs what; without one a
person reads only her own row, for her calendar. Changes need manage_staff.
"""

from typing import Any

from django.core.files import File
from django.db import transaction
from django.db.models import QuerySet
from django.http import FileResponse
from django.utils.translation import gettext_lazy as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core import emails
from core.api import (
    HistoryViewSetMixin,
    MoveSerializer,
    PartialUpdateMixin,
    TenantScopedModelSerializer,
    TenantScopedViewSetMixin,
)
from core.models import Membership, Perm, User
from core.permissions import HasPerm, current_membership
from core.team_api import INVITABLE_ROLES, add_to_team
from core.tenancy import request_membership
from scheduling.shifts import remove_future_shifts
from services.models import Resource, Service

from . import profile
from .models import StaffMember
from .photos import WrongPhoto, square_photo


class StaffInvitationSerializer(serializers.Serializer[None]):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=INVITABLE_ROLES)

    def validate_email(self, value: str) -> str:
        return User.objects.normalize_email(value)


class StaffMemberSerializer(TenantScopedModelSerializer[StaffMember]):
    invitation = StaffInvitationSerializer(
        write_only=True,
        required=False,
        help_text=(
            "Gives the person an account in the app: the new account is linked and gets an "
            "invitation. The e-mail of an account already in the business links that account "
            "and keeps its role."
        ),
    )
    services = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Service.objects.all(),
        required=False,
        help_text="The services the person performs. Saving sends the full list.",
    )
    stations = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Resource.objects.all(),
        required=False,
        help_text="The person's own stations; there may be several of one type. Saving sends "
        "the full list.",
    )

    photo_version = serializers.CharField(
        read_only=True, help_text="Changes with every new photo; empty when there is none."
    )

    class Meta:
        model = StaffMember
        fields = [
            "id",
            "first_name",
            "last_name",
            "is_active",
            "membership",
            "color",
            "takes_bookings",
            "bookable_online",
            "photo_version",
            "position",
            "services",
            "stations",
            "invitation",
        ]
        read_only_fields = ["position"]
        extra_kwargs = {
            "membership": {
                "validators": [],
                "help_text": "The person's account in the app, if they have one.",
            },
            "bookable_online": {
                "help_text": "Clients can choose the person on the public page, if she takes "
                "bookings."
            },
            "color": {"required": False, "help_text": "#RRGGBB; new people get the next one."},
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

    def validate_color(self, color: str) -> str:
        return color.upper()

    def validate_services(self, services: list[Service]) -> list[Service]:
        linked = {service.pk for service in self.instance.services} if self.instance else set()
        if any(service.is_archived and service.pk not in linked for service in services):
            raise serializers.ValidationError(_("Archived services cannot be assigned."))
        return services

    def validate_stations(self, stations: list[Resource]) -> list[Resource]:
        if any(station.is_archived or station.resource_type.is_archived for station in stations):
            raise serializers.ValidationError(_("Archived stations cannot be assigned."))
        return stations

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        invitation = attrs.get("invitation")
        if invitation is None:
            return attrs
        if attrs.get("membership") is not None:
            raise serializers.ValidationError(
                {"invitation": _("Choose an existing account or send an invitation, not both.")}
            )
        if "membership" not in attrs and self.instance and self.instance.membership_id:
            raise serializers.ValidationError(
                {"invitation": _("This person already has an account in the app.")}
            )
        tenant = current_membership(self.context["request"]).tenant
        account = (
            Membership.objects.for_tenant(tenant)
            .filter(user__email=invitation["email"])
            .select_related("user")
            .first()
        )
        if account is not None:
            # An account already in the business is linked, even before its invitation is
            # accepted, so nobody gets a second invitation.
            if not account.is_active:
                raise serializers.ValidationError(
                    {"invitation": {"email": [_("This account is deactivated.")]}}
                )
            linked = StaffMember.objects.filter(membership=account)
            if self.instance is not None:
                linked = linked.exclude(pk=self.instance.pk)
            if linked.exists():
                raise serializers.ValidationError(
                    {
                        "invitation": {
                            "email": [_("This account is already linked to another person.")]
                        }
                    }
                )
        attrs["invitation"] = {**invitation, "account": account}
        return attrs

    def create(self, validated_data: dict[str, Any]) -> StaffMember:
        services = validated_data.pop("services", None)
        stations = validated_data.pop("stations", None)
        invitation = validated_data.pop("invitation", None)
        tenant = validated_data["tenant"]
        validated_data.setdefault("color", profile.next_color(tenant))
        validated_data["position"] = profile.next_position(tenant)
        with transaction.atomic():
            invited = self._join_team(validated_data, invitation)
            member = super().create(validated_data)
            self._save_links(member, services, stations)
        self._send_invitation(invited)
        return member

    def update(self, instance: StaffMember, validated_data: dict[str, Any]) -> StaffMember:
        services = validated_data.pop("services", None)
        stations = validated_data.pop("stations", None)
        invitation = validated_data.pop("invitation", None)
        deactivated = instance.is_active and validated_data.get("is_active") is False
        with transaction.atomic():
            invited = self._join_team(validated_data, invitation)
            member = super().update(instance, validated_data)
            self._save_links(member, services, stations)
            if deactivated:
                remove_future_shifts(member)
        self._send_invitation(invited)
        return member

    def _join_team(
        self, validated_data: dict[str, Any], invitation: dict[str, Any] | None
    ) -> Membership | None:
        """Links the invitation's account to the person; returns it when it is new."""
        if invitation is None:
            return None
        account: Membership | None = invitation["account"]
        if account is not None:
            validated_data["membership"] = account
            return None
        names = {
            field: validated_data.get(field, getattr(self.instance, field, ""))
            for field in ("first_name", "last_name")
        }
        account = add_to_team(
            current_membership(self.context["request"]),
            invitation["email"],
            invitation["role"],
            **names,
        )
        validated_data["membership"] = account
        return account

    def _send_invitation(self, account: Membership | None) -> None:
        if account is not None:
            inviter = current_membership(self.context["request"]).user
            emails.send_invitation(account, inviter=inviter)

    def _save_links(
        self,
        member: StaffMember,
        services: list[Service] | None,
        stations: list[Resource] | None,
    ) -> None:
        if services is not None:
            profile.set_services(member, services)
        if stations is not None:
            profile.set_stations(member, stations)
        # The response shows the saved lists.
        member._prefetched_objects_cache = {}  # type: ignore[attr-defined]


class StaffPhotoSerializer(serializers.Serializer[None]):
    file = serializers.FileField(help_text="JPEG, PNG or WebP, up to 2 MB.")

    def validate_file(self, file: File[bytes]) -> File[bytes]:
        try:
            return square_photo(file)
        except WrongPhoto as error:
            raise serializers.ValidationError(str(error)) from error


class ReadsOwnRow(BasePermission):
    """The calendar's column needs the person's name and colour, also without any flag."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return request_membership(request) is not None and getattr(view, "action", None) in {
            "list",
            "retrieve",
        }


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

    queryset = StaffMember.objects.prefetch_related(
        "service_links__service", "station_links__resource"
    )
    serializer_class = StaffMemberSerializer
    permission_classes = [IsAuthenticated, HasPerm(write=Perm.MANAGE_STAFF) | ReadsOwnRow]

    def get_queryset(self) -> QuerySet[StaffMember]:
        people = super().get_queryset()
        membership = current_membership(self.request)
        return people if membership.permissions else people.filter(membership=membership)

    @extend_schema(request=MoveSerializer, responses={204: None})
    @action(detail=True, methods=["post"])
    def move(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Moves the person up or down in the calendar order."""
        member = self.get_object()
        data = MoveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        profile.move(member, data.validated_data["direction"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        operation_id="staff_members_photo_retrieve",
        responses={(200, "image/jpeg"): OpenApiTypes.BINARY},
    )
    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticated, HasPerm(Perm.MANAGE_STAFF)],
    )
    def photo(self, request: Request, *args: Any, **kwargs: Any) -> FileResponse:
        member = self.get_object()
        if not member.photo:
            raise NotFound()
        response = FileResponse(member.photo.open("rb"), content_type="image/jpeg")
        response["Cache-Control"] = "private, max-age=3600"
        return response

    @extend_schema(
        operation_id="staff_members_photo_create",
        request={"multipart/form-data": StaffPhotoSerializer},
        responses=StaffMemberSerializer,
    )
    @photo.mapping.post
    def upload_photo(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Adds or replaces the photo clients see on the public page."""
        member = self.get_object()
        upload = StaffPhotoSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        member.photo = upload.validated_data["file"]
        member.save()
        return Response(self.get_serializer(member).data)

    @extend_schema(
        operation_id="staff_members_photo_destroy",
        request=None,
        responses={200: StaffMemberSerializer},
    )
    @photo.mapping.delete
    def remove_photo(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The public page goes back to the person's initial."""
        member = self.get_object()
        member.photo = ""
        member.save()
        return Response(self.get_serializer(member).data)
