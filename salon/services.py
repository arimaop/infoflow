"""Бизнес-логика: клиенты, заказы, сообщения продавцу."""
from decimal import Decimal
from urllib.parse import quote

from django.db import transaction

from .models import Customer, Order, OrderItem, Product


def format_money(value) -> str:
    amount = Decimal(value or 0)
    text = f"{amount:,.2f}".replace(",", " ")
    if text.endswith(".00"):
        text = text[:-3]
    return f"{text} ₽"


def normalize_phone(phone: str) -> str:
    """Оставляет только цифры; российские номера приводит к виду 7XXXXXXXXXX."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    if not 11 <= len(digits) <= 15:
        raise ValueError("Укажите телефон в формате +7 900 000-00-00.")
    return digits


def get_customer_for_user(user) -> Customer:
    customer = Customer.objects.filter(user=user).first()
    if customer is None:
        customer = Customer.objects.create(
            user=user,
            full_name=user.get_full_name() or user.username,
            phone="",
            email=user.email or "",
        )
    return customer


@transaction.atomic
def create_order_from_cart(cart, customer, *, delivery_method, address="", comment="") -> Order:
    """Создаёт заказ из корзины, резервирует остаток и очищает корзину."""
    lines = cart.lines()
    if not lines:
        raise ValueError("Корзина пуста.")

    order = Order.objects.create(
        customer=customer,
        status=Order.Status.NEW,
        source=Order.Source.SITE,
        delivery_method=delivery_method,
        address=address if delivery_method == Order.Delivery.COURIER else "",
        comment=comment,
    )
    for line in lines:
        if line.kind == "product":
            product = Product.objects.select_for_update().get(pk=line.obj.pk)
            if not product.is_active or product.stock < line.quantity:
                raise ValueError(f"«{product.name}»: в наличии только {product.stock} шт.")
            OrderItem.objects.create(
                order=order, product=product, quantity=line.quantity, unit_price=product.price
            )
            product.stock -= line.quantity
            product.save(update_fields=["stock", "updated_at"])
        else:
            OrderItem.objects.create(
                order=order, service=line.obj, quantity=1, unit_price=line.obj.price, note=line.note
            )
    cart.clear()
    return order


@transaction.atomic
def adjust_stock_for_status(order: Order, old_status: str, new_status: str):
    """При отмене возвращает товар на склад, при восстановлении отменённого заказа списывает снова."""
    cancelled = Order.Status.CANCELLED
    if (old_status == cancelled) == (new_status == cancelled):
        return
    sign = 1 if new_status == cancelled else -1
    for item in order.items.filter(product__isnull=False):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        product.stock = max(0, product.stock + sign * item.quantity)
        product.save(update_fields=["stock", "updated_at"])


@transaction.atomic
def cancel_order(order: Order):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if not order.can_cancel:
        raise ValueError("Этот заказ уже в работе. Для отмены свяжитесь с продавцом.")
    adjust_stock_for_status(order, order.status, Order.Status.CANCELLED)
    order.status = Order.Status.CANCELLED
    order.save(update_fields=["status"])


def build_order_message(order: Order) -> str:
    """Готовый текст для отправки продавцу в мессенджер или SMS."""
    lines = [f"Здравствуйте! Хочу оформить заказ {order.number} с сайта BlueLine:"]
    for index, item in enumerate(order.items.select_related("product", "service"), start=1):
        sku = f" (арт. {item.product.sku})" if item.product_id else " (услуга)"
        note = f" — {item.note}" if item.note else ""
        lines.append(f"{index}. {item.title}{sku} × {item.quantity} = {format_money(item.line_total)}{note}")
    lines.append(f"Итого: {format_money(order.total)}")
    delivery = order.get_delivery_method_display()
    if order.address:
        delivery += f", {order.address}"
    lines.append(f"Получение: {delivery}")
    lines.append(f"Имя: {order.customer.full_name}, телефон: +{order.customer.phone}")
    if order.comment:
        lines.append(f"Комментарий: {order.comment}")
    return "\n".join(lines)


def contact_links(message: str, shop: dict) -> dict:
    phone = "".join(ch for ch in shop.get("phone", "") if ch.isdigit())
    whatsapp = "".join(ch for ch in shop.get("whatsapp", "") if ch.isdigit())
    text = quote(message)
    return {
        "vk": shop.get("vk_url", ""),
        "whatsapp": f"https://wa.me/{whatsapp}?text={text}" if whatsapp else "",
        "sms": f"sms:+{phone}?body={text}" if phone else "",
        "tel": f"tel:+{phone}" if phone else "",
    }
