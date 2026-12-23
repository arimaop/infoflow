from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from .models import Customer, Order, Product, Service
from .services import adjust_stock_for_status


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        cls.phone = Product.objects.get(sku="IP16-128-BK")
        cls.used = Product.objects.get(sku="IP15-128-BL-R")
        cls.service = Service.objects.filter(is_active=True, price__gt=0).first()
        cls.user = User.objects.create_user("buyer", password="Test-pass-123")
        cls.customer = Customer.objects.create(user=cls.user, full_name="Иван", phone="79000000001")

    def add(self, product=None, quantity=1, client=None):
        product = product or self.phone
        return (client or self.client).post(
            reverse("salon:cart_add_product", args=[product.pk]), {"quantity": quantity}
        )

    def checkout(self, **extra):
        data = {"full_name": "Иван Петров", "phone": "8 900 123-45-67", "delivery_method": "PICKUP", "agree": "on"}
        data.update(extra)
        return self.client.post(reverse("salon:checkout"), data)


class CatalogTests(Base):
    def test_catalog_shows_products_with_photos(self):
        response = self.client.get(reverse("salon:catalog"))
        self.assertContains(response, self.phone.name)
        self.assertContains(response, "images/products/ip16-128-bk.svg")

    def test_every_seeded_product_has_own_image(self):
        for product in Product.objects.all():
            self.assertTrue(finders.find(f"images/products/{product.sku.lower()}.svg"), product.sku)

    def test_product_page_shows_defects(self):
        response = self.client.get(reverse("salon:product", args=[self.used.pk]))
        self.assertContains(response, "Состояние и дефекты")
        self.assertContains(response, "царапина")

    def test_filters(self):
        response = self.client.get(reverse("salon:catalog"), {"category": "iphone", "sort": "price_asc"})
        self.assertContains(response, self.phone.name)
        self.assertNotContains(response, "MacBook Air")

    def test_info_pages(self):
        for name in ("about", "delivery", "legal", "services", "cart", "login", "register"):
            self.assertEqual(self.client.get(reverse(f"salon:{name}")).status_code, 200, name)


class CartTests(Base):
    def test_add_update_remove_without_login(self):
        self.add(quantity=2)
        key = f"p{self.phone.pk}"
        self.assertEqual(self.client.session["cart"][key]["q"], 2)
        self.client.post(reverse("salon:cart_update", args=[key]), {"quantity": 3})
        self.assertEqual(self.client.session["cart"][key]["q"], 3)
        self.client.post(reverse("salon:cart_remove", args=[key]))
        self.assertNotIn(key, self.client.session["cart"])

    def test_cannot_add_more_than_stock(self):
        self.add(quantity=self.phone.stock + 1)
        self.assertNotIn(f"p{self.phone.pk}", self.client.session.get("cart", {}))

    def test_bad_quantity(self):
        response = self.add(quantity="abc")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_service_in_cart(self):
        self.client.post(reverse("salon:cart_add_service", args=[self.service.pk]), {"note": "iPhone 13"})
        self.assertContains(self.client.get(reverse("salon:cart")), "iPhone 13")


