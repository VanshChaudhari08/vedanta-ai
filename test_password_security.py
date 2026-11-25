import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,override_settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from vedanta.password_validation import PasswordComplexityValidator

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PasswordSecurityTests(TestCase):
 def data(self,password,confirm=None):
  return {'name':'Leaf Grower','email':'grower@example.com','password':password,'confirm_password':password if confirm is None else confirm}
 def test_registration_rejects_missing_requirements_without_creating_user(self):
  for password in ['Abcd!12','abcdefgh!','Abcdefgh','Abcdefg ','Abcdefg\u200b']:
   response=self.client.post('/register/',self.data(password))
   self.assertEqual(response.status_code,400,password)
   self.assertContains(response,'one uppercase letter',status_code=400)
   self.assertFalse(get_user_model().objects.exists())
 def test_valid_eight_character_password_is_hashed_and_login_works(self):
  password='Blue!7xy'
  response=self.client.post('/register/',self.data(password))
  self.assertEqual(response.status_code,302)
  user=get_user_model().objects.get(email='grower@example.com')
  self.assertNotEqual(user.password,password);self.assertTrue(user.check_password(password))
  self.assertTrue(self.client.login(username=user.username,password=password))
 def test_password_confirmation_is_still_required(self):
  self.assertEqual(self.client.post('/register/',self.data('Blue!7xy','different')).status_code,400)
  self.assertFalse(get_user_model().objects.exists())
 def test_change_password_obeys_same_policy(self):
  user=get_user_model().objects.create_user('grower',password='Initial!73')
  self.client.force_login(user)
  for password in ['lowercase!','NoSymbol73','Aa!1234']:
   response=self.client.post('/user/settings/',{'old_password':'Initial!73','new_password1':password,'new_password2':password})
   self.assertEqual(response.status_code,400)
   user.refresh_from_db();self.assertTrue(user.check_password('Initial!73'))
 def test_existing_passwords_remain_valid_for_login(self):
  user=get_user_model().objects.create_user('legacy',password='oldpass')
  self.assertTrue(self.client.login(username='legacy',password='oldpass'))
 def test_help_is_shown_on_registration_and_settings(self):
  self.assertContains(self.client.get('/register/'),'one uppercase letter')
  user=get_user_model().objects.create_user('test',password='Initial!73');self.client.force_login(user)
  self.assertContains(self.client.get('/user/settings/'),'one uppercase letter')
 def test_rule_is_localized(self):
  from vedanta.interface_translations import TEXT
  from vedanta.password_validation import PASSWORD_RULE
  for language,index in [('hi',0),('gu',1)]:
   self.client.cookies['vedanta_language']=language
   response=self.client.post('/register/',self.data('weak'))
   self.assertContains(response,TEXT[PASSWORD_RULE][index],status_code=400)
