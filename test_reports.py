import os
from io import BytesIO
from pathlib import Path
import tempfile
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import TestCase,override_settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.urls import reverse
from django.utils import timezone, translation
from vedanta.models import PlantSpecies,Disease,DetectionSession,DetectionResult,DiagnosticReport
from vedanta.views import USER_COOKIE
from vedanta import reports


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReportFeatureTests(TestCase):
    def setUp(self):
        self.enterContext(translation.override('en'))
        self.enterContext(patch('vedanta.guidance_localization.translate_texts',side_effect=lambda texts,language:texts))
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.override=override_settings(BASE_DIR=Path(self.tmp.name));self.override.enable();self.addCleanup(self.override.disable)
        self.alice=get_user_model().objects.create_user('alice',email='alice@example.com',password='test')
        self.bob=get_user_model().objects.create_user('bob',email='bob@example.com',password='test')
        species=PlantSpecies.objects.create(common_name='Tomato')
        self.disease=Disease.objects.create(species=species,disease_name='Tomato Early Blight',symptoms='Saved symptom')
        self.result=self.make_result(self.alice)
        self.report=DiagnosticReport.objects.create(user=self.alice,result=self.result)
        self.other=self.make_result(self.bob,'Private condition for another user')
        self.other_report=DiagnosticReport.objects.create(user=self.bob,result=self.other)
        self.client.force_login(self.alice)

    def make_result(self,user,condition='Tomato Early Blight'):
        scan=DetectionSession.objects.create(user=user,status='Completed',image_path='/scan-images/annotated/leaf.png')
        return DetectionResult.objects.create(session=scan,disease=self.disease,confidence_score=43.4,affected_percentage=2.3,
            analysis_json={'species':'Tomato','disease_name':condition,'scientific_name':'Saved scientific name','severity':'Low',
            'guidance_source':'gemini_vision','symptoms':['Saved actual symptom'],'causes':['Saved possible cause'],
            'organic_treatment':'Saved organic guidance','chemical_treatment':'Saved chemical guidance',
            'fertilizer':'Saved nutrition guidance','prevention':['Saved prevention step']})

    def test_report_list_contains_real_entries_only(self):
        response=self.client.get('/user/reports/');html=response.content.decode()
        self.assertEqual(response.status_code,200)
        self.assertIn('Tomato Early Blight',html)
        self.assertNotIn('Private condition for another user',html)
        self.assertNotIn('V-240',html);self.assertNotIn('PDF preview placeholder',html)
        self.assertIn(reverse('user_report_download',args=[self.report.pk]),html)
        self.assertEqual(response['Cache-Control'],'private, no-store')

    def test_backfills_only_owned_real_scans_and_new_download_paths_are_private(self):
        missing=self.make_result(self.alice,'Own older scan')
        foreign=self.make_result(self.bob,'Foreign older scan')
        self.client.get('/user/reports/')
        created=DiagnosticReport.objects.get(result=missing)
        self.assertEqual(created.user_id,self.alice.pk)
        self.assertContains(self.client.get('/user/reports/'), reverse('user_report_download',args=[created.pk]))
        self.assertFalse(DiagnosticReport.objects.filter(result=foreign).exists())

    def test_preview_uses_saved_guidance_values_and_print_only_on_request(self):
        response=self.client.get(reverse('user_report_detail',args=[self.report.pk]));html=response.content.decode()
        for value in ('43.4%','2.3%','Saved scientific name','Saved actual symptom','Saved organic guidance','Saved chemical guidance','Saved nutrition guidance','Saved prevention step'):
            self.assertIn(value,html)
        self.assertNotIn("window.addEventListener('load'",html)
        printed=self.client.get(reverse('user_report_detail',args=[self.report.pk]),{'print':'1'}).content.decode()
        self.assertIn("window.addEventListener('load'",printed)
        self.assertIn('window.print()',printed)

    def test_pdf_is_generated_from_saved_scan_and_download_counter_is_atomic(self):
        from PIL import Image
        folder=Path(self.tmp.name)/'.private/uploads/annotated';folder.mkdir(parents=True)
        Image.new('RGB',(300,200),'green').save(folder/'leaf.png')
        for _ in range(2):
            response=self.client.get(reverse('user_report_download',args=[self.report.pk]))
            self.assertEqual(response.status_code,200)
            self.assertEqual(response['Content-Type'],'application/pdf')
            self.assertTrue(response.content.startswith(b'%PDF-'))
            self.assertIn(b'%%EOF',response.content)
            self.assertIn(b'/Subtype /Image',response.content)
            self.assertIn('attachment;',response['Content-Disposition'])
            self.assertEqual(response['Cache-Control'],'private, no-store')
        self.report.refresh_from_db();self.assertEqual(self.report.download_count,2)

    def test_report_endpoints_prevent_other_user_access(self):
        for route in ('user_report_detail','user_report_download'):
            response=self.client.get(reverse(route,args=[self.other_report.pk]))
            self.assertEqual(response.status_code,404)
        self.assertEqual(self.client.get(reverse('user_report_scan_download',args=[self.other.session_id])).status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('user_report_download',args=[self.report.pk])).status_code,302)

    def test_legacy_cookie_user_only_sees_anonymous_scans_in_own_session(self):
        own=self.make_result(None,'Own anonymous scan');foreign=self.make_result(None,'Another anonymous scan')
        self.client.logout();self.client.cookies[USER_COOKIE]=signing.dumps({'name':'Guest','email':'guest@example.com'},salt='vedanta-user')
        session=self.client.session;session['image_analysis_results']={str(own.session_id):{}};session.save()
        self.assertEqual(self.client.get('/user/reports/').status_code,302)
        self.assertFalse(DiagnosticReport.objects.filter(result=foreign).exists())
        self.assertEqual(self.client.get(reverse('user_report_download',args=[self.report.pk])).status_code,302)

    def test_empty_state_and_date_filters_have_no_samples(self):
        self.client.force_login(self.bob)
        response=self.client.get('/user/reports/',{'from_date':'2099-01-01'})
        self.assertContains(response,'No reports found.')
        self.assertNotContains(response,'Private condition for another user')
        for params in ({'from_date':'not-a-date'},{'from_date':'2026-12-31','to_date':'2026-01-01'}):
            self.assertEqual(self.client.get('/user/reports/',params).status_code,400)

    def test_pagination_uses_real_report_count(self):
        for index in range(13):self.make_result(self.alice,f'Real scan {index}')
        first=self.client.get('/user/reports/');second=self.client.get('/user/reports/',{'page':'2'})
        self.assertEqual(len(first.context['reports']),12)
        self.assertEqual(len(second.context['reports']),2)
        self.assertEqual(first.context['page_obj'].paginator.count,14)
        self.assertContains(first,'page=2')

    def test_guidance_pending_does_not_invoke_ai_or_invent_treatments(self):
        self.result.analysis_json={'species':'Tomato','disease_name':'Tomato Early Blight','guidance_source':'pending'};self.result.save()
        with patch('vedanta.views.get_image_guidance') as ai:
            response=self.client.get(reverse('user_report_detail',args=[self.report.pk]))
            pdf=self.client.get(reverse('user_report_download',args=[self.report.pk]))
        ai.assert_not_called();self.assertContains(response,'Guidance is still loading.')
        self.assertContains(response,'Information unavailable.')
        self.assertEqual(pdf.status_code,409)

    def test_image_paths_and_html_are_safely_handled(self):
        self.assertIsNone(reports.safe_image('https://example.com/leaf.jpg'))
        self.assertIsNone(reports.safe_image('/scan-images/../../secret.jpg'))
        self.result.analysis_json['symptoms']=['<script>danger()</script>'];self.result.save()
        html=self.client.get(reverse('user_report_detail',args=[self.report.pk])).content.decode()
        self.assertIn('&lt;script&gt;danger()',html);self.assertNotIn('<script>danger()',html)

    def test_pdf_failure_is_graceful_and_does_not_increment_download_count(self):
        with patch.object(reports,'build_pdf',side_effect=ValueError('PDF failure')):
            response=self.client.get(reverse('user_report_download',args=[self.report.pk]))
        self.assertEqual(response.status_code,503)
        self.report.refresh_from_db();self.assertEqual(self.report.download_count,0)

    def test_long_saved_guidance_generates_a_complete_pdf(self):
        self.result.analysis_json['organic_treatment']='Saved long guidance paragraph. '*700
        self.result.save()
        response=self.client.get(reverse('user_report_download',args=[self.report.pk]))
        self.assertEqual(response.status_code,200)
        self.assertGreater(response.content.count(b'/Type /Page'),2)

    def test_dashboard_report_count_matches_owned_exportable_scans(self):
        self.make_result(self.alice,'Own scan awaiting report metadata')
        response=self.client.get('/user/dashboard/')
        self.assertEqual(response.context['saved_reports'],2)

    def test_scan_download_alias_and_localized_preview(self):
        response=self.client.get(reverse('user_report_scan_download',args=[self.result.session_id]))
        self.assertEqual(response.status_code,200)
        self.client.cookies['vedanta_language']='gu'
        preview=self.client.get(reverse('user_report_detail',args=[self.report.pk])).content.decode()
        from vedanta.interface_translations import TEXT
        self.assertIn(TEXT['Download PDF'][1],preview)
        self.assertIn('Saved organic guidance',preview)

