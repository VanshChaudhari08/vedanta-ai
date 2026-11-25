import io
import json
import os
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase, Client, override_settings
from django.utils import translation
from vedanta.models import DetectionSession, DetectionResult, DiagnosticReport, Treatment, PlantSpecies, Disease, UserPreferences
from vedanta.private_uploads import upload_root, image_path


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PrivateUploadTests(TestCase):
    def test_saved_temporary_failure_can_recover_without_another_scan(self):
        self.detect()
        result = DetectionResult.objects.get()
        result.analysis_json.update(guidance_source='unavailable', guidance_error='gemini_http_503')
        result.save(update_fields=['analysis_json'])
        url = f'/user/result/?session_id={result.session_id}'
        with patch('vedanta.views.get_image_guidance') as provider:
            page = self.client.get(url)
        provider.assert_not_called()
        self.assertTrue(page.context['guidance_auto_retry'])
        self.assertIn('no-store', page['Cache-Control'])
        self.assertContains(page, 'Your saved diagnosis is ready. Retrying care guidance...')
        generated = {'organic_treatment': 'Recovered care guidance', 'prevention': ['Recovered advice'], 'severity': 'Low'}
        with patch('vedanta.views.get_image_guidance', return_value=(generated, 'gemini_vision', None)) as provider:
            response = self.client.post(f'/user/result/{result.session_id}/guidance/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Recovered care guidance', response.json()['html'])
        self.assertNotIn('Gemini', response.json()['html'])
        self.assertEqual(Treatment.objects.get(result=result).response_json['organic_treatment'], 'Recovered care guidance')
        with patch('vedanta.views.get_image_guidance') as provider:
            self.assertFalse(self.client.get(url).context['guidance_auto_retry'])
            self.assertEqual(self.client.post(f'/user/result/{result.session_id}/guidance/').status_code, 200)
        provider.assert_not_called()
        self.assertEqual(DetectionSession.objects.count(), 1)

    def test_failed_recovery_has_cooldown_and_friendly_warning(self):
        self.detect()
        result = DetectionResult.objects.get()
        with patch('vedanta.views.get_image_guidance', return_value=({}, 'unavailable', 'gemini_http_503')):
            response = self.client.post(f'/user/result/{result.session_id}/guidance/')
        self.assertIn('Care guidance is currently unavailable.', response.json()['html'])
        self.assertNotIn('Gemini', response.json()['html'])
        result.refresh_from_db()
        self.assertIn('guidance_failed_at', result.analysis_json)
        self.assertFalse(self.client.get(f'/user/result/?session_id={result.session_id}').context['guidance_auto_retry'])

    def test_missing_original_image_does_not_trigger_pointless_recovery(self):
        self.detect()
        result = DetectionResult.objects.get()
        image_path(result.analysis_json['original_image_path']).unlink()
        result.analysis_json.update(guidance_source='unavailable', guidance_error='gemini_http_503')
        result.save(update_fields=['analysis_json'])
        page = self.client.get(f'/user/result/?session_id={result.session_id}')
        self.assertFalse(page.context['guidance_auto_retry'])
        self.assertFalse(page.context['result_data']['guidance_retry_available'])
        self.assertContains(page, 'The original image is no longer available.')

    def test_invalid_streamed_image_never_runs_inference_or_completes(self):
        with patch('vedanta.views.analyze_plant_leaf_image') as analyze:
            response = self.client.post('/user/detect/', {'leaf_image': SimpleUploadedFile('leaf.jpg', b'not an image')}, HTTP_X_REQUESTED_WITH='XMLHttpRequest', HTTP_X_SCAN_PROGRESS='1')
            events = [json.loads(line) for line in b''.join(response.streaming_content).decode().splitlines()]
        analyze.assert_not_called()
        self.assertEqual(events[-1]['type'], 'error')
        self.assertNotIn(100, [event['percent'] for event in events if event['type'] == 'progress'])
        self.assertEqual(DetectionSession.objects.count(), 0)
        self.assertEqual(list((upload_root() / 'temp').iterdir()), [])

    def test_streamed_progress_uses_selected_language(self):
        from vedanta.interface_translations import TEXT
        self.client.cookies['vedanta_language'] = 'gu'
        with patch('vedanta.views.analyze_plant_leaf_image', side_effect=self.analysis):
            response = self.client.post('/user/detect/', {'leaf_image': self.upload()}, HTTP_X_REQUESTED_WITH='XMLHttpRequest', HTTP_X_SCAN_PROGRESS='1')
            events = [json.loads(line) for line in b''.join(response.streaming_content).decode().splitlines()]
        self.assertEqual(events[0]['message'], TEXT['Starting scan...'][1])
        self.assertTrue(any('\u0a80' <= char <= '\u0aff' for char in events[0]['message']))

    def test_stream_reports_real_stages_before_completion(self):
        with patch('vedanta.views.analyze_plant_leaf_image', side_effect=self.analysis) as analyze:
            response = self.client.post('/user/detect/', {'leaf_image': self.upload()}, HTTP_X_REQUESTED_WITH='XMLHttpRequest', HTTP_X_SCAN_PROGRESS='1')
            self.assertTrue(response.streaming)
            chunks = iter(response.streaming_content)
            events = []
            for expected in (0, 20, 40):
                event = json.loads(next(chunks))
                self.assertEqual(event['percent'], expected)
                events.append(event)
                analyze.assert_not_called()
            events.extend(json.loads(line) for line in b''.join(chunks).decode().splitlines())
        self.assertEqual([event['percent'] for event in events if event['type'] == 'progress'], [0, 20, 40, 60, 80, 100])
        self.assertEqual(events[-1]['type'], 'result')
        self.assertEqual(DetectionResult.objects.count(), 1)
        self.assertEqual(DiagnosticReport.objects.count(), 1)
        self.assertEqual(self.client.get(events[-1]['redirect_url']).status_code, 200)
        self.assertNotIn('last_result', self.client.session)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(list((upload_root() / 'temp').iterdir()), [])

    def test_private_stream_never_stores_results_or_images(self):
        UserPreferences.objects.create(user=self.owner, retain_images=False)
        with patch('vedanta.views.analyze_plant_leaf_image', side_effect=self.analysis):
            response = self.client.post('/user/detect/', {'leaf_image': self.upload()}, HTTP_X_REQUESTED_WITH='XMLHttpRequest', HTTP_X_SCAN_PROGRESS='1')
            events = [json.loads(line) for line in b''.join(response.streaming_content).decode().splitlines()]
        self.assertTrue(events[-1]['private_scan'])
        self.assertIn('data:image/png;base64,', events[-1]['html'])
        self.assertEqual(DetectionSession.objects.count(), 0)
        self.assertEqual(Treatment.objects.count(), 0)
        self.assertEqual(DiagnosticReport.objects.count(), 0)
        self.assertFalse(list(upload_root().rglob('*.png')))
        self.assertNotIn('last_result', self.client.session)

    def test_failed_stream_never_reports_full_completion(self):
        with patch('vedanta.views.analyze_plant_leaf_image', side_effect=RuntimeError('internal detail')), self.assertLogs('vedanta.detection_uploads', level='ERROR'):
            response = self.client.post('/user/detect/', {'leaf_image': self.upload()}, HTTP_X_REQUESTED_WITH='XMLHttpRequest', HTTP_X_SCAN_PROGRESS='1')
            events = [json.loads(line) for line in b''.join(response.streaming_content).decode().splitlines()]
        self.assertEqual(events[-1]['type'], 'error')
        self.assertNotIn('internal detail', events[-1]['error'])
        self.assertNotIn(100, [event['percent'] for event in events if event['type'] == 'progress'])
        self.assertEqual(DetectionSession.objects.count(), 0)
        self.assertEqual(list((upload_root() / 'temp').iterdir()), [])

    def setUp(self):
        self.enterContext(translation.override('en'))
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.enterContext(override_settings(BASE_DIR=Path(self.temporary.name)))
        self.owner = get_user_model().objects.create_user('owner', email='owner@example.com')
        self.other = get_user_model().objects.create_user('other', email='other@example.com')
        self.admin = get_user_model().objects.create_user('admin', is_staff=True)
        self.client.force_login(self.owner)
        self.inputs = []

    def upload(self, format='PNG'):
        stream = io.BytesIO()
        Image.new('RGB', (40, 30), 'green').save(stream, format=format)
        return SimpleUploadedFile('leaf.jpg', stream.getvalue(), content_type='image/jpeg')

    def analysis(self, source, **kwargs):
        self.inputs.append(Path(source))
        self.assertTrue(Path(source).is_file())
        self.assertTrue(Path(source).is_relative_to(upload_root() / 'temp'))
        token = uuid.uuid4().hex
        staging = kwargs['artifact_dir']
        for kind in ('original', 'annotated'):
            path = staging / kind / (token + '.png')
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (40, 30), 'green').save(path)
        data = {'disease_name': 'Test blight', 'species': 'Tomato', 'confidence_score': 88,
                'affected_percentage': 10, 'severity': 'Low', 'symptoms': ['Spots'],
                'original_image_path': f'/scan-images/original/{token}.png',
                'annotated_image_path': f'/scan-images/annotated/{token}.png',
                'guidance_source': 'pending' if kwargs['include_guidance'] is False else 'gemini_vision'}
        if kwargs['include_guidance']:
            data.update(organic_treatment='AI treatment from this image', prevention=['AI prevention'])
        return data

    def detect(self, client=None):
        with patch('vedanta.views.analyze_plant_leaf_image', side_effect=self.analysis):
            return (client or self.client).post('/user/detect/', {'leaf_image': self.upload()}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_invalid_and_unsupported_images_return_json_validation_errors(self):
        for upload in (SimpleUploadedFile('leaf.jpg', b'not an image', content_type='image/jpeg'), self.upload('GIF')):
            with patch('vedanta.views.analyze_plant_leaf_image') as analyze:
                response = self.client.post('/user/detect/', {'leaf_image': upload}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(response.status_code, 400)
            self.assertIn('valid JPG', response.json()['error'])
            analyze.assert_not_called()
        self.assertEqual(DetectionSession.objects.count(), 0)
        self.assertEqual(list((upload_root() / 'temp').iterdir()), [])

    def test_same_filename_uses_unique_request_directories_and_cleans_temporary_inputs(self):
        self.assertEqual(self.detect().status_code, 200)
        self.assertEqual(self.detect().status_code, 200)
        self.assertNotEqual(self.inputs[0], self.inputs[1])
        self.assertTrue(all(not path.exists() for path in self.inputs))
        self.assertEqual(list((upload_root() / 'temp').iterdir()), [])
        self.assertEqual(DetectionResult.objects.count(), 2)

    def test_private_images_require_ownership_and_are_not_in_static(self):
        response = self.detect()
        data = response.json()['result']
        original = data['original_image_path']
        annotated = data['annotated_image_path']
        for url in (original, annotated):
            owner_response = self.client.get(url)
            self.assertEqual(owner_response.status_code, 200)
            self.assertIn('private', owner_response['Cache-Control'])
            self.assertIn('no-store', owner_response['Cache-Control'])
            b"".join(owner_response.streaming_content)
            self.assertEqual(Client().get(url).status_code, 302)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(original).status_code, 404)
        self.assertEqual(self.client.get(annotated).status_code, 404)
        self.client.force_login(self.admin)
        staff_response = self.client.get(annotated)
        self.assertEqual(staff_response.status_code, 200)
        b"".join(staff_response.streaming_content)
        self.assertEqual(self.client.get(original).status_code, 404)
        self.assertFalse((Path(self.temporary.name) / 'static/uploads/annotated' / Path(annotated).name).exists())

    def test_engine_failure_is_generic_503_and_cleans_temporary_files(self):
        with patch('vedanta.views.analyze_plant_leaf_image', side_effect=RuntimeError('secret internal details')), self.assertLogs('vedanta.detection_uploads', level='ERROR'):
            response = self.client.post('/user/detect/', {'leaf_image': self.upload()}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('secret internal details', response.content.decode())
        self.assertEqual(list((upload_root() / 'temp').iterdir()), [])
        self.assertEqual(DetectionSession.objects.count(), 0)

    def test_database_failure_rolls_back_scan_catalog_and_result_and_removes_artifacts(self):
        with patch('vedanta.models.DiagnosticReport.objects.create', side_effect=IntegrityError('secret SQL details')), self.assertLogs('vedanta.detection_uploads', level='ERROR'):
            response = self.detect()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('secret SQL details', response.content.decode())
        for Model in (DetectionSession, DetectionResult, DiagnosticReport, PlantSpecies, Disease):
            self.assertEqual(Model.objects.count(), 0)
        self.assertFalse(list(upload_root().rglob('*.png')))

    def test_private_scan_displays_result_without_saving_any_scan_data(self):
        response = self.client.post('/user/settings/', {'action': 'privacy'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(UserPreferences.objects.get(user=self.owner).retain_images)
        self.assertFalse(self.client.get('/user/settings/').context['retain_images'])
        response = self.detect()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['private_scan'])
        self.assertIn('data:image/png;base64,', data['html'])
        self.assertIn('AI treatment from this image', data['html'])
        self.assertNotIn('data-diagnostic-export', data['html'])
        self.assertNotIn('Image not retained. Your diagnosis', data['html'])
        self.assertNotIn('session_id', data)
        for model in (DetectionSession, DetectionResult, DiagnosticReport, Treatment, Disease, PlantSpecies):
            self.assertEqual(model.objects.count(), 0)
        for key in ('last_result', 'last_session_id', 'image_analysis_results'):
            self.assertNotIn(key, self.client.session)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertFalse(list(upload_root().rglob('*.png')))
        self.assertEqual(list((upload_root() / 'temp').iterdir()), [])
        self.client.post('/user/settings/', {'action': 'privacy', 'retain_images': 'on'})
        self.assertTrue(UserPreferences.objects.get(user=self.owner).retain_images)
        self.assertEqual(self.detect().status_code, 200)
        self.assertEqual(DetectionSession.objects.count(), 1)
        self.assertEqual(DiagnosticReport.objects.count(), 1)

    def test_private_scan_without_javascript_also_saves_nothing(self):
        UserPreferences.objects.create(user=self.owner, retain_images=False)
        with patch('vedanta.views.analyze_plant_leaf_image', side_effect=self.analysis):
            response = self.client.post('/user/detect/', {'leaf_image': self.upload()})
        self.assertContains(response, 'Private scan: nothing is saved.')
        self.assertEqual(DetectionSession.objects.count(), 0)
        self.assertEqual(Treatment.objects.count(), 0)
        self.assertEqual(DiagnosticReport.objects.count(), 0)
        self.assertNotIn('last_result', self.client.session)
        self.assertFalse(list(upload_root().rglob('*.png')))

    def test_private_scan_preserves_existing_saved_scans_and_session(self):
        saved = self.detect().json()
        session_before = dict(self.client.session)
        UserPreferences.objects.create(user=self.owner, retain_images=False)
        response = self.detect()
        self.assertTrue(response.json()['private_scan'])
        self.assertEqual(dict(self.client.session), session_before)
        self.assertEqual(DetectionSession.objects.count(), 1)
        self.assertEqual(DiagnosticReport.objects.count(), 1)
        self.assertEqual(DetectionSession.objects.get().pk, saved['session_id'])

    def test_deleting_scan_removes_owned_images_without_touching_other_users_files(self):
        first = self.detect().json()
        other = Client()
        other.force_login(self.other)
        second = self.detect(other).json()
        original = image_path(first['result']['original_image_path'])
        annotated = image_path(first['result']['annotated_image_path'])
        other_image = image_path(second['result']['annotated_image_path'])
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(f"/user/history/{first['session_id']}/delete/").status_code, 302)
        self.assertFalse(original.exists())
        self.assertFalse(annotated.exists())
        self.assertTrue(other_image.exists())

    def test_clear_history_removes_images_and_shared_references_are_preserved(self):
        first = self.detect().json()
        annotated = image_path(first['result']['annotated_image_path'])
        original = image_path(first['result']['original_image_path'])
        DetectionSession.objects.create(user=self.other, image_path=first['result']['annotated_image_path'])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post('/user/history/clear-all/')
        self.assertTrue(annotated.exists())
        self.assertFalse(original.exists())

    def test_legacy_public_upload_migration_preserves_images_and_rewrites_references(self):
        root = Path(self.temporary.name)
        public = root / 'static/uploads/annotated/legacy.png'
        public.parent.mkdir(parents=True)
        public.write_bytes(b'legacy image bytes')
        scan = DetectionSession.objects.create(user=self.owner, image_path='/static/uploads/annotated/legacy.png')
        result = DetectionResult.objects.create(session=scan, confidence_score=70,
            analysis_json={'annotated_image_path': scan.image_path})
        call_command('migrate_private_uploads', stdout=io.StringIO())
        self.assertFalse(public.exists())
        self.assertEqual((upload_root() / 'annotated/legacy.png').read_bytes(), b'legacy image bytes')
        scan.refresh_from_db()
        result.refresh_from_db()
        self.assertEqual(scan.image_path, '/scan-images/annotated/legacy.png')
        self.assertEqual(result.analysis_json['annotated_image_path'], scan.image_path)
        call_command('migrate_private_uploads', stdout=io.StringIO())

    def test_delete_information_keeps_the_existing_privacy_choice(self):
        UserPreferences.objects.create(user=self.owner, retain_images=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post('/user/delete-information/')
        self.assertFalse(UserPreferences.objects.get(user=self.owner).retain_images)
