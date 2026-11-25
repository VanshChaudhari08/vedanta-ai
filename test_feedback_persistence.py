import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from vedanta.models import DetectionSession,DetectionResult,Feedback

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FeedbackPersistenceTests(TestCase):
 def setUp(self):
  self.owner=get_user_model().objects.create_user('owner',password='test')
  self.other=get_user_model().objects.create_user('other',password='test')
  self.scan=DetectionSession.objects.create(user=self.owner,status='Completed')
  DetectionResult.objects.create(session=self.scan,confidence_score=43.4,affected_percentage=2.3,analysis_json={'disease_name':'Pepper Bacterial Spot'})
  self.foreign=DetectionSession.objects.create(user=self.other,status='Completed')
  DetectionResult.objects.create(session=self.foreign,confidence_score=80,affected_percentage=5)
  self.client.force_login(self.owner)
  self.data={'session_id':self.scan.pk,'rating':'4','topic':'treatment','comments':'Actual feedback text','is_accurate':'on'}
 def test_form_has_real_post_csrf_and_owned_scan(self):
  response=self.client.get('/user/feedback/')
  self.assertContains(response,'method="post"');self.assertContains(response,'csrfmiddlewaretoken')
  self.assertContains(response,'name="comments"');self.assertContains(response,'Pepper Bacterial Spot')
  self.assertNotIn(self.foreign.pk,[scan.pk for scan in response.context['scan_sessions']])
 def test_submit_and_update_persist_without_duplicates(self):
  self.assertEqual(self.client.post('/user/feedback/',self.data).status_code,302)
  row=Feedback.objects.get(session=self.scan)
  self.assertEqual(row.user,self.owner);self.assertEqual(row.rating,4);self.assertEqual(row.topic,'treatment');self.assertTrue(row.is_accurate)
  self.data.update(comments='Updated real feedback',rating='2');self.data.pop('is_accurate')
  self.client.post('/user/feedback/',self.data);row.refresh_from_db()
  self.assertEqual(Feedback.objects.count(),1);self.assertEqual(row.comments,'Updated real feedback');self.assertEqual(row.rating,2);self.assertFalse(row.is_accurate)
  self.assertContains(self.client.get('/user/feedback/'),'Updated real feedback')
 def test_foreign_missing_and_invalid_sessions_never_use_last_global_scan(self):
  for value in [self.foreign.pk,'','invalid',999999]:
   self.assertEqual(self.client.post('/user/feedback/',dict(self.data,session_id=value)).status_code,400)
  self.assertFalse(Feedback.objects.exists())
 def test_invalid_ratings_and_empty_comments(self):
  for rating in ['0','6','NaN']:
   self.assertEqual(self.client.post('/user/feedback/',dict(self.data,rating=rating)).status_code,400)
  self.assertEqual(self.client.post('/user/feedback/',dict(self.data,comments=' ')).status_code,400)
  self.assertFalse(Feedback.objects.exists())
 def test_csrf_is_required(self):
  client=Client(enforce_csrf_checks=True);client.force_login(self.owner)
  self.assertEqual(client.post('/user/feedback/',self.data).status_code,403)
 def test_admin_reads_actual_feedback_and_saves_review_status(self):
  self.client.post('/user/feedback/',self.data)
  row=Feedback.objects.get(session=self.scan)
  self.owner.is_staff=True;self.owner.save()
  response=self.client.get('/admin/feedback/')
  self.assertContains(response,'Actual feedback text');self.assertNotContains(response,'user1@example.com')
  self.assertEqual(self.client.post('/admin/feedback/',{'feedback_id':row.pk,'status':'resolved'}).status_code,302)
  row.refresh_from_db();self.assertEqual(row.status,'resolved')
  self.assertEqual(self.client.post('/admin/feedback/',{'feedback_id':row.pk,'status':'invalid'}).status_code,400)
 def test_regular_user_cannot_change_admin_status(self):
  self.assertEqual(self.client.post('/admin/feedback/',{'feedback_id':1,'status':'resolved'}).status_code,403)

 def test_fresh_feedback_form_has_no_default_selections(self):
  response=self.client.get('/user/feedback/')
  form=response.context['feedback_form']
  self.assertIsNone(form['rating'].value())
  self.assertEqual(form['topic'].value(),'')
  self.assertFalse(form['is_accurate'].value())
  self.assertIsNone(form['session_id'].value())
  html=response.content.decode()
  self.assertIn('value="" selected>Select scan</option>',html)
  self.assertIn('value="" selected>Select topic</option>',html)
  import re
  for tag in re.findall(r'<input\b[^>]*>',html):
   if 'name="rating"' in tag or 'name="is_accurate"' in tag:self.assertNotIn('checked',tag)

 def test_validation_retains_only_user_selections_and_success_resets_form(self):
  response=self.client.post('/user/feedback/',dict(self.data,comments=''))
  self.assertEqual(response.status_code,400)
  form=response.context['feedback_form']
  self.assertEqual(form['rating'].value(),'4')
  self.assertEqual(form['topic'].value(),'treatment')
  self.assertTrue(form['is_accurate'].value())
  response=self.client.post('/user/feedback/',self.data,follow=True)
  self.assertEqual(response.context['feedback_form']['topic'].value(),'')
  self.assertIsNone(response.context['feedback_form']['rating'].value())
  self.assertFalse(response.context['feedback_form']['is_accurate'].value())
