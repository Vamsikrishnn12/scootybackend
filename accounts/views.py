import math
import polyline
import requests
import json
import datetime
import random
from django.utils import timezone
from datetime import timedelta, time
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET
from django.db.models import Q, Sum
from decimal import Decimal

from .models import LoginSession
from accounts.models import (
    Ride, Rider, RiderLocation, UserProfile, RiderOnboarding,
    RiderWallet, ReferralCode, ReferralUsage, WalletTransaction
)


# ======================================================
# 🔹 CONSTANTS
# ======================================================

HARDCODED_PHONE = "9345895807"
HARDCODED_OTP = "123456"
OTP_STORE = {}
RIDE_OTP_STORE = {}
GOOGLE_MAPS_API_KEY = "AIzaSyBNnOjHqQeCAF3bz2exFfwHw_ka8_eMiNg"


# ======================================================
# 🔹 HAVERSINE DISTANCE CALCULATION
# ======================================================

def haversine(lat1, lon1, lat2, lon2):
    """Calculate distance between two coordinates in kilometers"""
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat/2)**2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon/2)**2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c


# ======================================================
# 🔹 OTP HANDLING (TEST MODE)
# ======================================================

@csrf_exempt
def send_otp(request):
    """Send OTP to rider (test mode with hardcoded number)"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    data = json.loads(request.body.decode())
    phone = data.get("phone")

    if phone != HARDCODED_PHONE:
        return JsonResponse({"status": "error", "detail": "Phone not recognized"}, status=403)

    OTP_STORE[phone] = HARDCODED_OTP
    return JsonResponse({"status": "ok", "detail": "OTP sent"})


@csrf_exempt
def verify_otp(request):
    """Verify OTP for rider login"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    data = json.loads(request.body.decode())
    phone = data.get("phone")
    otp = data.get("otp")

    expected = OTP_STORE.get(phone)

    if expected == otp:
        OTP_STORE.pop(phone, None)
        return JsonResponse({"status": "ok", "token": "TEST_TOKEN_123"})

    return JsonResponse({"status": "error", "detail": "Invalid OTP"}, status=401)


# ======================================================
# 🔹 USER PROFILE ENDPOINTS
# ======================================================

@csrf_exempt
def save_user_details(request):
    """Save or update customer profile"""
    phone = request.POST.get("phone")
    name = request.POST.get("name")
    gender = request.POST.get("gender")
    email = request.POST.get("email")
    profile_picture = request.FILES.get("profile_picture")

    if not all([phone, name, gender, email]):
        return JsonResponse({"status": "error", "detail": "All fields required"}, status=400)

    user, created = UserProfile.objects.update_or_create(
        phone=phone,
        defaults={"name": name, "gender": gender, "email": email}
    )

    if profile_picture:
        user.profile_picture = profile_picture
        user.save()

    return JsonResponse({
        "status": "ok",
        "created": created,
        "profile_picture": (
            request.build_absolute_uri(user.profile_picture.url)
            if user.profile_picture else None
        )
    })


def get_user_details(request, phone):
    """Get customer profile details"""
    try:
        user = UserProfile.objects.get(phone=phone)
    except UserProfile.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "User not found"}, status=404)

    return JsonResponse({
        "status": "ok",
        "user": {
            "phone": user.phone,
            "name": user.name,
            "gender": user.gender,
            "email": user.email,
            "profile_picture": (
                request.build_absolute_uri(user.profile_picture.url)
                if user.profile_picture else None
            ),
        }
    })


# ======================================================
# 🔹 GOOGLE MAPS + AUTOCOMPLETE + DIRECTIONS
# ======================================================

@require_GET
def places_autocomplete(request):
    """
    Returns autocomplete suggestions (description + place_id).
    Frontend should call place_details when user selects.
    """
    query = request.GET.get("input", "").strip()
    if not query or len(query) < 3:
        return JsonResponse({"status": "error", "detail": "Query too short", "suggestions": []}, status=400)

    if not GOOGLE_MAPS_API_KEY:
        return JsonResponse({"status": "error", "detail": "Maps API key not configured", "suggestions": []}, status=500)

    try:
        params = {
            "input": query,
            "key": GOOGLE_MAPS_API_KEY,
            "components": "country:in",
        }
        r = requests.get("https://maps.googleapis.com/maps/api/place/autocomplete/json", params=params, timeout=6)
        r.raise_for_status()
        data = r.json()

        if data.get("status") not in ("OK", "ZERO_RESULTS"):
            return JsonResponse({"status": "error", "detail": data.get("status"), "suggestions": []}, status=502)

        suggestions = []
        for p in data.get("predictions", []):
            suggestions.append({
                "description": p.get("description"),
                "place_id": p.get("place_id"),
            })

        return JsonResponse({"status": "ok", "suggestions": suggestions})
    except requests.RequestException as e:
        return JsonResponse({"status": "error", "detail": "Google API request failed", "error": str(e), "suggestions": []}, status=502)
    except Exception as e:
        return JsonResponse({"status": "error", "detail": "Server error", "error": str(e), "suggestions": []}, status=500)


@require_GET
def place_details(request):
    """Get coordinates for a place_id"""
    place_id = request.GET.get("place_id", "").strip()
    if not place_id:
        return JsonResponse({"status": "error", "detail": "place_id required", "location": None}, status=400)

    if not GOOGLE_MAPS_API_KEY:
        return JsonResponse({"status": "error", "detail": "Maps API key not configured", "location": None}, status=500)

    try:
        params = {
            "place_id": place_id,
            "fields": "geometry",
            "key": GOOGLE_MAPS_API_KEY,
        }
        r = requests.get("https://maps.googleapis.com/maps/api/place/details/json", params=params, timeout=6)
        r.raise_for_status()
        data = r.json()

        if data.get("status") != "OK":
            return JsonResponse({"status": "error", "detail": data.get("status"), "location": None}, status=502)

        loc = data.get("result", {}).get("geometry", {}).get("location", {})
        if not loc:
            return JsonResponse({"status": "error", "detail": "No geometry", "location": None}, status=502)

        return JsonResponse({"status": "ok", "location": {"lat": loc.get("lat"), "lng": loc.get("lng")}})
    except requests.RequestException as e:
        return JsonResponse({"status": "error", "detail": "Google API request failed", "error": str(e), "location": None}, status=502)
    except Exception as e:
        return JsonResponse({"status": "error", "detail": "Server error", "error": str(e), "location": None}, status=500)


