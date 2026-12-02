from django.contrib import admin
from .models import (
    Event,
    Exhibit,
    MuseumTiming,
    NewsletterSubscriber,
    PartnershipInquiry,
    Staff,
    Ticket,
)


@admin.register(Exhibit)
class ExhibitAdmin(admin.ModelAdmin):
    list_display = ('title', 'date', 'ticket_price')
    search_fields = ('title', 'description')


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('name', 'date', 'time', 'location', 'ticket_price')
    search_fields = ('name', 'location', 'description')


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ('booking_ref', 'user', 'ticket_type', 'event', 'exhibit', 'visit_date', 'quantity', 'total_price', 'status', 'booking_date')
    list_filter = ('status', 'ticket_type', 'booking_date')
    search_fields = ('booking_ref', 'user__username', 'user__email')


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = ('name', 'role', 'contact_info', 'joined_date')


@admin.register(MuseumTiming)
class MuseumTimingAdmin(admin.ModelAdmin):
    list_display = ('day', 'open_time', 'close_time', 'is_closed', 'display_order')
    ordering = ('display_order', 'id')


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = ('email', 'subscribed_at')


@admin.register(PartnershipInquiry)
class PartnershipInquiryAdmin(admin.ModelAdmin):
    list_display = ('organization_name', 'business_email', 'created_at')
