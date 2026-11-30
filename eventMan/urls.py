"""Root URL configuration and custom HTTP error handlers for EventMan."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path

handler400 = "events.views.errors.bad_request_view"
handler403 = "events.views.errors.permission_denied_view"
handler404 = "events.views.errors.page_not_found_view"
handler500 = "events.views.errors.server_error_view"

urlpatterns: list[URLPattern | URLResolver] = [
    path("admin/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("", include("events.urls")),
]

if settings.DEBUG:
    if not settings.CLOUDINARY_URL:
        urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns.append(path("__debug__/", include("debug_toolbar.urls")))
