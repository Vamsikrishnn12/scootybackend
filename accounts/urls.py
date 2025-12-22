from django.urls import path
from . import views

urlpatterns = [
    # ======================================================
    # CUSTOMER ENDPOINTS
    # ======================================================
    path('send-otp/', views.send_otp),
    path('verify-otp/', views.verify_otp),
    path('save-user-details/', views.save_user_details),
    path('get-user/<str:phone>/', views.get_user_details),

    # ======================================================
    # FARE + MAP ENDPOINTS
    # ======================================================
    path("calculate-fare/", views.calculate_fare),
    path("places/autocomplete/", views.places_autocomplete),
    path("places/details/", views.place_details),
    path("places/route/", views.get_route),
    path("places/fare/", views.calculate_vehicle_fares),

    # ======================================================
    # RIDE ENDPOINTS
    # ======================================================
    path("create-ride/", views.create_ride),
    path("ride/status/", views.ride_status),
    path("ride/cancel/", views.cancel_ride),

    # ======================================================
    # RIDER AUTH & STATUS
    # ======================================================
    path("rider/by-phone/<str:phone>/", views.rider_by_phone),
    path("rider/update-location/", views.update_rider_location),
    path("rider/status/", views.set_rider_status),

    # ======================================================
    # RIDER FLOW (ACCEPT -> START -> END)
    # ======================================================
    path("rider/pending-ride/", views.rider_pending_ride),
    path("rider/accept-ride/", views.rider_accept_ride),
    path("rider/reject-ride/", views.rider_reject_ride),
    path("rider/at-pickup/", views.rider_at_pickup),
    path("rider/verify-otp/", views.verify_ride_otp),
    path("rider/start-ride/", views.rider_start_ride),
    path("rider/end-ride/", views.rider_end_ride),

    # ======================================================
    # RIDER ONBOARDING
    # ======================================================
    path("rider/onboarding/save/", views.save_onboarding),
    path("rider/onboarding/status/<int:rider_id>/", views.onboarding_status),

    # ======================================================
    # RIDER DASHBOARD & HISTORY
    # ======================================================
    path("rider/dashboard/", views.rider_dashboard, name="rider-dashboard"),
    path("rider/history/", views.rider_history, name="rider-history"),

    # ======================================================
    # REFERRAL SYSTEM
    # ======================================================
    path("rider/referral-code/", views.get_referral_code, name="get-referral-code"),
    path("rider/apply-referral/", views.apply_referral_code, name="apply-referral-code"),
    
    # ======================================================
    # WALLET SYSTEM (DEBT-BASED)
    # ======================================================
    path("rider/wallet-balance/", views.get_wallet_balance, name="wallet-balance"),
    path("rider/pay-commission/", views.pay_commission, name="pay-commission"),
    path("rider/check-eligibility/", views.check_ride_eligibility, name="check-eligibility"),
    
    # ======================================================
    # UPDATED RIDE ENDPOINTS (WITH COMMISSION)
    # ======================================================
    path("rider/end-ride-with-commission/", views.rider_end_ride_with_commission, name="end-ride-commission"),

    # support urls
    path("support/tickets/create/", views.create_support_ticket, name="create-support-ticket"),
path("support/tickets/rider/", views.rider_tickets, name="rider-tickets"),
path("support/dashboard/", views.support_dashboard, name="support-dashboard"),
path("support/tickets/<int:ticket_id>/status/", views.update_ticket_status, name="support-ticket-status"),

#admin
path("admin/login/", views.admin_login, name="admin-login"),
path("admin/dashboard/summary/", views.admin_dashboard_summary, name="admin-dashboard-summary"),
path("admin/tickets/", views.admin_tickets, name="admin-tickets"),
]
