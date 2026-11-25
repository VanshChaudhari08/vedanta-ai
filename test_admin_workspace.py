import os,tempfile
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from vedanta.models import DetectionSession,DetectionResult,DiagnosticReport,PlatformSettings,Feedback,AdminLog

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminWorkspaceTests(TestCase):
 def test_admin_can_delete_registered_users_scan_without_deleting_account(self):
  from vedanta.private_uploads import image_path
  path=image_path(self.scan.image_path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'image')
  with self.captureOnCommitCallbacks(execute=True):
   response=self.client.post(f'/admin/history/{self.scan.pk}/remove/',{'_return_q':'Pepper'})
  self.assertEqual(response.url,'/admin/history/?q=Pepper')
  self.assertFalse(DetectionSession.objects.filter(pk=self.scan.pk).exists())
  self.assertFalse(DetectionResult.objects.filter(pk=self.result.pk).exists())
  self.assertFalse(DiagnosticReport.objects.filter(pk=self.report.pk).exists())
  self.assertFalse(path.exists())
  self.assertTrue(get_user_model().objects.filter(pk=self.owner.pk).exists())
  self.assertTrue(AdminLog.objects.filter(action_type='scan_deleted').exists())

 def test_clear_history_removes_all_scans_and_keeps_accounts(self):
  from vedanta.private_uploads import image_path
  guest=DetectionSession.objects.create(image_path='/scan-images/original/guest.png')
  result=DetectionResult.objects.create(session=guest,confidence_score=50)
  DiagnosticReport.objects.create(result=result)
  path=image_path(guest.image_path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'image')
  accounts=get_user_model().objects.count()
  self.assertEqual(self.client.post('/admin/history/clear/').status_code,400)
  self.assertEqual(DetectionSession.objects.count(),2)
  with self.captureOnCommitCallbacks(execute=True):
   response=self.client.post('/admin/history/clear/',{'confirm':'clear_all_history','q':'does not match'})
  self.assertEqual(response.url,'/admin/history/')
  self.assertEqual(DetectionSession.objects.count(),0)
  self.assertEqual(DetectionResult.objects.count(),0)
  self.assertEqual(DiagnosticReport.objects.count(),0)
  self.assertFalse(path.exists())
  self.assertEqual(get_user_model().objects.count(),accounts)
  self.assertTrue(AdminLog.objects.filter(action_type='history_cleared').exists())

 def test_admin_history_delete_and_clear_require_staff_post_and_csrf(self):
  for url in [f'/admin/history/{self.scan.pk}/remove/','/admin/history/clear/']:
   self.assertEqual(self.client.get(url).status_code,405)
   normal=Client();normal.force_login(self.owner)
   self.assertEqual(normal.post(url,{'confirm':'clear_all_history'}).status_code,403)
   self.assertEqual(Client().post(url).status_code,302)
   csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.admin)
   self.assertEqual(csrf.post(url,{'confirm':'clear_all_history'}).status_code,403)
  self.assertTrue(DetectionSession.objects.filter(pk=self.scan.pk).exists())

 def test_clear_history_rolls_back_if_audit_log_cannot_be_saved(self):
  with patch('vedanta.admin_workspace.AdminLog.objects.create',side_effect=RuntimeError('Audit storage failed')):
   with self.assertRaises(RuntimeError):self.client.post('/admin/history/clear/',{'confirm':'clear_all_history'})
  self.assertTrue(DetectionSession.objects.filter(pk=self.scan.pk).exists())
  self.assertTrue(DiagnosticReport.objects.filter(pk=self.report.pk).exists())

 def test_guest_scan_deletion_removes_linked_data_and_images(self):
  from vedanta.models import PlantSpecies,Disease,Treatment
  from vedanta.private_uploads import image_path
  guest=DetectionSession.objects.create(status='Completed',image_path='/scan-images/annotated/guest.png')
  disease=Disease.objects.create(species=PlantSpecies.objects.create(common_name='Guest crop'),disease_name='Guest condition')
  result=DetectionResult.objects.create(session=guest,disease=disease,confidence_score=80,analysis_json={'original_image_path':'/scan-images/original/guest.png','annotated_image_path':guest.image_path})
  report=DiagnosticReport.objects.create(result=result)
  treatment=Treatment.objects.create(result=result,disease=disease,title='Guest guidance',response_json={'prevention':['Test']})
  feedback=Feedback.objects.create(session=guest)
  paths=[image_path('/scan-images/original/guest.png'),image_path(guest.image_path)]
  for path in paths:path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'image')
  self.assertContains(self.client.get('/admin/history/'),f'data-bs-target="#deleteScan{guest.pk}"')
  with self.captureOnCommitCallbacks(execute=True):
   response=self.client.post(f'/admin/history/{guest.pk}/delete/',{'_return_q':'Guest','_return_page':'2'})
  self.assertEqual(response.url,'/admin/history/?q=Guest&page=2')
  for model,pk in [(DetectionSession,guest.pk),(DetectionResult,result.pk),(DiagnosticReport,report.pk),(Treatment,treatment.pk),(Feedback,feedback.pk)]:
   self.assertFalse(model.objects.filter(pk=pk).exists())
  self.assertTrue(all(not path.exists() for path in paths))
  self.assertTrue(DetectionSession.objects.filter(pk=self.scan.pk).exists())
  self.assertTrue(AdminLog.objects.filter(action_type='guest_scan_deleted',admin_user=self.admin).exists())

 def test_guest_scan_deletion_requires_staff_post_csrf_and_guest_record(self):
  guest=DetectionSession.objects.create()
  url=f'/admin/history/{guest.pk}/delete/'
  self.assertEqual(self.client.get(url).status_code,405)
  self.assertEqual(self.client.post(f'/admin/history/{self.scan.pk}/delete/').status_code,404)
  self.assertEqual(Client().post(url).status_code,302)
  other=Client();other.force_login(self.owner)
  self.assertEqual(other.post(url).status_code,403)
  csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.admin)
  self.assertEqual(csrf.post(url).status_code,403)
  self.assertTrue(DetectionSession.objects.filter(pk=guest.pk).exists())

 def test_guest_scan_deletion_keeps_shared_images(self):
  from vedanta.private_uploads import image_path
  guest=DetectionSession.objects.create(image_path=self.scan.image_path)
  path=image_path(self.scan.image_path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'shared image')
  with self.captureOnCommitCallbacks(execute=True):
   self.assertEqual(self.client.post(f'/admin/history/{guest.pk}/delete/').status_code,302)
  self.assertTrue(path.exists())

 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.enterContext(override_settings(BASE_DIR=Path(self.temp.name)))
  self.enterContext(patch('vedanta.guidance_localization.translate_texts',side_effect=lambda texts,language:texts))
  self.admin=get_user_model().objects.create_user('admin-review',email='admin-review@example.com',password='Secure!84',is_staff=True)
  self.owner=get_user_model().objects.create_user('grower',email='grower@example.com',password='Secure!84')
  self.other=get_user_model().objects.create_user('other',email='other@example.com',password='Secure!84')
  self.scan=DetectionSession.objects.create(user=self.owner,status='Completed',image_path='/scan-images/annotated/missing.jpg')
  self.result=DetectionResult.objects.create(session=self.scan,confidence_score=43.4,affected_percentage=2.3,analysis_json={'disease_name':'Pepper Bacterial Spot','species':'Bell Pepper','guidance_source':'gemini_vision','symptoms':['Actual symptom'],'causes':['Actual cause'],'organic_treatment':'Actual organic guidance','chemical_treatment':'Actual chemical guidance','fertilizer':'Actual nutrition','prevention':['Actual prevention']})
  self.report=DiagnosticReport.objects.create(result=self.result,user=self.owner)
  self.client.force_login(self.admin)
 def test_admin_can_inspect_other_users_scan_without_weakening_user_access(self):
  page=self.client.get(f'/admin/history/{self.scan.pk}/')
  self.assertContains(page,'Pepper Bacterial Spot');self.assertNotContains(page,'Actual organic guidance')
  self.assertContains(page,'43.4%');self.assertContains(page,f'/admin/reports/{self.report.pk}/download/')
  self.assertNotContains(page,'href="/user/detect/"')
  self.client.force_login(self.other)
  self.assertEqual(self.client.get('/user/result/',{'session_id':self.scan.pk}).status_code,403)
  self.assertEqual(self.client.get(f'/admin/history/{self.scan.pk}/').status_code,403)
 def test_admin_history_and_dashboard_use_admin_scan_route(self):
  for path in ['/admin/history/','/admin/dashboard/']:
   self.assertContains(self.client.get(path),f'/admin/history/{self.scan.pk}/')
 def test_real_report_rows_and_admin_actions(self):
  response=self.client.get('/admin/reports/')
  self.assertContains(response,self.owner.email);self.assertContains(response,'Pepper Bacterial Spot')
  self.assertContains(response,f'/admin/reports/{self.report.pk}/download/')
  self.assertNotContains(response,'user1@example.com');self.assertNotContains(response,'VR-240')
  preview=self.client.get(f'/admin/reports/{self.report.pk}/')
  self.assertNotContains(preview,'Actual prevention');self.assertContains(preview,f'/admin/history/{self.scan.pk}/')
  self.assertContains(preview,'action="/admin/reports/'+str(self.report.pk)+'/download/"')
  printed=self.client.get(f'/admin/reports/{self.report.pk}/',{'print':'1'})
  self.assertContains(printed,"window.addEventListener('load'")
 def test_admin_download_is_real_pdf_and_print_uses_complete_report(self):
  response=self.client.get(f'/admin/reports/{self.report.pk}/download/')
  self.assertEqual(response.status_code,200);self.assertEqual(response['Content-Type'],'application/pdf')
  import pymupdf
  with pymupdf.open(stream=response.content,filetype='pdf') as pdf:
   text=''.join(page.get_text() for page in pdf)
   for value in ['43.4%','2.3%']:self.assertIn(value,text)
   for value in ['Actual organic guidance','Actual chemical guidance','Actual nutrition','Actual prevention']:self.assertNotIn(value,text)
  printed=self.client.post(f'/admin/reports/{self.report.pk}/download/',{'format':'print'})
  self.assertContains(printed,'Actual symptom');self.assertEqual(printed['X-Frame-Options'],'SAMEORIGIN')
 def test_delete_hides_report_and_preserves_scan_without_recreating_it(self):
  url=f'/admin/reports/{self.report.pk}/delete/'
  self.assertEqual(self.client.get(url).status_code,405)
  self.assertEqual(self.client.post(url).status_code,302)
  self.report.refresh_from_db();self.assertIsNotNone(self.report.deleted_at)
  self.assertTrue(DetectionResult.objects.filter(pk=self.result.pk).exists())
  self.assertEqual(self.client.get(f'/admin/reports/{self.report.pk}/').status_code,404)
  self.client.force_login(self.owner)
  response=self.client.get('/user/reports/')
  self.assertNotContains(response,'Pepper Bacterial Spot')
  self.assertEqual(DiagnosticReport.objects.filter(result=self.result).count(),1)
  self.assertEqual(self.client.get(f'/user/reports/{self.report.pk}/download/').status_code,404)
  self.assertTrue(AdminLog.objects.filter(action_type='report_deleted',admin_user=self.admin).exists())
 def test_nonstaff_and_anonymous_cannot_use_any_admin_action(self):
  urls=[('/admin/reports/','get'),(f'/admin/reports/{self.report.pk}/','get'),(f'/admin/reports/{self.report.pk}/download/','get'),(f'/admin/reports/{self.report.pk}/delete/','post'),('/admin/settings/','post')]
  for client,status in [(Client(),302),(self.client,403)]:
   if client is self.client:client.force_login(self.owner)
   for url,method in urls:self.assertEqual(getattr(client,method)(url).status_code,status)
 def test_admin_settings_persist_and_apply_to_new_visitors(self):
  data={'support_email':'help@example.com','default_language':'gu','max_upload_mb':'5'}
  self.assertEqual(self.client.post('/admin/settings/',data).status_code,302)
  config=PlatformSettings.load();self.assertEqual(config.max_upload_mb,5)
  visitor=Client();response=visitor.get('/')
  self.assertContains(response,'<html lang="gu">')
  visitor.cookies['vedanta_language']='en';self.assertContains(visitor.get('/'),'<html lang="en">')
  self.assertContains(visitor.get('/contact/'),'mailto:help@example.com')
  page=self.client.get('/admin/settings/');self.assertContains(page,'value="5" selected')
  self.assertContains(page,'value="help@example.com"')
  self.assertContains(page,'name="max_upload_mb"')
  self.assertNotContains(page,'data-admin-settings')
 def test_invalid_settings_are_not_saved(self):
  config=PlatformSettings.load()
  for field,value in [('max_upload_mb','100'),('default_language','mr'),('support_email','not-email')]:
   data={'support_email':'help@example.com','default_language':'en','max_upload_mb':'10'};data[field]=value
   response=self.client.post('/admin/settings/',data)
   self.assertEqual(response.status_code,400)
   config.refresh_from_db();self.assertEqual(config.default_language,'en');self.assertEqual(config.max_upload_mb,10);self.assertEqual(config.support_email,'support@vedanta.ai')
 def test_upload_limit_is_enforced_before_inference_and_shown_on_page(self):
  config=PlatformSettings.load();config.max_upload_mb=5;config.save()
  self.client.force_login(self.owner)
  self.assertContains(self.client.get('/user/detect/'),'data-max-upload-bytes="5242880"')
  file=SimpleUploadedFile('large.jpg',b'x'*(5*1024*1024+1),content_type='image/jpeg')
  with patch('vedanta.views.analyze_plant_leaf_image') as inference:
   response=self.client.post('/user/detect/',{'leaf_image':file})
  self.assertEqual(response.status_code,413);inference.assert_not_called()
 def test_date_filters_are_validated_and_report_results_are_paginated(self):
  self.assertEqual(self.client.get('/admin/reports/',{'from_date':'invalid'}).status_code,400)
  self.assertEqual(self.client.get('/admin/reports/',{'from_date':'2026-12-01','to_date':'2026-01-01'}).status_code,400)
  for index in range(21):
   scan=DetectionSession.objects.create(user=self.owner,status='Completed')
   DetectionResult.objects.create(session=scan,confidence_score=50,affected_percentage=1,analysis_json={'disease_name':f'Saved condition {index}','species':'Tomato'})
  page=self.client.get('/admin/reports/')
  self.assertEqual(page.context['page_obj'].paginator.count,22)
  self.assertEqual(len(page.context['reports']),20)
  self.assertEqual(len(self.client.get('/admin/reports/',{'page':'2'}).context['reports']),2)
  self.assertEqual(self.client.get('/admin/reports/',{'q':'Pepper Bacterial Spot'}).context['page_obj'].paginator.count,1)
 def test_csrf_protects_delete_and_settings(self):
  client=Client(enforce_csrf_checks=True);client.force_login(self.admin)
  self.assertEqual(client.post(f'/admin/reports/{self.report.pk}/delete/').status_code,403)
  self.assertEqual(client.post('/admin/settings/',{'default_language':'gu'}).status_code,403)

 def test_guest_scan_reports_are_real_and_inspectable_by_admin(self):
  scan=DetectionSession.objects.create(status='Completed')
  result=DetectionResult.objects.create(session=scan,confidence_score=30,affected_percentage=1,analysis_json={'disease_name':'Guest scan condition','species':'Tomato'})
  page=self.client.get('/admin/reports/')
  self.assertContains(page,'Guest scan condition');self.assertContains(page,'Session user')
  report=DiagnosticReport.objects.get(result=result)
  self.assertEqual(self.client.get(f'/admin/history/{scan.pk}/').status_code,200)
  self.assertEqual(self.client.get(f'/admin/reports/{report.pk}/').status_code,200)

 def test_saving_default_language_replaces_old_browser_preference_immediately(self):
  from vedanta.interface_translations import TEXT
  for language,index in [('hi',0),('gu',1),('en',None)]:
   self.client.cookies['vedanta_language']='en'
   response=self.client.post('/admin/settings/',{'support_email':'help@example.com','default_language':language,'max_upload_mb':'15'},follow=True)
   self.assertEqual(response.status_code,200)
   self.assertEqual(self.client.cookies['vedanta_language'].value,language)
   self.assertContains(response,f'<html lang="{language}">')
   self.assertContains(response,TEXT['Default language'][index] if index is not None else 'Default language')
   self.assertContains(response,TEXT['Save settings'][index] if index is not None else 'Save settings')
   self.assertContains(response,TEXT['Platform settings saved successfully.'][index] if index is not None else 'Platform settings saved successfully.')
   self.assertEqual(PlatformSettings.load().default_language,language)
   self.assertEqual(PlatformSettings.load().max_upload_mb,15)
 def test_saving_same_default_language_applies_it_to_current_browser(self):
  config=PlatformSettings.load();config.default_language='hi';config.save()
  self.client.cookies['vedanta_language']='en'
  response=self.client.post('/admin/settings/',{'support_email':config.support_email,'default_language':'hi','max_upload_mb':'10'})
  self.assertEqual(response.status_code,302)
  self.assertEqual(response.cookies['vedanta_language'].value,'hi')
  self.assertTrue(response.cookies['vedanta_language']['httponly'])
 def test_invalid_settings_do_not_replace_language_preference(self):
  self.client.cookies['vedanta_language']='en'
  response=self.client.post('/admin/settings/',{'support_email':'invalid','default_language':'gu','max_upload_mb':'10'})
  self.assertEqual(response.status_code,400)
  self.assertEqual(self.client.cookies['vedanta_language'].value,'en')
  self.assertEqual(PlatformSettings.load().default_language,'en')
