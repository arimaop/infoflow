from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

from .models import Order
from .services import normalize_phone


class PhoneMixin:
    def clean_phone(self):
        try:
            return normalize_phone(self.cleaned_data.get("phone", ""))
        except ValueError as exc:
            raise forms.ValidationError(str(exc))


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="Логин", widget=forms.TextInput(attrs={"autofocus": True}))
    password = forms.CharField(label="Пароль", strip=False, widget=forms.PasswordInput)


class RegisterForm(PhoneMixin, UserCreationForm):
    full_name = forms.CharField(label="Имя и фамилия", max_length=160)
    phone = forms.CharField(label="Телефон", max_length=32, widget=forms.TextInput(attrs={"placeholder": "+7 900 000-00-00", "type": "tel"}))
    email = forms.EmailField(label="Email", required=False)
    agree = forms.BooleanField(label="Согласен на обработку персональных данных")

    class Meta:
        model = User
        fields = ["username"]
        labels = {"username": "Логин"}


class ProfileForm(PhoneMixin, forms.Form):
    full_name = forms.CharField(label="Имя и фамилия", max_length=160)
    phone = forms.CharField(label="Телефон", max_length=32, widget=forms.TextInput(attrs={"type": "tel"}))
    email = forms.EmailField(label="Email", required=False)
    city = forms.CharField(label="Город", max_length=80, required=False)


class CheckoutForm(PhoneMixin, forms.Form):
    full_name = forms.CharField(label="Имя и фамилия", max_length=160)
    phone = forms.CharField(label="Телефон для связи", max_length=32, widget=forms.TextInput(attrs={"type": "tel"}))
    delivery_method = forms.ChoiceField(label="Как получить", choices=Order.Delivery.choices, widget=forms.RadioSelect, initial=Order.Delivery.PICKUP)
    address = forms.CharField(label="Адрес доставки (для курьера)", max_length=240, required=False)
    comment = forms.CharField(label="Комментарий продавцу", max_length=240, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    agree = forms.BooleanField(label="Согласен с офертой и обработкой персональных данных")

    def clean(self):
        data = super().clean()
        if data.get("delivery_method") == Order.Delivery.COURIER and not data.get("address", "").strip():
            self.add_error("address", "Укажите адрес для доставки курьером.")
        return data
