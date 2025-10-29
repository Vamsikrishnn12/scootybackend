from django.urls import path
from . import views

urlpatterns = [
    path('send-otp/', views.send_otp, name='send_otp'),
    path('verify-otp/', views.verify_otp, name='verify_otp'),
    path('save-user-details/', views.save_user_details, name='save_user_details'),
    path('get-user/<str:phone>/', views.get_user_details, name='get_user_details'),
    path("calculate-fare/", views.calculate_fare),
]
