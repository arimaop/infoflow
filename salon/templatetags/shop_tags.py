from django import template

from ..services import format_money

register = template.Library()


@register.filter
def money(value):
    return format_money(value)
