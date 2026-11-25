import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from django.test import RequestFactory, SimpleTestCase
from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from vedanta import views

class ProgressiveGuidanceTests(SimpleTestCase):
    def setUp(self):
        self.enterContext(patch('vedanta.views.transaction.atomic'))
        self.enterContext(patch.object(views, 'save_ai_treatment'))
        self.enterContext(patch.object(views, 'treatment_guidance', side_effect=lambda result, data: data))
        self.request = RequestFactory().post('/user/result/1/guidance/')
        self.request.user = get_user_model()(id=1, username='test')
        self.request.session = {}
        self.data = {'disease_name':'Apple Scab', 'species':'Apple', 'guidance_source':'pending',
                     'original_image_path':'/scan-images/original/leaf.jpg',
                     'annotated_image_path':'/scan-images/annotated/leaf.jpg',
                     'timings_seconds': {'model_loading': 0.1, 'detection_and_annotation': 1.0}}
        self.record = SimpleNamespace(pk=1, analysis_json=self.data, disease_id=None)

    def test_guidance_is_saved_and_rendered_after_scan(self):
        generated = views.unavailable_guidance('Apple Scab', 'Apple')
        generated.update(scientific_name='Generated scientific name', symptoms=['Generated symptom'])
        with patch.object(views, 'get_object_or_404', return_value=self.record), patch.object(
                views.DetectionResult, 'objects') as manager, patch('cv2.imread', return_value=np.zeros((30,30,3))), patch.object(
                views, 'get_image_guidance', return_value=(generated, 'gemini_vision', None)) as api:
            manager.filter.return_value.update.return_value = 1
            response = views.user_result_guidance.__wrapped__(self.request, 1)
            saved = manager.filter.return_value.update.call_args.kwargs['analysis_json']
            self.assertEqual(saved['guidance_source'], 'gemini_vision')
            self.assertEqual(saved['scientific_name'], generated['scientific_name'])
            api.assert_called_once()
            manager.select_related.return_value.filter.assert_called_once_with(session__user=self.request.user)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Generated scientific name', json.loads(response.content)['html'])

    def test_existing_guidance_does_not_generate_again(self):
        self.data.update(guidance_source='gemini_vision', scientific_name='Saved name')
        with patch.object(views, 'get_object_or_404', return_value=self.record), patch.object(
                views.DetectionResult, 'objects'), patch.object(views, 'get_image_guidance') as api:
            response = views.user_result_guidance.__wrapped__(self.request, 1)
        api.assert_not_called()
        self.assertIn('Saved name', json.loads(response.content)['html'])

    def test_concurrent_request_waits_without_api_call(self):
        self.data.update(guidance_source='loading', guidance_started_at=time.time())
        with patch.object(views, 'get_object_or_404', return_value=self.record), patch.object(
                views.DetectionResult, 'objects'), patch.object(views, 'get_image_guidance') as api:
            response = views.user_result_guidance.__wrapped__(self.request, 1)
        self.assertEqual(response.status_code, 202)
        api.assert_not_called()

    def test_unowned_cookie_session_cannot_generate_guidance(self):
        self.request.user = SimpleNamespace(is_authenticated=False)
        with patch.object(views.DetectionResult, 'objects'), patch.object(views, 'get_image_guidance') as api:
            response = views.user_result_guidance(self.request, 1)
        self.assertEqual(response.status_code, 302)
        api.assert_not_called()

    def test_pending_page_contains_background_request_and_loading_state(self):
        html = render_to_string('user/result.html', {'result_data':self.data, 'guidance_url':'/user/result/1/guidance/'}, request=self.request)
        self.assertIn('Loading scientific name and care guidance', html)
        self.assertIn('fetch(url', html)
        self.assertNotIn('Guidance unavailable. Please retry', html)

if __name__ == '__main__': unittest.main()
