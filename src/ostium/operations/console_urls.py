"""Aurora console URL routing."""

from django.urls import path

from . import console_views

app_name = "console"

urlpatterns = [
    path("", console_views.dashboard, name="dashboard"),
    path("users/", console_views.users, name="users"),
    path("users/bulk/", console_views.users_bulk, name="users_bulk"),
    path("users/new/", console_views.user_create, name="user_create"),
    path("users/import/", console_views.user_import, name="user_import"),
    path("users/export/", console_views.users_export, name="users_export"),
    path("users/<uuid:user_id>/subscription-check/", console_views.subscription_check, name="subscription_check"),
    path("users/<uuid:user_id>/traffic/", console_views.user_traffic_export, name="user_traffic_export"),
    path("users/<uuid:user_id>/", console_views.user_detail, name="user_detail"),
    path("inbounds/", console_views.inbounds, name="inbounds"),
    path("inbounds/health/", console_views.inbound_health, name="inbound_health"),
    path("subscriptions/", console_views.subscriptions, name="subscriptions"),
    path("connections/", console_views.connections, name="connections"),
    path("certificates/", console_views.certificates, name="certificates"),
    path("certificates/import/", console_views.certificate_import, name="certificate_import"),
    path("logs/", console_views.logs, name="logs"),
    path("jobs/", console_views.jobs, name="jobs"),
    path("system/", console_views.system, name="system"),
    path("system/backups/<uuid:backup_id>/", console_views.backup_detail, name="backup_detail"),
    path("system/backups/<uuid:backup_id>/download/", console_views.backup_download, name="backup_download"),
    path("system/backups/<uuid:backup_id>/copy/", console_views.backup_copy, name="backup_copy"),
    path("system/backups/<uuid:backup_id>/delete/", console_views.backup_delete, name="backup_delete"),
    path("settings/", console_views.settings_view, name="settings"),
    path("audit/", console_views.audit, name="audit"),
    path("api-keys/", console_views.api_keys, name="api_keys"),
    path("alerts/<int:alert_id>/ack/", console_views.alert_ack, name="alert_ack"),
]
