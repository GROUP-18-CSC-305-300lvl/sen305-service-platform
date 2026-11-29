from django.contrib.auth import get_user_model
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from .models import Category, Comment, ServiceRequest

User = get_user_model()


class UserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]


class CommentSerializer(serializers.ModelSerializer):
    author = UserSummarySerializer(read_only=True)

    class Meta:
        model = Comment
        fields = ["id", "author", "body", "is_internal", "created_at"]
        read_only_fields = ["id", "author", "is_internal", "created_at"]


class CommentCreateSerializer(serializers.Serializer):
    body = serializers.CharField(min_length=3, max_length=2000, trim_whitespace=True)


class ServiceRequestReadSerializer(serializers.ModelSerializer):
    requester = UserSummarySerializer(read_only=True)
    category = CategorySerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    comments = serializers.SerializerMethodField()

    @extend_schema_field(CommentSerializer(many=True))
    def get_comments(self, obj):
        request = self.context.get("request")
        comments = obj.comments.all()
        if not (request and request.user.is_staff):
            comments = [c for c in comments if not c.is_internal]
        return CommentSerializer(comments, many=True, context=self.context).data

    class Meta:
        model = ServiceRequest
        fields = [
            "id", "requester", "category", "title", "description",
            "location", "priority", "status", "status_display",
            "resolved_at", "created_at", "updated_at", "comments",
        ]    


class ServiceRequestWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceRequest
        fields = ["category", "title", "description", "location", "priority"]

    def validate_title(self, value):
        value = value.strip()
        if len(value) < 8:
            raise serializers.ValidationError("Use at least 8 characters.")
        return value

    def validate_category(self, value):
        if not value.is_active:
            raise serializers.ValidationError("Select an active category.")
        return value


class AssignmentSerializer(serializers.Serializer):
    technician_id = serializers.PrimaryKeyRelatedField(
        source="technician",
        queryset=User.objects.filter(is_active=True, is_staff=True),
    )


class ResolutionSerializer(serializers.Serializer):
    work_notes = serializers.CharField(min_length=5, max_length=5000, trim_whitespace=True)

class RequestSummarySerializer(serializers.Serializer):
    total = serializers.IntegerField()
    open = serializers.IntegerField()
    assigned = serializers.IntegerField()
    in_progress = serializers.IntegerField()
    resolved = serializers.IntegerField()
    closed = serializers.IntegerField() 

class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate_current_password(self, value):
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {"confirm_password": ["Passwords do not match."]}
            )
        try:
            validate_password(attrs["new_password"], user=self.context["request"].user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)})
        return attrs       