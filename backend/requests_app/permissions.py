from rest_framework.permissions import BasePermission
from .models import WorkOrder


class IsRequestOwnerOrStaff(BasePermission):
    message = "You do not have access to this service request."

    def has_object_permission(self, request, view, obj):
        if request.user.is_staff:
            return True
        return obj.requester_id == request.user.id


class IsStaffForWorkflowActions(BasePermission):
    message = "Staff access is required."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)

class IsStaffUser(BasePermission):
    message = "Staff access is required."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_staff
        )


class IsAssignedTechnicianOrStaff(BasePermission):
    message = "Only the assigned technician or staff may resolve this request."

    def has_object_permission(self, request, view, obj):
        if request.user.is_staff:
            return True
        return WorkOrder.objects.filter(
            service_request=obj, technician_id=request.user.id
        ).exists()    