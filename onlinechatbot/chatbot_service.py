"""Dialogflow ES integration and database-backed local development chatbot service."""

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import re
import uuid

from django.conf import settings
from django.utils import timezone

from .models import Event, Exhibit, MuseumTiming, TICKET_CATEGORY_INFO, Ticket

logger = logging.getLogger(__name__)

SESSION_ID_RE = re.compile(r'^[A-Za-z0-9_-]{8,64}$')
BOOKING_REF_RE = re.compile(r'\b(CM-[A-Z0-9]{4,12})\b', re.IGNORECASE)


@dataclass
class ChatbotReply:
    reply: str
    mode: str
    provider: str
    session_id: str
    intent: str = ''
    confidence: float | None = None
    links: list[dict[str, str]] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    error_code: str | None = None

    def to_dict(self):
        data = {
            'reply': self.reply,
            'mode': self.mode,
            'provider': self.provider,
            'session_id': self.session_id,
            'intent': self.intent,
            'links': self.links,
            'suggestions': self.suggestions,
        }
        if self.confidence is not None:
            data['confidence'] = round(float(self.confidence), 3)
        if self.error_code:
            data['error_code'] = self.error_code
        return data


def _load_dialogflow_credentials():
    """Load Google service account credentials from environment configuration."""
    raw_json = getattr(settings, 'DIALOGFLOW_CREDENTIALS_JSON', '')
    cred_path = getattr(settings, 'GOOGLE_APPLICATION_CREDENTIALS', '')

    try:
        from google.oauth2 import service_account
    except ImportError:
        return None, 'google-auth library is unavailable'

    if raw_json:
        try:
            info = json.loads(raw_json)
            if isinstance(info, dict) and info.get('type') == 'service_account':
                return service_account.Credentials.from_service_account_info(info), None
            return None, 'DIALOGFLOW_CREDENTIALS_JSON is not a service_account JSON object'
        except json.JSONDecodeError:
            return None, 'DIALOGFLOW_CREDENTIALS_JSON contains invalid JSON'

    if cred_path:
        path_obj = Path(cred_path)
        if path_obj.is_file():
            try:
                return service_account.Credentials.from_service_account_file(str(path_obj)), None
            except Exception as exc:  # pragma: no cover - defensive guard
                return None, f'Failed to read service account file: {exc.__class__.__name__}'
        return None, 'GOOGLE_APPLICATION_CREDENTIALS file does not exist'

    return None, 'No Dialogflow credentials configured'


def is_dialogflow_configured():
    """Return True only when project ID, SDK, and valid credentials are all available."""
    project_id = getattr(settings, 'DIALOGFLOW_PROJECT_ID', '')
    if not project_id:
        return False
    try:
        from google.cloud import dialogflow_v2  # noqa: F401
    except ImportError:
        return False
    creds, _ = _load_dialogflow_credentials()
    return creds is not None


def resolve_session_id(request, requested_session_id=None):
    """Maintain a stable per-user or per-browser-session Dialogflow conversation ID."""
    existing = request.session.get('chatbot_session_id')
    if existing and SESSION_ID_RE.match(existing):
        return existing

    if requested_session_id and SESSION_ID_RE.match(requested_session_id):
        prefix = f"u{request.user.id}-" if request.user.is_authenticated else 'g-'
        session_id = f"{prefix}{requested_session_id}"[:64]
    else:
        prefix = f"u{request.user.id}-" if request.user.is_authenticated else 'g-'
        session_id = f"{prefix}{uuid.uuid4().hex[:24]}"

    request.session['chatbot_session_id'] = session_id
    return session_id


def _format_timings_text():
    timings = list(MuseumTiming.objects.all())
    if not timings:
        return (
            "Ciphers Museum is open Tuesday–Sunday (10:00 AM – 6:00 PM; Fridays until 8:00 PM, "
            "Saturdays 9:30 AM – 8:00 PM) and closed on Mondays."
        )
    lines = ["Here are our current Museum Visiting Hours:"]
    for t in timings:
        if t.is_closed:
            lines.append(f"• {t.day}: Closed")
        else:
            lines.append(f"• {t.day}: {t.open_time} – {t.close_time}")
    return "\n".join(lines)


