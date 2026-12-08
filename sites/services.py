"""Operacje na stronach, które łączą bazę (metadane) z plikami na dysku."""

import logging

from django.conf import settings
from django.db import transaction

from . import storage
from .models import Deployment, Site

logger = logging.getLogger(__name__)


def deploy_upload(site: Site, user, fileobj) -> Deployment:
    """Rozpakowuje wgrany ZIP jako nową wersję i od razu ją aktywuje.

    Zwraca wersję ze statusem READY albo FAILED (powód w `error`).
    """
    deployment = Deployment.objects.create(site=site, created_by=user)
    try:
        result = storage.extract_archive(fileobj, storage.deployment_dir(site.slug, deployment.pk))
    except storage.BadArchive as exc:
        _mark_failed(deployment, str(exc))
        return deployment
    except Exception:
        _mark_failed(deployment, "Błąd serwera podczas rozpakowywania.")
        raise

    deployment.status = Deployment.Status.READY
    deployment.file_count = result.file_count
    deployment.size_bytes = result.size_bytes
    deployment.save(update_fields=["status", "file_count", "size_bytes"])
    logger.info("Strona %s: wgrana wersja #%s (%s B)", site.slug, deployment.pk, result.size_bytes)

    activate_deployment(deployment)
    prune_deployments(site)
    return deployment


def activate_deployment(deployment: Deployment) -> None:
    """Ustawia wersję jako aktywną: symlink na dysku i wskaźnik w bazie."""
    if deployment.status != Deployment.Status.READY:
        raise ValueError(f"Wersja #{deployment.pk} nie jest gotowa ({deployment.status}).")
    with transaction.atomic():
        # Blokada wiersza: dwa równoległe wdrożenia nie rozjadą symlinka i bazy.
        site = Site.objects.select_for_update().get(pk=deployment.site_id)
        storage.activate(site.slug, deployment.pk)
        site.active_deployment = deployment
        site.save(update_fields=["active_deployment"])


def prune_deployments(site: Site) -> None:
    """Zostawia na dysku KWS_KEEP_DEPLOYMENTS gotowych wersji (łącznie z aktywną)."""
    site.refresh_from_db(fields=["active_deployment"])
    old = (
        site.deployments.filter(status=Deployment.Status.READY)
        .exclude(pk=site.active_deployment_id)
        .order_by("-created_at", "-pk")[max(settings.KWS_KEEP_DEPLOYMENTS - 1, 0) :]
    )
    for deployment in old:
        storage.remove_deployment(site.slug, deployment.pk)
        deployment.status = Deployment.Status.PRUNED
        deployment.save(update_fields=["status"])


def _mark_failed(deployment: Deployment, message: str) -> None:
    deployment.status = Deployment.Status.FAILED
    deployment.error = message
    deployment.save(update_fields=["status", "error"])
    logger.info("Strona %s: odrzucona wersja #%s: %s", deployment.site.slug, deployment.pk, message)
