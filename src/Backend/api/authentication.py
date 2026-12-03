# Week 12 - Amina: login tokens with an expiry time.
# Before, a token worked forever: a token copied from a shared computer or from localStorage stayed valid
# until the user logged out. Now a token is accepted for TOKEN_TTL_HOURS (24 by default, see settings.py)
# after login; after that the server deletes it and answers 401, and the site sends the user to the login page.
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import AuthenticationFailed

EXPIRED_MESSAGE = 'Your session has expired. Please log in again.'


def token_lifetime():
    return timedelta(hours=settings.TOKEN_TTL_HOURS)


def is_expired(token):
    return token.created < timezone.now() - token_lifetime()


def issue_token(user):
    """Token for login/registration: the existing one if it is still valid, otherwise a new one."""
    token = Token.objects.filter(user=user).first()
    if token is not None and is_expired(token):
        token.delete()
        token = None
    if token is None:
        token = Token.objects.create(user=user)
    return token


def expires_at(token):
    return token.created + token_lifetime()


class ExpiringTokenAuthentication(TokenAuthentication):
    """The standard "Authorization: Token ..." check + the expiry time."""

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if is_expired(token):
            token.delete()
            raise AuthenticationFailed(EXPIRED_MESSAGE)
        set_audit_user(user.username)
        return user, token


# Week 13 - Amina: "who changed it" for the change history (table appointment_audit).
# The database trigger reads the setting app.user; here it gets the email of the logged-in user.
# AuditUserMiddleware clears it after the request, so a reused connection never keeps the previous user.
def set_audit_user(email):
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.user', %s, false)", [email])
    connection.audit_user_set = True


def clear_audit_user():
    if getattr(connection, 'audit_user_set', False) and connection.connection is not None:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.user', '', false)")
    connection.audit_user_set = False


class AuditUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            return self.get_response(request)
        finally:
            clear_audit_user()