def _format_pricing_text():
    lines = ["Here are our Museum Ticket Categories & Pricing:"]
    for key, info in TICKET_CATEGORY_INFO.items():
        lines.append(f"• {info['label']}: ₹{info['price']:.0f} — {info['description']}")

    events = list(Event.objects.order_by('date')[:3])
    if events:
        lines.append("\nSpecial Event Tickets:")
        for ev in events:
            lines.append(f"• {ev.name} ({ev.date}): ₹{ev.ticket_price:.0f}")

    exhibits = list(Exhibit.objects.order_by('date')[:3])
    if exhibits:
        lines.append("\nExhibition Passes:")
        for ex in exhibits:
            lines.append(f"• {ex.title} ({ex.date}): ₹{ex.ticket_price:.0f}")
    return "\n".join(lines)


def _format_events_text():
    events = list(Event.objects.order_by('date', 'time'))
    if not events:
        return "There are no special events scheduled at the moment, though general museum admission and exhibitions remain open."
    lines = ["Upcoming & Featured Museum Events:"]
    for ev in events[:5]:
        lines.append(f"• {ev.name} — {ev.date} at {ev.time.strftime('%I:%M %p')} ({ev.location}) | ₹{ev.ticket_price:.0f}")
    return "\n".join(lines)


def _format_exhibits_text():
    exhibits = list(Exhibit.objects.order_by('date'))
    if not exhibits:
        return "New exhibitions are being curated. Check back soon or explore our permanent gallery!"
    lines = ["Current & Upcoming Museum Exhibitions:"]
    for ex in exhibits[:5]:
        lines.append(f"• {ex.title} ({ex.date}) — {ex.description[:110]} | ₹{ex.ticket_price:.0f}")
    return "\n".join(lines)


def _format_user_bookings(user, ref_query=None):
    if not user.is_authenticated:
        return (
            "For your account security, please log in first to view your booking status or manage your tickets.",
            [{'label': 'Login to View Bookings', 'url': '/login/?next=/bookings/'}],
        )

    qs = Ticket.objects.filter(user=user).select_related('event', 'exhibit').order_by('-booking_date')
    if ref_query:
        ticket = qs.filter(booking_ref__iexact=ref_query).first()
        if not ticket:
            return (
                f"No booking with reference {ref_query.upper()} was found under your account ({user.username}).",
                [{'label': 'View My Bookings', 'url': '/bookings/'}],
            )
        visit_info = f"Visit Date: {ticket.visit_date}" if ticket.visit_date else "Open-date pass"
        return (
            f"Booking {ticket.booking_ref}: {ticket.target_title} ({ticket.get_ticket_type_display()})\n"
            f"• Status: {ticket.get_status_display()}\n"
            f"• Quantity: {ticket.quantity} | Total: ₹{ticket.total_price}\n"
            f"• {visit_info}",
            [{'label': 'Manage Booking', 'url': '/bookings/'}],
        )

    tickets = list(qs[:5])
    if not tickets:
        return (
            f"You don't have any ticket bookings on your account ({user.username}) yet. Would you like to book one?",
            [{'label': 'Book Tickets Now', 'url': '/book/'}],
        )

    lines = [f"Here are your latest bookings ({user.first_name or user.username}):"]
    for t in tickets:
        vdate = str(t.visit_date) if t.visit_date else 'Flexible date'
        lines.append(
            f"• {t.booking_ref} — {t.target_title} × {t.quantity} | ₹{t.total_price} | {t.get_status_display()} ({vdate})"
        )
    return "\n".join(lines), [{'label': 'Manage My Bookings', 'url': '/bookings/'}]


