from django.urls import path

from . import views

app_name = "salon"

urlpatterns = [
    path("", views.catalog, name="catalog"),
    path("product/<int:product_id>/", views.product_detail, name="product"),
    path("services/", views.services_page, name="services"),
    path("about/", views.about, name="about"),
    path("delivery/", views.delivery, name="delivery"),
    path("legal/", views.legal, name="legal"),
    # корзина
    path("cart/", views.cart_view, name="cart"),
    path("cart/add/product/<int:product_id>/", views.cart_add_product, name="cart_add_product"),
    path("cart/add/service/<int:service_id>/", views.cart_add_service, name="cart_add_service"),
    path("cart/update/<str:key>/", views.cart_update, name="cart_update"),
    path("cart/remove/<str:key>/", views.cart_remove, name="cart_remove"),
    path("cart/clear/", views.cart_clear, name="cart_clear"),
    # оформление и заказы
    path("checkout/", views.checkout, name="checkout"),
    path("order/<str:number>/", views.order_detail, name="order_detail"),
    path("order/<str:number>/cancel/", views.order_cancel, name="order_cancel"),
    # учётная запись покупателя
    path("account/", views.profile, name="profile"),
    path("account/register/", views.register, name="register"),
    path("account/login/", views.SiteLoginView.as_view(), name="login"),
    path("account/logout/", views.logout_view, name="logout"),
    path("account/password/", views.SitePasswordChangeView.as_view(), name="password"),
    # только для сотрудников
    path("warehouse/", views.warehouse, name="warehouse"),
    path("analytics/", views.analytics, name="analytics"),
]
