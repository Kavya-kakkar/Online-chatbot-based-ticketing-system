from datetime import date, datetime
import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .chatbot_service import (
    handle_chat_message,
    handle_dialogflow_webhook,
    is_dialogflow_configured,
)
from .models import (
    Event,
    Exhibit,
    MuseumTiming,
    NewsletterSubscriber,
    PartnershipInquiry,
    TICKET_CATEGORY_INFO,
    Ticket,
)

logger = logging.getLogger(__name__)


def _parse_json_body(request):
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _validate_ticket_payload(target_value, ticket_type, visit_date_str, quantity_raw):
    """Validate booking parameters and return (cleaned_dict, error_message)."""
    if ticket_type not in TICKET_CATEGORY_INFO:
        return None, 'Please choose a valid ticket category.'

    try:
        quantity = int(quantity_raw)
    except (TypeError, ValueError):
        return None, 'Ticket quantity must be a whole number.'
    if quantity < 1 or quantity > 20:
        return None, 'Ticket quantity must be between 1 and 20.'

    event = None
    exhibit = None
    target_str = (target_value or 'general').strip()
    if target_str.startswith('event:'):
        try:
            event_id = int(target_str.split(':', 1)[1])
            event = Event.objects.get(pk=event_id)
        except (ValueError, Event.DoesNotExist):
            return None, 'Selected event was not found.'
    elif target_str.startswith('exhibit:'):
        try:
            exhibit_id = int(target_str.split(':', 1)[1])
            exhibit = Exhibit.objects.get(pk=exhibit_id)
        except (ValueError, Exhibit.DoesNotExist):
            return None, 'Selected exhibition was not found.'
    elif target_str != 'general':
        return None, 'Invalid booking target.'

    visit_date = None
    if visit_date_str:
        try:
            visit_date = datetime.strptime(visit_date_str.strip(), '%Y-%m-%d').date()
        except ValueError:
            return None, 'Visit date must be in YYYY-MM-DD format.'
        if visit_date < timezone.localdate():
            return None, 'Visit date cannot be in the past.'

        # Enforce museum closed-day schedule for general and exhibition visits.
        if event is None:
            weekday_name = visit_date.strftime('%A')
            closed_entry = MuseumTiming.objects.filter(day__iexact=weekday_name, is_closed=True).first()
            if closed_entry:
                return None, f'The museum is closed on {closed_entry.day}s. Please pick another visit date.'
    elif event is not None:
        visit_date = event.date
    elif exhibit is not None:
        visit_date = max(exhibit.date, timezone.localdate())
    else:
        return None, 'Please choose a visit date.'

    return {
        'event': event,
        'exhibit': exhibit,
        'ticket_type': ticket_type,
        'visit_date': visit_date,
        'quantity': quantity,
    }, None


def _serialize_ticket(ticket):
    return {
        'id': ticket.id,
        'booking_ref': ticket.booking_ref,
        'target': ticket.target_title,
        'event_id': ticket.event_id,
        'exhibit_id': ticket.exhibit_id,
        'ticket_type': ticket.ticket_type,
        'ticket_type_label': ticket.get_ticket_type_display(),
        'visit_date': ticket.visit_date.isoformat() if ticket.visit_date else None,
        'booking_date': ticket.booking_date.isoformat(),
        'quantity': ticket.quantity,
        'unit_price': str(ticket.unit_price),
        'total_price': str(ticket.total_price),
        'status': ticket.status,
        'notes': ticket.notes,
    }


def index(request):
    events = Event.objects.order_by('date')[:3]
    exhibits = Exhibit.objects.order_by('date')[:4]
    return render(request, 'index.html', {'events': events, 'exhibits': exhibits})


def About(request):
    return render(request, 'About.html')


def event(request):
    events = Event.objects.order_by('date', 'time')
    return render(request, 'event.html', {'events': events})


def exhibit(request):
    exhibits = Exhibit.objects.order_by('date')
    return render(request, 'exhibit.html', {'exhibits': exhibits})


def time(request):
    timings = MuseumTiming.objects.all()
    return render(
        request,
        'time.html',
        {'timings': timings, 'ticket_categories': TICKET_CATEGORY_INFO},
    )


def our_terms(request):
    return render(request, 'our_terms.html')


def carrer(request):
    return render(request, 'carrer.html')


def mission(request):
    return render(request, 'mission.html')


def partnerships(request):
    if request.method == 'POST':
        org_name = request.POST.get('organization_name', '').strip()
        business_email = request.POST.get('business_email', '').strip()
        message = request.POST.get('message', '').strip()

        if not org_name or not business_email:
            messages.error(request, 'Organization name and business email are required.')
            return render(
                request,
                'partnership.html',
                {'form_data': {'organization_name': org_name, 'business_email': business_email, 'message': message}},
            )

        try:
            validate_email(business_email)
        except ValidationError:
            messages.error(request, 'Please enter a valid business email address.')
            return render(
                request,
                'partnership.html',
                {'form_data': {'organization_name': org_name, 'business_email': business_email, 'message': message}},
            )

        PartnershipInquiry.objects.create(
            organization_name=org_name,
            business_email=business_email,
            message=message,
        )
        messages.success(request, 'Thank you! Your partnership inquiry has been submitted.')
        return redirect('partnerships')

    return render(request, 'partnership.html')


