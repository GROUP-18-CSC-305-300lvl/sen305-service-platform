from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from requests_app.models import Category, ServiceRequest


class CategoryApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("user", password="pass12345")
        Category.objects.create(name="Zebra Support", is_active=True)
        Category.objects.create(name="Alpha Support", is_active=True)
        self.inactive = Category.objects.create(name="Retired Category", is_active=False)
        self.list_url = reverse("category-list")

    def test_anonymous_cannot_list_categories(self):
        response = self.client.get(self.list_url)
        self.assertIn(response.status_code, {401, 403})

    def test_list_returns_only_active_categories_ordered_by_name(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = [row["name"] for row in response.data["results"]]
        self.assertEqual(names, ["Alpha Support", "Zebra Support"])

    def test_inactive_category_is_not_retrievable(self):
        self.client.force_authenticate(self.user)
        url = reverse("category-detail", args=[self.inactive.id])
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_post_is_not_allowed(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.list_url, {"name": "New"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertFalse(Category.objects.filter(name="New").exists())


class SummaryApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.other = User.objects.create_user("other", password="pass12345")
        self.staff = User.objects.create_user("staff", password="pass12345", is_staff=True)
        self.category = Category.objects.create(name="ICT Support", is_active=True)
        S = ServiceRequest.Status
        self.make(self.owner, S.OPEN)
        self.make(self.owner, S.ASSIGNED)
        self.make(self.other, S.RESOLVED)
        self.url = reverse("service-request-summary")

    def make(self, requester, request_status):
        extra = {}
        if request_status == ServiceRequest.Status.RESOLVED:
            extra = {"resolved_at": timezone.now(), "resolution_summary": "Fixed."}
        return ServiceRequest.objects.create(
            requester=requester, category=self.category,
            title="Synthetic request record", description="Synthetic.",
            location="Lab", priority=3, status=request_status, **extra,
        )

    def test_requires_authentication(self):
        self.assertIn(self.client.get(self.url).status_code, {401, 403})

    def test_requester_counts_cover_only_own_requests(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {
            "total": 2, "open": 1, "assigned": 1,
            "in_progress": 0, "resolved": 0, "closed": 0,
        })

    def test_staff_counts_cover_all_requests(self):
        self.client.force_authenticate(self.staff)
        response = self.client.get(self.url)
        self.assertEqual(response.data["total"], 3)
        self.assertEqual(response.data["resolved"], 1)

    def test_status_counts_add_up_to_total(self):
        self.client.force_authenticate(self.staff)
        data = self.client.get(self.url).data
        parts = sum(v for k, v in data.items() if k != "total")
        self.assertEqual(parts, data["total"])