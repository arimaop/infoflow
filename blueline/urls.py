from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from salon.admin_auth import admin_login_view, admin_logout_view

urlpatterns = [
    path("admin/logout/", admin_logout_view, name="admin_logout"),
    path("admin/login/", admin_login_view),
    path("admin/", admin.site.urls),
    path("", include("salon.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