@csrf_exempt
def calculate_fare(request):
    """Calculate fare based on distance"""
    data = json.loads(request.body.decode())
    pickup = data.get("pickup")
    drop = data.get("drop")

    url = f"https://maps.googleapis.com/maps/api/distancematrix/json?origins={pickup}&destinations={drop}&key={GOOGLE_MAPS_API_KEY}"
    res = requests.get(url).json()

    element = res["rows"][0]["elements"][0]
    distance_km = float(element["distance"]["text"].replace(" km", ""))
    fare = round(distance_km * 10, 2)

    return JsonResponse({"status": "ok", "distance_km": distance_km, "fare": fare})


def get_route(request):
    """Get route polyline between two points"""
    origin = request.GET.get("origin")
    destination = request.GET.get("destination")

    url = f"https://maps.googleapis.com/maps/api/directions/json?origin={origin}&destination={destination}&key={GOOGLE_MAPS_API_KEY}"
    res = requests.get(url).json()

    route = res["routes"][0]
    encoded = route["overview_polyline"]["points"]
    decoded = polyline.decode(encoded)

    coords = [{"latitude": lat, "longitude": lng} for lat, lng in decoded]
    leg = route["legs"][0]

    return JsonResponse({
        "status": "ok",
        "coords": coords,
        "distance": leg["distance"]["text"],
        "duration": leg["duration"]["text"]
    })


@csrf_exempt
def calculate_vehicle_fares(request):
    """Calculate fares for all vehicle types"""
    origin = request.GET.get("origin")
    destination = request.GET.get("destination")

    url = f"https://maps.googleapis.com/maps/api/directions/json?origin={origin}&destination={destination}&key={GOOGLE_MAPS_API_KEY}"
    res = requests.get(url).json()

    leg = res["routes"][0]["legs"][0]
    distance = float(leg["distance"]["text"].replace(" km", ""))

    fares = {
        "Bike": round(distance * 9, 2),
        "Scooty": round(distance * 11, 2),
        "Auto": round(distance * 18, 2),
        "Cab": round(distance * 32, 2),
        "Cab(SUV)": round(distance * 36, 2),
        "Pink Bike": round(distance * 19, 2),
    }

    return JsonResponse({"status": "ok", "distance_km": distance, "fares": fares})


# ======================================================
# 🔹 RIDER LOGIN
# ======================================================

def rider_by_phone(request, phone):
    """Rider login by phone (hardcoded number only)"""
    if phone != HARDCODED_PHONE:
        return JsonResponse({"status": "error", "detail": "Invalid rider phone"}, status=403)

    try:
        r = Rider.objects.get(phone=phone)
        return JsonResponse({"status": "ok", "rider": {"id": r.id, "name": r.name}})
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not registered"}, status=404)


# ======================================================
# 🔹 RIDER: LOCATION + ONLINE/OFFLINE
# ======================================================

@csrf_exempt
def update_rider_location(request):
    """Update rider's live location"""
    try:
        data = json.loads(request.body.decode())

        rider_id = data.get("rider_id")
        lat = data.get("lat")
        lng = data.get("lng")

        if not rider_id or rider_id in ["null", "None", "undefined"]:
            return JsonResponse({"status": "error", "detail": "Invalid rider_id"}, status=400)

        if lat is None or lng is None:
            return JsonResponse({"status": "error", "detail": "Missing lat/lng"}, status=400)

        try:
            rider = Rider.objects.get(id=rider_id)
        except Rider.DoesNotExist:
            return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)

        RiderLocation.objects.update_or_create(
            rider=rider,
            defaults={"latitude": lat, "longitude": lng}
        )

        return JsonResponse({"status": "ok"})

    except Exception as e:
        print("ERROR in update_rider_location:", e)
        return JsonResponse({"status": "error", "detail": str(e)}, status=500)


@csrf_exempt
def set_rider_status(request):
    """Set rider online/offline status"""
    data = json.loads(request.body.decode())
    rider = Rider.objects.get(id=data.get("rider_id"))

    new_online = (data.get("status") == "online")
    
    # Create login session when going online
    if new_online and not rider.is_online:
        LoginSession.objects.create(rider=rider, started_at=timezone.now())
    
    # Close login session when going offline
    if not new_online and rider.is_online:
        open_sessions = LoginSession.objects.filter(rider=rider, ended_at__isnull=True)
        for s in open_sessions:
            s.ended_at = timezone.now()
            s.save()

    rider.is_online = new_online
    rider.save()

    return JsonResponse({"status": "ok", "is_online": rider.is_online})


# ======================================================
# 🔹 CREATE RIDE (AUTO-ASSIGN NEAREST RIDER)
# ======================================================

