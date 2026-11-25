import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.core import signing
from vedanta.views import USER_COOKIE

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ChangePasswordTests(TestCase):
 def setUp(self):
  self.old='Initial-Secure!71'
  self.new='Changed-Secret!92'
  self.user=get_user_model().objects.create_user('grower',email='grower@example.com',password=self.old)
  self.client.force_login(self.user)
  self.data={'old_password':self.old,'new_password1':self.new,'new_password2':self.new}
 def test_form_is_connected_with_csrf_and_no_password_values(self):
  response=self.client.get('/user/settings/')
  self.assertContains(response,'action="/user/settings/#change-password"')
  for name in self.data:self.assertContains(response,'name="'+name+'"')
  self.assertContains(response,'autocomplete="current-password"')
  self.assertContains(response,'csrfmiddlewaretoken')
  self.assertNotContains(response,self.old)
 def test_success_hashes_password_keeps_session_and_login_accepts_only_new_password(self):
  response=self.client.post('/user/settings/',self.data,follow=True)
  self.assertEqual(response.status_code,200)
  self.assertContains(response,'Your password has been updated successfully.')
  self.user.refresh_from_db()
  self.assertTrue(self.user.check_password(self.new));self.assertFalse(self.user.check_password(self.old))
  self.assertNotEqual(self.user.password,self.new)
  self.assertTrue(response.wsgi_request.user.is_authenticated)
  self.assertFalse(Client().login(username=self.user.username,password=self.old))
  self.assertTrue(Client().login(username=self.user.username,password=self.new))
 def test_wrong_current_password_does_not_change_password(self):
  response=self.client.post('/user/settings/',dict(self.data,old_password='wrong'))
  self.assertEqual(response.status_code,400)
  self.assertIn('old_password',response.context['password_form'].errors)
  self.user.refresh_from_db();self.assertTrue(self.user.check_password(self.old))
  self.assertNotContains(response,self.new,status_code=400)
 def test_mismatch_and_weak_passwords_are_rejected(self):
  for password,confirm in [(self.new,'different'),'aa aa'.split(),('123456789','123456789'),('password','password')]:
   response=self.client.post('/user/settings/',dict(self.data,new_password1=password,new_password2=confirm))
   self.assertEqual(response.status_code,400)
   self.user.refresh_from_db();self.assertTrue(self.user.check_password(self.old))
 def test_missing_values_are_rejected(self):
  response=self.client.post('/user/settings/',{})
  self.assertEqual(response.status_code,400)
  self.assertEqual(set(response.context['password_form'].errors),set(self.data))
 def test_csrf_required(self):
  client=Client(enforce_csrf_checks=True);client.force_login(self.user)
  self.assertEqual(client.post('/user/settings/',self.data).status_code,403)
  client.get('/user/settings/')
  data=dict(self.data,csrfmiddlewaretoken=client.cookies['csrftoken'].value)
  self.assertEqual(client.post('/user/settings/',data).status_code,302)
 def test_signed_cookie_alone_cannot_change_database_password(self):
  client=Client();client.cookies[USER_COOKIE]=signing.dumps({'email':self.user.email,'name':'Grower'},salt='vedanta-user')
  self.assertEqual(client.post('/user/settings/',self.data).status_code,302)
  self.user.refresh_from_db();self.assertTrue(self.user.check_password(self.old))
 def test_anonymous_and_unsupported_method(self):
  self.assertEqual(Client().post('/user/settings/',self.data).status_code,302)
  self.assertEqual(self.client.put('/user/settings/').status_code,405)
 def test_success_and_errors_follow_selected_language(self):
  from vedanta.interface_translations import TEXT
  for language,index in [('hi',0),('gu',1)]:
   self.client.cookies['vedanta_language']=language
   response=self.client.post('/user/settings/',dict(self.data,old_password='wrong'))
   self.assertContains(response,TEXT['Please correct the password errors below.'][index],status_code=400)
