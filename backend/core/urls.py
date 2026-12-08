from django.urls import path
from rest_framework.routers import SimpleRouter

from . import auth_api
from .team_api import MembershipViewSet, RoleDefaultsView
from .views import HealthView

router = SimpleRouter()
router.register("team/memberships", MembershipViewSet)

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("auth/csrf/", auth_api.CsrfView.as_view(), name="auth-csrf"),
    path("auth/login/", auth_api.LoginView.as_view(), name="auth-login"),
    path("auth/logout/", auth_api.LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", auth_api.MeView.as_view(), name="auth-me"),
    path("auth/password-reset/", auth_api.PasswordResetView.as_view(), name="auth-password-reset"),
    path("auth/set-password/", auth_api.SetPasswordView.as_view(), name="auth-set-password"),
    path("team/roles/", RoleDefaultsView.as_view(), name="team-roles"),
    *router.urls,
]
