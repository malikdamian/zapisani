"""Moje zarobki (PAY-3): the earnings of the person linked to the account. It needs no flags
and takes no person, so nobody sees another person's pay here."""

from typing import Any

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import current_membership
from core.tenancy import request_membership
from finance.recurring import tenant_today
from sales.checkout import own_staff_member

from .api import money
from .mine import my_pay
from .models import ContractType


class IsMember(BasePermission):
    """Any member of the business."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return request_membership(request) is not None


class RateLineSerializer(serializers.Serializer[Any]):
    name = serializers.CharField(
        allow_null=True, help_text="A category or service; empty: default."
    )
    rate = serializers.DecimalField(max_digits=5, decimal_places=2)


class MyServiceSerializer(serializers.Serializer[Any]):
    date = serializers.DateField(source="sale.performed_on")
    name = serializers.CharField()
    list_price = money()
    discount = money()
    price = money()
    is_free = serializers.BooleanField()
    with_voucher = serializers.BooleanField(help_text="Paid with a voucher.")
    commission_rate = serializers.DecimalField(max_digits=5, decimal_places=2)
    commission_amount = money()


class MyMonthSerializer(serializers.Serializer[Any]):
    month = serializers.DateField(source="payroll.month")
    services_count = serializers.IntegerField()
    commission = money()
    net = money(source="final_net")


class MyPaySerializer(serializers.Serializer[Any]):
    staff_member_name = serializers.CharField(source="person.__str__")
    month = serializers.DateField()
    today = serializers.DateField()
    contract_type = serializers.ChoiceField(choices=ContractType.choices, allow_null=True)
    base_salary = money(allow_null=True, help_text="Gross from the contract; empty without one.")
    services_count = serializers.IntegerField()
    services_value = money()
    commission = money(help_text="Commission of this month's visits so far.")
    gross_so_far = money()
    pace_commission = money(
        allow_null=True, help_text="The month's commission at today's pace, to 10 zł."
    )
    rates = RateLineSerializer(many=True)
    services = MyServiceSerializer(many=True, help_text="This month's services, newest first.")
    months = MyMonthSerializer(many=True, help_text="Approved months, newest first.")


class MyPayView(APIView):
    permission_classes = [IsAuthenticated, IsMember]

    @extend_schema(responses=MyPaySerializer, operation_id="payroll_my_retrieve")
    def get(self, request: Request) -> Response:
        """This month so far and the approved months of the account's own person."""
        membership = current_membership(request)
        person = own_staff_member(membership)
        if person is None:
            raise NotFound(_("Your account is not linked to a person in Zespół."))
        pay = my_pay(person, tenant_today(membership.tenant))
        return Response(MyPaySerializer(pay).data)
