from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from requests_app.models import Category, ServiceRequest, WorkOrder


class AssignedToMeTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.tech1 = User.objects.create_user("tech1", password="pass12345", is_staff=True)
        self.tech2 = User.objects.create_user("tech2", password="pass12345", is_staff=True)
        category = Category.objects.create(name="ICT Support", is_active=True)

        def make(title):
            return ServiceRequest.objects.create(
                requester=self.owner, category=category, title=title,
                description="Synthetic.", location="Lab", priority=3,
            )

        self.item1 = make("Assigned to tech one")
        self.item2 = make("Assigned to tech two")
        self.item3 = make("Not assigned to anyone")
        WorkOrder.objects.create(service_request=self.item1, technician=self.tech1)
        WorkOrder.objects.create(service_request=self.item2, technician=self.tech2)
        self.url = reverse("service-request-assigned-to-me")

    def titles(self, user):
        self.client.force_authenticate(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return [row["title"] for row in response.data["results"]]

    def test_technician_sees_only_own_assignments(self):
        self.assertEqual(self.titles(self.tech1), ["Assigned to tech one"])
        self.assertEqual(self.titles(self.tech2), ["Assigned to tech two"])

    def test_staff_with_no_assignments_gets_empty_list(self):
        admin = get_user_model().objects.create_user("idle", password="pass12345", is_staff=True)
        self.assertEqual(self.titles(admin), [])

    def test_requester_is_forbidden(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)

    def test_anonymous_is_rejected(self):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)