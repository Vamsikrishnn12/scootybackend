from django.db import models
from django.utils import timezone
import string
import random


class UserProfile(models.Model):
    phone = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=100)
    gender = models.CharField(max_length=10)
    email = models.EmailField()
    profile_picture = models.ImageField(upload_to='profile_pics/', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Rider(models.Model):
    """
    Rider model with profile picture and rating
    """
    VEHICLE_TYPES = [
        ("Bike", "Bike"),
        ("Scooty", "Scooty"),
        ("Auto", "Auto"),
        ("Cab", "Cab"),
        ("Cab(SUV)", "Cab(SUV)"),
        ("Pink Scooty", "Pink Scooty"),
    ]

    phone = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=100)
    gender = models.CharField(max_length=10, default="male")
    vehicle_type = models.CharField(max_length=50, choices=VEHICLE_TYPES)
    profile_picture = models.ImageField(upload_to='rider_pics/', null=True, blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=4.50)
    
    is_online = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} - {self.vehicle_type}"


class RiderLocation(models.Model):
    rider = models.OneToOneField(Rider, on_delete=models.CASCADE)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.rider.name} - Location"


class Ride(models.Model):
    """
    Ride model with OTP verification and timestamps
    Status flow: pending -> assigned -> accepted -> at_pickup -> otp_verified -> started -> completed/cancelled
    """
    customer = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    rider = models.ForeignKey(Rider, on_delete=models.SET_NULL, null=True, blank=True)

    vehicle_type = models.CharField(max_length=50, default="Bike")

    pickup_lat = models.FloatField()
    pickup_lng = models.FloatField()
    drop_lat = models.FloatField()
    drop_lng = models.FloatField()

    distance_km = models.FloatField(default=0)
    fare = models.FloatField(default=0)

    # OTP for ride verification
    otp = models.CharField(max_length=4, null=True, blank=True)
    
    # Status flow
    status = models.CharField(max_length=20, default="pending")
    
    # Timestamps for ride tracking
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Ride {self.id} - {self.status}"


class RiderOnboarding(models.Model):
    rider = models.OneToOneField(Rider, on_delete=models.CASCADE)

    driver_name = models.CharField(max_length=100)
    email = models.EmailField()
    dob = models.DateField()
    gender = models.CharField(max_length=10)
    blood_group = models.CharField(max_length=10)
    emergency_contact = models.CharField(max_length=15)

    # Driving License
    dl_number = models.CharField(max_length=50)
    dl_issue_date = models.DateField()
    dl_expiry_date = models.DateField()
    dl_front = models.ImageField(upload_to="dl/front/", null=True, blank=True)
    dl_back = models.ImageField(upload_to="dl/back/", null=True, blank=True)

    # Aadhar
    aadhar_number = models.CharField(max_length=20)
    aadhar_front = models.ImageField(upload_to="aadhar/front/", null=True, blank=True)
    aadhar_back = models.ImageField(upload_to="aadhar/back/", null=True, blank=True)

    # PAN
    pan_number = models.CharField(max_length=20)
    pan_card = models.ImageField(upload_to="pan/", null=True, blank=True)

    # Address
    present_address = models.TextField(null=True, blank=True)
    present_city = models.CharField(max_length=100, null=True, blank=True)
    present_state = models.CharField(max_length=100, null=True, blank=True)
    present_zip = models.CharField(max_length=10, null=True, blank=True)

    # Bank
    bank_name = models.CharField(max_length=100)
    account_number = models.CharField(max_length=50)
    ifsc_code = models.CharField(max_length=20)

    status = models.CharField(max_length=20, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.rider.name} - {self.status}"


class LoginSession(models.Model):
    rider = models.ForeignKey(Rider, on_delete=models.CASCADE, related_name="login_sessions")
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    def duration_seconds(self):
        end = self.ended_at or timezone.now()
        return (end - self.started_at).total_seconds()

    def __str__(self):
        return f"{self.rider.name} session {self.started_at} - {self.ended_at or 'ongoing'}"


