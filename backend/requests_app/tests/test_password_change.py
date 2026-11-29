from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken


class PasswordChangeTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user("requester1", password="OldPass-4821")
        self.url = reverse("change-password")
        self.client.force_authenticate(self.user)

    def tearDown(self):
        cache.clear()

    def payload(self, **overrides):
        data = {
            "current_password": "OldPass-4821",
            "new_password": "BrandNew-9173-xyz",
            "confirm_password": "BrandNew-9173-xyz",
        }
        data.update(overrides)
        return data

    def test_wrong_current_password_is_rejected(self):
        response = self.client.post(self.url, self.payload(current_password="nope"), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("current_password", response.data)

    def test_mismatched_confirmation_is_rejected(self):
        response = self.client.post(self.url, self.payload(confirm_password="different"), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("confirm_password", response.data)

    def test_weak_password_is_rejected(self):
        response = self.client.post(self.url, self.payload(
            new_password="12345678", confirm_password="12345678"), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("new_password", response.data)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("OldPass-4821"))

    def test_success_hashes_password_and_revokes_refresh_tokens(self):
        refresh = str(RefreshToken.for_user(self.user))
        response = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("BrandNew-9173-xyz"))
        self.assertNotEqual(self.user.password, "BrandNew-9173-xyz")

        replay = self.client.post(
            reverse("token-refresh"), {"refresh": refresh}, format="json"
        )
        self.assertEqual(replay.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_old_password_no_longer_logs_in(self):
        self.client.post(self.url, self.payload(), format="json")
        self.client.force_authenticate(None)
        old = self.client.post(reverse("token-obtain"), {
            "username": "requester1", "password": "OldPass-4821"}, format="json")
        new = self.client.post(reverse("token-obtain"), {
            "username": "requester1", "password": "BrandNew-9173-xyz"}, format="json")
        self.assertEqual(old.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(new.status_code, status.HTTP_200_OK)

    def test_requires_authentication(self):
        self.client.force_authenticate(None)
        response = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)