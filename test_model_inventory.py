import os,tempfile
from pathlib import Path
import json,io
from types import SimpleNamespace
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,override_settings,Client
from django.contrib.auth import get_user_model
from django.core.management import call_command,CommandError
from vedanta.models import AIModel,DetectionSession,DetectionResult
from vedanta import ai_engine

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminModelInventoryTests(TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name);self.weights=self.root/'models';self.weights.mkdir()
  self.enterContext(override_settings(BASE_DIR=self.root))
  self.enterContext(patch.object(ai_engine,'MODELS_DIR',self.weights))
  self.enterContext(patch.object(ai_engine,'_LOADED_MODELS_CACHE',None))
  self.loader=self.enterContext(patch.object(ai_engine,'YOLO'))
  self.admin=get_user_model().objects.create_user('model-review',password='Secure!84',is_staff=True)
  self.client.force_login(self.admin)
 def file(self,name,size=12):
  path=self.weights/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'x'*size);return path
 def scan(self,timing=None,model=None):
  scan=DetectionSession.objects.create(user=self.admin,status='Completed')
  data={'detecting_model':'plant_disease_best'}
  if timing is not None:data['timings_seconds']={'detection_and_annotation':timing}
  return DetectionResult.objects.create(session=scan,model=model,confidence_score=99.9,affected_percentage=1,analysis_json=data)
 def test_offline_inspection_survives_worker_restart_without_loading_models(self):
  path=self.file('potato.pt');stat=path.stat()
  cache=self.root/'.cache'/'model-metadata.json';cache.parent.mkdir()
  cache.write_text(json.dumps({'version':1,'models':{'potato.pt':{'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,'classes':['Potato Late Blight','Potato Healthy'],'architecture':'YOLO / detect'}}}),encoding='utf-8')
  item=ai_engine.get_registered_models_metadata()[0]
  self.assertTrue(item['metadata_inspected']);self.assertEqual(item['classes_count'],2)
  self.assertFalse(item['is_loaded']);self.assertEqual(item['status'],'Available on disk')
  self.assertIn('Potato',item['crops']);self.loader.assert_not_called()
  path.write_bytes(b'new checkpoint content')
  self.assertFalse(ai_engine.get_registered_models_metadata()[0]['metadata_inspected'])
 def test_corrupt_inspection_file_does_not_break_inventory(self):
  self.file('potato.pt');cache=self.root/'.cache'/'model-metadata.json';cache.parent.mkdir()
  for data in ['broken JSON','[]','{"version":1,"models":[]}']:
   cache.write_text(data,encoding='utf-8')
   self.assertFalse(ai_engine.get_registered_models_metadata()[0]['metadata_inspected'])
 def test_inspection_command_records_measurements_and_sample_scope(self):
  self.file('potato.pt')
  from unittest.mock import MagicMock
  detector=MagicMock();detector.names={0:'Potato Late Blight'};detector.task='detect'
  with patch('ultralytics.YOLO',return_value=detector):
   call_command('inspect_model_files',benchmark=True,runs=3,stdout=io.StringIO())
  item=ai_engine.get_registered_models_metadata()[0]
  self.assertTrue(item['metadata_inspected']);self.assertEqual(detector.predict.call_count,4)
  self.assertEqual(item['cpu_benchmark']['runs'],3)
  self.assertEqual(len(item['cpu_benchmark']['samples_ms']),3)
  self.assertEqual(item['cpu_benchmark']['device'],'cpu')
  self.assertIsNone(item['accuracy_score']);self.loader.assert_not_called()
  with self.assertRaises(CommandError):call_command('inspect_model_files',runs=0,stdout=io.StringIO())
 def test_inventory_matches_only_real_files_and_never_loads_weights(self):
  names=['corn_leaf_disease.pt','Corn_peach_strawberry_tomato.pt','plant_disease_best.pt','potato.pt','tomato_disease.pt']
  for name in names:self.file(name)
  inventory=ai_engine.get_registered_models_metadata()
  self.assertEqual({item['filename'] for item in inventory},set(names))
  self.assertEqual(len(inventory),5)
  self.assertTrue(all(item['file_size_bytes']==12 for item in inventory))
  self.assertTrue(all(item['accuracy_score'] is None for item in inventory))
  self.assertTrue(all(item['status']=='Available on disk' for item in inventory))
  self.loader.assert_not_called()
 def test_unknown_file_is_discovered_and_deleted_files_disappear(self):
  path=self.file('new-detector.pt')
  self.assertEqual(ai_engine.get_registered_models_metadata()[0]['filename'],'new-detector.pt')
  path.unlink();self.assertEqual(ai_engine.get_registered_models_metadata(),[])
 def test_counts_and_classes_come_from_loaded_metadata(self):
  path=self.file('plant_disease_best.pt')
  self.file('potato.pt')
  loaded=[{'name':'plant_disease_best','path':str(path),'model':SimpleNamespace(names={0:'Tomato Early Blight',1:'Potato Late Blight',2:'Tomato Healthy'})}]
  with patch.object(ai_engine,'_LOADED_MODELS_CACHE',loaded):
   response=self.client.get('/admin/models/')
  self.assertEqual(response.context['total_models'],2)
  self.assertEqual(response.context['loaded_models'],1)
  self.assertEqual(response.context['total_classes'],3)
  self.assertEqual(response.context['total_crops'],2)
  self.assertContains(response,'Loaded in this worker')
  self.assertContains(response,'Available on disk')
  self.loader.assert_not_called()
 def test_empty_directory_does_not_fabricate_counts_or_speed(self):
  response=self.client.get('/admin/models/')
  self.assertEqual(response.context['total_models'],0)
  self.assertContains(response,'0 Files')
  self.assertContains(response,'No weight files were found')
  self.assertContains(response,'Not measured')
  self.assertNotContains(response,'45 ms');self.assertNotContains(response,'7 deployed')
 def test_legacy_accuracy_database_values_are_not_presented_as_benchmarks(self):
  self.file('potato.pt')
  AIModel.objects.create(model_name='potato',version='1.0',accuracy_score=97.4,architecture='ResNet50 / Vision Transformer')
  response=self.client.get('/admin/models/')
  self.assertNotContains(response,'97.4%');self.assertNotContains(response,'ResNet50')
  self.assertContains(response,'Not measured')
  self.assertContains(response,'Not inspected')
 def test_scan_timings_are_measured_and_labelled_as_pipeline_not_inference(self):
  self.file('plant_disease_best.pt')
  self.scan(.1);self.scan(.3);self.scan('invalid');self.scan(-1);self.scan(True);self.scan()
  response=self.client.get('/admin/models/')
  self.assertEqual(response.context['timing_sample_count'],2)
  self.assertEqual(response.context['processing_time_ms'],200)
  self.assertContains(response,'200.0 ms')
  self.assertContains(response,'not a model-only inference benchmark')
  self.assertNotContains(response,'99.9%')
 def test_usage_is_real_and_not_double_counted_between_foreign_key_and_json(self):
  self.file('plant_disease_best.pt')
  model=AIModel.objects.create(model_name='plant_disease_best',version='1.0')
  self.scan(.1,model)
  response=self.client.get('/admin/models/')
  self.assertEqual(response.context['models'][0]['usage_count'],1)
 def test_missing_database_weights_are_explicitly_identified(self):
  self.file('potato.pt')
  AIModel.objects.create(model_name='Cotton',version='1.0')
  response=self.client.get('/admin/models/')
  self.assertEqual(response.context['total_models'],1)
  self.assertContains(response,'Database records without a matching weight file: Cotton')
 def test_duplicate_basenames_do_not_get_misleading_usage_counts(self):
  self.file('first/detector.pt');self.file('second/detector.pt')
  response=self.client.get('/admin/models/')
  self.assertEqual(response.context['total_models'],2)
  self.assertTrue(all(item['usage_count'] is None for item in response.context['models']))
 def test_admin_permission_is_required(self):
  self.assertEqual(Client().get('/admin/models/').status_code,302)
  user=get_user_model().objects.create_user('grower',password='Secure!84');self.client.force_login(user)
  self.assertEqual(self.client.get('/admin/models/').status_code,403)

 def test_retired_missing_records_are_separate_and_preserve_historical_scans(self):
  self.file('potato.pt')
  retired=AIModel.objects.create(model_name='Cotton',version='1.0',is_active=False)
  scan=self.scan(.2,retired)
  response=self.client.get('/admin/models/')
  self.assertEqual(response.context['total_models'],1)
  self.assertEqual(response.context['missing_records'],[])
  self.assertEqual(response.context['retired_records'],['Cotton'])
  self.assertContains(response,'Retired model records (1)')
  self.assertNotContains(response,'Database records without a matching weight file:')
  scan.refresh_from_db();self.assertEqual(scan.model_id,retired.pk)
