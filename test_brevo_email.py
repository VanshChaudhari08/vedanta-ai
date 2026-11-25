import json
from io import BytesIO
from email.mime.image import MIMEImage
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.core.mail import EmailMultiAlternatives
from django.test import SimpleTestCase, override_settings

from vedanta.brevo_email import BrevoDeliveryError, EmailBackend


@override_settings(BREVO_API_KEY='test-key', EMAIL_TIMEOUT=15)
class BrevoEmailTests(SimpleTestCase):
    def mail(self):
        mail = EmailMultiAlternatives('OTP', 'Your code: 123456',
            'Vedanta AI <sender@example.com>', ['owner@example.com'])
        mail.attach_alternative('<p>123456</p><img src="cid:logo">', 'text/html')
        image = MIMEImage(b'image-bytes', _subtype='png')
        image.add_header('Content-ID', '<logo>')
        mail.attach(image)
        return mail

    @patch('vedanta.brevo_email.urlopen')
    def test_https_payload_and_inline_image(self, urlopen):
        urlopen.return_value.__enter__.return_value.status = 201
        self.assertEqual(EmailBackend().send_messages([self.mail()]), 1)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.brevo.com/v3/smtp/email')
        self.assertEqual(request.get_header('Api-key'), 'test-key')
        payload = json.loads(request.data)
        self.assertEqual(payload['sender']['email'], 'sender@example.com')
        self.assertEqual(payload['to'], [{'email': 'owner@example.com'}])
        self.assertIn('123456', payload['htmlContent'])
        self.assertEqual(payload['attachment'][0]['name'], 'logo.png')
        self.assertIn('cid:logo.png', payload['htmlContent'])

    @patch('vedanta.brevo_email.urlopen')
    def test_rejection_does_not_expose_provider_body(self, urlopen):
        urlopen.side_effect = HTTPError('https://api.brevo.com', 401, 'secret', {}, None)
        with self.assertLogs('vedanta.brevo_email', level='ERROR') as logs:
            with self.assertRaisesMessage(BrevoDeliveryError, 'HTTP 401'):
                EmailBackend().send_messages([self.mail()])
        self.assertIn('HTTP 401', logs.output[0])
        self.assertNotIn('secret', logs.output[0])
        self.assertNotIn('test-key', logs.output[0])

    @patch('vedanta.brevo_email.urlopen', side_effect=URLError('private details'))
    def test_network_failure_and_fail_silently(self, urlopen):
        with self.assertRaisesMessage(BrevoDeliveryError, 'HTTPS connection failed'):
            EmailBackend().send_messages([self.mail()])
        self.assertEqual(EmailBackend(fail_silently=True).send_messages([self.mail()]), 0)

    @patch('vedanta.brevo_email.urlopen')
    def test_sender_rejection_is_classified_without_private_data(self, urlopen):
        body = json.dumps({'code': 'invalid_parameter',
            'message': 'sender private@example.com is invalid; secret OTP 123456'}).encode()
        urlopen.side_effect = HTTPError('https://api.brevo.com', 400, 'bad request', {}, BytesIO(body))
        with self.assertLogs('vedanta.brevo_email', level='ERROR') as logs:
            with self.assertRaisesMessage(BrevoDeliveryError, 'Sender rejected'):
                EmailBackend().send_messages([self.mail()])
        self.assertNotIn('private@example.com', logs.output[0])
        self.assertNotIn('123456', logs.output[0])

    @override_settings(BREVO_API_KEY='')
    @patch('vedanta.brevo_email.urlopen')
    def test_missing_key_fails_without_network(self, urlopen):
        with self.assertRaisesMessage(BrevoDeliveryError, 'not configured'):
            EmailBackend().send_messages([self.mail()])
        urlopen.assert_not_called()