class CheckoutTests(Base):
    def test_checkout_requires_login(self):
        self.add()
        response = self.client.get(reverse("salon:checkout"))
        self.assertRedirects(response, "/account/login/?next=/checkout/", fetch_redirect_response=False)

    def test_registration_keeps_cart(self):
        self.add()
        response = self.client.post(
            reverse("salon:register"),
            {
                "username": "newbuyer", "password1": "Strong-pass-2026", "password2": "Strong-pass-2026",
                "full_name": "Пётр", "phone": "+7 900 555-44-33", "agree": "on", "next": "/checkout/",
            },
        )
        self.assertRedirects(response, "/checkout/", fetch_redirect_response=False)
        self.assertIn(f"p{self.phone.pk}", self.client.session["cart"])
        self.assertEqual(Customer.objects.get(user__username="newbuyer").phone, "79005554433")

    def test_order_with_product_and_service(self):
        self.client.force_login(self.user)
        stock = self.phone.stock
        self.add(quantity=2)
        self.client.post(reverse("salon:cart_add_service", args=[self.service.pk]), {"note": "перенос данных"})
        response = self.checkout()
        order = Order.objects.get(customer=self.customer)
        self.assertEqual(response.url, f"/order/{order.number}/?new=1")
        self.assertEqual(order.status, Order.Status.NEW)
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.total, self.phone.price * 2 + self.service.price)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, stock - 2)
        self.assertEqual(self.client.session.get("cart"), {})

        page = self.client.get(response.url)
        for text in ("vk.me/", "wa.me/", "tel:+74951201600", "sms:+", order.number, "перенос данных"):
            self.assertContains(page, text)

    def test_courier_needs_address(self):
        self.client.force_login(self.user)
        self.add()
        self.assertContains(self.checkout(delivery_method="COURIER"), "Укажите адрес")
        self.assertFalse(Order.objects.filter(customer=self.customer).exists())

    def test_stock_gone_before_checkout(self):
        self.client.force_login(self.user)
        self.add(quantity=2)
        Product.objects.filter(pk=self.phone.pk).update(stock=1)
        self.checkout()
        self.assertFalse(Order.objects.filter(customer=self.customer).exists())
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, 1)

    def test_other_users_cannot_see_order(self):
        self.client.force_login(self.user)
        self.add()
        self.checkout()
        order = Order.objects.get(customer=self.customer)
        other = Client()
        self.assertEqual(other.get(f"/order/{order.number}/").status_code, 302)
        other.force_login(User.objects.create_user("other", password="Test-pass-123"))
        self.assertEqual(other.get(f"/order/{order.number}/").status_code, 404)
        self.assertEqual(other.post(f"/order/{order.number}/cancel/").status_code, 404)
        self.assertNotContains(other.get(reverse("salon:profile")), order.number)

    def test_cancel_returns_stock(self):
        self.client.force_login(self.user)
        stock = self.phone.stock
        self.add()
        self.checkout()
        order = Order.objects.get(customer=self.customer)
        self.client.post(reverse("salon:order_cancel", args=[order.number]))
        self.client.post(reverse("salon:order_cancel", args=[order.number]))
        order.refresh_from_db()
        self.phone.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(self.phone.stock, stock)
        adjust_stock_for_status(order, Order.Status.CANCELLED, Order.Status.CONFIRMED)
        self.phone.refresh_from_db()
        self.assertEqual(self.phone.stock, stock - 1)


class AccessTests(Base):
    def test_internal_pages_only_for_staff(self):
        for name in ("warehouse", "analytics"):
            self.assertEqual(self.client.get(reverse(f"salon:{name}")).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("salon:warehouse")).status_code, 302)
        self.client.force_login(User.objects.get(username="admin"))
        self.assertContains(self.client.get(reverse("salon:warehouse")), self.phone.sku)
        self.assertEqual(self.client.get(reverse("salon:analytics")).status_code, 200)

    def test_customer_logout_closes_cabinet(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("salon:profile"))
        self.assertIn("no-store", response["Cache-Control"])
        self.client.post(reverse("salon:logout"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("salon:profile")).status_code, 302)

    def test_admin_login_has_back_button(self):
        response = self.client.get("/admin/login/", follow=True)
        self.assertContains(response, "Назад на сайт")

    def test_admin_login_leads_to_admin(self):
        response = self.client.get("/admin/login/")
        self.assertRedirects(response, "/admin/login/?next=/admin/", fetch_redirect_response=False)
        response = self.client.post("/admin/login/?next=/admin/", {"username": "admin", "password": "admin123"})
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_admin_logout_closes_admin(self):
        self.client.force_login(User.objects.get(username="admin"))
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        response = self.client.get("/admin/logout/")
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("no-store", response["Cache-Control"])

    def test_admin_pages_open(self):
        self.client.force_login(User.objects.get(username="admin"))
        order = Order.objects.first()
        for url in (
            "/admin/salon/product/", f"/admin/salon/product/{self.used.pk}/change/",
            "/admin/salon/order/", "/admin/salon/order/add/", f"/admin/salon/order/{order.pk}/change/",
            "/admin/salon/customer/", f"/admin/salon/customer/{self.customer.pk}/change/",
        ):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_seed_twice_does_not_duplicate_orders(self):
        count = Order.objects.count()
        call_command("seed_demo", verbosity=0)
        self.assertEqual(Order.objects.count(), count)
