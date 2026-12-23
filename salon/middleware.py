from django.utils.cache import add_never_cache_headers

# Личные страницы не должны открываться из кэша кнопкой «Назад» после выхода.
PRIVATE_PREFIXES = ("/admin/", "/account", "/checkout", "/order/", "/cart", "/warehouse", "/analytics")


class AdminNoCacheMiddleware:
    """Запрещает кэшировать админку и личные страницы."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith(PRIVATE_PREFIXES):
            add_never_cache_headers(response)
            response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0, private"
            response["Pragma"] = "no-cache"
        return response
