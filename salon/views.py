from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .cart import Cart
from .forms import CheckoutForm, LoginForm, ProfileForm, RegisterForm
from .models import Category, Customer, Order, OrderItem, Product, Service
from .services import (
    build_order_message,
    cancel_order,
    contact_links,
    create_order_from_cart,
    format_money,
    get_customer_for_user,
)

SORTS = {
    "": ("Сначала по категориям", ("category__sort_order", "name")),
    "price_asc": ("Сначала дешевле", ("price", "name")),
    "price_desc": ("Сначала дороже", ("-price", "name")),
}


def _back(request, fallback):
    """Возврат на страницу, с которой пришла форма (только внутри сайта)."""
    url = request.POST.get("next", "")
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(url)
    return redirect(fallback)


# ───────────── Витрина и информационные страницы ─────────────

def catalog(request):
    products = Product.objects.filter(is_active=True).select_related("category")
    category = request.GET.get("category", "")
    condition = request.GET.get("condition", "")
    query = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "")
    if sort not in SORTS:
        sort = ""
    if category:
        products = products.filter(category__slug=category)
    if condition in Product.Condition.values:
        products = products.filter(condition=condition)
    if query:
        products = products.filter(Q(name__icontains=query) | Q(sku__icontains=query))
    return render(
        request,
        "salon/catalog.html",
        {
            "products": products.order_by(*SORTS[sort][1]),
            "categories": Category.objects.all(),
            "conditions": Product.Condition.choices,
            "sorts": [(key, value[0]) for key, value in SORTS.items()],
            "current": {"category": category, "condition": condition, "q": query, "sort": sort},
            "filtered": bool(category or condition or query),
        },
    )


def product_detail(request, product_id: int):
    product = get_object_or_404(Product.objects.select_related("category"), pk=product_id, is_active=True)
    related = (
        Product.objects.filter(is_active=True, category=product.category)
        .exclude(pk=product.pk)
        .select_related("category")[:4]
    )
    return render(request, "salon/product_detail.html", {"product": product, "related": related})


def services_page(request):
    return render(request, "salon/services.html", {"services": Service.objects.filter(is_active=True)})


def about(request):
    return render(request, "salon/about.html")


def legal(request):
    return render(request, "salon/legal.html")


def delivery(request):
    return render(request, "salon/delivery.html")


# ───────────── Корзина ─────────────

def cart_view(request):
    cart = Cart(request)
    lines = cart.lines()
    return render(
        request,
        "salon/cart.html",
        {
            "lines": lines,
            "total": sum((line.total for line in lines), Decimal("0")),
            "has_problems": any(line.problem for line in lines),
        },
    )


@require_POST
def cart_add_product(request, product_id: int):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    try:
        quantity = int(request.POST.get("quantity", "1"))
    except (TypeError, ValueError):
        messages.error(request, "Укажите количество целым числом.")
        return _back(request, "salon:catalog")
    try:
        Cart(request).add_product(product, quantity)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"«{product.name}» добавлен в корзину.")
    return _back(request, "salon:cart")


@require_POST
def cart_add_service(request, service_id: int):
    service = get_object_or_404(Service, pk=service_id, is_active=True)
    Cart(request).add_service(service, request.POST.get("note", ""))
    messages.success(request, f"Услуга «{service.name}» добавлена в корзину.")
    return _back(request, "salon:cart")


@require_POST
def cart_update(request, key: str):
    try:
        Cart(request).set_quantity(key, int(request.POST.get("quantity", "1")))
    except (TypeError, ValueError) as exc:
        text = str(exc)
        messages.error(request, text if "наличии" in text or "продажи" in text else "Укажите количество целым числом.")
    return redirect("salon:cart")


@require_POST
def cart_remove(request, key: str):
    Cart(request).remove(key)
    return redirect("salon:cart")


@require_POST
def cart_clear(request):
    Cart(request).clear()
    return redirect("salon:cart")


# ───────────── Оформление и заказы покупателя ─────────────

@never_cache
@login_required
def checkout(request):
    cart = Cart(request)
    lines = cart.lines()
    if not lines:
        messages.info(request, "Корзина пуста. Добавьте товары или услуги.")
        return redirect("salon:cart")

    customer = get_customer_for_user(request.user)
    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                with transaction.atomic():
                    customer.full_name = data["full_name"]
                    customer.phone = data["phone"]
                    customer.save(update_fields=["full_name", "phone"])
                    order = create_order_from_cart(
                        cart,
                        customer,
                        delivery_method=data["delivery_method"],
                        address=data["address"],
                        comment=data["comment"],
                    )
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("salon:cart")
            return redirect(reverse("salon:order_detail", args=[order.number]) + "?new=1")
    else:
        form = CheckoutForm(initial={"full_name": customer.full_name, "phone": customer.phone})

    return render(
        request,
        "salon/checkout.html",
        {"form": form, "lines": lines, "total": sum((line.total for line in lines), Decimal("0"))},
    )


def _own_order(request, number: str) -> Order:
    order = get_object_or_404(Order.objects.select_related("customer"), number=number)
    if order.customer.user_id != request.user.id and not request.user.is_staff:
        raise Http404("Заказ не найден")
    return order


@never_cache
@login_required
def order_detail(request, number: str):
    order = _own_order(request, number)
    message = build_order_message(order)
    return render(
        request,
        "salon/order_detail.html",
        {
            "order": order,
            "items": order.items.select_related("product__category", "service"),
            "message": message,
            "links": contact_links(message, settings.SHOP),
            "is_new": request.GET.get("new") == "1",
        },
    )