@csrf_exempt
def create_ride(request):
    """Create ride and assign to nearest available rider"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    data = json.loads(request.body.decode())

    phone = data.get("phone")
    vehicle_type = data.get("vehicle_type")

    if not phone:
        return JsonResponse({"status": "error", "detail": "phone required"}, status=400)
    if not vehicle_type:
        return JsonResponse({"status": "error", "detail": "vehicle_type required"}, status=400)

    try:
        customer = UserProfile.objects.get(phone=phone)
    except UserProfile.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "User not found"}, status=404)

    pickup_lat = data.get("pickup_lat")
    pickup_lng = data.get("pickup_lng")
    drop_lat = data.get("drop_lat")
    drop_lng = data.get("drop_lng")

    if not all([pickup_lat, pickup_lng, drop_lat, drop_lng]):
        return JsonResponse({"status": "error", "detail": "Missing coordinates"}, status=400)

    # Filter eligible riders
    eligible_riders = Rider.objects.filter(
        is_online=True,
        vehicle_type=vehicle_type
    )

    # Pink Scooty → only female riders
    if vehicle_type.lower() == "pink scooty":
        eligible_riders = eligible_riders.filter(gender="female")

    nearest_rider = None
    min_dist = 999999

    for r in eligible_riders:
        loc = RiderLocation.objects.filter(rider=r).first()
        if not loc:
            continue

        dist = haversine(pickup_lat, pickup_lng, loc.latitude, loc.longitude)

        if dist < min_dist:
            min_dist = dist
            nearest_rider = r

    if not nearest_rider:
        return JsonResponse({
            "status": "error",
            "detail": "No riders available for this vehicle type"
        }, status=404)

    # Create ride
    ride = Ride.objects.create(
        customer=customer,
        rider=nearest_rider,
        pickup_lat=pickup_lat,
        pickup_lng=pickup_lng,
        drop_lat=drop_lat,
        drop_lng=drop_lng,
        vehicle_type=vehicle_type,
        status="assigned"
    )

    return JsonResponse({
        "status": "ok",
        "ride_id": ride.id,
        "rider": nearest_rider.name
    })


# ======================================================
# 🔹 RIDER FLOW: PENDING → ACCEPT → START → END
# ======================================================

def rider_pending_ride(request):
    """Check if rider has pending ride assignment"""
    rider_id = request.GET.get("rider_id")
    
    if not rider_id:
        return JsonResponse({"status": "error", "detail": "rider_id required"}, status=400)
    
    try:
        rider = Rider.objects.get(id=rider_id)
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)

    ride = Ride.objects.filter(rider=rider, status="assigned").first()
    if not ride:
        return JsonResponse({"status": "ok", "ride": None})

    # Get distance and duration from Google Maps
    origin = f"{ride.pickup_lat},{ride.pickup_lng}"
    destination = f"{ride.drop_lat},{ride.drop_lng}"
    
    try:
        # Get directions
        directions_url = f"https://maps.googleapis.com/maps/api/directions/json?origin={origin}&destination={destination}&key={GOOGLE_MAPS_API_KEY}"
        directions_res = requests.get(directions_url, timeout=5).json()
        
        if directions_res.get("status") == "OK":
            leg = directions_res["routes"][0]["legs"][0]
            distance_text = leg["distance"]["text"]
            duration_text = leg["duration"]["text"]
            distance_km = float(distance_text.replace(" km", "").replace(",", ""))
            duration_mins = int(leg["duration"]["value"] / 60)
            
            # Get pickup address
            pickup_geocode_url = f"https://maps.googleapis.com/maps/api/geocode/json?latlng={ride.pickup_lat},{ride.pickup_lng}&key={GOOGLE_MAPS_API_KEY}"
            pickup_res = requests.get(pickup_geocode_url, timeout=5).json()
            pickup_address = pickup_res["results"][0]["formatted_address"] if pickup_res.get("results") else "Pickup location"
            
            # Get drop address
            drop_geocode_url = f"https://maps.googleapis.com/maps/api/geocode/json?latlng={ride.drop_lat},{ride.drop_lng}&key={GOOGLE_MAPS_API_KEY}"
            drop_res = requests.get(drop_geocode_url, timeout=5).json()
            drop_address = drop_res["results"][0]["formatted_address"] if drop_res.get("results") else "Drop location"
            
            # Calculate fare based on vehicle type
            fare_rates = {
                "bike": 9,
                "scooty": 11,
                "auto": 18,
                "cab": 32,
                "cab(suv)": 36,
                "pink bike": 19,
            }
            rate = fare_rates.get(ride.vehicle_type.lower(), 10)
            calculated_fare = round(distance_km * rate, 2)
            
            # Update ride with calculated values
            ride.distance_km = distance_km
            ride.fare = calculated_fare
            ride.save()
            
        else:
            # Fallback if Google Maps fails
            distance_km = 0
            duration_mins = 0
            pickup_address = f"{ride.pickup_lat}, {ride.pickup_lng}"
            drop_address = f"{ride.drop_lat}, {ride.drop_lng}"
            
    except Exception as e:
        print(f"Error getting route details: {e}")
        distance_km = 0
        duration_mins = 0
        pickup_address = f"{ride.pickup_lat}, {ride.pickup_lng}"
        drop_address = f"{ride.drop_lat}, {ride.drop_lng}"

    # Get current time for pickup_time
    now = timezone.now()
    pickup_time = now.strftime("%I:%M%p")

    return JsonResponse({
        "status": "ok",
        "ride": {
            "id": ride.id,
            "pickup_lat": ride.pickup_lat,
            "pickup_lng": ride.pickup_lng,
            "drop_lat": ride.drop_lat,
            "drop_lng": ride.drop_lng,
            "pickup_address": pickup_address,
            "drop_address": drop_address,
            "pickup_time": pickup_time,
            "distance": distance_km,
            "duration": duration_mins,
            "total_distance": distance_km,
            "total_duration": duration_mins,
            "fare": ride.fare,
            "bonus": 0,
        }
    })


@csrf_exempt
def rider_accept_ride(request):
    """Rider accepts ride and generates OTP"""
    data = json.loads(request.body.decode())
    ride_id = data.get("ride_id")
    
    try:
        ride = Ride.objects.get(id=ride_id)
    except Ride.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ride not found"}, status=404)

    if ride.status != "assigned":
        return JsonResponse({"status": "error", "detail": "Ride already taken"}, status=400)

    # Generate OTP (hardcoded for testing)
    otp = "1234"
    RIDE_OTP_STORE[ride_id] = otp
    
    ride.status = "accepted"
    ride.otp = otp
    ride.accepted_at = timezone.now()
    ride.save()

    return JsonResponse({
        "status": "ok",
        "otp": otp
    })


@csrf_exempt
def rider_reject_ride(request):
    """Rider rejects ride"""
    data = json.loads(request.body.decode())
    ride = Ride.objects.get(id=data["ride_id"])

    ride.rider = None
    ride.status = "pending"
    ride.save()

    return JsonResponse({"status": "ok"})


@csrf_exempt
def rider_at_pickup(request):
    """Rider reached pickup location"""
    data = json.loads(request.body.decode())
    ride_id = data.get("ride_id")
    
    try:
        ride = Ride.objects.get(id=ride_id)
    except Ride.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ride not found"}, status=404)

    if ride.status != "accepted":
        return JsonResponse({"status": "error", "detail": "Invalid ride state"}, status=400)

    ride.status = "at_pickup"
    ride.save()

    return JsonResponse({
        "status": "ok",
        "message": "Please enter OTP from customer"
    })


@csrf_exempt
def verify_ride_otp(request):
    """Verify OTP before starting ride"""
    data = json.loads(request.body.decode())
    ride_id = data.get("ride_id")
    entered_otp = data.get("otp")
    
    try:
        ride = Ride.objects.get(id=ride_id)
    except Ride.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ride not found"}, status=404)

    # Check OTP
    stored_otp = RIDE_OTP_STORE.get(ride_id) or ride.otp
    
    if str(entered_otp) != str(stored_otp):
        return JsonResponse({"status": "error", "detail": "Invalid OTP"}, status=400)

    # OTP verified
    ride.status = "otp_verified"
    ride.save()
    
    # Clear OTP from store
    RIDE_OTP_STORE.pop(ride_id, None)

    return JsonResponse({
        "status": "ok",
        "message": "OTP verified, you can start the ride"
    })


@csrf_exempt
def rider_start_ride(request):
    """Start the ride after OTP verification"""
    data = json.loads(request.body.decode())
    ride_id = data.get("ride_id")
    
    try:
        ride = Ride.objects.get(id=ride_id)
    except Ride.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ride not found"}, status=404)

    if ride.status != "otp_verified":
        return JsonResponse({"status": "error", "detail": "Please verify OTP first"}, status=400)

    ride.status = "started"
    ride.started_at = timezone.now()
    ride.save()

    return JsonResponse({"status": "ok"})


@csrf_exempt
def rider_end_ride(request):
    """End the ride at drop location"""
    data = json.loads(request.body.decode())
    ride_id = data.get("ride_id")
    
    try:
        ride = Ride.objects.get(id=ride_id)
    except Ride.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ride not found"}, status=404)

    if ride.status != "started":
        return JsonResponse({"status": "error", "detail": "Ride not started yet"}, status=400)

    ride.status = "completed"
    ride.completed_at = timezone.now()
    ride.save()

    return JsonResponse({
        "status": "ok",
        "fare": ride.fare,
        "distance": ride.distance_km
    })


# ======================================================
# 🔹 RIDER ONBOARDING
# ======================================================

@csrf_exempt
def save_onboarding(request):
    """Save rider onboarding details"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    rider_id = request.POST.get("rider_id")

    try:
        rider = Rider.objects.get(id=rider_id)
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)

    onboarding, created = RiderOnboarding.objects.update_or_create(
        rider=rider,
        defaults={
            "driver_name": request.POST.get("driver_name"),
            "email": request.POST.get("email"),
            "dob": request.POST.get("dob"),
            "gender": request.POST.get("gender"),
            "blood_group": request.POST.get("blood_group"),
            "emergency_contact": request.POST.get("emergency_contact"),
            "dl_number": request.POST.get("dl_number"),
            "dl_issue_date": request.POST.get("dl_issue_date"),
            "dl_expiry_date": request.POST.get("dl_expiry_date"),
            "aadhar_number": request.POST.get("aadhar_number"),
            "pan_number": request.POST.get("pan_number"),
            "present_address": request.POST.get("present_address"),
            "present_city": request.POST.get("present_city"),
            "present_state": request.POST.get("present_state"),
            "present_zip": request.POST.get("present_zip"),
            "bank_name": request.POST.get("bank_name"),
            "account_number": request.POST.get("account_number"),
            "ifsc_code": request.POST.get("ifsc_code"),
        }
    )

    # Upload images
    if request.FILES.get("dl_front"):
        onboarding.dl_front = request.FILES["dl_front"]
    if request.FILES.get("dl_back"):
        onboarding.dl_back = request.FILES["dl_back"]
    if request.FILES.get("aadhar_front"):
        onboarding.aadhar_front = request.FILES["aadhar_front"]
    if request.FILES.get("aadhar_back"):
        onboarding.aadhar_back = request.FILES["aadhar_back"]
    if request.FILES.get("pan_card"):
        onboarding.pan_card = request.FILES["pan_card"]

    onboarding.save()

    return JsonResponse({"status": "ok", "detail": "Onboarding submitted"})


