from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView, TokenVerifyView

from .auth_views import CurrentUserView, LogoutView, ServiceDeskTokenObtainPairView, ChangePasswordView

urlpatterns = [
    path("token/", ServiceDeskTokenObtainPairView.as_view(), name="token-obtain"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("token/verify/", TokenVerifyView.as_view(), name="token-verify"),
    path("me/", CurrentUserView.as_view(), name="current-user"),
    path("logout/", LogoutView.as_view(), name="api-logout"),
    path("change-password/", ChangePasswordView.as_view(), name="change-password"),
]