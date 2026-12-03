# Week 12 - Amina: the Django app runs as the limited database role clinic_app (database/03_roles.sql).
# The Django tables (logins, tokens) are created by "python manage.py migrate" AFTER 03_roles.sql,
# so clinic_app gets its rights on them here. Called by "python manage.py setup_roles" (run as postgres).
from django.db import connection

APP_ROLE = 'clinic_app'

# the site changes these: registration, login token, log out (deletes the token), password change
READ_WRITE = ['auth_user', 'auth_user_groups', 'authtoken_token']
# the site only reads these (roles, Django bookkeeping)
READ_ONLY = ['auth_group', 'auth_permission', 'auth_group_permissions', 'auth_user_user_permissions',
             'django_content_type', 'django_migrations']


def app_role_exists():
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', [APP_ROLE])
        return cursor.fetchone() is not None


def grant_django_tables():
    """Give clinic_app the rights on the Django tables. Returns False if the role does not exist yet."""
    if not app_role_exists():
        return False
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        existing = {row[0] for row in cursor.fetchall()}
        for table in READ_WRITE:
            if table in existing:
                cursor.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON {quote(table)} TO {APP_ROLE}')
        for table in READ_ONLY:
            if table in existing:
                cursor.execute(f'GRANT SELECT ON {quote(table)} TO {APP_ROLE}')
        # ids of new users and group links
        cursor.execute(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}')
    return True
