from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path('', views.catalog, name='catalog'),
    path('products/<slug:sku>/', views.product_detail, name='product'),
    path('cart/', views.cart_detail, name='cart'),
    path('cart/<slug:sku>/add/', views.cart_change, {'action': 'add'}, name='cart_add'),
    path('cart/<slug:sku>/update/', views.cart_change, {'action': 'update'}, name='cart_update'),
    path('cart/<slug:sku>/remove/', views.cart_change, {'action': 'remove'}, name='cart_remove'),
    path('register/', views.register, name='register'),
    path('login/', views.StoreLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('checkout/', views.checkout, name='checkout'),
    path('orders/', views.history, name='history'),
    path('orders/<uuid:number>/', views.order_detail, name='order'),
    path('orders/<uuid:number>/pay/', views.pay, name='pay'),
    path('orders/<uuid:number>/cancel/', views.cancel, name='cancel'),
    path('orders/<uuid:number>/lines/<int:line_id>/ship/', views.fulfillment, {'action': 'ship'}, name='ship'),
    path('orders/<uuid:number>/lines/<int:line_id>/return/', views.fulfillment, {'action': 'return'}, name='return_line'),
    path('staff/payment-simulator/', views.payment_simulator, name='payment_simulator'),
    path('staff/payment-simulator/pause/', views.payment_pause, name='payment_pause'),
    path('seller/', views.seller_dashboard, name='seller_dashboard'),
    path('seller/parts/<uuid:part_number>/', views.seller_part, name='seller_part'),
    path('seller/parts/<uuid:part_number>/lines/<int:line_id>/ship/', views.seller_fulfillment, {'action': 'ship'}, name='seller_ship'),
    path('seller/parts/<uuid:part_number>/lines/<int:line_id>/return/', views.seller_fulfillment, {'action': 'return'}, name='seller_return'),
]
