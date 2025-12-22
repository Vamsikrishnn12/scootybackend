from django.contrib import admin
from .models import Rider, RiderLocation, Ride, UserProfile,RiderOnboarding

admin.site.register(Rider)
admin.site.register(RiderLocation)
admin.site.register(Ride)
admin.site.register(UserProfile)
admin.site.register(RiderOnboarding)