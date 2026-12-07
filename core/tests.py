from django.test import TestCase


class HomeTests(TestCase):
    def test_home_ok(self):
        response = self.client.get("/")
        self.assertContains(response, "CELOWO ZEPSUTY TEST")


class HealthzTests(TestCase):
    def test_healthz_ok(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
