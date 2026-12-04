from django import template

register = template.Library()


@register.filter
def rub(value):
    rubles, kopeks = divmod(int(value), 100)
    return f'{rubles:,}'.replace(',', '\u202f') + f',{kopeks:02d}\u00a0₽'
