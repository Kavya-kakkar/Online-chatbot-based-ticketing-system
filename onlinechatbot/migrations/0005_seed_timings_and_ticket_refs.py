from decimal import Decimal
import uuid
from django.db import migrations


def seed_data(apps, schema_editor):
    MuseumTiming = apps.get_model('onlinechatbot', 'MuseumTiming')
    Ticket = apps.get_model('onlinechatbot', 'Ticket')

    if not MuseumTiming.objects.exists():
        default_schedule = [
            ('Monday', '', '', True, 1),
            ('Tuesday', '10:00 AM', '06:00 PM', False, 2),
            ('Wednesday', '10:00 AM', '06:00 PM', False, 3),
            ('Thursday', '10:00 AM', '06:00 PM', False, 4),
            ('Friday', '10:00 AM', '08:00 PM', False, 5),
            ('Saturday', '09:30 AM', '08:00 PM', False, 6),
            ('Sunday', '10:00 AM', '06:00 PM', False, 7),
        ]
        for day, open_time, close_time, is_closed, order in default_schedule:
            MuseumTiming.objects.create(
                day=day,
                open_time=open_time,
                close_time=close_time,
                is_closed=is_closed,
                display_order=order,
            )

    for ticket in Ticket.objects.filter(booking_ref__isnull=True):
        ticket.booking_ref = f"CM-{uuid.uuid4().hex[:8].upper()}"
        if ticket.event:
            unit = ticket.event.ticket_price
        elif ticket.exhibit:
            unit = ticket.exhibit.ticket_price
        else:
            unit = Decimal('150.00')
        ticket.unit_price = unit
        ticket.total_price = (unit * Decimal(ticket.quantity)).quantize(Decimal('0.01'))
        ticket.save(update_fields=['booking_ref', 'unit_price', 'total_price'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('onlinechatbot', '0004_newslettersubscriber_partnershipinquiry_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_data, noop_reverse),
    ]
