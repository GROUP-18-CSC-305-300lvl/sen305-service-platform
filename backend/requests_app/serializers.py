from django.contrib.auth import get_user_model
from rest_framework import serializers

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
    comments = CommentSerializer(many=True, read_only=True)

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