def onboarding_status(request, rider_id):
    """Get rider onboarding status"""
    try:
        onboarding = RiderOnboarding.objects.get(rider_id=rider_id)
        return JsonResponse({
            "status": "ok",
            "onboarding_status": onboarding.status
        })
    except RiderOnboarding.DoesNotExist:
        return JsonResponse({"status": "ok", "onboarding_status": "not_submitted"})


# ======================================================
# 🔹 RIDE STATUS & CANCELLATION
# ======================================================

@require_GET
def ride_status(request):
    """Get ride status for customer"""
    ride_id = request.GET.get("ride_id")
    if not ride_id:
        return JsonResponse({"status": "error", "detail": "ride_id required"}, status=400)

    try:
        ride = Ride.objects.get(id=ride_id)
    except Ride.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ride not found"}, status=404)

    rider_info = None
    if ride.rider:
        rider_info = {"id": ride.rider.id, "name": ride.rider.name, "phone": ride.rider.phone}

    return JsonResponse({
        "status": "ok",
        "ride": {
            "id": ride.id,
            "status": ride.status,
            "pickup_lat": ride.pickup_lat,
            "pickup_lng": ride.pickup_lng,
            "drop_lat": ride.drop_lat,
            "drop_lng": ride.drop_lng,
            "fare": ride.fare,
            "distance_km": ride.distance_km,
            "rider": rider_info
        }
    })


