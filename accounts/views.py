import requests
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
import json

from accounts.models import UserProfile

# Hardcoded test details
HARDCODED_PHONE = "9345895807"
HARDCODED_OTP = "123456"

OTP_STORE = {}

@csrf_exempt
def send_otp(request):
    """POST: { "phone": "9345895807" }"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    try:
        data = json.loads(request.body.decode())
    except Exception:
        return JsonResponse({"status": "error", "detail": "Invalid JSON"}, status=400)

    phone = data.get("phone", "").strip()
    if not phone:
        return JsonResponse({"status": "error", "detail": "phone required"}, status=400)

    if phone != HARDCODED_PHONE:
        return JsonResponse({"status": "error", "detail": "Phone not recognized (test mode)"}, status=403)

    OTP_STORE[phone] = HARDCODED_OTP
    return JsonResponse({"status": "ok", "detail": "OTP sent (test mode)", "phone": phone})


@csrf_exempt
def verify_otp(request):
    """POST: { "phone": "9345895807", "otp": "123456" }"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    try:
        data = json.loads(request.body.decode())
    except Exception:
        return JsonResponse({"status": "error", "detail": "Invalid JSON"}, status=400)

    phone = data.get("phone", "").strip()
    otp = data.get("otp", "").strip()

    if not phone or not otp:
        return JsonResponse({"status": "error", "detail": "phone and otp required"}, status=400)

    expected = OTP_STORE.get(phone, HARDCODED_OTP if phone == HARDCODED_PHONE else None)

    if expected == otp:
        OTP_STORE.pop(phone, None)
        return JsonResponse({"status": "ok", "detail": "OTP verified", "token": "TEST_TOKEN_123"})
    else:
        return JsonResponse({"status": "error", "detail": "Invalid OTP"}, status=401)


@csrf_exempt
def save_user_details(request):
    """POST (multipart/form-data): phone, name, gender, email, profile_picture (optional)"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    phone = request.POST.get("phone")
    name = request.POST.get("name")
    gender = request.POST.get("gender")
    email = request.POST.get("email")
    profile_picture = request.FILES.get("profile_picture")

    if not all([phone, name, gender, email]):
        return JsonResponse({"status": "error", "detail": "All fields required"}, status=400)

    user, created = UserProfile.objects.update_or_create(
        phone=phone,
        defaults={
            "name": name,
            "gender": gender,
            "email": email,
        }
    )

    if profile_picture:
        user.profile_picture = profile_picture
        user.save()

    return JsonResponse({
        "status": "ok",
        "detail": "Profile saved successfully",
        "created": created,
        "profile_picture": (
            request.build_absolute_uri(user.profile_picture.url)
            if user.profile_picture else None
        )
    })

@csrf_exempt
def get_user_details(request, phone):
    """
    GET user details by phone number
    URL: /get-user/<phone>/
    """
    try:
        user = UserProfile.objects.get(phone=phone)
        data = {
            "phone": user.phone,
            "name": user.name,
            "gender": user.gender,
            "email": user.email,
            "profile_picture": request.build_absolute_uri(user.profile_picture.url) if user.profile_picture else None,
        }
        return JsonResponse({"status": "ok", "user": data})
    except UserProfile.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "User not found"}, status=404)


GOOGLE_MAPS_API_KEY = "AIzaSyBNnOjHqQeCAF3bz2exFfwHw_ka8_eMiNg"
FARE_PER_KM = 10  # ₹10 per km

@csrf_exempt
def calculate_fare(request):
    """
    POST JSON: { "pickup": "Chennai Central", "drop": "Velachery" }
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    try:
        data = json.loads(request.body.decode())
        pickup = data.get("pickup")
        drop = data.get("drop")
    except Exception as e:
        return JsonResponse({"error": "Invalid JSON", "detail": str(e)}, status=400)

    if not pickup or not drop:
        return JsonResponse({"error": "pickup and drop required"}, status=400)

    try:
        # Build Google Distance Matrix URL
        url = (
            "https://maps.googleapis.com/maps/api/distancematrix/json"
            f"?origins={pickup}"
            f"&destinations={drop}"
            f"&key={GOOGLE_MAPS_API_KEY}"
        )

        g_response = requests.get(url, timeout=10)
        result = g_response.json()

        # Check for errors returned by Google
        if result.get("status") != "OK":
            return JsonResponse(
                {
                    "error": "Google API error",
                    "google_status": result.get("status"),
                    "google_error_message": result.get("error_message"),
                    "raw_response": result,
                },
                status=502,
            )

        element = result["rows"][0]["elements"][0]
        if element.get("status") != "OK":
            return JsonResponse(
                {"error": "Invalid route", "element_status": element.get("status"), "raw_response": element},
                status=400,
            )

        # Extract distance
        distance_text = element["distance"]["text"]  # e.g. "12.3 km"
        distance_km = float(distance_text.replace(" km", "").strip())

        fare = round(distance_km * FARE_PER_KM, 2)

        return JsonResponse(
            {
                "status": "ok",
                "pickup": pickup,
                "drop": drop,
                "distance_km": distance_km,
                "fare": fare,
                "google_origin": result["origin_addresses"],
                "google_destination": result["destination_addresses"],
            }
        )

    except requests.RequestException as e:
        # Any network-level error
        return JsonResponse({"error": "Network failure contacting Google", "detail": str(e)}, status=504)
    except Exception as e:
        # Unexpected parsing or logic error
        return JsonResponse({"error": "Server error", "detail": str(e)}, status=500)
