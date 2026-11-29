from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from requests_app.models import Category, Comment, ServiceRequest, WorkOrder


class PermissionMatrixTests(APITestCase):
    LIST_VISIBLE = {"requester1": True, "requester2": False, "technician1": True}
    DETAIL = {"requester1": 200, "requester2": 404, "technician1": 200}
    COMMENT = {"requester1": 201, "requester2": 404, "technician1": 201}
    ASSIGN = {"requester1": 403, "requester2": 403, "technician1": 200}
    RESOLVE = {"requester1": 403, "requester2": 404, "technician1": 200}

    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.users = {
            "requester1": User.objects.create_user("requester1", password="pass12345"),
            "requester2": User.objects.create_user("requester2", password="pass12345"),
            "technician1": User.objects.create_user(
                "technician1", password="pass12345", is_staff=True
            ),
        }
        self.category = Category.objects.create(name="ICT Support", is_active=True)

    def tearDown(self):
        cache.clear()

    def as_user(self, role):
        self.client.force_authenticate(self.users[role])

    def make_item(self, assigned=False):
        item = ServiceRequest.objects.create(
            requester=self.users["requester1"], category=self.category,
            title="Laboratory projector loses signal",
            description="Synthetic request for permission tests.",
            location="Lab", priority=3,
        )
        if assigned:
            WorkOrder.objects.create(
                service_request=item, technician=self.users["technician1"]
            )
            item.status = ServiceRequest.Status.ASSIGNED
            item.save(update_fields=["status", "updated_at"])
        return item

    def test_list_matrix(self):
        item = self.make_item()
        for role, visible in self.LIST_VISIBLE.items():
            with self.subTest(role=role):
                self.as_user(role)
                response = self.client.get(reverse("service-request-list"))
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                ids = {row["id"] for row in response.data["results"]}
                self.assertEqual(str(item.id) in ids, visible)

    def test_detail_matrix(self):
        item = self.make_item()
        url = reverse("service-request-detail", args=[item.id])
        for role, expected in self.DETAIL.items():
            with self.subTest(role=role):
                self.as_user(role)
                self.assertEqual(self.client.get(url).status_code, expected)

    def test_comment_matrix(self):
        for role, expected in self.COMMENT.items():
            with self.subTest(role=role):
                item = self.make_item()
                url = reverse("service-request-add-comment", args=[item.id])
                self.as_user(role)
                response = self.client.post(url, {"body": "Checked the cable."}, format="json")
                self.assertEqual(response.status_code, expected)
                created = Comment.objects.filter(service_request=item).count()
                self.assertEqual(created, 1 if expected == 201 else 0)

    def test_assign_matrix(self):
        technician = self.users["technician1"]
        for role, expected in self.ASSIGN.items():
            with self.subTest(role=role):
                item = self.make_item()
                url = reverse("service-request-assign", args=[item.id])
                self.as_user(role)
                response = self.client.post(url, {"technician_id": technician.id}, format="json")
                self.assertEqual(response.status_code, expected)
                item.refresh_from_db()
                orders = WorkOrder.objects.filter(service_request=item).count()
                if expected == 200:
                    self.assertEqual(orders, 1)
                    self.assertEqual(item.status, ServiceRequest.Status.ASSIGNED)
                else:
                    self.assertEqual(orders, 0)
                    self.assertEqual(item.status, ServiceRequest.Status.OPEN)

    def test_resolve_matrix(self):
        for role, expected in self.RESOLVE.items():
            with self.subTest(role=role):
                item = self.make_item(assigned=True)
                url = reverse("service-request-resolve", args=[item.id])
                self.as_user(role)
                response = self.client.post(
                    url, {"work_notes": "Replaced the cable and tested it."}, format="json"
                )
                self.assertEqual(response.status_code, expected)
                item.refresh_from_db()
                order = WorkOrder.objects.get(service_request=item)
                if expected == 200:
                    self.assertEqual(item.status, ServiceRequest.Status.RESOLVED)
                    self.assertIsNotNone(item.resolved_at)
                    self.assertIsNotNone(order.completed_at)
                else:
                    self.assertEqual(item.status, ServiceRequest.Status.ASSIGNED)
                    self.assertIsNone(item.resolved_at)
                    self.assertIsNone(order.completed_at)

    def test_requester_cannot_reach_staff_actions_by_direct_calls(self):
        item = self.make_item()
        technician = self.users["technician1"]
        self.as_user("requester1")

        responses = [
            self.client.get(reverse("service-request-assigned-to-me")),
            self.client.post(
                reverse("service-request-assign", args=[item.id]),
                {"technician_id": technician.id}, format="json"),
            self.client.post(
                reverse("service-request-add-internal-comment", args=[item.id]),
                {"body": "Direct call attempt."}, format="json"),
        ]
        for response in responses:
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        item.refresh_from_db()
        self.assertEqual(item.status, ServiceRequest.Status.OPEN)
        self.assertEqual(WorkOrder.objects.count(), 0)
        self.assertEqual(Comment.objects.count(), 0)