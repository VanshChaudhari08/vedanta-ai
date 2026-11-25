"""Optional Django email backend using Brevo's HTTPS transactional API."""
import base64
import json
import logging
from email.utils import parseaddr
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)


class BrevoDeliveryError(Exception):
    """Sanitized error: never include the API key or message body."""


def address(value):
    name, email = parseaddr(value)
    return {'email': email, **({'name': name} if name else {})}


def rejection_reason(error):
    """Classify provider feedback without logging its potentially private text."""
    try:
        details = json.loads(error.read(16384))
        if not isinstance(details, dict):
            return 'Unclassified provider rejection'
        message = str(details.get('message', '')).lower()
        code = details.get('code')
        if code == 'account_under_validation' or 'not activated' in message or 'not yet activated' in message:
            return 'Transactional sending requires Brevo account activation'
        if 'sender' in message:
            return 'Sender rejected; check DEFAULT_FROM_EMAIL and Brevo sender verification'
        if 'attachment' in message or 'file extension' in message:
            return 'Attachment format rejected'
        if 'ip' in message and ('unauthor' in message or 'unrecogn' in message):
            return 'Sending server IP is not authorized in Brevo'
        reasons = {
            'invalid_parameter': 'Invalid email request parameter',
            'missing_parameter': 'Required email request parameter missing',
            'permission_denied': 'Brevo account or API key lacks sending permission',
            'unauthorized': 'Brevo authentication or authorization rejected',
            'not_enough_credits': 'Brevo sending allowance unavailable',
        }
        return reasons.get(code, 'Unclassified provider rejection')
    except (ValueError, TypeError, OSError):
        return 'Provider rejection details unavailable'


class EmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or []:
            if not message.recipients():
                continue
            try:
                if not settings.BREVO_API_KEY:
                    raise BrevoDeliveryError('BREVO_API_KEY is not configured.')
                payload = {
                    'sender': address(message.from_email),
                    'subject': message.subject,
                    'textContent': message.body,
                }
                for field in ('to', 'cc', 'bcc'):
                    values = getattr(message, field)
                    if values:
                        payload[field] = [address(value) for value in values]
                if message.reply_to:
                    payload['replyTo'] = address(message.reply_to[0])
                for content, mimetype in getattr(message, 'alternatives', []):
                    if mimetype == 'text/html':
                        payload['htmlContent'] = content
                attachments = []
                for attachment in message.attachments:
                    if hasattr(attachment, 'get_payload'):
                        # Preserve the OTP template's cid image references.
                        content_id = attachment.get('Content-ID', '').strip('<>')
                        name = attachment.get_filename() or content_id or 'attachment'
                        if attachment.get_content_type() == 'image/png' and not name.endswith('.png'):
                            name += '.png'
                        if content_id and 'htmlContent' in payload:
                            payload['htmlContent'] = payload['htmlContent'].replace('cid:' + content_id, 'cid:' + name)
                        content = attachment.get_payload(decode=True)
                    else:
                        name, content, _ = attachment
                        if isinstance(content, str):
                            content = content.encode('utf-8')
                    attachments.append({'name': name, 'content': base64.b64encode(content).decode('ascii')})
                if attachments:
                    payload['attachment'] = attachments
                request = Request('https://api.brevo.com/v3/smtp/email',
                    data=json.dumps(payload).encode('utf-8'), method='POST',
                    headers={'api-key': settings.BREVO_API_KEY,
                             'Content-Type': 'application/json', 'Accept': 'application/json'})
                try:
                    with urlopen(request, timeout=settings.EMAIL_TIMEOUT) as response:
                        if response.status != 201:
                            raise BrevoDeliveryError('Brevo did not accept the email.')
                except HTTPError as error:
                    status = error.code
                    try:
                        reason = rejection_reason(error)
                    finally:
                        error.close()
                    raise BrevoDeliveryError(f'Brevo rejected the email (HTTP {status}). {reason}.') from None
                except (URLError, TimeoutError, OSError):
                    raise BrevoDeliveryError('Brevo HTTPS connection failed.') from None
                sent += 1
            except BrevoDeliveryError as error:
                # Only our fixed, sanitized diagnostics; never provider bodies.
                logger.error('Brevo email delivery failed: %s', error)
                if not self.fail_silently:
                    raise
            except Exception:
                if not self.fail_silently:
                    raise
        return sent
