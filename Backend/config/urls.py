"""All API URLs start with /api/ (see api/urls.py)."""

from django.urls import path, include

urlpatterns = [
    path('api/', include('api.urls')),
]

# Week 14 - Amina: unknown address and unexpected error -> JSON {"detail": ...} (only when DJANGO_DEBUG=0)
handler404 = 'api.errors.not_found'
handler500 = 'api.errors.server_error'