def _build_local_reply(message, request, session_id):
    """Database-grounded local development assistant used when Dialogflow ES keys are unset."""
    text = message.lower().strip()
    ref_match = BOOKING_REF_RE.search(message)
    default_suggestions = ['Visiting Hours', 'Ticket Prices', 'Upcoming Events', 'How to Book', 'My Bookings']

    if ref_match or any(k in text for k in ('my booking', 'my ticket', 'booking status', 'check booking', 'reservation', 'order status')):
        ref_code = ref_match.group(1) if ref_match else None
        reply_text, links = _format_user_bookings(request.user, ref_query=ref_code)
        return ChatbotReply(
            reply=reply_text,
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='booking.status',
            links=links,
            suggestions=['Book Another Ticket', 'Cancellation Policy', 'Visiting Hours'],
        )

    if any(k in text for k in ('cancel', 'refund', 'reschedule', 'modify')):
        return ChatbotReply(
            reply=(
                "Cancellation & Refund Policy:\n"
                "• Within 24 hours of booking: 100% full refund.\n"
                "• Up to 7 days before the event/visit: 50% refund.\n"
                "• Less than 48 hours before the event/visit: Non-refundable.\n"
                "• Refunds process within 5–7 business days (full refund if cancelled by Ciphers Museum).\n\n"
                "You can view, reschedule, or cancel confirmed bookings anytime from your My Bookings dashboard."
            ),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='cancellation.policy',
            links=[
                {'label': 'My Bookings', 'url': '/bookings/'},
                {'label': 'Cancellation Policy', 'url': '/Cacellation/'},
            ],
            suggestions=['My Bookings', 'Visiting Hours', 'Book Tickets'],
        )

    if any(k in text for k in ('how to book', 'book ticket', 'buy ticket', 'purchase', 'booking procedure', 'reserve')):
        return ChatbotReply(
            reply=(
                "Booking tickets at Ciphers Museum is quick and takes 4 steps:\n"
                "1. Sign in or register an account.\n"
                "2. Open the Book Tickets page and choose General Admission, an Exhibition, or a Special Event.\n"
                "3. Select your ticket category (General, Student, Family Pass, or VIP), visit date, and quantity.\n"
                "4. Confirm to receive your instant Booking Reference (e.g. CM-XXXXXXXX) in My Bookings!"
            ),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='booking.guide',
            links=[
                {'label': 'Book Tickets Now', 'url': '/book/'},
                {'label': 'Booking Guide', 'url': '/booking_guide/'},
            ],
            suggestions=['Ticket Prices', 'Upcoming Events', 'Visiting Hours'],
        )

    if any(k in text for k in ('price', 'cost', 'fee', 'discount', 'offer', 'category', 'categories', 'student', 'family', 'vip', 'ticket')):
        return ChatbotReply(
            reply=_format_pricing_text(),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='museum.pricing',
            links=[
                {'label': 'Book Tickets', 'url': '/book/'},
                {'label': 'Special Offers', 'url': '/Offers/'},
            ],
            suggestions=['How to Book', 'Upcoming Events', 'Exhibitions'],
        )

    if any(k in text for k in ('hour', 'timing', 'time', 'open', 'close', 'schedule', 'monday', 'weekend', 'when')):
        return ChatbotReply(
            reply=_format_timings_text(),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='museum.hours',
            links=[
                {'label': 'View Timing Page', 'url': '/time/'},
                {'label': 'Book a Visit', 'url': '/book/'},
            ],
            suggestions=['Ticket Prices', 'Upcoming Events', 'Exhibitions'],
        )

    if any(k in text for k in ('event', 'republic', 'new year', 'workshop', 'celebration')):
        return ChatbotReply(
            reply=_format_events_text(),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='museum.events',
            links=[
                {'label': 'All Events', 'url': '/event/'},
                {'label': 'Book Event Ticket', 'url': '/book/'},
            ],
            suggestions=['Exhibitions', 'Ticket Prices', 'How to Book'],
        )

    if any(k in text for k in ('exhibit', 'exhibition', 'artifact', 'gallery', 'art', 'display')):
        return ChatbotReply(
            reply=_format_exhibits_text(),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='museum.exhibits',
            links=[
                {'label': 'Exhibitions', 'url': '/exhibit/'},
                {'label': 'Photo Gallery', 'url': '/Gallery/'},
            ],
            suggestions=['Upcoming Events', 'Ticket Prices', 'Visiting Hours'],
        )

    if any(k in text for k in ('faq', 'print', 'digital', 'payment', 'safe', 'support', 'contact', 'email', 'help', 'navigate', 'sitemap', 'page')):
        return ChatbotReply(
            reply=(
                "Frequently Asked Questions & Navigation:\n"
                "• Do I need to print my ticket? No — your digital booking reference (CM-XXXXXXXX) is accepted at entry.\n"
                "• Support Email: support@ciphersmuseum.com\n"
                "• Quick Pages: About Us, Museum Timing, Exhibitions, Events, Offers, FAQ, and My Bookings."
            ),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='museum.faq',
            links=[
                {'label': 'FAQ Page', 'url': '/FAQ/'},
                {'label': 'Sitemap', 'url': '/site_map/'},
                {'label': 'About Museum', 'url': '/About/'},
            ],
            suggestions=default_suggestions,
        )

    if any(k in text for k in ('about', 'museum', 'ciphers', 'history', 'mission')):
        return ChatbotReply(
            reply=(
                "Ciphers Museum is dedicated to preserving and showcasing art, cultural heritage, and historical "
                "artifacts through engaging exhibitions, seasonal events, and digital visitor services."
            ),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='museum.about',
            links=[
                {'label': 'About Us', 'url': '/About/'},
                {'label': 'Our Mission', 'url': '/mission/'},
            ],
            suggestions=default_suggestions,
        )

    if any(k in text for k in ('hi', 'hello', 'hey', 'namaste', 'good morning', 'good afternoon', 'good evening', 'thanks', 'thank you')):
        name = request.user.first_name or request.user.username if request.user.is_authenticated else 'Visitor'
        return ChatbotReply(
            reply=(
                f"Hello {name}! Welcome to Ciphers Museum. I can help you with visiting hours, "
                "ticket prices & offers, upcoming events and exhibitions, booking steps, cancellation policy, "
                "or checking your booking status."
            ),
            mode='local_mock',
            provider='local-dev-museum-assistant',
            session_id=session_id,
            intent='welcome',
            suggestions=default_suggestions,
        )

    return ChatbotReply(
        reply=(
            "I'm running in local development assistant mode right now. I can help you with:\n"
            "• Visiting hours & closed days\n"
            "• Ticket categories, discounts & pricing\n"
            "• Current exhibitions & upcoming events\n"
            "• Ticket booking guide & checking your booking status\n"
            "• Cancellation & refund policy\n\n"
            "Try clicking one of the quick options below or asking a specific question!"
        ),
        mode='local_mock',
        provider='local-dev-museum-assistant',
        session_id=session_id,
        intent='fallback',
        links=[
            {'label': 'Book Tickets', 'url': '/book/'},
            {'label': 'FAQ', 'url': '/FAQ/'},
            {'label': 'Sitemap', 'url': '/site_map/'},
        ],
        suggestions=default_suggestions,
    )


