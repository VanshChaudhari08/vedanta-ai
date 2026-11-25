import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from vedanta.models import AIModel, DetectionSession, DetectionResult, Disease, Feedback, PlantSpecies, Treatment
from vedanta.reports import report_payload
from vedanta.treatments import save_ai_treatment, treatment_guidance


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DatabaseIntegrityTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('owner', email='owner@example.com', password='Blue!7xy')
        self.other = get_user_model().objects.create_user('other', email='other@example.com')
        species = PlantSpecies.objects.create(common_name='Tomato')
        self.disease = Disease.objects.create(species=species, disease_name='Blight', symptoms='Spots')

    def result(self, **kwargs):
        return DetectionResult.objects.create(session=DetectionSession.objects.create(user=self.user),
            disease=self.disease, confidence_score=kwargs.pop('confidence_score', 80), **kwargs)

    def test_database_rejects_invalid_percentages_including_updates(self):
        result = self.result()
        for field in ('confidence_score', 'affected_percentage'):
            for value in (-0.1, 100.1, float('nan')):
                with self.subTest(field=field, value=value), self.assertRaises(IntegrityError), transaction.atomic():
                    DetectionResult.objects.filter(pk=result.pk).update(**{field: value})
            for value in (0, 100):
                DetectionResult.objects.filter(pk=result.pk).update(**{field: value})
        for value in (-1, 101):
            with self.assertRaises(IntegrityError), transaction.atomic():
                AIModel.objects.create(model_name='invalid', version='1', accuracy_score=value)

    def test_rating_range_is_enforced_in_database_and_model_validation(self):
        for value in (0, 6):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Feedback.objects.create(session=DetectionSession.objects.create(), rating=value)
            with self.assertRaises(ValidationError):
                Feedback(rating=value).full_clean()
        for value in (1, 5):
            Feedback.objects.create(session=DetectionSession.objects.create(), rating=value)

    def test_email_unique_even_when_case_or_spaces_differ(self):
        for email in ('owner@example.com', 'OWNER@EXAMPLE.COM', ' owner@example.com '):
            with self.assertRaises(IntegrityError), transaction.atomic():
                get_user_model().objects.create_user('duplicate', email=email)
        # Blank technical accounts are not email logins.
        get_user_model().objects.create_user('technical-one')
        get_user_model().objects.create_user('technical-two')

    def test_duplicate_registration_is_friendly_and_case_insensitive(self):
        response = self.client.post('/register/', {'name': 'Duplicate', 'email': 'OWNER@example.com',
            'password': 'Blue!7xy', 'confirm_password': 'Blue!7xy'})
        self.assertContains(response, 'already exists', status_code=400)

    def test_registration_handles_concurrent_email_conflict(self):
        with patch('django.contrib.auth.models.UserManager.create_user', side_effect=IntegrityError):
            response = self.client.post('/register/', {'name': 'New', 'email': 'new@example.com',
                'password': 'Blue!7xy', 'confirm_password': 'Blue!7xy'})
        self.assertContains(response, 'already exists', status_code=400)

    def test_user_profile_cannot_take_another_accounts_email(self):
        self.client.force_login(self.user)
        response = self.client.post('/user/profile/', {'first_name': 'Owner', 'last_name': '',
            'email': 'OTHER@EXAMPLE.COM', 'region': 'Gujarat, India'})
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'owner@example.com')

    def test_profile_can_change_to_unique_email_and_login(self):
        self.client.force_login(self.user)
        response = self.client.post('/user/profile/', {'first_name': 'Owner', 'last_name': '',
            'email': 'Updated@Example.com', 'region': 'Gujarat, India'})
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'updated@example.com')
        self.client.logout()
        self.assertEqual(self.client.post('/login/', {'email': 'UPDATED@example.com', 'password': 'Blue!7xy'}).status_code, 302)

    def test_same_disease_keeps_independent_severity_across_results_and_reports(self):
        low = self.result(severity='Low', analysis_json={'severity': 'Stale value'})
        high = self.result(severity='High')
        self.client.force_login(self.user)
        for result, expected in ((low, 'Low'), (high, 'High')):
            response = self.client.get('/user/result/', {'session_id': result.session_id})
            self.assertEqual(response.context['result_data']['severity'], expected)
            from vedanta.models import DiagnosticReport
            report = DiagnosticReport.objects.create(result=result)
            self.assertEqual(report_payload(report)['data']['severity'], expected)

    def test_ai_treatment_and_severity_persist_without_duplicate_analysis_content(self):
        result = self.result(analysis_json={'guidance_source': 'pending', 'disease_name': 'Blight',
            'original_image_path': '/scan-images/original/test.jpg'})
        self.client.force_login(self.user)
        generated = {'severity': 'Moderate to high based on visual coverage', 'organic_treatment': 'AI care',
                     'chemical_treatment': 'AI chemical care', 'prevention': ['AI prevention']}
        with patch('cv2.imread', return_value=object()), patch('vedanta.views.get_image_guidance',
                return_value=(generated, 'gemini_vision', None)) as api:
            path = f'/user/result/{result.session_id}/guidance/'
            self.assertEqual(self.client.post(path).status_code, 200)
            response = self.client.post(path)
        api.assert_called_once()
        self.assertIn('AI care', response.json()['html'])
        result.refresh_from_db()
        self.assertEqual(result.severity, generated['severity'])
        self.assertNotIn('organic_treatment', result.analysis_json)
        self.assertEqual(Treatment.objects.get(result=result).response_json['organic_treatment'], 'AI care')
        self.assertEqual(treatment_guidance(result)['prevention'], ['AI prevention'])
        self.assertEqual(Treatment.objects.filter(result=result).count(), 1)