@csrf_exempt
def cancel_ride(request):
    """Customer cancels a ride"""
    try:
        data = json.loads(request.body.decode())
    except Exception:
        return JsonResponse({"status":"error","detail":"Invalid JSON"}, status=400)

    ride_id = data.get("ride_id")
    if not ride_id:
        return JsonResponse({"status":"error","detail":"ride_id required"}, status=400)

    try:
        ride = Ride.objects.get(id=ride_id)
    except Ride.DoesNotExist:
        return JsonResponse({"status":"error","detail":"Ride not found"}, status=404)

    ride.status = "cancelled"
    ride.save()

    rider_info = None
    if ride.rider:
        rider_info = {"id": ride.rider.id, "name": ride.rider.name, "phone": ride.rider.phone}

    return JsonResponse({"status":"ok","detail":"ride cancelled","rider":rider_info})


# ======================================================
# 🔹 RIDER DASHBOARD
# ======================================================

def rider_dashboard(request):
    """Get rider dashboard with stats and ongoing bookings"""
    rider_id = request.GET.get("rider_id")
    if not rider_id:
        return JsonResponse({"status":"error","detail":"rider_id required"}, status=400)
    
    try:
        rider = Rider.objects.get(id=rider_id)
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)

    today = timezone.now().date()
    today_rides = Ride.objects.filter(rider=rider, created_at__date=today)

    earnings_today = round(today_rides.filter(status="completed").aggregate(total=Sum('fare'))['total'] or 0, 2)
    total_trips_today = today_rides.count()
    cancelled_today = today_rides.filter(status="cancelled").count()

    trips_taken_total = Ride.objects.filter(rider=rider, status="completed").count()

    # Ongoing bookings
    ongoing_qs = Ride.objects.filter(rider=rider, status__in=["accepted", "started"])
    ongoing_list = []
    now = timezone.now()
    for r in ongoing_qs:
        diff = r.created_at - now
        starts_in_text = "In progress"
        if diff.total_seconds() > 0:
            mins = int(diff.total_seconds() / 60)
            starts_in_text = f"{mins} mins"
        ongoing_list.append({
            "id": r.id,
            "vehicle_type": r.vehicle_type,
            "pickup_time": r.created_at.strftime("%d %b, %I:%M %p"),
            "starts_in": starts_in_text,
            "fare": r.fare,
            "distance_km": r.distance_km,
        })

    # Compute login hours
    start_of_day = timezone.make_aware(datetime.datetime.combine(today, datetime.time.min))
    end_of_day = timezone.make_aware(datetime.datetime.combine(today, datetime.time.max))

    sessions = LoginSession.objects.filter(rider=rider).filter(
        Q(started_at__date=today) | Q(ended_at__date=today) | Q(ended_at__isnull=True)
    )

    total_seconds = 0
    for s in sessions:
        s_start = s.started_at
        s_end = s.ended_at or timezone.now()
        if s_start.date() < today:
            s_start = start_of_day
        if s_end.date() > today:
            s_end = end_of_day
        delta = (s_end - s_start).total_seconds()
        if delta > 0:
            total_seconds += delta

    login_hours_today = round(total_seconds / 3600, 2)

    # Safely get profile picture and rating
    profile_picture_url = None
    try:
        if hasattr(rider, 'profile_picture') and rider.profile_picture:
            profile_picture_url = request.build_absolute_uri(rider.profile_picture.url)
    except Exception as e:
        print(f"Error getting profile picture: {e}")
    
    rider_rating = 4.5
    try:
        if hasattr(rider, 'rating') and rider.rating is not None:
            rider_rating = float(rider.rating)
    except Exception as e:
        print(f"Error getting rating: {e}")

    return JsonResponse({
        "status": "ok",
        "rider": {
            "id": rider.id,
            "phone": rider.phone,
            "name": rider.name,
            "profile_picture": profile_picture_url,
            "rating": rider_rating,
            "is_online": rider.is_online
        },
        "stats": {
            "earnings_today": earnings_today,
            "total_trips_today": total_trips_today,
            "login_hours_today": login_hours_today,
            "cancelled_rides": cancelled_today
        },
        "trips_taken_total": trips_taken_total,
        "ongoing_bookings": ongoing_list
    })


# ======================================================
# 🔹 RIDER HISTORY
# ======================================================

