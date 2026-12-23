from django.conf import settings

from .cart import SESSION_KEY


def site(request):
    cart = request.session.get(SESSION_KEY) if hasattr(request, "session") else None
    count = sum(item.get("q", 0) for item in cart.values()) if isinstance(cart, dict) else 0
    return {"shop": settings.SHOP, "cart_count": count}
