from django.conf import settings


def kws(request):
    """Dane potrzebne każdej stronie: licznik stron w menu i początek adresu stron."""
    context = {
        # "http://personal.localhost:8080/{slug}/" -> "personal.localhost:8080/"
        "sites_prefix": settings.KWS_SITES_URL.split("{slug}")[0].split("://", 1)[-1],
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        context["nav_site_count"] = user.sites.count()
    return context