class SchemaMigrationTests(TransactionTestCase):
    def test_existing_treatments_and_scan_severity_survive_migration(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        old_target = [('vedanta', '0014_remove_adminnotificationreceipt_user_and_more')]
        new_target = [('vedanta', '0020_userpreferences')]
        executor = MigrationExecutor(connection)
        try:
            executor.migrate(old_target)
            old = executor.loader.project_state(old_target).apps
            Species = old.get_model('vedanta', 'PlantSpecies')
            DiseaseModel = old.get_model('vedanta', 'Disease')
            Session = old.get_model('vedanta', 'DetectionSession')
            Result = old.get_model('vedanta', 'DetectionResult')
            TreatmentModel = old.get_model('vedanta', 'Treatment')
            species = Species.objects.create(common_name='Tomato')
            disease = DiseaseModel.objects.create(species=species, disease_name='Blight', severity_level='High', symptoms='Spots')
            result = Result.objects.create(session=Session.objects.create(), disease=disease, confidence_score=80,
                analysis_json={'severity': 'Low to moderate', 'guidance_source': 'gemini_vision',
                               'organic_treatment': 'Original AI advice', 'prevention': ['Original prevention']})
            record = TreatmentModel.objects.create(result=result, disease=disease, title='Saved care',
                response_json={'organic_treatment': 'Authoritative JSON advice'},
                organic_treatment='Duplicate text advice', application_guide='Preserve these instructions')
            legacy = TreatmentModel.objects.create(disease=disease, title='Legacy record', organic_treatment='Legacy advice')
            unknown = Result.objects.create(session=Session.objects.create(), disease=disease, confidence_score=60)
            executor = MigrationExecutor(connection)
            executor.migrate(new_target)
            current = executor.loader.project_state(new_target).apps
            Result = current.get_model('vedanta', 'DetectionResult')
            TreatmentModel = current.get_model('vedanta', 'Treatment')
            self.assertEqual(Result.objects.get(pk=result.pk).severity, 'Low to moderate')
            self.assertEqual(Result.objects.get(pk=unknown.pk).severity, 'Unknown')
            self.assertNotIn('organic_treatment', Result.objects.get(pk=result.pk).analysis_json)
            response = TreatmentModel.objects.get(pk=record.pk).response_json
            self.assertEqual(response['organic_treatment'], 'Authoritative JSON advice')
            self.assertEqual(response['application_guide'], 'Preserve these instructions')
            self.assertEqual(response['prevention'], ['Original prevention'])
            self.assertFalse(TreatmentModel.objects.filter(pk=legacy.pk).exists())
            self.assertTrue(TreatmentModel.objects.filter(pk=record.pk, result_id=result.pk).exists())
        finally:
            MigrationExecutor(connection).migrate(new_target)
