from django.conf import settings
from django.contrib import admin
from django.urls import path
from django.views.static import serve

from shop import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.catalog, name='catalog'),
    path('products/<slug:sku>/', views.product_detail, name='product'),
    path('cart/', views.basket, name='cart'),
    path('cart/<slug:sku>/add/', views.change_cart, {'action': 'add'}, name='cart_add'),
    path('cart/<slug:sku>/quantity/', views.change_cart, {'action': 'set'}, name='cart_set'),
    path('cart/<slug:sku>/remove/', views.change_cart, {'action': 'remove'}, name='cart_remove'),
    path('login/', views.sign_in, name='login'),
    path('register/', views.register, name='register'),
    path('logout/', views.sign_out, name='logout'),
    path('checkout/', views.checkout, name='checkout'),
    path('orders/', views.history, name='history'),
    path('orders/<uuid:number>/', views.order_detail, name='order'),
    path('orders/<uuid:number>/pay/', views.pay, name='pay'),
    path('orders/<uuid:number>/cancel/', views.cancel, name='cancel'),
    path('orders/<uuid:number>/payment-event/', views.payment_event, name='payment_event'),
    path('orders/<uuid:number>/lines/<int:line_id>/ship/', views.fulfillment, {'returning': False}, name='ship'),
    path('orders/<uuid:number>/lines/<int:line_id>/return/', views.fulfillment, {'returning': True}, name='return_line'),
    path('seller/', views.seller_home, name='seller_home'),
    path('seller/parts/<uuid:number>/', views.seller_part, name='seller_part'),
    path('seller/parts/<uuid:number>/lines/<int:line_id>/ship/', views.seller_fulfillment,
         {'returning': False}, name='seller_ship'),
    path('seller/parts/<uuid:number>/lines/<int:line_id>/return/', views.seller_fulfillment,
         {'returning': True}, name='seller_return'),
    path('media/<path:path>', serve, {'document_root': settings.MEDIA_ROOT}),
]
