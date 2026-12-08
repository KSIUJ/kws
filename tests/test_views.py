"""Panel stron: logowanie, tworzenie, upload, uprawnienia."""

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from sites.models import Site
from tests.helpers import INDEX, TempSitesRootMixin, make_zip


class ViewTests(TempSitesRootMixin, TestCase):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.ala = User.objects.create_user("ala", password="x")
        self.bob = User.objects.create_user("bob", password="x")
        self.client.force_login(self.ala)

    def upload(self, slug, files):
        archive = SimpleUploadedFile("site.zip", make_zip(files).getvalue(), content_type="application/zip")
        return self.client.post(f"/panel/{slug}/upload/", {"archive": archive}, follow=True)

    def test_login_required(self):
        self.client.logout()
        response = self.client.get("/panel/")
        self.assertRedirects(response, "/login/?next=/panel/")

    def test_login_page(self):
        self.client.logout()
        self.assertContains(self.client.get("/login/"), "Logowanie")

    def test_create_and_upload(self):
        response = self.client.post("/panel/new/", {"slug": "moja-strona"}, follow=True)
        self.assertContains(response, "Utworzono stronę moja-strona")
        response = self.upload("moja-strona", {"index.html": INDEX})
        self.assertContains(response, "jest już online")
        self.assertContains(response, "http://personal.localhost:8080/moja-strona/")
        self.assertEqual((self.root / "moja-strona" / "current" / "index.html").read_bytes(), INDEX)

    def test_rejected_upload_shows_reason(self):
        Site.objects.create(slug="ala-site", owner=self.ala)
        response = self.upload("ala-site", {"index.html": INDEX, "../x.html": b""})
        self.assertContains(response, "Archiwum odrzucone")

    def test_invalid_and_reserved_slugs(self):
        for slug in ["ab", "-abc", "abc-", "ABC", "a_b", "admin", "new", "a" * 41]:
            with self.subTest(slug=slug):
                response = self.client.post("/panel/new/", {"slug": slug})
                self.assertEqual(response.status_code, 200)  # formularz z błędem
        self.assertFalse(Site.objects.exists())

    @override_settings(KWS_MAX_SITES_PER_USER=1)
    def test_site_limit(self):
        Site.objects.create(slug="pierwsza", owner=self.ala)
        response = self.client.post("/panel/new/", {"slug": "druga"}, follow=True)
        self.assertContains(response, "Limit stron")
        self.assertFalse(Site.objects.filter(slug="druga").exists())

    def test_other_users_site_is_404(self):
        site = Site.objects.create(slug="bob-site", owner=self.bob)
        self.assertEqual(self.client.get("/panel/bob-site/").status_code, 404)
        self.assertEqual(self.upload("bob-site", {"index.html": INDEX}).status_code, 404)
        self.assertFalse(site.deployments.exists())

    def test_rollback_view(self):
        site = Site.objects.create(slug="ala-site", owner=self.ala)
        self.upload("ala-site", {"index.html": b"v1"})
        self.upload("ala-site", {"index.html": b"v2"})
        v1 = site.deployments.order_by("pk").first()
        response = self.client.post(f"/panel/ala-site/deployments/{v1.pk}/activate/", follow=True)
        self.assertContains(response, f"Przywrócono wersję #{v1.pk}")
        self.assertEqual((self.root / "ala-site" / "current" / "index.html").read_bytes(), b"v1")
