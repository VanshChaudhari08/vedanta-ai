import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vedanta.settings")
import django
django.setup()

from html.parser import HTMLParser
from pathlib import Path
import re
from django.template.loader import render_to_string
from django.test import SimpleTestCase, RequestFactory
from django.contrib.auth import get_user_model

ROOT = Path(__file__).resolve().parent


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.mobile_styles = []

    def handle_starttag(self, tag, attributes):
        data = dict(attributes)
        if tag == "link" and "mobile-tablet.css" in data.get("href", ""):
            self.mobile_styles.append(data)


class DesktopProtectionTests(SimpleTestCase):
    def test_camera_and_mobile_controls_load_before_external_vendors(self):
        request = RequestFactory().get("/user/detect/")
        request.user = get_user_model()(username="responsive-test")
        html = render_to_string("user/detect.html", request=request)
        vendor = html.index("bootstrap.bundle.min.js")
        self.assertLess(html.index("js/leaf-camera.js"), vendor)
        self.assertLess(html.index("js/mobile-responsive.js"), vendor)
        self.assertIn('id="nativeCameraInput"', html)

    def test_all_new_css_is_inside_desktop_protection_query(self):
        css = re.sub(r"/\*.*?\*/", "", (ROOT / "static/css/mobile-tablet.css").read_text(), flags=re.S).strip()
        self.assertTrue(css.startswith("@media screen and (max-width: 1023.98px) {"))
        depth = 0
        closed_at = None
        for i, char in enumerate(css):
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    closed_at = i
                    break
        self.assertEqual(depth, 0)
        self.assertEqual(closed_at, len(css) - 1, "CSS rules outside the protected media query")
        self.assertNotIn("overflow-x: hidden", css)
        self.assertNotIn("overflow-x: clip", css)

    def test_new_stylesheet_is_non_matching_at_desktop_widths_in_all_layouts(self):
        request = RequestFactory().get("/user/dashboard/")
        request.user = get_user_model()(username="responsive-test")
        for layout in ("public", "user", "admin"):
            parser = LinkParser()
            parser.feed(render_to_string(f"base/{layout}_base.html", request=request))
            self.assertEqual(len(parser.mobile_styles), 1)
            self.assertEqual(parser.mobile_styles[0]["media"], "screen and (max-width: 1023.98px)")

    def test_mobile_result_rendering_keeps_prediction_and_guidance_values(self):
        result = {
            "disease_name": "Pepper Bell Bacterial Spot",
            "scientific_name": "Scientific name supplied by the API",
            "confidence_score": 43.4, "affected_percentage": 2.3,
            "guidance_source": "gemini_vision", "species": "Pepper",
            "severity": "Unknown", "category": "Model prediction",
            "model_name": "Existing model identifier",
            "symptoms": ["Observed symptom from the image"],
            "causes": ["Possible cause supplied by the API"],
            "organic_treatment": "Organic guidance supplied by the API",
            "chemical_treatment": "Chemical guidance supplied by the API",
            "fertilizer": "Nutrition guidance supplied by the API",
            "prevention": ["Prevention supplied by the API"],
        }
        html = render_to_string("user/result_content.html", {"result_data": result})
        for value in ("43.4%", "2.3%", result["disease_name"], result["scientific_name"],
                      result["model_name"], result["organic_treatment"], result["chemical_treatment"],
                      result["fertilizer"], result["symptoms"][0], result["prevention"][0]):
            self.assertIn(value, html)
