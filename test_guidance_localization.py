import os,json,tempfile
from pathlib import Path
from unittest.mock import patch,MagicMock
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import SimpleTestCase,override_settings
from django.utils import translation
from vedanta.guidance_localization import localized_guidance,translate_texts

class GuidanceLocalizationTests(SimpleTestCase):
 def test_private_translation_does_not_open_a_disk_cache(self):
  with patch('vedanta.guidance_localization.FileBasedCache') as cache, patch('vedanta.guidance_localization.translate_texts', side_effect=lambda texts,language:texts):
   translated=localized_guidance({'disease_name':'Leaf blight'},'hi',cache_results=False)
  cache.assert_not_called()
  self.assertEqual(translated['display_disease_name'],'Leaf blight')

 def test_history_disease_label_uses_selected_language_without_changing_source(self):
  from vedanta.templatetags.ui_language import disease_label
  for language, expected in [('hi', 'पत्तियों का झुलसा'), ('gu', 'પાનનો સુકારો')]:
   with translation.override(language), patch('vedanta.guidance_localization.translate_texts', return_value=[expected]):
    self.assertEqual(disease_label('Leaf blight'), expected)
  with translation.override('en'):
   self.assertEqual(disease_label('Leaf blight'), 'Leaf blight')

 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.enterContext(override_settings(BASE_DIR=Path(self.temp.name)))
  self.source={'disease_name':'Pepper Bacterial Spot','species':'Bell Pepper','scientific_name':'Xanthomonas','confidence_score':43.4,'affected_percentage':2.3,'guidance_source':'gemini_vision','symptoms':['Spots on leaves'],'organic_treatment':'Remove affected leaves.','prevention':['Keep leaves dry.']}
 def test_selected_language_cached_and_original_data_unchanged(self):
  with patch('vedanta.guidance_localization.translate_texts',return_value=['पत्तियों पर धब्बे','प्रभावित पत्तियाँ हटाएँ।','पत्तियाँ सूखी रखें।']) as translator:
   translated=localized_guidance(self.source,'hi');second=localized_guidance(self.source,'hi')
  translator.assert_called_once();self.assertEqual(translated,second)
  self.assertEqual(translated['symptoms'],['पत्तियों पर धब्बे'])
  self.assertEqual(self.source['symptoms'],['Spots on leaves'])
  for key in ['disease_name','scientific_name','confidence_score','affected_percentage']:
   self.assertEqual(translated[key],self.source[key])
 def test_failure_never_drops_guidance(self):
  with patch('vedanta.guidance_localization.translate_texts',side_effect=TimeoutError):
   result=localized_guidance(self.source,'gu')
  self.assertEqual(result['prevention'],self.source['prevention']);self.assertIn('translation_notice',result)
 def test_english_and_pending_do_not_call_provider(self):
  with patch('vedanta.guidance_localization.translate_texts') as translator:
   self.assertEqual(localized_guidance(self.source,'en'),self.source)
   localized_guidance(dict(self.source,guidance_source='pending'),'gu')
  translator.assert_not_called()
 def test_provider_numeric_changes_and_truncation_are_rejected(self):
  for finish,text in [('STOP','["20 g"]'),('MAX_TOKENS','["10 g"]'),('STOP','[]')]:
   response=MagicMock();response.read.return_value=json.dumps({'candidates':[{'finishReason':finish,'content':{'parts':[{'text':text}]}}]}).encode()
   with patch.dict(os.environ,{'GEMINI_API_KEY':'test-not-a-real-key','GUIDANCE_TRANSLATION_ENABLED':'1'}),patch('vedanta.guidance_localization.urlopen') as fetch:
    fetch.return_value.__enter__.return_value=response
    with self.assertRaises(ValueError):translate_texts(['10 g'],'hi')
 def test_numbered_report_headings_follow_website_language(self):
  from vedanta.templatetags.ui_language import translate_ui
  from vedanta.interface_translations import TEXT
  for code,index in [('hi',0),('gu',1)]:
   with translation.override(code):self.assertEqual(translate_ui('1. Symptoms'),'1. '+TEXT['Symptoms'][index])

 def test_external_translation_requires_explicit_opt_in(self):
  with patch.dict(os.environ,{'GUIDANCE_TRANSLATION_ENABLED':'0'}),patch('vedanta.guidance_localization.urlopen') as fetch:
   with self.assertRaises(RuntimeError):translate_texts(['Original guidance'],'hi')
  fetch.assert_not_called()
