import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import Client,TestCase,override_settings
from django.core import signing
from django.contrib.auth import get_user_model
from django.utils import translation
from django.template.loader import render_to_string,get_template
from vedanta.views import USER_COOKIE
from vedanta.interface_translations import TEXT
from pathlib import Path


@override_settings(ALLOWED_HOSTS=['testserver'])
class WebsiteLanguageTests(TestCase):
    def test_login_copy_and_result_severity_follow_selected_language(self):
        for language, index in [('hi', 0), ('gu', 1)]:
            with translation.override(language):
                admin = render_to_string('authentication/admin_login.html')
                login = render_to_string('authentication/login.html')
                result = render_to_string('user/result_content.html', {'result_data': {
                    'severity': 'High', 'disease_name': 'Apple Rust Leaf',
                    'guidance_source': 'pending',
                }})
            self.assertIn(TEXT['Administrator sign in'][index], admin)
            self.assertIn(TEXT['Create an account'][index], login)
            self.assertIn(TEXT['High'][index], result)
            self.assertIn('bg-warning', result)

    def setUp(self):
        self.enterContext(translation.override('en'))
        self.client=Client(enforce_csrf_checks=True)
        self.client.force_login(get_user_model().objects.create_user("language-test", email="test@example.com", first_name="Test", last_name="User"))
        self.client.cookies[USER_COOKIE]=signing.dumps({'name':'Test User','email':'test@example.com'},salt='vedanta-user')

    def choose(self,code,next_url='/user/settings/'):
        self.client.get('/user/settings/')
        token=self.client.cookies['csrftoken'].value
        return self.client.post('/i18n/set-language/',{'language':code,'next':next_url,'csrfmiddlewaretoken':token})

    def test_settings_and_header_offer_three_native_language_names(self):
        html=self.client.get('/user/settings/').content.decode()
        self.assertIn('Language &amp; Region',html)
        self.assertIn('Website Language',html)
        self.assertIn('value="en" lang="en" selected',html)
        for code,label in [('en','English'),('hi','\u0939\u093f\u0928\u094d\u0926\u0940'),('gu','\u0a97\u0ac1\u0a9c\u0ab0\u0abe\u0aa4\u0ac0')]:
            self.assertIn(label,html)
        self.assertIn('bi-globe2',html)
        self.assertIn('value="/user/settings/"',html)

    def test_hindi_and_gujarati_preferences_persist_across_pages(self):
        for language,index in [('hi',0),('gu',1)]:
            response=self.choose(language)
            self.assertEqual(response.status_code,302)
            cookie=response.cookies['vedanta_language']
            self.assertEqual(cookie.value,language);self.assertTrue(cookie['httponly']);self.assertEqual(cookie['samesite'],'Lax')
            html=self.client.get('/user/settings/').content.decode()
            self.assertIn(f'<html lang="{language}">',html)
            self.assertIn(TEXT['Website Language'][index],html)
            self.assertIn(TEXT['Detect disease'][index],html)
            profile=self.client.get('/user/profile/').content.decode()
            self.assertIn(TEXT['Growing region'][index],profile)
            self.assertIn(TEXT['Gujarat, India'][index],profile)
            self.assertIn('Test User',html)
            self.assertIn('test@example.com',profile)
            home=self.client.get('/').content.decode()
            self.assertIn(f'<html lang="{language}">',home)
            self.assertIn(TEXT['Start free scan'][index],home)
            faq=self.client.get('/faq/').content.decode()
            self.assertIn(TEXT['How accurate is a Vedanta.ai scan?'][index],faq)
            self.assertIn(TEXT['Use natural light, keep the affected area sharp and avoid busy backgrounds.'][index],faq)

    def test_can_switch_back_to_english_and_region_cookie_is_unchanged(self):
        original=self.client.cookies[USER_COOKIE].value
        self.choose('hi');self.choose('en')
        html=self.client.get('/user/settings/').content.decode()
        self.assertIn('<html lang="en">',html);self.assertIn('Website Language',html)
        self.assertEqual(self.client.cookies[USER_COOKIE].value,original)

    def test_unsupported_language_get_csrf_and_external_redirect(self):
        self.assertEqual(self.client.get('/i18n/set-language/').status_code,405)
        self.assertEqual(self.client.post('/i18n/set-language/',{'language':'hi'}).status_code,403)
        self.assertEqual(self.choose('fr').status_code,400)
        self.assertEqual(self.choose('hi','https://untrusted.example/').headers['Location'],'/')

    def test_original_diagnosis_and_video_metadata_are_not_translated(self):
        for language in ('hi','gu'):
            with translation.override(language):
                html=render_to_string('user/result_content.html',{'result_data':{
                    'species':'Apple','disease_name':'Apple Rust Leaf',
                    'scientific_name':'Original scientific name','symptoms':['Original guidance from model'],
                    'organic_treatment':'Original treatment guidance','guidance_source':'gemini_vision'}})
            self.assertIn('Apple Rust Leaf',html);self.assertIn('Original scientific name',html)
            self.assertIn('Original treatment guidance',html)
            self.assertIn(TEXT['Diagnosed Condition'][0 if language=='hi' else 1],html)

    def test_all_changed_templates_compile(self):
        for root in ('templates/user','templates/public','templates/authentication','templates/components'):
            for path in Path(root).glob('*.html'):
                get_template(str(path.relative_to('templates')).replace('\\','/'))
