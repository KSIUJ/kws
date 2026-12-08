from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services
from .forms import SiteForm, UploadForm
from .models import Deployment, Site


def _own_site(request, slug: str) -> Site:
    # Cudza strona to 404, a nie 403: nie zdradzamy, że taki adres istnieje.
    return get_object_or_404(Site, slug=slug, owner=request.user)


@login_required
def dashboard(request):
    sites = request.user.sites.select_related("active_deployment")
    can_create = sites.count() < settings.KWS_MAX_SITES_PER_USER
    return render(
        request,
        "sites/dashboard.html",
        {"sites": sites, "can_create": can_create, "max_sites": settings.KWS_MAX_SITES_PER_USER},
    )


@login_required
def site_create(request):
    if request.user.sites.count() >= settings.KWS_MAX_SITES_PER_USER:
        messages.error(request, f"Limit stron na osobę: {settings.KWS_MAX_SITES_PER_USER}.")
        return redirect("sites:dashboard")

    form = SiteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        site = form.save(commit=False)
        site.owner = request.user
        site.save()
        messages.success(request, f"Utworzono stronę {site.slug}. Wgraj pierwszą wersję.")
        return redirect(site)
    return render(request, "sites/site_form.html", {"form": form})


@login_required
def site_detail(request, slug):
    site = _own_site(request, slug)
    return render(
        request,
        "sites/site_detail.html",
        {
            "site": site,
            "form": UploadForm(),
            "deployments": site.deployments.select_related("created_by")[:20],
            "max_upload": settings.KWS_MAX_UPLOAD_BYTES,
            "max_site": settings.KWS_MAX_SITE_BYTES,
        },
    )


@login_required
@require_POST
def site_upload(request, slug):
    site = _own_site(request, slug)
    form = UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        for error in form.errors.get("archive", ["Niepoprawny formularz."]):
            messages.error(request, error)
        return redirect(site)

    deployment = services.deploy_upload(site, request.user, form.cleaned_data["archive"])
    if deployment.status == Deployment.Status.READY:
        messages.success(request, f"Wersja #{deployment.pk} jest już online.")
    else:
        messages.error(request, f"Archiwum odrzucone: {deployment.error}")
    return redirect(site)


@login_required
@require_POST
def deployment_activate(request, slug, pk):
    site = _own_site(request, slug)
    deployment = get_object_or_404(site.deployments, pk=pk, status=Deployment.Status.READY)
    services.activate_deployment(deployment)
    messages.success(request, f"Przywrócono wersję #{deployment.pk}.")
    return redirect(site)