@require_GET
def rider_history(request):
    """Get completed ride history for a rider"""
    rider_id = request.GET.get("rider_id")
    if not rider_id:
        return JsonResponse({"status": "error", "detail": "rider_id required"}, status=400)
    
    try:
        rider = Rider.objects.get(id=rider_id)
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)
    
    completed_rides = Ride.objects.filter(
        rider=rider, 
        status="completed"
    ).order_by('-completed_at')
    
    history = []
    for ride in completed_rides:
        # Get addresses
        try:
            pickup_geocode_url = f"https://maps.googleapis.com/maps/api/geocode/json?latlng={ride.pickup_lat},{ride.pickup_lng}&key={GOOGLE_MAPS_API_KEY}"
            pickup_res = requests.get(pickup_geocode_url, timeout=5).json()
            pickup_address = pickup_res["results"][0]["formatted_address"] if pickup_res.get("results") else f"{ride.pickup_lat}, {ride.pickup_lng}"
            
            drop_geocode_url = f"https://maps.googleapis.com/maps/api/geocode/json?latlng={ride.drop_lat},{ride.drop_lng}&key={GOOGLE_MAPS_API_KEY}"
            drop_res = requests.get(drop_geocode_url, timeout=5).json()
            drop_address = drop_res["results"][0]["formatted_address"] if drop_res.get("results") else f"{ride.drop_lat}, {ride.drop_lng}"
        except:
            pickup_address = f"{ride.pickup_lat}, {ride.pickup_lng}"
            drop_address = f"{ride.drop_lat}, {ride.drop_lng}"
        
        # Calculate duration
        duration_mins = 0
        if ride.started_at and ride.completed_at:
            duration = ride.completed_at - ride.started_at
            duration_mins = int(duration.total_seconds() / 60)
        
        history.append({
            "id": ride.id,
            "ride_code": f"#0AC6C64",
            "customer_name": ride.customer.name,
            "pickup_address": pickup_address,
            "drop_address": drop_address,
            "vehicle_type": ride.vehicle_type,
            "distance_km": ride.distance_km,
            "duration_mins": duration_mins,
            "fare": ride.fare,
            "completed_at": ride.completed_at.strftime("%d/%m/%Y"),
            "completed_time": ride.completed_at.strftime("%I:%M %p"),
        })
    
    return JsonResponse({
        "status": "ok",
        "history": history
    })


# ======================================================
# 🔹 REFERRAL SYSTEM
# ======================================================

@require_GET
def get_referral_code(request):
    """Get or create referral code for a rider"""
    rider_id = request.GET.get("rider_id")
    if not rider_id:
        return JsonResponse({"status": "error", "detail": "rider_id required"}, status=400)
    
    try:
        rider = Rider.objects.get(id=rider_id)
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)
    
    referral_code, created = ReferralCode.objects.get_or_create(
        rider=rider,
        defaults={'code': ReferralCode.generate_unique_code()}
    )
    
    referrals = ReferralUsage.objects.filter(referrer=rider)
    
    referral_list = []
    for ref in referrals:
        referral_list.append({
            "referred_rider_name": ref.referred_rider.name,
            "referred_rider_phone": ref.referred_rider.phone,
            "used_at": ref.used_at.strftime("%d/%m/%Y %I:%M %p"),
            "is_active": ref.is_free_ride_valid()
        })
    
    return JsonResponse({
        "status": "ok",
        "referral_code": referral_code.code,
        "total_referrals": referral_code.total_referrals,
        "successful_referrals": referral_code.successful_referrals,
        "referrals": referral_list
    })


@csrf_exempt
def apply_referral_code(request):
    """Apply referral code for new rider (gives free rides for entire day)"""
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)
    
    data = json.loads(request.body.decode())
    rider_id = data.get("rider_id")
    referral_code = data.get("referral_code", "").strip().upper()
    
    if not rider_id or not referral_code:
        return JsonResponse({"status": "error", "detail": "rider_id and referral_code required"}, status=400)
    
    try:
        rider = Rider.objects.get(id=rider_id)
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)
    
    if hasattr(rider, 'referred_by'):
        return JsonResponse({"status": "error", "detail": "You have already used a referral code"}, status=400)
    
    try:
        ref_code = ReferralCode.objects.get(code=referral_code)
    except ReferralCode.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Invalid referral code"}, status=404)
    
    if ref_code.rider.id == rider.id:
        return JsonResponse({"status": "error", "detail": "You cannot use your own referral code"}, status=400)
    
    # Set free ride expiry to end of today
    today = timezone.now().date()
    expiry = timezone.make_aware(datetime.datetime.combine(today, time(23, 59, 59)))
    
    ReferralUsage.objects.create(
        referrer=ref_code.rider,
        referred_rider=rider,
        code_used=referral_code,
        free_ride_expiry=expiry
    )
    
    ref_code.total_referrals += 1
    ref_code.save()
    
    return JsonResponse({
        "status": "ok",
        "message": "Referral code applied! You can take unlimited free rides today!",
        "free_until": expiry.strftime("%d/%m/%Y %I:%M %p"),
        "referrer_name": ref_code.rider.name
    })


# ======================================================
# 🔹 WALLET SYSTEM (DEBT-BASED)
# ======================================================

@csrf_exempt
def get_wallet_balance(request):
    """
    Get wallet balance (amount owed to company)
    Positive balance = debt owed to company
    """
    rider_id = request.GET.get("rider_id")
    
    if not rider_id:
        return JsonResponse({"status": "error", "detail": "rider_id is required"}, status=400)
    
    try:
        rider = Rider.objects.get(id=rider_id)
        wallet, created = RiderWallet.objects.get_or_create(rider=rider)
        
        can_take_ride = wallet.balance < 20
        
        message = ""
        if not can_take_ride:
            message = f"Please pay ₹{wallet.balance:.2f} to continue taking rides"
        elif wallet.balance > 0:
            message = f"You owe ₹{wallet.balance:.2f} to the company"
        
        return JsonResponse({
            "status": "ok",
            "balance": float(wallet.balance),
            "can_take_ride": can_take_ride,
            "total_earned": float(wallet.total_earned),
            "total_recharged": float(wallet.total_recharged),
            "total_spent": float(wallet.total_spent),
            "message": message
        })
        
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)
    except Exception as e:
        return JsonResponse({"status": "error", "detail": str(e)}, status=500)


