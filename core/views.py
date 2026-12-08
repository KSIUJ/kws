from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render

from sites.models import Deployment, Site


def home(request):
    stats = {
        "online": Site.objects.filter(active_deployment__isnull=False).count(),
        "deployments": Deployment.objects.exclude(status=Deployment.Status.FAILED).count(),
    }
    return render(request, "core/home.html", {"stats": stats})


def healthz(request):
    """Healthcheck dla Dockera i CI: 200 tylko wtedy, gdy
    aplikacja wstała i ma połączenie z bazą."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"status": "error", "db": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})