def _query_dialogflow(message, session_id):
    """Send user query to Google Dialogflow ES via the official Python SDK."""
    from google.api_core import exceptions as api_exceptions
    from google.cloud import dialogflow_v2 as dialogflow

    creds, cred_err = _load_dialogflow_credentials()
    if creds is None:
        raise RuntimeError(cred_err or 'Dialogflow credentials unavailable')

    project_id = settings.DIALOGFLOW_PROJECT_ID
    language_code = settings.DIALOGFLOW_LANGUAGE_CODE
    timeout = settings.DIALOGFLOW_TIMEOUT

    client = dialogflow.SessionsClient(credentials=creds)
    session_path = client.session_path(project_id, session_id)
    text_input = dialogflow.TextInput(text=message, language_code=language_code)
    query_input = dialogflow.QueryInput(text=text_input)

    try:
        response = client.detect_intent(
            request={'session': session_path, 'query_input': query_input},
            timeout=timeout,
        )
    except api_exceptions.DeadlineExceeded as exc:
        raise TimeoutError('Dialogflow request timed out.') from exc
    except api_exceptions.GoogleAPIError as exc:
        raise ConnectionError(f'Dialogflow API error: {exc.message}') from exc

    query_result = response.query_result
    reply_text = (query_result.fulfillment_text or '').strip()
    intent_name = query_result.intent.display_name if query_result.intent else ''
    confidence = getattr(query_result, 'intent_detection_confidence', None)

    if not reply_text:
        reply_text = (
            "I didn't receive a configured response for that topic. You can check our FAQ, "
            "Exhibitions, or Book Tickets pages for full details."
        )

    return ChatbotReply(
        reply=reply_text,
        mode='dialogflow',
        provider='google-dialogflow-es',
        session_id=session_id,
        intent=intent_name,
        confidence=confidence,
        suggestions=['Visiting Hours', 'Ticket Prices', 'Upcoming Events', 'My Bookings'],
    )


