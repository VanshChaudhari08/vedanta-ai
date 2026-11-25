import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
import runpy
import tempfile
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, TestCase, override_settings
from vedanta.models import PlantSpecies, Disease, DetectionSession, DetectionResult, DiagnosticReport, Treatment, Feedback
from vedanta.views import USER_COOKIE


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SessionSecurityTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user('owner', email='owner@example.com', password='Blue!7xy', first_name='Owner')
        self.other = User.objects.create_user('other', email='other@example.com')
        self.admin = User.objects.create_user('admin', email='admin@example.com', password='Blue!7xy', is_staff=True)
        disease = Disease.objects.create(species=PlantSpecies.objects.create(common_name='Tomato'), disease_name='Blight', symptoms='Spots')
        self.scan = DetectionSession.objects.create(user=self.owner)
        self.result = DetectionResult.objects.create(session=self.scan, disease=disease, confidence_score=0,
            analysis_json={'guidance_source': 'gemini_vision', 'disease_name': 'Blight', 'symptoms': ['Spots']})
        self.report = DiagnosticReport.objects.create(result=self.result, user=self.owner)
        Treatment.objects.create(result=self.result, disease=disease, title='Care', response_json={'organic_treatment': 'Private AI treatment'})
        Feedback.objects.create(session=self.scan, user=self.owner, rating=4)
        self.other_scan = DetectionSession.objects.create(user=self.other)
        self.client.force_login(self.owner)

    def test_legacy_cookie_cannot_read_or_delete_any_database_records(self):
        client = Client()
        client.cookies[USER_COOKIE] = signing.dumps({'email': self.owner.email, 'name': 'Owner'}, salt='vedanta-user')
        for path in ('/user/history/', '/user/dashboard/', '/user/profile/', '/user/reports/'):
            self.assertEqual(client.get(path).status_code, 302)
        for path in ('/user/history/clear-all/', f'/user/history/{self.other_scan.pk}/delete/', '/user/delete-information/', '/user/delete-account/'):
            self.assertEqual(client.post(path).status_code, 302)
        self.assertEqual(DetectionSession.objects.count(), 2)
        self.assertTrue(get_user_model().objects.filter(pk=self.owner.pk).exists())
        self.assertFalse(client.get('/').context['user_authenticated'])

    def test_deactivated_account_cannot_use_an_old_cookie(self):
        self.owner.is_active = False
        self.owner.save(update_fields=['is_active'])
        self.client.cookies[USER_COOKIE] = signing.dumps({'email': self.owner.email}, salt='vedanta-user')
        self.assertEqual(self.client.post('/user/history/clear-all/').status_code, 302)
        self.assertEqual(DetectionSession.objects.count(), 2)

    def test_history_deletion_is_owner_scoped(self):
        self.assertEqual(self.client.post(f'/user/history/{self.other_scan.pk}/delete/').status_code, 404)
        self.assertEqual(self.client.post('/user/history/clear-all/').status_code, 302)
        self.assertFalse(DetectionSession.objects.filter(pk=self.scan.pk).exists())
        self.assertTrue(DetectionSession.objects.filter(pk=self.other_scan.pk).exists())

    def test_invalid_and_reversed_history_dates_are_validation_errors(self):
        for data in ({'from_date': 'bad'}, {'to_date': '2026-02-30'}, {'from_date': '2026-12-31', 'to_date': '2026-01-01'}):
            response = self.client.get('/user/history/', data)
            self.assertContains(response, 'Enter valid dates', status_code=400)
        self.assertEqual(self.client.get('/user/history/', {'from_date': '2026-01-01', 'to_date': '2026-12-31'}).status_code, 200)

    def test_admin_login_routes_to_admin_and_cannot_use_user_actions(self):
        self.client.logout()
        response = self.client.post('/login/', {'email': self.admin.email, 'password': 'Blue!7xy'})
        self.assertEqual(response.url, '/admin/dashboard/')
        for path in ('/user/dashboard/', '/user/history/', '/user/profile/'):
            self.assertRedirects(self.client.get(path), '/admin/dashboard/', fetch_redirect_response=False)
        self.assertRedirects(self.client.post('/user/history/clear-all/'), '/admin/dashboard/', fetch_redirect_response=False)
        self.assertEqual(DetectionSession.objects.count(), 2)

    def test_empty_and_zero_confidence_are_not_fabricated(self):
        empty = get_user_model().objects.create_user('empty')
        self.client.force_login(empty)
        response = self.client.get('/user/dashboard/')
        self.assertIsNone(response.context['recent_confidence'])
        self.assertContains(response, 'No completed scans yet')
        self.assertNotContains(response, '94.2')
        self.client.force_login(self.owner)
        response = self.client.get('/user/dashboard/')
        self.assertEqual(response.context['recent_confidence'], 0)
        self.assertContains(response, '0.0%')

    def test_delete_information_removes_owned_data_and_logs_out_but_keeps_login(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post('/user/delete-information/').status_code, 302)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, 'owner@example.com')
        self.assertTrue(self.owner.check_password('Blue!7xy'))
        self.assertEqual(self.owner.first_name, '')
        self.assertFalse(DetectionSession.objects.filter(user=self.owner).exists())
        self.assertFalse(DiagnosticReport.objects.filter(user=self.owner).exists())
        self.assertFalse(Treatment.objects.exists())
        self.assertFalse(Feedback.objects.filter(user=self.owner).exists())
        self.assertTrue(DetectionSession.objects.filter(pk=self.other_scan.pk).exists())
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_delete_information_removes_private_uploads(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(BASE_DIR=Path(folder)):
            image = Path(folder) / '.private/uploads/original/owned.png'
            image.parent.mkdir(parents=True)
            image.write_bytes(b'owned image')
            self.result.analysis_json['original_image_path'] = '/scan-images/original/owned.png'
            self.result.save()
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post('/user/delete-information/')
            self.assertFalse(image.exists())

    def test_account_deletion_does_not_leave_orphan_scans(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post('/user/delete-account/').status_code, 302)
        self.assertFalse(get_user_model().objects.filter(pk=self.owner.pk).exists())
        self.assertFalse(DetectionSession.objects.filter(pk=self.scan.pk).exists())
        self.assertTrue(DetectionSession.objects.filter(pk=self.other_scan.pk).exists())

    def test_destructive_actions_require_post_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for path in ('/user/delete-information/', '/user/delete-account/', '/user/history/clear-all/'):
            self.assertEqual(self.client.get(path).status_code, 405)
            self.assertEqual(client.post(path).status_code, 403)

    def test_admin_pdf_and_print_do_not_include_private_treatments(self):
        import pymupdf
        self.client.force_login(self.admin)
        with patch('vedanta.reports.attach_videos', side_effect=lambda payload, request: payload):
            response = self.client.get(f'/admin/reports/{self.report.pk}/download/')
            self.assertEqual(response.status_code, 200)
            with pymupdf.open(stream=response.content, filetype='pdf') as doc:
                self.assertNotIn('Private AI treatment', ''.join(page.get_text() for page in doc))
            self.assertNotContains(self.client.post(f'/admin/reports/{self.report.pk}/download/', {'format': 'print'}), 'Private AI treatment')
            self.client.force_login(self.owner)
            self.assertContains(self.client.post(f'/user/reports/{self.report.pk}/download/', {'format': 'print'}), 'Private AI treatment')

    def test_demo_creation_is_off_by_default_and_never_enabled_in_production(self):
        self.client.logout()
        self.assertEqual(self.client.post('/login/', {'email': 'user@vedanta.ai', 'password': 'user123'}).status_code, 401)
        self.assertFalse(get_user_model().objects.filter(email='user@vedanta.ai').exists())
        with override_settings(DEBUG=False, ENABLE_DEMO_LOGIN=True), patch.dict(os.environ, {'VEDANTA_USER_EMAIL': 'demo@example.com', 'VEDANTA_USER_PASSWORD': 'Demo!7xy'}):
            self.assertEqual(self.client.post('/login/', {'email': 'demo@example.com', 'password': 'Demo!7xy'}).status_code, 401)
        with override_settings(DEBUG=True, ENABLE_DEMO_LOGIN=True), patch.dict(os.environ, {'VEDANTA_USER_EMAIL': 'demo@example.com', 'VEDANTA_USER_PASSWORD': 'Demo!7xy'}):
            self.assertEqual(self.client.post('/login/', {'email': 'demo@example.com', 'password': 'Demo!7xy'}).status_code, 302)

    def test_production_settings_are_secure_and_require_a_secret(self):
        env = {'DJANGO_DEBUG': '0', 'DJANGO_SECRET_KEY': 'test-only-production-key-' + 'Abc123xyz!' * 6, 'DJANGO_ALLOWED_HOSTS': 'vedanta.example'}
        with patch.dict(os.environ, env):
            config = runpy.run_path(str(settings.BASE_DIR / 'vedanta/settings.py'))
            self.assertFalse(config['DEBUG'])
            self.assertTrue(config['SECURE_SSL_REDIRECT'])
            self.assertTrue(config['SESSION_COOKIE_SECURE'])
            self.assertTrue(config['CSRF_COOKIE_SECURE'])
            self.assertGreater(config['SECURE_HSTS_SECONDS'], 0)
            self.assertFalse(config['ENABLE_DEMO_LOGIN'])
        with patch.dict(os.environ, {**env, 'DJANGO_SECRET_KEY': ''}):
            with self.assertRaises(ImproperlyConfigured):
                runpy.run_path(str(settings.BASE_DIR / 'vedanta/settings.py'))
