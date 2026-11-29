from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from django.db import transaction
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from drf_spectacular.utils import OpenApiResponse, extend_schema
from .auth_serializers import CurrentUserSerializer, ServiceDeskTokenObtainPairSerializer, ChangePasswordSerializer, LogoutSerializer
from .throttles import LoginRateThrottle


class ServiceDeskTokenObtainPairView(TokenObtainPairView):
    serializer_class = ServiceDeskTokenObtainPairSerializer
    throttle_classes = [LoginRateThrottle]


class CurrentUserView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Current user",
        responses={200: CurrentUserSerializer, 401: OpenApiResponse(description="Not authenticated.")},
    )
    def get(self, request):
        return Response(CurrentUserSerializer(request.user).data)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Log out by revoking the refresh token",
        request=LogoutSerializer,
        responses={
            204: None,
            400: OpenApiResponse(description="Refresh token missing, invalid or already revoked."),
            401: OpenApiResponse(description="Not authenticated."),
        },
    )
    def post(self, request):
        refresh_value = request.data.get("refresh")
        if not refresh_value:
            return Response(
                {"refresh": ["This field is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            RefreshToken(refresh_value).blacklist()
        except TokenError:
            return Response(
                {"detail": "Refresh token is invalid or already revoked."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Change password",
        request=ChangePasswordSerializer,
        responses={
            200: OpenApiResponse(description="Password changed; all refresh tokens revoked."),
            400: OpenApiResponse(description="Validation failed."),
            401: OpenApiResponse(description="Not authenticated."),
        },
    )
    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        user = request.user
        with transaction.atomic():
            user.set_password(serializer.validated_data["new_password"])
            user.save(update_fields=["password"])
            for token in OutstandingToken.objects.filter(user=user):
                BlacklistedToken.objects.get_or_create(token=token)
        return Response(
            {"detail": "Password changed. Sign in again."},
            status=status.HTTP_200_OK,
        )        