def handle_chat_message(message, request, requested_session_id=None):
    """Process an incoming chat message via Dialogflow ES or explicit local dev fallback."""
    session_id = resolve_session_id(request, requested_session_id)

    if is_dialogflow_configured():
        return _query_dialogflow(message, session_id)

    logger.info('Dialogflow ES credentials not configured; serving local_mock museum assistant.')
    return _build_local_reply(message, request, session_id)


def handle_dialogflow_webhook(payload, is_authorized=False):
    """Handle Dialogflow ES v2 fulfillment webhook requests using live PostgreSQL data."""
    query_result = payload.get('queryResult') or {}
    intent_obj = query_result.get('intent') or {}
    intent_name = (intent_obj.get('displayName') or '').lower()
    parameters = query_result.get('parameters') or {}

    if 'hour' in intent_name or 'timing' in intent_name:
        return {'fulfillmentText': _format_timings_text()}
    if 'price' in intent_name or 'pricing' in intent_name or 'ticket' in intent_name:
        return {'fulfillmentText': _format_pricing_text()}
    if 'event' in intent_name:
        return {'fulfillmentText': _format_events_text()}
    if 'exhibit' in intent_name:
        return {'fulfillmentText': _format_exhibits_text()}
    if 'cancel' in intent_name or 'refund' in intent_name:
        return {
            'fulfillmentText': (
                "Cancellations within 24 hours receive a 100% refund; up to 7 days prior receive 50%; "
                "less than 48 hours before the visit are non-refundable. Visit /bookings/ to manage your tickets."
            )
        }
    if 'booking' in intent_name:
        if not is_authorized:
            return {
                'fulfillmentText': (
                    'For your security, please sign in on the Ciphers Museum website and visit My Bookings '
                    '(/bookings/) or use the authenticated website chat widget to view your booking status.'
                )
            }
        if parameters.get('booking_ref'):
            ref = str(parameters['booking_ref']).strip()
            ticket = Ticket.objects.filter(booking_ref__iexact=ref).select_related('event', 'exhibit').first()
            if not ticket:
                return {'fulfillmentText': f'No booking was found with reference {ref}.'}
            return {
                'fulfillmentText': (
                    f"Booking {ticket.booking_ref} for {ticket.target_title} is currently "
                    f"{ticket.get_status_display()} (Quantity: {ticket.quantity}, Total: ₹{ticket.total_price})."
                )
            }

    return {
        'fulfillmentText': (
            "Welcome to Ciphers Museum! Ask about visiting hours, ticket pricing, upcoming events, "
            "exhibitions, or booking guidelines."
        )
    }
