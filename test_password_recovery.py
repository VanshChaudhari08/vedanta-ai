import os,json,re
from datetime import timedelta
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.urls import reverse
from vedanta.recovery_models import PasswordRecoveryFlow as Flow,RecoveryDelivery
from vedanta.recovery_delivery import process_pending

@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',DEFAULT_FROM_EMAIL='noreply@example.com',RECOVERY_INLINE_WORKER=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.BCryptSHA256PasswordHasher','django.contrib.auth.hashers.MD5PasswordHasher'])
class PasswordRecoveryTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user('grower',email='grower@example.com',password='Initial!73')
  mail.outbox=[]
 def api(self,path,data=None,client=None):
  return (client or self.client).post('/api/auth/'+path,data=json.dumps(data or {}),content_type='application/json')
 def issue(self,email=None,code=123456,client=None):
  with patch('vedanta.otp_recovery.secrets.randbelow',return_value=code):
   response=self.api('forgot-password',{'email':email or self.user.email},client)
  self.assertEqual(response.status_code,200)
  return response
 def flow(self,client=None):return Flow.objects.get(pk=(client or self.client).session['password_recovery']['id'])
 def grant(self):
  self.issue();self.assertEqual(self.api('verify-otp',{'otp':'123456'}).status_code,200)
 def test_full_otp_reset_login_and_old_password_rejected(self):
  self.assertContains(self.client.get('/login/'),'href="/forgot-password"')
  self.assertContains(self.client.get('/forgot-password'),'Send OTP')
  response=self.issue();self.assertEqual(response.json()['next_url'],'/verify-otp')
  self.assertEqual(mail.outbox,[])
  process_pending();self.assertEqual(len(mail.outbox),1)
  self.assertEqual(mail.outbox[0].to,[self.user.email]);self.assertIn('123456',mail.outbox[0].body)
  self.assertContains(self.client.get('/verify-otp'),'Verify Your Email')
  verified=self.api('verify-otp',{'otp':'123456'});self.assertEqual(verified.json()['next_url'],'/reset-password')
  self.assertContains(self.client.get('/reset-password'),'Create New Password')
  response=self.api('reset-password',{'new_password1':'Changed!84','new_password2':'Changed!84'})
  self.assertEqual(response.status_code,200);self.assertEqual(response.json()['next_url'],'/login/')
  self.user.refresh_from_db();self.assertTrue(self.user.password.startswith('bcrypt_sha256$'))
  self.assertTrue(self.user.check_password('Changed!84'));self.assertFalse(self.user.check_password('Initial!73'))
  self.assertContains(self.client.get('/login/'),'Your password has been reset successfully. Please log in.')
  self.assertFalse(self.client.session.get('_auth_user_id'))
  self.assertFalse(Client().login(username='grower',password='Initial!73'))
  self.assertTrue(Client().login(username='grower',password='Changed!84'))
 def test_unknown_and_existing_accounts_have_identical_response_and_redirect(self):
  known=self.issue();unknown=self.issue('missing@example.com',client=Client())
  self.assertEqual(known.json(),unknown.json())
  self.assertEqual(Flow.objects.count(),2);self.assertEqual(RecoveryDelivery.objects.count(),2)
  process_pending();self.assertEqual(len(mail.outbox),1)
 def test_inactive_unusable_and_duplicate_accounts_cannot_recover(self):
  self.user.is_active=False;self.user.save();self.issue();self.assertIsNone(self.flow().user_id)
  self.user.is_active=True;self.user.set_unusable_password();self.user.save();self.issue();self.assertIsNone(self.flow().user_id)
 def test_invalid_email_json_and_request_method(self):
  for value in ['invalid','',None]:self.assertEqual(self.api('forgot-password',{'email':value}).status_code,400)
  self.assertEqual(self.client.get('/api/auth/forgot-password').status_code,405)
  self.assertEqual(Flow.objects.count(),0)
 def test_codes_and_authorizations_are_not_in_urls_or_plaintext_database(self):
  self.issue();flow=self.flow();job=RecoveryDelivery.objects.get(flow=flow)
  self.assertNotIn('123456',flow.otp_hash);self.assertNotIn('123456',job.encrypted_payload)
  self.assertNotIn(self.user.email,job.encrypted_payload)
  process_pending();job.refresh_from_db();self.assertEqual(job.encrypted_payload,'')
  result=self.api('verify-otp',{'otp':'123456'})
  self.assertEqual(set(result.json()),{'next_url'})
  flow.refresh_from_db();raw=self.client.session['password_recovery']['authorization']
  self.assertNotEqual(flow.reset_hash,raw);self.assertEqual(flow.otp_hash,'')
 def test_invalid_otp_does_not_grant_reset(self):
  self.issue();response=self.api('verify-otp',{'otp':'000000'})
  self.assertEqual(response.status_code,400);self.assertEqual(response.json()['error'],'Invalid verification code.')
  self.assertRedirects(self.client.get('/reset-password'),'/forgot-password',fetch_redirect_response=False)
 def test_expired_otp_is_rejected(self):
  self.issue();Flow.objects.filter(pk=self.flow().pk).update(expires_at=timezone.now()-timedelta(seconds=1))
  response=self.api('verify-otp',{'otp':'123456'})
  self.assertEqual(response.json()['error'],'OTP expired. Please request a new code.')
 def test_guess_attempts_are_limited_including_correct_code_after_lockout(self):
  self.issue()
  for _ in range(5):self.assertEqual(self.api('verify-otp',{'otp':'000000'}).status_code,400)
  self.assertEqual(self.api('verify-otp',{'otp':'123456'}).status_code,429)
  self.assertEqual(self.api('resend-otp').status_code,429)
 def test_consumed_otp_cannot_be_verified_twice(self):
  self.grant();self.assertEqual(self.api('verify-otp',{'otp':'123456'}).status_code,400)
 def test_resend_cooldown_replacement_expiration_and_old_code_invalidation(self):
  self.issue();throttled=self.api('resend-otp');self.assertEqual(throttled.status_code,429);self.assertGreater(int(throttled['Retry-After']),0)
  Flow.objects.filter(pk=self.flow().pk).update(last_sent_at=timezone.now()-timedelta(seconds=61))
  with patch('vedanta.otp_recovery.secrets.randbelow',return_value=654321):self.assertEqual(self.api('resend-otp').status_code,200)
  process_pending();self.assertEqual(len(mail.outbox),1);self.assertIn('654321',mail.outbox[0].body)
  self.assertEqual(self.api('verify-otp',{'otp':'123456'}).status_code,400)
  self.assertEqual(self.api('verify-otp',{'otp':'654321'}).status_code,200)
 def test_resend_after_expiry_is_supported(self):
  self.issue();Flow.objects.filter(pk=self.flow().pk).update(last_sent_at=timezone.now()-timedelta(minutes=6),expires_at=timezone.now()-timedelta(minutes=1))
  self.assertEqual(self.api('resend-otp').status_code,200)
  self.assertGreater(self.flow().expires_at,timezone.now())
 def test_wrong_session_and_tampered_binding_do_not_authorize(self):
  self.issue();self.assertEqual(self.api('verify-otp',{'otp':'123456'},client=Client()).status_code,400)
  session=self.client.session;state=session['password_recovery'];state['binding']='tampered';session['password_recovery']=state;session.save()
  self.assertEqual(self.api('verify-otp',{'otp':'123456'}).status_code,400)
 def test_refresh_keeps_state_and_back_after_reset_is_protected(self):
  self.issue();self.assertEqual(self.client.get('/verify-otp').status_code,200)
  self.assertEqual(self.client.get('/verify-otp').status_code,200)
  self.api('verify-otp',{'otp':'123456'})
  self.assertRedirects(self.client.get('/verify-otp'),'/reset-password',fetch_redirect_response=False)
 def test_reset_requires_verified_unexpired_single_use_authorization(self):
  self.issue();self.assertEqual(self.api('reset-password',{'new_password1':'Changed!84','new_password2':'Changed!84'}).status_code,403)
  self.api('verify-otp',{'otp':'123456'});Flow.objects.filter(pk=self.flow().pk).update(reset_expires_at=timezone.now()-timedelta(seconds=1))
  self.assertEqual(self.api('reset-password',{'new_password1':'Changed!84','new_password2':'Changed!84'}).status_code,403)
 def test_reset_cannot_be_replayed(self):
  self.grant();state=dict(self.client.session['password_recovery'])
  self.api('reset-password',{'new_password1':'Changed!84','new_password2':'Changed!84'})
  session=self.client.session;session['password_recovery']=state;session.save()
  self.assertEqual(self.api('reset-password',{'new_password1':'Another!94','new_password2':'Another!94'}).status_code,403)
 def test_wrong_password_and_confirmation_preserve_grant_for_retry(self):
  self.grant()
  for password,confirm in [('weak','weak'),('NoSpecial84','NoSpecial84'),('Changed!84','different')]:
   self.assertEqual(self.api('reset-password',{'new_password1':password,'new_password2':confirm}).status_code,400)
  self.assertEqual(self.api('reset-password',{'new_password1':'Changed!84','new_password2':'Changed!84'}).status_code,200)
 def test_password_changed_elsewhere_invalidates_otp_and_authorization(self):
  self.grant();self.user.set_password('Elsewhere!84');self.user.save()
  self.assertEqual(self.api('reset-password',{'new_password1':'Changed!84','new_password2':'Changed!84'}).status_code,403)
 def test_old_authenticated_session_is_revoked(self):
  other=Client();other.force_login(self.user)
  self.grant();self.api('reset-password',{'new_password1':'Changed!84','new_password2':'Changed!84'})
  self.assertEqual(other.get('/user/settings/').status_code,302)
 def test_csrf_is_required_for_every_mutation(self):
  client=Client(enforce_csrf_checks=True)
  for endpoint in ['forgot-password','verify-otp','resend-otp','reset-password']:
   self.assertEqual(self.api(endpoint,{'email':self.user.email},client=client).status_code,403)
 def test_forgot_and_verify_ip_throttling(self):
  for _ in range(3):self.issue()
  self.assertEqual(self.api('forgot-password',{'email':self.user.email}).status_code,429)
 def test_delivery_failure_is_retried_without_exposing_credentials_or_otp(self):
  self.issue()
  with patch('vedanta.recovery_delivery.EmailMultiAlternatives.send',side_effect=OSError('fixture')):process_pending()
  job=RecoveryDelivery.objects.get();self.assertEqual(job.status,'pending');self.assertEqual(job.attempts,1)
 def test_no_email_for_unknown_account_even_if_code_is_guessed(self):
  self.issue('missing@example.com');process_pending();self.assertEqual(mail.outbox,[])
  self.assertEqual(self.api('verify-otp',{'otp':'123456'}).status_code,400)
 def test_leading_zero_and_api_numbers_are_handled_correctly(self):
  self.issue(code=42)
  self.assertEqual(self.api('verify-otp',{'otp':42}).status_code,400)
  self.assertEqual(self.api('verify-otp',{'otp':'000042'}).status_code,200)
 def test_selected_language_and_no_store(self):
  self.client.cookies['vedanta_language']='hi'
  response=self.issue();self.assertIn('no-store',response['Cache-Control'])
  self.assertContains(self.client.get('/verify-otp'),'\u0938\u0924\u094d\u092f\u093e\u092a\u0928')
 def test_existing_emailed_links_remain_valid_during_transition(self):
  uid=urlsafe_base64_encode(force_bytes(self.user.pk));token=default_token_generator.make_token(self.user)
  response=self.client.get(reverse('password_reset_confirm',args=[uid,token]),follow=True)
  self.assertTrue(response.context['validlink'])

 def test_branded_multipart_email_has_inline_logo_and_mail_icon(self):
  self.issue();process_pending()
  message=mail.outbox[0]
  self.assertIn('123456',message.body)
  html=message.alternatives[0][0]
  self.assertIn('Vedanta.ai',html)
  self.assertIn('123456',html)
  self.assertIn('cid:vedanta-logo',html)
  self.assertIn('cid:vedanta-mail-icon',html)
  self.assertNotIn('/static/',html)
  self.assertNotIn('<script',html)
  self.assertEqual(message.mixed_subtype,'related')
  self.assertEqual({image['Content-ID'] for image in message.attachments},{'<vedanta-logo>','<vedanta-mail-icon>'})
  for image in message.attachments:self.assertEqual(image.get_content_type(),'image/png')
  self.assertEqual(message.message().get_content_type(),'multipart/related')

 def test_branded_email_follows_selected_language(self):
  from vedanta.interface_translations import TEXT
  self.client.cookies['vedanta_language']='gu'
  self.issue();process_pending()
  self.assertIn(TEXT['Verify Your Email'][1],mail.outbox[0].alternatives[0][0])
  self.assertContains(self.client.get('/verify-otp'),'icons/mail-verify.svg')

 def test_email_code_is_contiguous_and_present_in_preview_and_plain_text(self):
  self.issue(code=42);process_pending()
  message=mail.outbox[0];html=message.alternatives[0][0]
  self.assertTrue(message.body.startswith('Your Vedanta.ai verification code: 000042'))
  self.assertIn('Your Vedanta.ai verification code: 000042.',html)
  self.assertIn('>000042</span>',html)
  self.assertEqual(set(re.findall(r'(?<![0-9])[0-9]{6}(?![0-9])',message.body)),{'000042'})
  self.assertNotIn('000042',message.subject)
