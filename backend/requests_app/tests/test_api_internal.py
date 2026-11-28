from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from requests_app.models import Category, Comment, ServiceRequest


class InternalCommentApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.staff = User.objects.create_user("staff", password="pass12345", is_staff=True)
        category = Category.objects.create(name="ICT Support", is_active=True)
        self.item = ServiceRequest.objects.create(
            requester=self.owner, category=category,
            title="Laboratory computer cannot start",
            description="No power indicator.", location="Lab", priority=3,
        )
        self.url = reverse("service-request-add-internal-comment", args=[self.item.id])
        self.detail_url = reverse("service-request-detail", args=[self.item.id])

    def test_staff_can_add_internal_comment(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(self.url, {"body": "Check the power supply."}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        comment = Comment.objects.get(service_request=self.item)
        self.assertTrue(comment.is_internal)
        self.assertEqual(comment.author, self.staff)

    def test_client_cannot_set_author_or_internal_flag(self):
        self.client.force_authenticate(self.staff)
        self.client.post(self.url, {
            "body": "Check the power supply.",
            "is_internal": False,
            "author": self.owner.id,
        }, format="json")
        comment = Comment.objects.get(service_request=self.item)
        self.assertTrue(comment.is_internal)
        self.assertEqual(comment.author, self.staff)

    def test_requester_cannot_add_internal_comment(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url, {"body": "Trying to post."}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Comment.objects.count(), 0)

    def test_internal_comment_hidden_from_requester_but_visible_to_staff(self):
        Comment.objects.create(service_request=self.item, author=self.staff,
                               body="Internal note text", is_internal=True)
        Comment.objects.create(service_request=self.item, author=self.staff,
                               body="Public reply text", is_internal=False)

        self.client.force_authenticate(self.owner)
        owner_bodies = [c["body"] for c in self.client.get(self.detail_url).data["comments"]]
        self.assertEqual(owner_bodies, ["Public reply text"])

        self.client.force_authenticate(self.staff)
        staff_bodies = [c["body"] for c in self.client.get(self.detail_url).data["comments"]]
        self.assertEqual(sorted(staff_bodies), ["Internal note text", "Public reply text"])