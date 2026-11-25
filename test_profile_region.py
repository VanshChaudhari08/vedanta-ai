import os
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.core import signing
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase
from vedanta.views import user_profile, USER_COOKIE
from vedanta.regions import INDIA_REGIONS


class ProfileRegionTests(TestCase):
    def setUp(self):
        self.user=SimpleNamespace(pk=1,is_active=True,is_authenticated=True,is_staff=False,first_name='Test',last_name='User',
                                  email='test@example.com',username='test@example.com',save=Mock())

    def request(self,method='get',data=None,cookie=None,user=None):
        request=getattr(RequestFactory(),method)('/user/profile/',data or {})
        request.user=user or self.user;request.session={};request._messages=FallbackStorage(request)
        if cookie:request.COOKIES[USER_COOKIE]=cookie
        return request

    def test_default_gujarat_and_all_state_territory_choices(self):
        html=user_profile(self.request()).content.decode()
        self.assertIn('<select class="form-select" id="profileRegion" name="region" required>',html)
        self.assertIn('<option value="Gujarat, India" selected>',html)
        self.assertIn('<optgroup label="States">',html)
        self.assertIn('<optgroup label="Union territories">',html)
        self.assertEqual(html.count('<option value='),36)
        for name in ('Ladakh, India','Telangana, India','Jammu and Kashmir, India','Dadra and Nagar Haveli and Daman and Diu, India'):
            self.assertIn(name,html)

    def test_selected_region_survives_authenticated_profile_save_and_reload(self):
        response=user_profile(self.request('post',{'first_name':'Test','last_name':'User','email':'test@example.com','region':'Ladakh, India'}))
        self.assertEqual(response.status_code,302);self.user.save.assert_called_once()
        cookie=response.cookies[USER_COOKIE].value
        self.assertEqual(signing.loads(cookie,salt='vedanta-user')['region'],'Ladakh, India')
        html=user_profile(self.request(cookie=cookie)).content.decode()
        self.assertIn('<option value="Ladakh, India" selected>',html)
        self.assertNotIn('<option value="Gujarat, India" selected>',html)

    def test_invalid_region_does_not_save_profile(self):
        response=user_profile(self.request('post',{'first_name':'Test','email':'test@example.com','region':'Unlisted region'}))
        self.assertEqual(response.status_code,400);self.user.save.assert_not_called()
        self.assertIn('Select an Indian state or union territory.',response.content.decode())

    def test_other_account_cookie_does_not_change_default(self):
        cookie=signing.dumps({'email':'other@example.com','region':'Maharashtra, India'},salt='vedanta-user')
        html=user_profile(self.request(cookie=cookie)).content.decode()
        self.assertIn('<option value="Gujarat, India" selected>',html)

    def test_legacy_signed_cookie_profiles_keep_valid_region(self):
        cookie=signing.dumps({'name':'Test User','email':'test@example.com','region':'Kerala, India'},salt='vedanta-user')
        response=user_profile(self.request(cookie=cookie,user=SimpleNamespace(is_authenticated=False)))
        self.assertEqual(response.status_code,302)
        self.assertTrue(response.url.startswith('/login/'))
