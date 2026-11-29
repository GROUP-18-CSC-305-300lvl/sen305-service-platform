from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from .models import Category, ServiceRequest, WorkOrder
from .permissions import (
    IsAssignedTechnicianOrStaff,
    IsRequestOwnerOrStaff,
    IsStaffForWorkflowActions,
    IsStaffUser,
)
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
from .serializers import RequestSummarySerializer
from .services import (
    comment_create,
    service_request_assign,
    service_request_create,
    service_request_resolve,
    service_request_update,
)


BAD_REQUEST = OpenApiResponse(description="Validation failed. The body lists the problems.")
NOT_FOUND = OpenApiResponse(description="Request not found, or not visible to the current user.")
STAFF_ONLY = OpenApiResponse(description="Staff access is required.")
@extend_schema_view(
    list=extend_schema(
        summary="List requests visible to the current user",
        description="Requesters see their own requests and staff see all. Supports filtering by status, priority and category, search, ordering and pagination.",
    ),
    retrieve=extend_schema(
        summary="Retrieve one request",
        responses={200: ServiceRequestReadSerializer, 404: NOT_FOUND},
    ),
    create=extend_schema(
        summary="Create a request",
        description="The requester is the signed-in user and the status always starts as open.",
        request=ServiceRequestWriteSerializer,
        responses={201: ServiceRequestReadSerializer, 400: BAD_REQUEST},
    ),
    partial_update=extend_schema(
        summary="Update approved request fields",
        request=ServiceRequestWriteSerializer,
        responses={200: ServiceRequestReadSerializer, 400: BAD_REQUEST, 404: NOT_FOUND},
    ),
)
class ServiceRequestViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsRequestOwnerOrStaff]
    filterset_fields = ["status", "priority", "category"]
    search_fields = ["title", "description", "location"]
    ordering_fields = ["created_at", "updated_at", "priority"]
    ordering = ["-created_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ServiceRequest.objects.none()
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

    @extend_schema(
        summary="Add a comment",
        description="The author is the signed-in user. Comments added here are never internal.",
        request=CommentCreateSerializer,
        responses={201: CommentSerializer, 400: BAD_REQUEST, 404: NOT_FOUND},
    )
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

    @extend_schema(
        summary="Assign a technician",
        description="Staff only. Creates or updates the work order and sets the request to assigned in one transaction.",
        request=AssignmentSerializer,
        responses={200: ServiceRequestReadSerializer, 400: BAD_REQUEST, 403: STAFF_ONLY, 404: NOT_FOUND},
    )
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

    @extend_schema(
        summary="Resolve a request",
        description="Allowed for the assigned technician or staff. Completes the work order and marks the request resolved in one transaction.",
        request=ResolutionSerializer,
        responses={
            200: ServiceRequestReadSerializer,
            400: BAD_REQUEST,
            403: OpenApiResponse(description="Only the assigned technician or staff may resolve."),
            404: NOT_FOUND,
        },
    )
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

    @extend_schema(
        summary="Request counts by status",
        description="Counts come from one database aggregation over the same user-scoped queryset as the list endpoint.",
        responses={200: RequestSummarySerializer},
    )
    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        return Response(service_request_status_counts(user=request.user))

    @action( detail=True, methods=["post"], url_path="internal-comments", permission_classes=[IsAuthenticated, IsStaffForWorkflowActions],)
    @extend_schema(
        summary="Add an internal staff comment",
        description="Staff only. Only body is accepted; the server sets the author and the internal flag. Requesters never see these comments.",
        request=CommentCreateSerializer,
        responses={201: CommentSerializer, 400: BAD_REQUEST, 403: STAFF_ONLY, 404: NOT_FOUND},
    )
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

    def get_permissions(self):
        if self.action in {"assign", "add_internal_comment", "assigned_to_me"}:
            classes = [IsAuthenticated, IsStaffUser]
        elif self.action == "resolve":
            classes = [IsAuthenticated, IsAssignedTechnicianOrStaff]
        else:
            classes = self.permission_classes
        return [permission() for permission in classes]

    @extend_schema(
        summary="Requests assigned to the current technician",
        description="Staff only. Returns requests whose work order technician is the signed-in user.",
        responses={200: ServiceRequestReadSerializer(many=True), 403: STAFF_ONLY},
    )
    @action(detail=False, methods=["get"], url_path="assigned-to-me")
    def assigned_to_me(self, request):
        assigned_ids = WorkOrder.objects.filter(
            technician=request.user
        ).values("service_request_id")
        queryset = self.filter_queryset(self.get_queryset().filter(id__in=assigned_ids))
        page = self.paginate_queryset(queryset)
        serializer = ServiceRequestReadSerializer(
            page, many=True, context={"request": request}
        )
        return self.get_paginated_response(serializer.data)

class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.filter(is_active=True).order_by("name")
    serializer_class = CategorySerializer
    permission_classes = [IsAuthenticated]    