class ProfessionalReportTests(ReportFeatureTests):
    def signed_videos(self,count=25):
        # Synthetic metadata only in automated tests; never production recommendations.
        return {'crop':'Tomato','disease':'Early Blight','language':'en','matchScope':'exact',
            'videos':[{'videoId':f'TEST{i:07d}','title':f'Fixture video {i} & plant guidance',
            'channelTitle':'Fixture agricultural channel','category':'Organic Treatment',
            'publishedAt':'2026-01-15T12:00:00Z'} for i in range(count)]}

    def test_every_video_is_present_clickable_and_snapshot_survives_cache_changes(self):
        import sys
        sys.path.insert(0,str(Path(__file__).parent/'.pdf-tools'))
        import fitz
        snapshot=self.signed_videos()
        token=signing.dumps(snapshot,salt='diagnosis-report-videos',compress=True)
        response=self.client.post(reverse('user_report_download',args=[self.report.pk]),{'video_token':token})
        self.assertEqual(response.status_code,200)
        doc=fitz.open(stream=response.content,filetype='pdf')
        text=''.join(page.get_text() for page in doc)
        urls=[link['uri'] for page in doc for link in page.get_links() if 'uri' in link]
        for video in snapshot['videos']:
            self.assertIn(video['title'],text)
            self.assertIn('https://www.youtube.com/watch?v='+video['videoId'],urls)
        self.assertGreater(len(doc),2)
        self.assertIn('43.4%',text);self.assertIn('2.3%',text)
        self.assertIn('AI SCAN COMPLETE',text)
        self.assertIn('Based on the predicted condition; not confirmed by laboratory testing.',text)

    def test_invalid_or_wrong_diagnosis_snapshot_is_rejected(self):
        url=reverse('user_report_download',args=[self.report.pk])
        self.assertEqual(self.client.post(url,{'video_token':'tampered'}).status_code,400)
        data=self.signed_videos(1);data['disease']='Late Blight'
        self.assertEqual(self.client.post(url,{'video_token':signing.dumps(data,salt='diagnosis-report-videos')}).status_code,400)

    def test_long_guidance_and_checklist_have_every_tail_sentinel(self):
        import sys
        sys.path.insert(0,str(Path(__file__).parent/'.pdf-tools'))
        import fitz
        analysis=self.result.analysis_json
        analysis['organic_treatment']='Long full guidance. '*900+' ORGANIC-END'
        analysis['prevention']=[f'Prevention item {i}: preserve this complete instruction.' for i in range(120)]
        analysis['chemical_treatment']='Full chemical guidance. CHEMICAL-END'
        self.result.save()
        pdf=reports.build_pdf(reports.report_payload(self.report))
        doc=fitz.open(stream=pdf,filetype='pdf');text=''.join(page.get_text() for page in doc)
        self.assertIn('ORGANIC-END',text);self.assertIn('CHEMICAL-END',text)
        for i in range(120):self.assertIn(f'Prevention item {i}:',text)
        for page in doc:
            self.assertAlmostEqual(page.rect.width,595.28,places=1)
            for block in page.get_text('blocks'):
                self.assertGreaterEqual(block[0],40)
                self.assertLessEqual(block[2],page.rect.width-40)
                self.assertLessEqual(block[3],page.rect.height-15)

    def test_print_action_uses_same_complete_dataset(self):
        token=signing.dumps(self.signed_videos(3),salt='diagnosis-report-videos')
        response=self.client.post(reverse('user_report_scan_download',args=[self.result.session_id]),{'format':'print','video_token':token})
        self.assertContains(response,'Fixture video 2 &amp; plant guidance')
        self.assertContains(response,'report-print.css')
        self.assertEqual(response['X-Frame-Options'],'SAMEORIGIN')
        self.assertContains(response,"window.addEventListener('load'")
        self.assertContains(response,'Saved prevention step')

    def test_missing_name_and_image_and_exact_precision(self):
        self.result.analysis_json.pop('scientific_name');self.result.confidence_score=43.4567;self.result.save()
        payload=reports.report_payload(self.report)
        self.assertEqual(payload['data']['scientific_name'],'Not confirmed / Not available')
        self.assertIsNone(payload['image_path'])
        html=self.client.get(reverse('user_report_detail',args=[self.report.pk]))
        self.assertContains(html,'43.4567%');self.assertContains(html,'Annotated image unavailable.')

    def test_hindi_gujarati_pdf_generation(self):
        self.result.analysis_json['symptoms']=['पत्तियों पर धब्बे दिखाई देते हैं।','પાંદડા પર ડાઘ દેખાય છે.'];self.result.save()
        pdf=reports.build_pdf(reports.report_payload(self.report))
        self.assertTrue(pdf.startswith(b'%PDF-'))

    def test_original_annotated_pixels_and_aspect_are_preserved(self):
        from PIL import Image
        import pymupdf
        folder=Path(self.tmp.name)/'.private/uploads/annotated';folder.mkdir(parents=True)
        Image.new('RGB',(1600,900),(23,107,77)).save(folder/'leaf.png')
        payload=reports.report_payload(self.report)
        pdf=pymupdf.open(stream=reports.build_pdf(payload),filetype='pdf')
        images=[image for page in pdf for image in page.get_images()]
        original=next(image for image in images if image[2:4]==(1600,900))
        rectangles=[rect for page in pdf for rect in page.get_image_rects(original[0])]
        self.assertAlmostEqual(rectangles[0].width/rectangles[0].height,1600/900,places=4)

    def test_invalid_signed_video_id_is_never_rendered_as_a_link(self):
        snapshot=self.signed_videos(1);snapshot['videos'][0]['videoId']='javascript:alert(1)'
        response=self.client.post(reverse('user_report_download',args=[self.report.pk]),{'video_token':signing.dumps(snapshot,salt='diagnosis-report-videos')})
        self.assertEqual(response.status_code,400)

    def test_selected_language_applies_to_website_print_and_download(self):
        import pymupdf
        from vedanta.interface_translations import TEXT
        for language,index in [('hi',0),('gu',1)]:
            self.client.cookies['vedanta_language']=language
            prefix='\u0939\u093f\u0928\u094d\u0926\u0940 ' if language=='hi' else '\u0a97\u0ac1\u0a9c\u0ab0\u0abe\u0aa4\u0ac0 '
            with patch('vedanta.guidance_localization.translate_texts',side_effect=lambda texts,code:[prefix+text for text in texts]):
                website=self.client.get('/user/result/',{'session_id':self.result.session_id})
                self.assertContains(website,prefix+'Saved organic guidance')
                printed=self.client.post(reverse('user_report_download',args=[self.report.pk]),{'format':'print'})
                self.assertContains(printed,prefix+'Saved organic guidance')
                self.assertContains(printed,TEXT['Diagnosis Summary'][index])
                response=self.client.get(reverse('user_report_download',args=[self.report.pk]))
                self.assertEqual(response.status_code,200)
                pdf=pymupdf.open(stream=response.content,filetype='pdf')
                text=''.join(page.get_text() for page in pdf)
                self.assertIn('Saved organic guidance',text)
                self.assertTrue(any(0x0900<=ord(c)<=0x097f for c in text) if language=='hi' else any(0x0a80<=ord(c)<=0x0aff for c in text))
                self.assertIn('43.4%',text)
            self.result.refresh_from_db()
            self.assertEqual(self.result.analysis_json['organic_treatment'],'Saved organic guidance')

    def test_failed_translation_never_downloads_an_english_report_as_selected_language(self):
        self.client.cookies['vedanta_language']='hi'
        with patch('vedanta.guidance_localization.translate_texts',side_effect=TimeoutError):
            response=self.client.get(reverse('user_report_download',args=[self.report.pk]))
        self.assertEqual(response.status_code,503)
        self.assertNotEqual(response.get('Content-Type'),'application/pdf')

    def test_youtube_emoji_presentation_selectors_do_not_break_download(self):
        import pymupdf
        snapshot=self.signed_videos(1)
        snapshot['videos'][0]['title']='Treatment guidance \u2764\ufe0f'
        snapshot['videos'][0]['channelTitle']='Agricultural education \u2764\ufe0f'
        token=signing.dumps(snapshot,salt='diagnosis-report-videos',compress=True)
        response=self.client.post(reverse('user_report_download',args=[self.report.pk]),{'video_token':token})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'application/pdf')
        with pymupdf.open(stream=response.content,filetype='pdf') as document:
            text=''.join(page.get_text() for page in document)
            self.assertIn('Treatment guidance',text)
            self.assertIn('Agricultural education',text)
            links=[link.get('uri') for page in document for link in page.get_links()]
            self.assertIn('https://www.youtube.com/watch?v='+snapshot['videos'][0]['videoId'],links)