class ReferralCode(models.Model):
    """
    Stores unique referral codes for each rider
    """
    rider = models.OneToOneField(Rider, on_delete=models.CASCADE, related_name='referral_code')
    code = models.CharField(max_length=8, unique=True)  # e.g., "VAMSI123"
    created_at = models.DateTimeField(auto_now_add=True)
    
    # Track referrals
    total_referrals = models.IntegerField(default=0)
    successful_referrals = models.IntegerField(default=0)  # Riders who completed at least 1 ride
    
    def __str__(self):
        return f"{self.rider.name} - {self.code}"
    
    @staticmethod
    def generate_unique_code():
        """Generate a unique 8-character alphanumeric code"""
        while True:
            code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
            if not ReferralCode.objects.filter(code=code).exists():
                return code


class ReferralUsage(models.Model):
    """
    Tracks when a rider uses someone's referral code
    Gives unlimited free rides for entire day
    """
    referrer = models.ForeignKey(Rider, on_delete=models.CASCADE, related_name='referrals_made')
    referred_rider = models.OneToOneField(Rider, on_delete=models.CASCADE, related_name='referred_by')
    code_used = models.CharField(max_length=8)
    
    # Free ride tracking
    free_rides_given = models.IntegerField(default=1)  # Number of free rides (unlimited for one day)
    free_ride_expiry = models.DateTimeField()  # End of the day when code was used
    
    used_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)  # Active until expiry
    
    def __str__(self):
        return f"{self.referred_rider.name} used {self.referrer.name}'s code"
    
    def is_free_ride_valid(self):
        """Check if free ride period is still active"""
        return self.is_active and timezone.now() < self.free_ride_expiry


class RiderWallet(models.Model):
    """
    DEBT-BASED WALLET SYSTEM
    
    How it works:
    - Rider collects FULL fare (₹10) from customer in cash/GPay
    - Rider owes 20% commission (₹2) to company
    - Wallet tracks DEBT (amount owed to company)
    - Positive balance = amount rider owes
    - If debt >= ₹20, rider cannot take rides
    - Rider must pay commission to reduce debt
    """
    rider = models.OneToOneField(Rider, on_delete=models.CASCADE, related_name='wallet')
    balance = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # Debt owed
    
    # Lifetime stats
    total_earned = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # Collected from customers
    total_spent = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # Pending commission
    total_recharged = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # Paid to company
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.rider.name} - Owes ₹{self.balance}"
    
    def can_take_ride(self):
        """Check if rider can take rides (debt must be < ₹20)"""
        return self.balance < 20


class WalletTransaction(models.Model):
    """
    Track all wallet transactions
    """
    TRANSACTION_TYPES = [
        ('commission_debt', 'Commission Debt'),  # When commission is added after ride
        ('payment', 'Commission Payment'),  # When rider pays commission
        ('ride_commission', 'Ride Commission'),  # Legacy
        ('recharge', 'Wallet Recharge'),  # Legacy
        ('withdrawal', 'Withdrawal'),
        ('deduction', 'Deduction'),
        ('referral_bonus', 'Referral Bonus'),
    ]
    
    wallet = models.ForeignKey(RiderWallet, on_delete=models.CASCADE, related_name='transactions')
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    
    # Optional references
    ride = models.ForeignKey(Ride, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.TextField(blank=True)
    
    # Balance tracking
    balance_before = models.DecimalField(max_digits=10, decimal_places=2)
    balance_after = models.DecimalField(max_digits=10, decimal_places=2)
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.wallet.rider.name} - {self.transaction_type} - ₹{self.amount}"
    
    class Meta:
        ordering = ['-created_at']


class SupportTicket(models.Model):
    SOURCE_TYPES = [
        ("onboarding", "Onboarding"),
        ("customer", "Customer"),
        ("rider", "Rider"),
    ]
    STATUS_TYPES = [
        ("open", "Open"),
        ("in_progress", "In Progress"),
        ("resolved", "Resolved"),
        ("closed", "Closed"),
    ]

    source = models.CharField(max_length=20, choices=SOURCE_TYPES, default="rider")
    rider = models.ForeignKey(Rider, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets")
    customer = models.ForeignKey(UserProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets")
    ride = models.ForeignKey(Ride, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets")

    title = models.CharField(max_length=200)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_TYPES, default="open")
    priority = models.CharField(max_length=20, default="medium")  # optional
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.source} ticket #{self.id} - {self.status}"