@csrf_exempt
def pay_commission(request):
    """
    Rider pays commission debt to company
    This REDUCES wallet balance (debt)
    """
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST method required"}, status=405)
    
    try:
        data = json.loads(request.body)
        rider_id = data.get("rider_id")
        amount = Decimal(str(data.get("amount", 0)))
        payment_method = data.get("payment_method", "cash")
        
        if not rider_id or amount <= 0:
            return JsonResponse({"status": "error", "detail": "Invalid rider_id or amount"}, status=400)
        
        rider = Rider.objects.get(id=rider_id)
        wallet, created = RiderWallet.objects.get_or_create(rider=rider)
        
        balance_before = wallet.balance
        
        # Reduce debt
        wallet.balance -= amount
        if wallet.balance < 0:
            wallet.balance = 0
        
        wallet.total_recharged += amount
        wallet.save()
        
        WalletTransaction.objects.create(
            wallet=wallet,
            transaction_type="payment",
            amount=amount,
            description=f"Commission payment via {payment_method}",
            balance_before=balance_before,
            balance_after=wallet.balance
        )
        
        return JsonResponse({
            "status": "ok",
            "message": f"Payment of ₹{amount:.2f} successful",
            "new_balance": float(wallet.balance),
            "can_take_ride": wallet.balance < 20
        })
        
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)
    except Exception as e:
        return JsonResponse({"status": "error", "detail": str(e)}, status=500)


@csrf_exempt
def rider_end_ride_with_commission(request):
    """
    End ride and calculate commission
    - Free ride: no commission
    - Paid ride: add 20% commission to debt
    """
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST method required"}, status=405)
    
    try:
        data = json.loads(request.body)
        ride_id = data.get("ride_id")
        
        if not ride_id:
            return JsonResponse({"status": "error", "detail": "ride_id is required"}, status=400)
        
        ride = Ride.objects.get(id=ride_id)
        
        # Check if free ride
        is_free_ride = False
        if hasattr(ride.rider, 'referred_by'):
            referral_usage = ride.rider.referred_by
            if referral_usage.is_free_ride_valid():
                is_free_ride = True
        
        if not is_free_ride:
            # Paid ride - add commission debt
            wallet, created = RiderWallet.objects.get_or_create(rider=ride.rider)
            
            balance_before = wallet.balance
            
            # 20% commission
            company_commission = float(ride.fare) * 0.20
            
            # ADD to debt
            wallet.balance += Decimal(str(company_commission))
            wallet.total_earned += ride.fare
            wallet.total_spent += Decimal(str(company_commission))
            wallet.save()
            
            WalletTransaction.objects.create(
                wallet=wallet,
                transaction_type="commission_debt",
                amount=Decimal(str(company_commission)),
                ride=ride,
                description=f"Commission for Ride #{ride.id} (₹{ride.fare:.2f} x 20%)",
                balance_before=balance_before,
                balance_after=wallet.balance
            )
            
            message = f"Ride completed. Commission ₹{company_commission:.2f} added to payment due. Total due: ₹{wallet.balance:.2f}"
        else:
            message = "Free ride completed. No commission charged!"
            wallet = RiderWallet.objects.get_or_create(rider=ride.rider)[0]
        
        ride.status = "completed"
        ride.completed_at = timezone.now()
        ride.save()
        
        return JsonResponse({
            "status": "ok",
            "message": message,
            "is_free_ride": is_free_ride,
            "commission_charged": 0 if is_free_ride else company_commission,
            "total_fare": float(ride.fare),
            "wallet_balance": float(wallet.balance)
        })
        
    except Ride.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ride not found"}, status=404)
    except Exception as e:
        return JsonResponse({"status": "error", "detail": str(e)}, status=500)


@csrf_exempt
def check_ride_eligibility(request):
    """
    Check if rider can take new ride
    Cannot take ride if debt >= ₹20
    """
    rider_id = request.GET.get("rider_id")
    
    if not rider_id:
        return JsonResponse({"status": "error", "detail": "rider_id is required"}, status=400)
    
    try:
        rider = Rider.objects.get(id=rider_id)
        
        # Check for free ride
        if hasattr(rider, 'referred_by'):
            referral_usage = rider.referred_by
            if referral_usage.is_free_ride_valid():
                return JsonResponse({
                    "status": "ok",
                    "eligible": True,
                    "reason": "free_ride",
                    "message": "You have free rides available today!"
                })
        
        # Check wallet debt
        wallet, created = RiderWallet.objects.get_or_create(rider=rider)
        
        if wallet.balance >= 20:
            return JsonResponse({
                "status": "ok",
                "eligible": False,
                "reason": "high_debt",
                "debt_amount": float(wallet.balance),
                "message": f"Please pay ₹{wallet.balance:.2f} commission to continue taking rides"
            })
        else:
            message = "You can take rides"
            if wallet.balance > 0:
                message += f". Current payment due: ₹{wallet.balance:.2f}"
            
            return JsonResponse({
                "status": "ok",
                "eligible": True,
                "reason": "low_debt",
                "debt_amount": float(wallet.balance),
                "message": message
            })
        
    except Rider.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Rider not found"}, status=404)
    except Exception as e:
        return JsonResponse({"status": "error", "detail": str(e)}, status=500)



from .models import LoginSession, SupportTicket  # add import

@csrf_exempt
def create_support_ticket(request):
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)

    data = json.loads(request.body.decode())
    rider_id = data.get("rider_id")
    customer_phone = data.get("customer_phone")
    ride_id = data.get("ride_id")
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()

    if not title or not description:
        return JsonResponse({"status": "error", "detail": "title and description required"}, status=400)

    rider = Rider.objects.filter(id=rider_id).first() if rider_id else None
    customer = UserProfile.objects.filter(phone=customer_phone).first() if customer_phone else None
    ride = Ride.objects.filter(id=ride_id).first() if ride_id else None

    source = "rider" if rider else "customer" if customer else "onboarding"
    ticket = SupportTicket.objects.create(
        source=source,
        rider=rider,
        customer=customer,
        ride=ride,
        title=title,
        description=description,
    )

    return JsonResponse({"status": "ok", "ticket_id": ticket.id})

