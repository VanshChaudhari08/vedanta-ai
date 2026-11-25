import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vedanta.settings")
import django
django.setup()

from django.contrib.staticfiles.views import serve
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.contrib.auth import get_user_model
from types import SimpleNamespace
from datetime import datetime


class StaticDeliveryTests(SimpleTestCase):
    @override_settings(DEBUG=True)
    def test_script_responses_have_executable_mime_type(self):
        for filename in ("theme.js", "mobile-responsive.js", "vedanta.js", "leaf-camera.js", "scan-loader.js", "youtube.js", "treatment-search.js", "ui-language.js"):
            with self.subTest(filename=filename):
                path = "js/" + filename
                response = serve(RequestFactory().get("/static/" + path), path)
                try:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["Content-Type"].split(";")[0], "text/javascript")
                finally:
                    response.close()

    def test_history_retains_six_fields_and_mobile_labels(self):
        disease = SimpleNamespace(disease_name="Example diagnosis", species=SimpleNamespace(common_name="Pepper"))
        session = SimpleNamespace(id=12, image_path="/static/example.jpg", created_at=datetime(2026, 11, 20, 12),
                                  result=SimpleNamespace(disease=disease, confidence_score=43.4, severity="High"))
        request = RequestFactory().get("/user/history/")
        request.user = get_user_model()(username="test")
        html = render_to_string("user/history.html", {"sessions": [session]}, request=request)
        self.assertIn('id="scanHistoryTable"', html)
        for label in ("Scan Thumbnail", "Diagnosed Condition", "Date &amp; Time", "AI Confidence", "Severity", "Actions"):
            self.assertIn('data-label="' + label + '"', html)
        self.assertIn("43.4%", html)
        self.assertIn("/user/result/?session_id=12", html)
        table_end = html.index('</table>')
        delete_modal = html.index('id="deleteModal12"')
        self.assertGreater(delete_modal, table_end)
        self.assertIn('scan-delete-modal-dialog', html)
        self.assertIn('overflow-wrap: anywhere', html)
