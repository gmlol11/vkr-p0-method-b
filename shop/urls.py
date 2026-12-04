from django.urls import path

from . import views

app_name = 'shop'
urlpatterns = [
    path('', views.catalog, name='catalog'),
    path('products/<slug:sku>/', views.product_detail, name='product'),
    path('cart/', views.basket, name='cart'),
    path('cart/<slug:sku>/<slug:action>/', views.change_cart, name='cart_action'),
    path('account/login/', views.ShopLogin.as_view(), name='login'),
    path('account/register/', views.register, name='register'),
    path('account/logout/', views.sign_out, name='logout'),
    path('checkout/', views.checkout, name='checkout'),
    path('orders/', views.history, name='history'),
    path('orders/<uuid:number>/', views.order_detail, name='order'),
    path('orders/<uuid:number>/pay/', views.payment, name='payment'),
]