@require_POST
@login_required
def order_cancel(request, number: str):
    order = _own_order(request, number)
    try:
        cancel_order(order)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Заказ {order.number} отменён.")
    return redirect("salon:profile")


# ───────────── Учётная запись покупателя ─────────────

@never_cache
def register(request):
    if request.user.is_authenticated:
        return redirect("salon:profile")
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save(commit=False)
                user.email = form.cleaned_data["email"]
                user.save()
                Customer.objects.create(
                    user=user,
                    full_name=form.cleaned_data["full_name"],
                    phone=form.cleaned_data["phone"],
                    email=user.email,
                )
            login(request, user)  # корзина из сессии сохраняется
            messages.success(request, "Регистрация прошла успешно.")
            if next_url and url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
                return redirect(next_url)
            return redirect("salon:profile")
    else:
        form = RegisterForm()
    return render(request, "salon/account/register.html", {"form": form, "next": next_url})


class SiteLoginView(auth_views.LoginView):
    template_name = "salon/account/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return reverse("salon:profile")


@never_cache
@require_POST
def logout_view(request):
    logout(request)  # полностью очищает сессию
    response = redirect("salon:catalog")
    response["Clear-Site-Data"] = '"cache"'
    return response


@never_cache
@login_required
def profile(request):
    customer = get_customer_for_user(request.user)
    if request.method == "POST":
        form = ProfileForm(request.POST)
        if form.is_valid():
            for field in ("full_name", "phone", "email", "city"):
                setattr(customer, field, form.cleaned_data[field])
            customer.save()
            request.user.email = customer.email
            request.user.save(update_fields=["email"])
            messages.success(request, "Данные профиля сохранены.")
            return redirect("salon:profile")
    else:
        form = ProfileForm(
            initial={
                "full_name": customer.full_name,
                "phone": customer.phone,
                "email": customer.email,
                "city": customer.city,
            }
        )
    orders = customer.orders.prefetch_related("items__product", "items__service")
    return render(request, "salon/account/profile.html", {"form": form, "orders": orders, "customer": customer})


class SitePasswordChangeView(auth_views.PasswordChangeView):
    template_name = "salon/account/password.html"
    success_url = reverse_lazy("salon:profile")

    def form_valid(self, form):
        messages.success(self.request, "Пароль изменён.")
        return super().form_valid(form)


# ───────────── Разделы только для сотрудников ─────────────

@staff_member_required
def warehouse(request):
    cards = []
    stock_sum = Decimal("0")
    retail_sum = Decimal("0")
    for product in Product.objects.select_related("category"):
        stock_sum += product.stock_value
        retail_sum += product.retail_value
        cards.append(
            {
                "name": product.name,
                "sku": product.sku,
                "category": product.category.name,
                "stock": product.stock,
                "price": format_money(product.price),
                "purchase": format_money(product.purchase_price),
                "margin": format_money(product.margin),
                "stock_value": format_money(product.stock_value),
                "low": product.stock <= 2,
            }
        )
    summary = {
        "positions": Product.objects.count(),
        "units": Product.objects.aggregate(total=Sum("stock"))["total"] or 0,
        "stock_sum": format_money(stock_sum),
        "retail_sum": format_money(retail_sum),
    }
    return render(request, "salon/warehouse.html", {"products": cards, "summary": summary})


@staff_member_required
def analytics(request):
    since = timezone.now() - timezone.timedelta(days=30)
    active_orders = Order.objects.exclude(status=Order.Status.CANCELLED)
    orders_30d = active_orders.filter(created_at__gte=since)
    revenue = OrderItem.objects.filter(order__in=active_orders).aggregate(
        total=Sum(F("unit_price") * F("quantity"))
    )["total"] or Decimal("0")
    revenue_30d = OrderItem.objects.filter(order__in=orders_30d).aggregate(
        total=Sum(F("unit_price") * F("quantity"))
    )["total"] or Decimal("0")
    count_30d = orders_30d.count()
    avg_check = (revenue_30d / count_30d) if count_30d else Decimal("0")

    kpis = [
        {"label": "Заказов за 30 дней", "value": str(count_30d), "hint": "без отменённых"},
        {"label": "Выручка за 30 дней", "value": format_money(revenue_30d), "hint": "сумма позиций"},
        {"label": "Средний чек", "value": format_money(avg_check), "hint": "выручка / заказы"},
        {"label": "Выручка всего", "value": format_money(revenue), "hint": "все подтверждённые продажи"},
    ]

    category_rows = (
        OrderItem.objects.filter(order__in=active_orders)
        .values("product__category__name")
        .annotate(qty=Sum("quantity"), amount=Sum(F("unit_price") * F("quantity")))
        .order_by("-amount")
    )
    total_amount = sum((row["amount"] or Decimal("0") for row in category_rows), Decimal("0"))
    allocations = []
    for row in category_rows:
        amount = row["amount"] or Decimal("0")
        pct = int(round((amount / total_amount) * 100)) if total_amount else 0
        allocations.append(
            {
                "name": row["product__category__name"] or "Услуги",
                "pct": pct,
            }
        )

    status_counts = (
        Order.objects.values("status").annotate(total=Count("id")).order_by("status")
    )
    status_map = dict(Order.Status.choices)
    notes = [
        "Заказ с сайта получает статус «Новый», товар при этом резервируется на складе.",
        "Отмена заказа возвращает товар на склад.",
        "Услуги входят в заказ отдельными строками.",
    ]
    return render(
        request,
        "salon/analytics.html",
        {
            "kpis": kpis,
            "allocations": allocations,
            "notes": notes,
            "status_counts": [
                {"label": status_map.get(row["status"], row["status"]), "total": row["total"]}
                for row in status_counts
            ],
        },
    )