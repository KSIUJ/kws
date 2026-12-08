"""Wdrażanie wersji, przełączanie symlinka, przywracanie i sprzątanie."""

import os

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from sites import services, storage
from sites.models import Deployment, Site
from tests.helpers import INDEX, TempSitesRootMixin, make_zip


class DeployTests(TempSitesRootMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_user("ala", password="x")
        self.site = Site.objects.create(slug="ala", owner=self.user)

    def deploy(self, body=INDEX):
        return services.deploy_upload(self.site, self.user, make_zip({"index.html": body}))

    def served_index(self):
        return (self.root / "ala" / "current" / "index.html").read_bytes()

    def test_upload_activates(self):
        d = self.deploy(b"v1")
        self.assertEqual(d.status, Deployment.Status.READY)
        self.site.refresh_from_db()
        self.assertEqual(self.site.active_deployment, d)
        self.assertEqual(storage.active_deployment_id("ala"), d.pk)
        self.assertEqual(self.served_index(), b"v1")
        # Względny symlink: nginx montuje ten katalog pod inną ścieżką niż aplikacja.
        self.assertFalse(os.path.isabs(os.readlink(self.root / "ala" / "current")))

    def test_new_version_and_rollback(self):
        v1 = self.deploy(b"v1")
        self.deploy(b"v2")
        self.assertEqual(self.served_index(), b"v2")
        services.activate_deployment(v1)
        self.assertEqual(self.served_index(), b"v1")
        self.assertEqual(storage.active_deployment_id("ala"), v1.pk)

    def test_bad_upload_keeps_current_version(self):
        self.deploy(b"v1")
        bad = services.deploy_upload(self.site, self.user, make_zip({"x.php": b""}))
        self.assertEqual(bad.status, Deployment.Status.FAILED)
        self.assertIn("Niedozwolony", bad.error)
        self.assertEqual(self.served_index(), b"v1")

    @override_settings(KWS_KEEP_DEPLOYMENTS=2)
    def test_prune_old_versions(self):
        old = [self.deploy() for _ in range(3)]
        latest = self.deploy()
        statuses = [Deployment.objects.get(pk=d.pk).status for d in old]
        self.assertEqual(statuses, ["pruned", "pruned", "ready"])
        self.assertFalse(storage.deployment_dir("ala", old[0].pk).exists())
        self.assertTrue(storage.deployment_dir("ala", old[2].pk).exists())
        self.assertTrue(storage.deployment_dir("ala", latest.pk).exists())

    def test_cannot_activate_failed(self):
        bad = services.deploy_upload(self.site, self.user, make_zip({}))
        with self.assertRaises(ValueError):
            services.activate_deployment(bad)
