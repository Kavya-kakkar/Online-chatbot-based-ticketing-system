from decimal import Decimal
from pathlib import Path
import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models


TICKET_CATEGORY_INFO = {
    'general': {
        'label': 'General Admission',
        'price': Decimal('150.00'),
        'description': 'Standard single-visitor museum entry pass.',
    },
    'student': {
        'label': 'Student Pass (50% Off)',
        'price': Decimal('75.00'),
        'description': 'Discounted entry with valid student ID at entry.',
    },
    'family': {
        'label': 'Family Day Pass (25% Off)',
        'price': Decimal('450.00'),
        'description': 'Group day pass covering up to 4 family members.',
    },
    'vip': {
        'label': 'VIP Guided Tour',
        'price': Decimal('350.00'),
        'description': 'Priority entry plus curated audio & guided tour.',
    },
}


class Exhibit(models.Model):
    date = models.DateField()
    title = models.CharField(max_length=200)
    description = models.TextField()
    ticket_price = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('150.00'))

    def __str__(self):
        return self.title


class Event(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField()
    date = models.DateField()
    time = models.TimeField()
    location = models.CharField(max_length=200)
    image = models.ImageField(upload_to='events/', blank=True, null=True)
    ticket_price = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('200.00'))

    @property
    def display_image_url(self):
        """Return media URL if present, falling back to bundled static event image."""
        if not self.image:
            return ''
        media_file = Path(settings.MEDIA_ROOT) / self.image.name
        if media_file.exists():
            return self.image.url
        static_file = Path(settings.BASE_DIR) / 'static' / self.image.name
        if static_file.exists():
            static_prefix = settings.STATIC_URL if settings.STATIC_URL.startswith('/') else f'/{settings.STATIC_URL}'
            return f"{static_prefix.rstrip('/')}/{self.image.name}"
        return self.image.url

    def __str__(self):
        return self.name


class Ticket(models.Model):
    TICKET_TYPE_CHOICES = [
        ('general', 'General Admission'),
        ('student', 'Student Pass (50% Off)'),
        ('family', 'Family Day Pass (25% Off)'),
        ('vip', 'VIP Guided Tour'),
    ]
    STATUS_CHOICES = [
        ('confirmed', 'Confirmed'),
        ('cancelled', 'Cancelled'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tickets')
    event = models.ForeignKey(Event, on_delete=models.CASCADE, blank=True, null=True)
    exhibit = models.ForeignKey(Exhibit, on_delete=models.CASCADE, blank=True, null=True)
    booking_ref = models.CharField(max_length=20, unique=True, blank=True, null=True)
    ticket_type = models.CharField(max_length=20, choices=TICKET_TYPE_CHOICES, default='general')
    visit_date = models.DateField(blank=True, null=True)
    booking_date = models.DateTimeField(auto_now_add=True)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('150.00'))
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('150.00'))
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='confirmed')
    notes = models.CharField(max_length=255, blank=True, default='')
    cancelled_at = models.DateTimeField(blank=True, null=True)

    @property
    def target_title(self):
        if self.event:
            return self.event.name
        if self.exhibit:
            return self.exhibit.title
        return 'General Museum Admission'

    def calculate_unit_price(self):
        """Determine unit price from selected event, exhibit, or ticket tier."""
        if self.event:
            base = self.event.ticket_price
        elif self.exhibit:
            base = self.exhibit.ticket_price
        else:
            base = TICKET_CATEGORY_INFO.get(self.ticket_type, TICKET_CATEGORY_INFO['general'])['price']

        if self.event or self.exhibit:
            if self.ticket_type == 'student':
                return (base * Decimal('0.50')).quantize(Decimal('0.01'))
            if self.ticket_type == 'family':
                return (base * Decimal('0.75') * Decimal('4')).quantize(Decimal('0.01'))
            if self.ticket_type == 'vip':
                return (base + Decimal('150.00')).quantize(Decimal('0.01'))
        return base

    def save(self, *args, **kwargs):
        if not self.booking_ref:
            self.booking_ref = f"CM-{uuid.uuid4().hex[:8].upper()}"
        self.unit_price = self.calculate_unit_price()
        self.total_price = (self.unit_price * Decimal(self.quantity)).quantize(Decimal('0.01'))
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.booking_ref or self.id} - {self.user.username} - {self.target_title}"


class Staff(models.Model):
    name = models.CharField(max_length=100, default='Museum Staff')
    role = models.CharField(max_length=100, default='Curator')
    contact_info = models.CharField(max_length=200, blank=True, default='')
    photo = models.ImageField(upload_to='staff/', blank=True, null=True)
    bio = models.TextField(blank=True, null=True)
    joined_date = models.DateField(auto_now_add=True)

    def __str__(self):
        return self.name


class MuseumTiming(models.Model):
    day = models.CharField(max_length=20)
    open_time = models.CharField(max_length=20, blank=True, null=True)
    close_time = models.CharField(max_length=20, blank=True, null=True)
    is_closed = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['display_order', 'id']

    def __str__(self):
        return self.day


class NewsletterSubscriber(models.Model):
    email = models.EmailField(unique=True)
    subscribed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email


class PartnershipInquiry(models.Model):
    organization_name = models.CharField(max_length=150)
    business_email = models.EmailField()
    message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.organization_name} ({self.business_email})"
