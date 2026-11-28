from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from requests_app.models import Category, Comment, ServiceRequest, WorkOrder


class ServiceRequestApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.other = User.objects.create_user("other", password="pass12345")
        self.staff = User.objects.create_user(
            "staff", password="pass12345", is_staff=True
        )
        self.category = Category.objects.create(name="ICT Support", is_active=True)
        self.item = ServiceRequest.objects.create(
            requester=self.owner,
            category=self.category,
            title="Laboratory computer cannot start",
            description="The workstation has no power indication.",
            location="Software Laboratory",
            priority=4,
        )
        self.list_url = reverse("service-request-list")
        self.detail_url = reverse("service-request-detail", args=[self.item.id])

    def test_anonymous_user_cannot_list_requests(self):
        response = self.client.get(self.list_url)
        self.assertIn(response.status_code, {
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        })

    def test_owner_can_retrieve_request(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(self.item.id))

    def test_other_requester_receives_not_found(self):
        self.client.force_authenticate(self.other)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_create_ignores_server_owned_fields(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.list_url, {
            "category": self.category.id,
            "title": "Projector loses signal repeatedly",
            "description": "HDMI signal disappears after ten minutes.",
            "location": "Room B12",
            "priority": 3,
            "requester": self.other.id,
            "status": "resolved",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        created = ServiceRequest.objects.get(id=response.data["id"])
        self.assertEqual(created.requester, self.owner)
        self.assertEqual(created.status, ServiceRequest.Status.OPEN)

    def test_invalid_create_returns_400_and_creates_nothing(self):
        self.client.force_authenticate(self.owner)
        before = ServiceRequest.objects.count()
        response = self.client.post(self.list_url, {
            "category": self.category.id,
            "title": "PC",
            "priority": 9,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("title", response.data)
        self.assertEqual(ServiceRequest.objects.count(), before)

    def test_owner_can_add_comment(self):
        self.client.force_authenticate(self.owner)
        url = reverse("service-request-add-comment", args=[self.item.id])
        response = self.client.post(url, {"body": "Cable checked."}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        comment = Comment.objects.get(service_request=self.item)
        self.assertEqual(comment.author, self.owner)

    def test_list_contains_only_current_user_items(self):
        ServiceRequest.objects.create(
            requester=self.other, category=self.category,
            title="Other user request record",
            description="This record must not appear for the owner.",
            location="Room C10", priority=1,
        )
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.list_url)
        returned_ids = {row["id"] for row in response.data["results"]}
        self.assertIn(str(self.item.id), returned_ids)
        self.assertEqual(len(returned_ids), 1)

    def test_status_filter(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.list_url, {"status": "open"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["results"])
        self.assertTrue(all(row["status"] == "open" for row in response.data["results"]))

    def test_non_staff_assignment_returns_403_and_creates_no_work_order(self):
        self.client.force_authenticate(self.owner)
        url = reverse("service-request-assign", args=[self.item.id])
        response = self.client.post(url, {"technician_id": self.staff.id}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(WorkOrder.objects.count(), 0)

    def test_staff_assignment_creates_work_order_and_sets_assigned(self):
        self.client.force_authenticate(self.staff)
        url = reverse("service-request-assign", args=[self.item.id])
        response = self.client.post(url, {"technician_id": self.staff.id}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "assigned")
        self.assertEqual(WorkOrder.objects.filter(service_request=self.item).count(), 1)

    def test_assigned_technician_can_resolve_through_service(self):
        work_order = WorkOrder.objects.create(
            service_request=self.item, technician=self.staff
        )
        self.item.status = ServiceRequest.Status.ASSIGNED
        self.item.save(update_fields=["status", "updated_at"])

        self.client.force_authenticate(self.staff)
        url = reverse("service-request-resolve", args=[self.item.id])
        response = self.client.post(
            url, {"work_notes": "Replaced the HDMI cable."}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.item.refresh_from_db()
        work_order.refresh_from_db()
        self.assertEqual(self.item.status, ServiceRequest.Status.RESOLVED)
        self.assertIsNotNone(self.item.resolved_at)
        self.assertEqual(work_order.work_notes, "Replaced the HDMI cable.")
        self.assertIsNotNone(work_order.completed_at)