def FAQ(request):
    return render(request, 'FAQ.html')


def booking_guide(request):
    return render(request, 'Booking_guide.html')


def Cacellation(request):
    return render(request, 'Cacellation.html')


def site_map(request):
    return render(request, 'site_map.html')


def Newsletter(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        if not email:
            messages.error(request, 'Please enter an email address.')
            return redirect('Newsletter')
        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Please enter a valid email address.')
            return redirect('Newsletter')

        _, created = NewsletterSubscriber.objects.get_or_create(email=email)
        if created:
            messages.success(request, 'Subscribed successfully! Welcome to the Ciphers Museum newsletter.')
        else:
            messages.info(request, 'This email is already subscribed to our newsletter.')
        return redirect('Newsletter')

    return render(request, 'Newsletter.html')


def Blog(request):
    return render(request, 'Blog.html')


def Gallery(request):
    return render(request, 'Gallery.html')


def Offers(request):
    return render(request, 'Offers.html')


def Privacy(request):
    return render(request, 'Privacy.html')


@login_required
def book_ticket(request):
    events = Event.objects.order_by('date', 'time')
    exhibits = Exhibit.objects.order_by('date')
    timings = MuseumTiming.objects.all()

    selected_target = 'general'
    if request.GET.get('event'):
        selected_target = f"event:{request.GET.get('event')}"
    elif request.GET.get('exhibit'):
        selected_target = f"exhibit:{request.GET.get('exhibit')}"
    selected_type = request.GET.get('ticket_type', 'general')
    if selected_type not in TICKET_CATEGORY_INFO:
        selected_type = 'general'

    if request.method == 'POST':
        selected_target = request.POST.get('target', 'general').strip()
        selected_type = request.POST.get('ticket_type', 'general').strip()
        visit_date_str = request.POST.get('visit_date', '').strip()
        quantity_raw = request.POST.get('quantity', '1')
        notes = request.POST.get('notes', '').strip()[:255]

        cleaned, error = _validate_ticket_payload(
            selected_target, selected_type, visit_date_str, quantity_raw
        )
        if error:
            messages.error(request, error)
        else:
            ticket = Ticket.objects.create(
                user=request.user,
                event=cleaned['event'],
                exhibit=cleaned['exhibit'],
                ticket_type=cleaned['ticket_type'],
                visit_date=cleaned['visit_date'],
                quantity=cleaned['quantity'],
                notes=notes,
            )
            messages.success(
                request,
                f"Booking confirmed! Reference: {ticket.booking_ref} (Total: ₹{ticket.total_price}).",
            )
            return redirect('my_bookings')

    return render(
        request,
        'book_ticket.html',
        {
            'events': events,
            'exhibits': exhibits,
            'timings': timings,
            'ticket_categories': TICKET_CATEGORY_INFO,
            'selected_target': selected_target,
            'selected_type': selected_type,
            'today': date.today().isoformat(),
        },
    )


@login_required
def my_bookings(request):
    tickets = Ticket.objects.filter(user=request.user).select_related('event', 'exhibit').order_by('-booking_date')
    confirmed_count = tickets.filter(status='confirmed').count()
    return render(
        request,
        'my_bookings.html',
        {
            'tickets': tickets,
            'confirmed_count': confirmed_count,
            'today': date.today().isoformat(),
        },
    )


@login_required
@require_POST
def update_ticket(request, ticket_id):
    ticket = get_object_or_404(Ticket, pk=ticket_id, user=request.user)
    if ticket.status == 'cancelled':
        messages.error(request, 'Cancelled bookings cannot be modified.')
        return redirect('my_bookings')

    target = f"event:{ticket.event_id}" if ticket.event_id else (f"exhibit:{ticket.exhibit_id}" if ticket.exhibit_id else 'general')
    visit_date_str = request.POST.get('visit_date', '').strip() or (
        ticket.visit_date.isoformat() if ticket.visit_date else ''
    )
    quantity_raw = request.POST.get('quantity', str(ticket.quantity))

    cleaned, error = _validate_ticket_payload(
        target, ticket.ticket_type, visit_date_str, quantity_raw
    )
    if error:
        messages.error(request, error)
        return redirect('my_bookings')

    ticket.visit_date = cleaned['visit_date']
    ticket.quantity = cleaned['quantity']
    ticket.save()
    messages.success(request, f"Booking {ticket.booking_ref} updated (Total: ₹{ticket.total_price}).")
    return redirect('my_bookings')


@login_required
@require_POST
def cancel_ticket(request, ticket_id):
    ticket = get_object_or_404(Ticket, pk=ticket_id, user=request.user)
    if ticket.status == 'cancelled':
        messages.info(request, f"Booking {ticket.booking_ref} is already cancelled.")
        return redirect('my_bookings')

    ticket.status = 'cancelled'
    ticket.cancelled_at = timezone.now()
    ticket.save(update_fields=['status', 'cancelled_at'])
    messages.success(request, f"Booking {ticket.booking_ref} has been cancelled.")
    return redirect('my_bookings')


@require_GET
def api_museum_info(request):
    timings = [
        {
            'day': t.day,
            'open_time': t.open_time,
            'close_time': t.close_time,
            'is_closed': t.is_closed,
        }
        for t in MuseumTiming.objects.all()
    ]
    events = [
        {
            'id': ev.id,
            'name': ev.name,
            'date': ev.date.isoformat(),
            'time': ev.time.strftime('%H:%M'),
            'location': ev.location,
            'ticket_price': str(ev.ticket_price),
        }
        for ev in Event.objects.order_by('date', 'time')
    ]
    exhibits = [
        {
            'id': ex.id,
            'title': ex.title,
            'date': ex.date.isoformat(),
            'ticket_price': str(ex.ticket_price),
        }
        for ex in Exhibit.objects.order_by('date')
    ]
    categories = {
        key: {
            'label': info['label'],
            'price': str(info['price']),
            'description': info['description'],
        }
        for key, info in TICKET_CATEGORY_INFO.items()
    }
    return JsonResponse(
        {
            'museum': 'Ciphers Museum',
            'timings': timings,
            'ticket_categories': categories,
            'events': events,
            'exhibits': exhibits,
            'dialogflow_configured': is_dialogflow_configured(),
        }
    )


@require_http_methods(['GET', 'POST'])
def api_tickets(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required.'}, status=401)

    if request.method == 'GET':
        tickets = Ticket.objects.filter(user=request.user).select_related('event', 'exhibit').order_by('-booking_date')
        return JsonResponse({'tickets': [_serialize_ticket(t) for t in tickets]})

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({'error': 'Invalid JSON request body.'}, status=400)

    target = payload.get('target', 'general')
    if payload.get('event_id'):
        target = f"event:{payload.get('event_id')}"
    elif payload.get('exhibit_id'):
        target = f"exhibit:{payload.get('exhibit_id')}"

    cleaned, error = _validate_ticket_payload(
        target,
        str(payload.get('ticket_type', 'general')).strip(),
        str(payload.get('visit_date', '')).strip(),
        payload.get('quantity', 1),
    )
    if error:
        return JsonResponse({'error': error}, status=400)

    ticket = Ticket.objects.create(
        user=request.user,
        event=cleaned['event'],
        exhibit=cleaned['exhibit'],
        ticket_type=cleaned['ticket_type'],
        visit_date=cleaned['visit_date'],
        quantity=cleaned['quantity'],
        notes=str(payload.get('notes', '')).strip()[:255],
    )
    return JsonResponse({'ticket': _serialize_ticket(ticket)}, status=201)


@require_POST
def api_cancel_ticket(request, ticket_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required.'}, status=401)

    ticket = Ticket.objects.filter(pk=ticket_id, user=request.user).first()
    if ticket is None:
        return JsonResponse({'error': 'Ticket not found.'}, status=404)
    if ticket.status == 'cancelled':
        return JsonResponse({'error': 'Ticket is already cancelled.'}, status=400)

    ticket.status = 'cancelled'
    ticket.cancelled_at = timezone.now()
    ticket.save(update_fields=['status', 'cancelled_at'])
    return JsonResponse({'ticket': _serialize_ticket(ticket)})


@require_POST
def api_chatbot(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

    raw_message = payload.get('message')
    if not isinstance(raw_message, str) or not raw_message.strip():
        return JsonResponse({'error': 'Message cannot be empty.'}, status=400)

    message = raw_message.strip()
    if len(message) > 500:
        return JsonResponse({'error': 'Message is too long (maximum 500 characters).'}, status=400)

    requested_session_id = payload.get('session_id')
    if requested_session_id is not None and not isinstance(requested_session_id, str):
        requested_session_id = None

    try:
        result = handle_chat_message(message, request, requested_session_id)
        return JsonResponse(result.to_dict(), status=200)
    except TimeoutError:
        logger.warning('Dialogflow request timed out.')
        return JsonResponse(
            {'error': 'The chatbot assistant timed out. Please try again shortly.'},
            status=504,
        )
    except (ConnectionError, RuntimeError):
        logger.exception('Chatbot provider error.')
        return JsonResponse(
            {'error': 'Unable to reach the Dialogflow service right now. Please try again later.'},
            status=502,
        )
    except Exception:  # pragma: no cover - defensive boundary
        logger.exception('Unexpected error in api_chatbot.')
        return JsonResponse(
            {'error': 'An unexpected error occurred while processing your message.'},
            status=500,
        )


@csrf_exempt
@require_POST
def api_chatbot_webhook(request):
    expected_secret = getattr(settings, 'DIALOGFLOW_WEBHOOK_SECRET', '')
    provided_secret = request.headers.get('X-Dialogflow-Webhook-Secret', '')
    is_authorized = False
    if expected_secret:
        if not hmac.compare_digest(provided_secret, expected_secret):
            return JsonResponse({'error': 'Unauthorized webhook request.'}, status=403)
        is_authorized = True

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

    return JsonResponse(handle_dialogflow_webhook(payload, is_authorized=is_authorized))
