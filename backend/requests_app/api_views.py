from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Category, ServiceRequest
from .permissions import IsRequestOwnerOrStaff, IsStaffForWorkflowActions
from .selectors import service_request_filter, service_request_status_counts
from .serializers import (
    AssignmentSerializer,
    CategorySerializer,
    CommentCreateSerializer,
    CommentSerializer,
    ResolutionSerializer,
    ServiceRequestReadSerializer,
    ServiceRequestWriteSerializer,
)
from .services import (
    comment_create,
    service_request_assign,
    service_request_create,
    service_request_resolve,
    service_request_update,
)


class ServiceRequestViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsRequestOwnerOrStaff]
    filterset_fields = ["status", "priority", "category"]
    search_fields = ["title", "description", "location"]
    ordering_fields = ["created_at", "updated_at", "priority"]
    ordering = ["-created_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return service_request_filter(user=self.request.user).prefetch_related(
            "comments__author"
        )

    def get_serializer_class(self):
        if self.action in {"create", "partial_update"}:
            return ServiceRequestWriteSerializer
        return ServiceRequestReadSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        values.setdefault("priority", ServiceRequest._meta.get_field("priority").get_default())
        item = service_request_create(requester=request.user, **values)
        output = ServiceRequestReadSerializer(item, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        values = {
            "category": data.get("category", item.category),
            "title": data.get("title", item.title),
            "description": data.get("description", item.description),
            "location": data.get("location", item.location),
            "priority": data.get("priority", item.priority),
        }
        try:
            item = service_request_update(item=item, actor=request.user, **values)
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        output = ServiceRequestReadSerializer(item, context={"request": request})
        return Response(output.data)

    @action(detail=True, methods=["post"], url_path="comments")
    def add_comment(self, request, pk=None):
        item = self.get_object()
        serializer = CommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = comment_create(
            item=item,
            author=request.user,
            **serializer.validated_data,
        )
        output = CommentSerializer(comment, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="assign")
    def assign(self, request, pk=None):
        if not request.user.is_staff:
            raise PermissionDenied("Staff access is required.")
        item = self.get_object()
        serializer = AssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            service_request_assign(
                item=item,
                technician=serializer.validated_data["technician"],
                actor=request.user,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        item.refresh_from_db()
        return Response(ServiceRequestReadSerializer(item, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="resolve")
    def resolve(self, request, pk=None):
        item = self.get_object()
        serializer = ResolutionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            item = service_request_resolve(
                item=item,
                actor=request.user,
                **serializer.validated_data,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ServiceRequestReadSerializer(item, context={"request": request}).data)

    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        return Response(service_request_status_counts(user=request.user))

    @action( detail=True, methods=["post"], url_path="internal-comments", permission_classes=[IsAuthenticated, IsStaffForWorkflowActions],)
    def add_internal_comment(self, request, pk=None):
        item = self.get_object()
        serializer = CommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = comment_create(
            item=item,
            author=request.user,
            is_internal=True,
            **serializer.validated_data,
        )
        output = CommentSerializer(comment, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED)

class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.filter(is_active=True).order_by("name")
    serializer_class = CategorySerializer
    permission_classes = [IsAuthenticated]    