import json
import os
import tempfile
import unittest
import io
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import cv2
import numpy as np
from vedanta import ai_engine as engine

class ImageAnalysisTests(unittest.TestCase):
    def test_busy_gemini_is_retried_once(self):
        busy = HTTPError('https://generativelanguage.googleapis.com', 503, 'busy', {}, None)
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'}), patch.object(
                engine, 'urlopen', side_effect=[busy, HTTPError('https://generativelanguage.googleapis.com', 503, 'busy', {}, None)]) as call, patch.object(engine.time, 'sleep') as sleep:
            result, source, error = engine.get_image_guidance(
                np.zeros((50, 50, 3), dtype=np.uint8), [], 'Apple Scab', 'Apple')
        self.assertEqual(call.call_count, 2)
        sleep.assert_called_once_with(1)
        self.assertEqual(error, 'gemini_http_503')

    def test_incomplete_gemini_response_is_not_used(self):
        response = io.BytesIO(json.dumps({'candidates': [{
            'finishReason': 'MAX_TOKENS', 'content': {'parts': [{'text': '{}'}]}
        }]}).encode())
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'}), patch.object(engine, 'urlopen', return_value=response):
            result, source, error = engine.get_image_guidance(
                np.zeros((50, 50, 3), dtype=np.uint8), [], 'Apple Scab', 'Apple')
        self.assertEqual(source, 'unavailable')
        self.assertEqual(error, 'invalid_response')

    def test_unknown_pathogen_and_empty_lists_keep_generated_guidance(self):
        guidance = {
            'scientific_name': None, 'severity': 'Unknown', 'category': 'Uncertain',
            'symptoms': [], 'causes': [], 'prevention': [],
            'organic_treatment': 'Generated organic advice',
            'chemical_treatment': 'Generated chemical advice',
            'fertilizer': 'Generated nutrition advice',
        }
        response = io.BytesIO(json.dumps({'candidates': [{'finishReason':'STOP', 'content': {'parts': [{'text':json.dumps(guidance)}]}}]}).encode())
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'}), patch.object(engine, 'urlopen', return_value=response):
            result, source, error = engine.get_image_guidance(
                np.zeros((50, 50, 3), dtype=np.uint8), [], 'Pepper Bell Bacterial Spot', 'Pepper Bell')
        self.assertEqual(source, 'gemini_vision')
        self.assertIsNone(error)
        self.assertEqual(result['scientific_name'], 'Not identified from this image')
        self.assertEqual(result['organic_treatment'], guidance['organic_treatment'])

    def test_gemini_errors_are_identified(self):
        for status, expected in ((401, 'invalid_api_key'), (403, 'access_denied'),
                                 (404, 'model_unavailable'), (429, 'rate_limited')):
            with self.subTest(status=status), patch.dict(os.environ, {'GEMINI_API_KEY':'test-key'}), patch.object(
                    engine, 'urlopen', side_effect=HTTPError('https://generativelanguage.googleapis.com', status, 'failed', {}, None)):
                result, source, error = engine.get_image_guidance(
                    np.zeros((50, 50, 3), dtype=np.uint8), [], 'Apple Scab', 'Apple')
                self.assertEqual(error, expected)
                self.assertEqual(source, 'unavailable')

    def test_only_primary_weights_are_loaded(self):
        with patch.object(engine, '_LOADED_MODELS_CACHE', None), patch.object(
                engine, 'discover_model_files', return_value=['models/potato.pt', 'models/plant_disease_best.pt']), patch.object(engine, 'YOLO') as loader:
            loaded = engine.get_all_ai_models()
            self.assertEqual([m['name'] for m in loaded], ['plant_disease_best'])
            loader.assert_called_once_with('models/plant_disease_best.pt')
            engine.get_all_ai_models()
            self.assertEqual(loader.call_count, 1)

    def test_api_failure_has_no_invented_guidance(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'}), patch.object(engine, 'urlopen', side_effect=OSError('offline')):
            result, source, error = engine.get_image_guidance(
                np.zeros((50, 50, 3), dtype=np.uint8), [], 'Banana Pestalotiopsis', 'Banana')
        self.assertEqual(source, 'unavailable')
        self.assertEqual(result['disease_name'], 'Banana Pestalotiopsis')
        self.assertEqual(result['scientific_name'], 'Unconfirmed')
        self.assertEqual(result['symptoms'], [])
        self.assertIn('unavailable', result['chemical_treatment'])

    def test_primary_model_and_labels(self):
        primary = {'name': 'plant_disease_best'}
        self.assertEqual(engine.get_models_for_crop([{'name':'potato'}, primary], 'tomato'), [primary])
        self.assertEqual(engine.clean_label_name('tomato_septoria_leaf_spot', 'plant_disease_best'), ('Tomato Septoria Leaf Spot', 'Tomato'))
        self.assertEqual(engine.clean_label_name('apple_scab', 'plant_disease_best'), ('Apple Scab', 'Apple'))

    def test_no_detection_is_inconclusive(self):
        with tempfile.TemporaryDirectory(dir=engine.BASE_DIR) as folder:
            path = Path(folder) / 'leaf.jpg'
            cv2.imwrite(str(path), np.zeros((100, 100, 3), dtype=np.uint8))
            with patch.object(engine, 'get_all_ai_models', return_value=[]), patch.dict(os.environ, {'GEMINI_API_KEY':''}), patch.object(engine, 'UPLOAD_ORIGINAL_DIR', Path(folder)), patch.object(engine, 'UPLOAD_ANNOTATED_DIR', Path(folder)):
                result = engine.analyze_plant_leaf_image(path)
            self.assertEqual(result['confidence_score'], 0)
            self.assertEqual(result['diagnosis_status'], 'inconclusive')
            self.assertEqual(result['severity'], 'Unknown')
            self.assertEqual(result['bounding_boxes'], [])

    def test_deferred_scan_does_not_call_gemini(self):
        with tempfile.TemporaryDirectory(dir=engine.BASE_DIR) as folder:
            path = Path(folder) / 'leaf.jpg'
            cv2.imwrite(str(path), np.zeros((100, 100, 3), dtype=np.uint8))
            with patch.object(engine, 'get_all_ai_models', return_value=[]), patch.object(
                    engine, 'get_image_guidance') as guidance, patch.object(
                    engine, 'UPLOAD_ORIGINAL_DIR', Path(folder)), patch.object(
                    engine, 'UPLOAD_ANNOTATED_DIR', Path(folder)):
                result = engine.analyze_plant_leaf_image(path, include_guidance=False)
            guidance.assert_not_called()
            self.assertEqual(result['guidance_source'], 'pending')
            self.assertTrue(result['annotated_image_path'])

    def test_gemini_receives_image_and_preserves_label(self):
        guidance = engine.unavailable_guidance('Tomato Early Blight', 'Tomato').copy()
        guidance['symptoms'] = ['Visible brown patches on this leaf.']
        guidance['causes'] = ['Possible fungal infection.']
        guidance['prevention'] = ['Keep foliage dry.']
        guidance.update(scientific_name='Example pathogen from Gemini',
                        organic_treatment='Image-specific biological management.',
                        chemical_treatment='Image-specific chemical guidance.',
                        fertilizer='Image-specific nutrition guidance.')
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(guidance)}]}}]}).encode()
        with patch.dict(os.environ, {'GEMINI_API_KEY':'test-key'}), patch.object(engine, 'urlopen', return_value=Response()) as call:
            result, source, error = engine.get_image_guidance(np.zeros((50,50,3), dtype=np.uint8), [], 'Tomato Early Blight', 'Tomato')
        self.assertEqual(source, 'gemini_vision')
        self.assertEqual(result['symptoms'], guidance['symptoms'])
        for field in ('scientific_name', 'organic_treatment', 'chemical_treatment', 'fertilizer', 'prevention'):
            self.assertEqual(result[field], guidance[field])
        body = json.loads(call.call_args.args[0].data)
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, 'https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent')
        self.assertEqual(request.get_header('User-agent'), 'Vedanta/1.0')
        self.assertEqual(body['contents'][0]['parts'][1]['inline_data']['mime_type'], 'image/jpeg')
        self.assertTrue(body['contents'][0]['parts'][1]['inline_data']['data'])
        self.assertEqual(body['generationConfig']['responseMimeType'], 'application/json')
        self.assertEqual(request.get_header('X-goog-api-key'), 'test-key')
        self.assertIsNone(request.get_header('Authorization'))

if __name__ == '__main__': unittest.main()
