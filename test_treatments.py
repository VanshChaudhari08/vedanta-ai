import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from unittest.mock import patch
from vedanta.models import PlantSpecies, Disease, Treatment, DetectionSession, DetectionResult, DiagnosticReport
from vedanta.treatments import save_ai_treatment, treatment_guidance
from vedanta.reports import report_payload, build_pdf

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TreatmentTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('grower', password='test')
        self.other = get_user_model().objects.create_user('other', password='test')
        self.admin = get_user_model().objects.create_user('admin', password='test', is_staff=True)
        species = PlantSpecies.objects.create(common_name='Tomato')
        self.disease = Disease.objects.create(species=species, disease_name='Test condition', symptoms='Spots')
        self.result = self.make_result(self.user, 'Private AI organic care')
        self.report = DiagnosticReport.objects.create(result=self.result, user=self.user)

    def make_result(self, user, organic):
        session = DetectionSession.objects.create(user=user, status='Completed')
        return DetectionResult.objects.create(session=session, disease=self.disease, confidence_score=80,
            analysis_json={'disease_name': 'Test condition', 'organic_treatment': organic,
                           'chemical_treatment': 'Private chemical advice', 'prevention': ['Private prevention'],
                           'application_guide': 'Private application guide', 'guidance_source': 'gemini_vision'})

    def test_ai_response_saved_per_scan_and_repeated_calls_do_not_duplicate(self):
        save_ai_treatment(self.result, self.result.analysis_json)
        save_ai_treatment(self.result, self.result.analysis_json)
        record = Treatment.objects.get(result=self.result)
        self.assertEqual(record.response_json['organic_treatment'], 'Private AI organic care')
        self.assertEqual(record.response_json['prevention'], ['Private prevention'])
        self.assertEqual(Treatment.objects.count(), 1)

    def test_same_disease_does_not_share_treatment_or_use_legacy_records(self):
        other = self.make_result(self.other, 'Other user private care')
        save_ai_treatment(other, other.analysis_json)
        Treatment.objects.create(disease=self.disease, title='Legacy', response_json={'organic_treatment': 'Shared old treatment'})
        self.assertEqual(treatment_guidance(self.result)['organic_treatment'], 'Private AI organic care')
        self.assertEqual(treatment_guidance(other)['organic_treatment'], 'Other user private care')

    def test_pending_or_failed_ai_not_saved(self):
        for source in ('pending', 'loading', 'unavailable'):
            save_ai_treatment(self.result, {**self.result.analysis_json, 'guidance_source': source})
        self.assertEqual(Treatment.objects.count(), 0)

    def test_owner_can_see_treatment_and_other_users_cannot(self):
        self.client.force_login(self.user)
        response = self.client.post(f'/user/result/{self.result.session_id}/guidance/')
        self.assertIn('Private AI organic care', response.json()['html'])
        self.assertTrue(Treatment.objects.filter(result=self.result).exists())
        self.assertContains(self.client.get('/user/result/', {'session_id': self.result.session_id}), 'Private AI organic care')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get('/user/result/', {'session_id': self.result.session_id}).status_code, 403)
        self.assertEqual(self.client.post(f'/user/result/{self.result.session_id}/guidance/').status_code, 404)
        self.assertEqual(self.client.get(f'/user/reports/{self.report.pk}/').status_code, 404)

    def test_ai_generation_persists_response(self):
        self.result.analysis_json = {'guidance_source': 'pending', 'disease_name': 'Test condition',
            'original_image_path': '/scan-images/original/test.jpg'}
        self.result.save()
        self.client.force_login(self.user)
        with patch('cv2.imread', return_value=object()), patch('vedanta.views.get_image_guidance', return_value=(
            {'organic_treatment': 'New generated advice', 'prevention': ['Generated step']}, 'gemini_vision', None)):
            response = self.client.post(f'/user/result/{self.result.session_id}/guidance/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Treatment.objects.get(result=self.result).response_json['organic_treatment'], 'New generated advice')

    def test_admin_treatment_section_removed_and_private_content_hidden(self):
        save_ai_treatment(self.result, self.result.analysis_json)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/admin/treatments/').status_code, 404)
        self.assertEqual(self.client.get('/admin/treatments/1/edit/').status_code, 404)
        response = self.client.get(f'/admin/history/{self.result.session_id}/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Private AI organic care')
        self.assertNotContains(response, 'Private chemical advice')
        with patch('vedanta.reports.attach_videos', side_effect=lambda payload, request: payload):
            response = self.client.get(f'/admin/reports/{self.report.pk}/')
        self.assertNotContains(response, 'Private AI organic care')
        self.assertNotContains(response, 'Private chemical advice')
        self.assertNotContains(response, '/admin/treatments/')

    def test_user_pdf_uses_saved_ai_content_admin_payload_omits_it(self):
        save_ai_treatment(self.result, self.result.analysis_json)
        payload = report_payload(self.report)
        self.assertEqual(payload['data']['organic_treatment'], 'Private AI organic care')
        import pymupdf
        with pymupdf.open(stream=build_pdf(payload), filetype='pdf') as doc:
            text = ''.join(page.get_text() for page in doc)
        self.assertIn('Private AI organic care', text)
        private = report_payload(self.report, include_treatments=False)
        self.assertNotIn('Private AI organic care', str(private['sections']))
        self.assertEqual(private['data']['organic_treatment'], '')
