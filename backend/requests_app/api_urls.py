from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api_views import ServiceRequestViewSet

router = DefaultRouter()
router.register("requests", ServiceRequestViewSet, basename="service-request")

urlpatterns = [
    path("", include(router.urls)),
]