@require_GET
def rider_tickets(request):
    rider_id = request.GET.get("rider_id")
    if not rider_id:
        return JsonResponse({"status": "error", "detail": "rider_id required"}, status=400)

    tickets = SupportTicket.objects.filter(rider_id=rider_id).order_by("-created_at")
    data = []
    for t in tickets:
        data.append({
            "id": t.id,
            "title": t.title,
            "description": t.description,
            "status": t.status,
            "priority": t.priority,
            "ride_id": t.ride_id,
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M"),
        })
    return JsonResponse({"status": "ok", "tickets": data})

@require_GET
def support_dashboard(request):
    """
    Single endpoint that powers three tabs on the web dashboard:
    - onboarding tickets
    - customer tickets
    - rider tickets
    """
    group = request.GET.get("group", "rider")  # rider|customer|onboarding
    if group not in ["rider", "customer", "onboarding"]:
        return JsonResponse({"status": "error", "detail": "invalid group"}, status=400)

    tickets = SupportTicket.objects.filter(source=group).order_by("-created_at")
    rows = []
    for t in tickets:
        rows.append({
            "id": t.id,
            "title": t.title,
            "description": t.description,
            "status": t.status,
            "priority": t.priority,
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M"),
            "rider": {
                "id": t.rider.id if t.rider else None,
                "name": t.rider.name if t.rider else None,
                "phone": t.rider.phone if t.rider else None,
            } if t.rider else None,
            "customer": {
                "name": t.customer.name if t.customer else None,
                "phone": t.customer.phone if t.customer else None,
            } if t.customer else None,
            "ride": {
                "id": t.ride.id if t.ride else None,
                "status": t.ride.status if t.ride else None,
                "fare": t.ride.fare if t.ride else None,
                "pickup": {"lat": t.ride.pickup_lat, "lng": t.ride.pickup_lng} if t.ride else None,
                "drop": {"lat": t.ride.drop_lat, "lng": t.ride.drop_lng} if t.ride else None,
            } if t.ride else None,
        })
    return JsonResponse({"status": "ok", "tickets": rows})

@csrf_exempt
def update_ticket_status(request, ticket_id):
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)
    data = json.loads(request.body.decode())
    status_value = data.get("status")
    priority = data.get("priority")
    try:
        ticket = SupportTicket.objects.get(id=ticket_id)
    except SupportTicket.DoesNotExist:
        return JsonResponse({"status": "error", "detail": "Ticket not found"}, status=404)
    if status_value:
        ticket.status = status_value
    if priority:
        ticket.priority = priority
    ticket.save()
    return JsonResponse({"status": "ok"})

@csrf_exempt
def admin_login(request):
    if request.method != "POST":
        return JsonResponse({"status": "error", "detail": "POST required"}, status=405)
    
    data = json.loads(request.body.decode())
    email = (data.get("email") or "").strip().lower()
    password = (data.get("password") or "")
    if email == "vamsi@scooty.com" and password == "scooty@1234":
        # Extremely simple token; for prod use session/JWT
        token = "ADMIN_TOKEN_" + str(int(datetime.datetime.now().timestamp()))
        return JsonResponse({"status": "ok", "token": token, "user": {"email": email, "name": "Admin"}})
    return JsonResponse({"status": "error", "detail": "Invalid credentials"}, status=401)

@require_GET
def admin_dashboard_summary(request):
    group = request.GET.get("group", "rider")
    if group not in ["rider", "customer", "onboarding"]:
        return JsonResponse({"status": "error", "detail": "invalid group"}, status=400)
    qs = SupportTicket.objects.filter(source=group)

    def count_status(s):
        return qs.filter(status=s).count()
    
    summary = {
        "open": count_status("open"),
        "new": count_status("new") if "new" in [c[0] for c in getattr(SupportTicket, "STATUS_TYPES", [])] else qs.filter(status="open").count(),
        "in_process": count_status("in_progress"),
        "closed": count_status("closed"),
    }

    latest = []
    for t in qs.order_by("-created_at")[:10]:
        latest.append({
            "id": t.id,
            "title": t.title,
            "status": t.status,
            "priority": getattr(t, "priority", "medium"),
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M"),
            "rider": ({"id": t.rider.id, "name": t.rider.name, "phone": t.rider.phone} if t.rider else None),
            "customer": ({"name": t.customer.name, "phone": t.customer.phone} if t.customer else None),
            "ride": ({"id": t.ride.id, "status": t.ride.status, "fare": t.ride.fare} if t.ride else None),
        })
    return JsonResponse({"status": "ok", "summary": summary, "latest": latest})

@require_GET
def admin_tickets(request):
    group = request.GET.get("group", "rider")
    status = request.GET.get("status")
    page = int(request.GET.get("page", 1))
    page_size = int(request.GET.get("page_size", 20))

    qs = SupportTicket.objects.all()
    if group in ["rider", "customer", "onboarding"]:
        qs = qs.filter(source=group)
    if status:
        qs = qs.filter(status=status)
    total = qs.count()
    start = (page - 1) * page_size
    end = start + page_size

    rows = []
    for t in qs.order_by("-created_at")[start:end]:
        rows.append({
            "id": t.id,
            "title": t.title,
            "description": t.description,
            "status": t.status,
            "priority": getattr(t, "priority", "medium"),
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M"),
            "rider": ({"id": t.rider.id, "name": t.rider.name, "phone": t.rider.phone} if t.rider else None),
            "customer": ({"name": t.customer.name, "phone": t.customer.phone} if t.customer else None),
            "ride": ({"id": t.ride.id, "status": t.ride.status, "fare": t.ride.fare} if t.ride else None),
        })
    return JsonResponse({"status": "ok", "total": total, "page": page, "page_size": page_size, "tickets": rows})

