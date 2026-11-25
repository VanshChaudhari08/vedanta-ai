import os,json
from datetime import timedelta
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from vedanta.models import DetectionSession,DetectionResult,Feedback,AdminLog

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminCorrectionsTests(TestCase):
 def setUp(self):
  self.admin=get_user_model().objects.create_user('admin-review',email='admin-review@example.com',password='Initial!73',is_staff=True)
  self.owner=get_user_model().objects.create_user('grower',email='grower@example.com',password='Initial!73')
  self.scan=DetectionSession.objects.create(user=self.owner,status='Completed')
  self.result=DetectionResult.objects.create(session=self.scan,confidence_score=0,affected_percentage=0,analysis_json={'disease_name':'Tomato observation'})
  self.feedback=Feedback.objects.create(user=self.owner,session=self.scan,rating=4,comments='Private comment not included in audit details')
  self.client.force_login(self.admin)
 def test_zero_and_missing_confidence_are_never_replaced_with_92(self):
  DetectionSession.objects.create(status='Failed')
  for path in ['/admin/history/','/admin/dashboard/']:
   response=self.client.get(path)
   self.assertContains(response,'0.0%');self.assertContains(response,'Unavailable')
   self.assertNotContains(response,'92.0%')
 def test_actual_confidence_precision_is_preserved(self):
  self.result.confidence_score=43.4567;self.result.save()
  for path in ['/admin/history/','/admin/dashboard/']:self.assertContains(self.client.get(path),'43.4567%')
 def test_admin_password_rejects_weak_mismatch_and_wrong_current_password(self):
  for old,password,confirm in [('Initial!73','lowercase!','lowercase!'),('Initial!73','NoSpecial84','NoSpecial84'),('Initial!73','Aa!1234','Aa!1234'),('Initial!73','Changed!84','different'),('wrong','Changed!84','Changed!84'),('Initial!73','Changed!84','')]:
   response=self.client.post('/admin/profile/',{'action':'password','current_password':old,'new_password':password,'confirm_password':confirm,'next':'/admin/settings/'},follow=True)
   self.assertContains(response,'alert-danger')
   self.admin.refresh_from_db();self.assertTrue(self.admin.check_password('Initial!73'))
  self.assertFalse(AdminLog.objects.filter(action_type='admin_password_changed').exists())
 def test_successful_password_change_keeps_session_and_logs_without_secrets(self):
  response=self.client.post('/admin/profile/',{'action':'password','current_password':'Initial!73','new_password':'Changed!84','confirm_password':'Changed!84'},follow=True)
  self.assertContains(response,'Password updated successfully.')
  self.assertTrue(response.wsgi_request.user.is_authenticated)
  self.admin.refresh_from_db();self.assertTrue(self.admin.check_password('Changed!84'))
  event=AdminLog.objects.get(action_type='admin_password_changed')
  self.assertEqual(event.admin_user,self.admin)
  self.assertNotIn('Changed!84',event.details);self.assertNotIn('Initial!73',event.details);self.assertNotIn(self.admin.password,event.details)
  self.assertTrue(Client().login(username=self.admin.username,password='Changed!84'))
 def test_admin_login_never_creates_or_resets_demo_admin(self):
  self.client.logout()
  with override_settings(DEBUG=True):
   count=get_user_model().objects.count();self.client.get('/admin-login/')
  self.assertEqual(get_user_model().objects.count(),count)
  self.admin.refresh_from_db();self.assertTrue(self.admin.check_password('Initial!73'))
 def test_missing_admin_password_confirmation_is_rejected(self):
  response=self.client.post('/admin/profile/',{'action':'password','current_password':'Initial!73','new_password':'Changed!84'},follow=True)
  self.assertContains(response,'alert-danger')
  self.admin.refresh_from_db();self.assertTrue(self.admin.check_password('Initial!73'))
 def test_history_and_reports_reject_invalid_dates_and_ranges(self):
  for path in ['/admin/history/','/admin/reports/']:
   for params in [{'from_date':'bad'},{'to_date':'2026-02-30'},{'from_date':'2026-12-31','to_date':'2026-01-01'}]:
    response=self.client.get(path,params)
    self.assertEqual(response.status_code,400)
    self.assertContains(response,'Enter valid dates',status_code=400)
 def test_history_pagination_reaches_records_beyond_50_and_preserves_filters(self):
  for _ in range(60):
   scan=DetectionSession.objects.create(user=self.owner,status='Completed')
   DetectionResult.objects.create(session=scan,confidence_score=50,affected_percentage=1,analysis_json={'disease_name':'Tomato observation'})
  today=timezone.localdate().isoformat()
  params={'q':'Tomato','from_date':today,'to_date':today}
  first=self.client.get('/admin/history/',params)
  self.assertEqual(first.context['page_obj'].paginator.count,61)
  self.assertEqual(len(first.context['sessions']),20)
  self.assertIn('q=Tomato',first.context['filter_query'])
  last=self.client.get('/admin/history/',dict(params,page='4'))
  self.assertEqual(len(last.context['sessions']),1)
  self.assertEqual(list(last.context['sessions'])[0].pk,self.scan.pk)
 def test_empty_and_bad_page_numbers_are_safe(self):
  for value in ['bad','-1','9999']:
   self.assertEqual(self.client.get('/admin/history/',{'page':value}).status_code,200)
  self.assertContains(self.client.get('/admin/history/',{'q':'no such condition'}),'No global scan records')
 def test_user_activation_log_contains_actor_target_and_state(self):
  self.client.post(f'/admin/users/{self.owner.pk}/toggle/')
  self.owner.refresh_from_db();self.assertFalse(self.owner.is_active)
  event=AdminLog.objects.get(action_type='user_activation_changed')
  self.assertEqual(event.admin_user,self.admin)
  details=json.loads(event.details);self.assertEqual(details['user_id'],self.owner.pk);self.assertTrue(details['was_active']);self.assertFalse(details['is_active'])
 def test_user_deletion_is_logged_and_log_survives_target_deletion(self):
  target=self.owner.pk
  self.client.post(f'/admin/users/{target}/delete/')
  self.assertFalse(get_user_model().objects.filter(pk=target).exists())
  event=AdminLog.objects.get(action_type='user_deleted');self.assertEqual(json.loads(event.details)['user_id'],target)
  self.assertEqual(event.admin_user,self.admin)
 def test_failed_audit_write_rolls_back_activation(self):
  with patch('vedanta.views.AdminLog.objects.create',side_effect=RuntimeError('fixture')):
   with self.assertRaises(RuntimeError):self.client.post(f'/admin/users/{self.owner.pk}/toggle/')
  self.owner.refresh_from_db();self.assertTrue(self.owner.is_active)
 def test_feedback_update_logs_actual_transition_only(self):
  payload={'feedback_id':self.feedback.pk,'status':'resolved'}
  self.client.post('/admin/feedback/',payload);self.client.post('/admin/feedback/',payload)
  self.assertEqual(AdminLog.objects.filter(action_type='feedback_updated').count(),1)
  event=AdminLog.objects.get(action_type='feedback_updated');details=json.loads(event.details)
  self.assertEqual(details['previous_status'],'unreviewed');self.assertEqual(details['status'],'resolved')
  self.assertNotIn(self.feedback.comments,event.details)
 def test_profile_update_is_logged_with_before_after_and_collision_is_rejected(self):
  response=self.client.post('/admin/profile/',{'action':'profile','name':'Updated Admin','email':'changed@example.com'})
  self.assertEqual(response.status_code,302)
  self.admin.refresh_from_db();self.assertEqual(self.admin.email,'changed@example.com')
  details=json.loads(AdminLog.objects.get(action_type='admin_profile_updated').details)
  self.assertEqual(details['before']['email'],'admin-review@example.com');self.assertEqual(details['after']['email'],'changed@example.com')
  response=self.client.post('/admin/profile/',{'action':'profile','name':'Other Name','email':self.owner.email},follow=True)
  self.assertContains(response,'unique email address')
  self.admin.refresh_from_db();self.assertEqual(self.admin.email,'changed@example.com')
 def test_nonstaff_and_csrf_cannot_change_accounts_or_create_logs(self):
  client=Client(enforce_csrf_checks=True);client.force_login(self.admin)
  self.assertEqual(client.post(f'/admin/users/{self.owner.pk}/toggle/').status_code,403)
  self.client.force_login(self.owner)
  self.assertEqual(self.client.post('/admin/profile/',{'action':'profile'}).status_code,403)
  self.assertFalse(AdminLog.objects.exists())
