# Week 14 - Amina: JSON instead of Django's HTML error pages.
# Django uses these only when DJANGO_DEBUG=0 (on Render). With DEBUG on, the usual debug pages stay.
# The frontend always gets {"detail": "..."} and can show the text, never an HTML page.
from django.http import JsonResponse


def not_found(request, exception=None):
    return JsonResponse({'detail': 'This address does not exist in the API.'}, status=404)


def server_error(request):
    return JsonResponse({'detail': 'Something went wrong on the server. Please try again in a minute.'}, status=500)
