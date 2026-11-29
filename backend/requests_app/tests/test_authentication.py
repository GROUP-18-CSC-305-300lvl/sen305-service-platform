from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken


class JwtAuthenticationTests(APITestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user(username="requester1", password="pass12345")
        self.token_url = reverse("token-obtain")
        self.refresh_url = reverse("token-refresh")
        self.me_url = reverse("current-user")
        self.logout_url = reverse("api-logout")
        self.list_url = reverse("service-request-list")

    def tearDown(self):
        cache.clear()

    def login(self):
        return self.client.post(self.token_url, {
            "username": "requester1", "password": "pass12345",
        }, format="json")

    def test_valid_login_returns_token_pair(self):
        response = self.login()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_invalid_password_is_rejected(self):
        response = self.client.post(self.token_url, {
            "username": "requester1", "password": "wrong",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_protected_endpoint_requires_token(self):
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_access_token_identifies_current_user(self):
        access = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "requester1")

    def test_refresh_token_is_not_accepted_as_bearer(self):
        refresh = str(RefreshToken.for_user(self.user))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh}")
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_token_contains_only_safe_claims(self):
        payload = AccessToken(self.login().data["access"]).payload
        self.assertEqual(payload["username"], "requester1")
        self.assertFalse(payload["is_staff"])
        self.assertIn("user_id", payload)
        self.assertNotIn("password", payload)
        self.assertNotIn("email", payload)

    def test_refresh_issues_new_tokens(self):
        refresh = str(RefreshToken.for_user(self.user))
        response = self.client.post(self.refresh_url, {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_rotation_blacklists_the_old_refresh_token(self):
        old = str(RefreshToken.for_user(self.user))
        first = self.client.post(self.refresh_url, {"refresh": old}, format="json")
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        replay = self.client.post(self.refresh_url, {"refresh": old}, format="json")
        self.assertEqual(replay.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_blacklists_refresh_token(self):
        refresh = RefreshToken.for_user(self.user)
        access = str(refresh.access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        response = self.client.post(self.logout_url, {"refresh": str(refresh)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.client.credentials()
        retry = self.client.post(self.refresh_url, {"refresh": str(refresh)}, format="json")
        self.assertEqual(retry.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_requires_refresh_field(self):
        access = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        response = self.client.post(self.logout_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_current_user_role_for_each_account_type(self):
        User = get_user_model()
        technician = User.objects.create_user("technician1", password="pass12345", is_staff=True)
        admin = User.objects.create_superuser("admin1", password="pass12345")
        expected = {self.user: "requester", technician: "technician", admin: "administrator"}
        for user, role in expected.items():
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(self.me_url).data["role"], role)

    def test_login_is_throttled_after_five_attempts(self):
        codes = []
        for _ in range(6):
            response = self.client.post(self.token_url, {
                "username": "requester1", "password": "wrong-password",
            }, format="json")
            codes.append(response.status_code)
        self.assertEqual(codes[:5], [status.HTTP_401_UNAUTHORIZED] * 5)
        self.assertEqual(codes[5], status.HTTP_429_TOO_MANY_REQUESTS)

    def test_cors_allows_listed_origin_only(self):
        allowed = self.client.options(
            self.list_url,
            HTTP_ORIGIN="http://127.0.0.1:5500",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        )
        self.assertEqual(allowed["Access-Control-Allow-Origin"], "http://127.0.0.1:5500")
        blocked = self.client.options(
            self.list_url,
            HTTP_ORIGIN="http://unapproved.example",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        )
        self.assertFalse(blocked.has_header("Access-Control-Allow-Origin"))