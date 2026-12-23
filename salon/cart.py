"""Корзина покупателя, хранится в сессии (работает и без входа в аккаунт)."""
import re
from dataclasses import dataclass
from decimal import Decimal

from .models import Product, Service

SESSION_KEY = "cart"
KEY_RE = re.compile(r"^[ps]\d+$")


@dataclass
class CartLine:
    key: str
    kind: str  # "product" или "service"
    obj: object
    quantity: int
    note: str
    unit_price: Decimal
    problem: str = ""

    @property
    def total(self) -> Decimal:
        return self.unit_price * self.quantity


class Cart:
    def __init__(self, request):
        self.session = request.session
        data = self.session.get(SESSION_KEY)
        self.data = data if isinstance(data, dict) else {}

    def _save(self):
        self.session[SESSION_KEY] = self.data
        self.session.modified = True

    def add_product(self, product: Product, quantity: int = 1):
        if quantity <= 0:
            raise ValueError("Количество должно быть больше нуля.")
        if not product.in_stock:
            raise ValueError("Этого товара сейчас нет в наличии.")
        key = f"p{product.pk}"
        new_qty = self.data.get(key, {}).get("q", 0) + quantity
        if new_qty > product.stock:
            raise ValueError(f"В наличии только {product.stock} шт.")
        self.data[key] = {"q": new_qty, "n": ""}
        self._save()

    def add_service(self, service: Service, note: str = ""):
        if not service.is_active:
            raise ValueError("Услуга сейчас недоступна.")
        self.data[f"s{service.pk}"] = {"q": 1, "n": (note or "").strip()[:200]}
        self._save()

    def set_quantity(self, key: str, quantity: int):
        if key not in self.data or not key.startswith("p"):
            return
        if quantity <= 0:
            self.remove(key)
            return
        product = Product.objects.filter(pk=int(key[1:]), is_active=True).first()
        if product is None:
            self.remove(key)
            raise ValueError("Товар снят с продажи и удалён из корзины.")
        if quantity > product.stock:
            raise ValueError(f"В наличии только {product.stock} шт.")
        self.data[key]["q"] = quantity
        self._save()

    def remove(self, key: str):
        if KEY_RE.match(key or "") and self.data.pop(key, None) is not None:
            self._save()

    def clear(self):
        self.data = {}
        self._save()

    def lines(self) -> list:
        product_ids = [int(k[1:]) for k in self.data if k.startswith("p")]
        service_ids = [int(k[1:]) for k in self.data if k.startswith("s")]
        products = Product.objects.select_related("category").in_bulk(product_ids)
        services = Service.objects.in_bulk(service_ids)
        result = []
        for key, item in list(self.data.items()):
            pk = int(key[1:])
            obj = (products if key.startswith("p") else services).get(pk)
            if obj is None or not obj.is_active:
                self.remove(key)
                continue
            quantity = item.get("q", 1)
            problem = ""
            if key.startswith("p") and quantity > obj.stock:
                problem = f"Сейчас в наличии {obj.stock} шт. Измените количество."
            result.append(
                CartLine(
                    key=key,
                    kind="product" if key.startswith("p") else "service",
                    obj=obj,
                    quantity=quantity,
                    note=item.get("n", ""),
                    unit_price=obj.price,
                    problem=problem,
                )
            )
        return result
