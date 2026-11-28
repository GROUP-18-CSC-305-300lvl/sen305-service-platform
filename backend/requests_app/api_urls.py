from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api_views import ServiceRequestViewSet
from .api_views import CategoryViewSet, ServiceRequestViewSet

router = DefaultRouter()
router.register("requests", ServiceRequestViewSet, basename="service-request")
router.register("categories", CategoryViewSet, basename="category")

urlpatterns = [
    path("", include(router.urls)),
]