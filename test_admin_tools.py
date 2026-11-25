import os,io,json
from datetime import timedelta
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from vedanta.models import AdminLog,DetectionSession,Feedback

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminToolsTests(TestCase):
 def setUp(self):
  self.admin=get_user_model().objects.create_user('admin-review',email='review@example.com',password='Secure!84',is_staff=True)
  self.other_admin=get_user_model().objects.create_user('second-admin',password='Secure!84',is_staff=True)
  self.user=get_user_model().objects.create_user('grower',email='grower@example.com',password='Secure!84')
  self.client.force_login(self.admin)
 def image(self,size=(800,600)):
  output=io.BytesIO();Image.new('RGB',size,(20,100,70)).save(output,format='PNG')
  return SimpleUploadedFile('photo.png',output.getvalue(),content_type='image/png')
 def test_list_dates_are_validated_and_actions_preserve_filters(self):
  for path in ['/admin/users/','/admin/feedback/']:
   self.assertEqual(self.client.get(path,{'from_date':'bad'}).status_code,400)
   response=self.client.get(path,{'from_date':(timezone.localdate()+timedelta(days=1)).isoformat()})
   self.assertEqual(response.context['page_obj'].paginator.count,0)
  response=self.client.post(f'/admin/users/{self.user.pk}/toggle/',{'_return_page':'2','_return_q':'grower','_return_status':'active'})
  self.assertEqual(response.status_code,302)
  self.assertIn('page=2',response.url)
  self.assertIn('q=grower',response.url)
 def test_users_are_paginated_and_search_and_status_filter_all_records(self):
  get_user_model().objects.bulk_create([get_user_model()(username=f'account{i}',email=f'account{i}@example.com',is_active=(i%2==0)) for i in range(44)])
  page=self.client.get('/admin/users/')
  self.assertEqual(page.context['page_obj'].paginator.count,45)
  self.assertEqual(len(page.context['managed_users']),20)
  last=self.client.get('/admin/users/',{'page':'3'})
  self.assertEqual(len(last.context['managed_users']),5)
  filtered=self.client.get('/admin/users/',{'status':'inactive','q':'account'})
  self.assertEqual(filtered.context['page_obj'].paginator.count,22)
  self.assertIn('status=inactive',filtered.context['filter_query'])
 def test_feedback_pagination_and_filters(self):
  scans=DetectionSession.objects.bulk_create([DetectionSession(user=self.user,status='Completed') for _ in range(43)])
  Feedback.objects.bulk_create([Feedback(user=self.user,session=scan,comments='Saved comment '+str(i),status='resolved' if i%2 else 'unreviewed',rating=4) for i,scan in enumerate(scans)])
  first=self.client.get('/admin/feedback/');self.assertEqual(first.context['total_feedback'],43);self.assertEqual(len(first.context['feedbacks']),20)
  last=self.client.get('/admin/feedback/',{'page':'3'});self.assertEqual(len(last.context['feedbacks']),3)
  filtered=self.client.get('/admin/feedback/',{'q':'Saved comment','status':'resolved'})
  self.assertEqual(filtered.context['total_feedback'],21)
  self.assertIn('status=resolved',filtered.context['filter_query'])
 def test_admin_photo_uses_browser_storage_without_server_endpoints(self):
  response=self.client.get('/admin/profile/')
  self.assertContains(response,'data-profile-photo')
  self.assertNotContains(response,'data-server-profile-photo')
  self.assertNotContains(response,'data-admin-photo-form')
  self.assertEqual(self.client.get('/admin/profile/photo/').status_code,404)
  self.assertEqual(self.client.post('/admin/profile/photo/upload/').status_code,404)
 def test_audit_view_is_read_only_and_staff_only(self):
  AdminLog.objects.create(admin_user=self.admin,action_type='feedback_updated',details='Reviewed actual feedback')
  self.assertContains(self.client.get('/admin/audit-logs/'),'Reviewed actual feedback')
  self.assertEqual(self.client.post('/admin/audit-logs/').status_code,405)
  self.assertEqual(Client().get('/admin/audit-logs/').status_code,302)
  client=Client();client.force_login(self.user);self.assertEqual(client.get('/admin/audit-logs/').status_code,403)
 def test_audit_search_actor_action_dates_and_pagination(self):
  records=AdminLog.objects.bulk_create([AdminLog(admin_user=self.admin,action_type='feedback_updated',details=f'Feedback audit {i}') for i in range(30)])
  older=AdminLog.objects.create(admin_user=self.other_admin,action_type='user_deleted',details='Older deletion')
  AdminLog.objects.filter(pk=older.pk).update(timestamp=timezone.now()-timedelta(days=5))
  self.assertEqual(self.client.get('/admin/audit-logs/').context['page_obj'].paginator.count,31)
  self.assertEqual(len(self.client.get('/admin/audit-logs/',{'page':'2'}).context['logs']),6)
  today=timezone.localdate().isoformat()
  page=self.client.get('/admin/audit-logs/',{'q':'Feedback audit','actor':self.admin.pk,'action':'feedback_updated','from_date':today,'to_date':today})
  self.assertEqual(page.context['page_obj'].paginator.count,30)
  self.assertIn('action=feedback_updated',page.context['filter_query'])
 def test_audit_invalid_filters_show_errors_instead_of_crashing(self):
  for query in [{'from_date':'invalid'},{'actor':'bad'},{'from_date':'2026-12-31','to_date':'2026-01-01'}]:
   self.assertEqual(self.client.get('/admin/audit-logs/',query).status_code,400)
 def test_audit_details_are_safely_escaped(self):
  AdminLog.objects.create(admin_user=self.admin,action_type='feedback_updated',details='<script>alert(1)</script>')
  response=self.client.get('/admin/audit-logs/')
  self.assertContains(response,'&lt;script&gt;alert(1)&lt;/script&gt;');self.assertNotContains(response,'<script>alert(1)</script>')
 def test_admin_ui_is_localized_without_changing_user_data(self):
  from vedanta.interface_translations import TEXT
  cases=[('/admin/dashboard/','System Overview Dashboard'),('/admin/users/','User records'),('/admin/history/','Global Detection History'),('/admin/reports/','Generated reports'),('/admin/feedback/','Feedback records'),('/admin/models/','Available Weight Files'),('/admin/profile/','Admin profile'),('/admin/audit-logs/','Audit logs')]
  for code,index in [('hi',0),('gu',1)]:
   self.client.cookies['vedanta_language']=code
   for path,label in cases:
    response=self.client.get(path);self.assertEqual(response.status_code,200,path)
    self.assertContains(response,TEXT[label][index])
   self.assertContains(self.client.get('/admin/users/'),'grower@example.com')
