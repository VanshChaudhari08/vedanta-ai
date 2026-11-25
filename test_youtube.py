import copy
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
from django.test import SimpleTestCase, RequestFactory, override_settings
from vedanta import youtube as yt


def video(crop='Bell Pepper', disease='Bacterial Spot', vid='abcdefghijk', topic='identification symptoms organic management prevention'):
    return {'id':vid, 'snippet':{'title':f'{crop} {disease} {topic}',
        'description':f'{crop} {disease} agricultural education', 'channelTitle':'Fixture education',
        'channelId':'test-institution', 'publishedAt':'2025-01-01T00:00:00Z', 'defaultAudioLanguage':'en',
        'thumbnails':{'high':{'url':'https://i.ytimg.com/vi/'+vid+'/hqdefault.jpg'}}},
        'status':{'privacyStatus':'public','uploadStatus':'processed','embeddable':True},
        'contentDetails':{'duration':'PT3M20S'}}


class YouTubeTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.override = override_settings(BASE_DIR=Path(self.tmp.name), YOUTUBE_API_KEY='fixture-secret', YOUTUBE_MAX_SEARCHES=1)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(self.tmp.cleanup)

    def test_crop_disease_cases_and_unrelated_exclusion(self):
        for crop, disease in [('Bell Pepper','Bacterial Spot'),('Tomato','Early Blight'),('Potato','Late Blight'),('Apple','Scab'),('Banana','Panama Disease')]:
            c,d,l = yt.normalize(crop, crop+' '+disease, 'en')
            ranked = yt.rank([video(crop,disease),video('Orange','Scab',vid='bcdefghijkl')],c,d,l)
            self.assertEqual(len(ranked),1, (crop,disease))
            self.assertEqual(ranked[0]['videoId'],'abcdefghijk')

    def test_pepper_alias_and_mixed_crop_educational_videos(self):
        pepper = video('Peppers', 'Bacterial Spot', topic='')
        mixed = video('Tomatoes and Peppers', 'Bacterial Spot', vid='bcdefghijkl')
        wrong = video('Tomato', 'Bacterial Spot', vid='cdefghijklm')
        wrong['snippet']['description'] += ' bell pepper'
        black = video('Black Pepper', 'Bacterial Spot', vid='defghijklmn')
        chili = video('Chili Pepper', 'Bacterial Spot', vid='efghijklmno')
        results = yt.rank([pepper,mixed,wrong,black,chili], 'bell pepper','bacterial spot','en')
        self.assertEqual({v['videoId'] for v in results}, {'abcdefghijk','bcdefghijkl'})
        self.assertIn('Disease Overview', results[0]['categories'] if results[0]['videoId']=='abcdefghijk' else results[1]['categories'])

    def test_second_search_runs_when_first_has_no_relevant_results(self):
        with override_settings(YOUTUBE_MAX_SEARCHES=2), patch.object(yt,'api',side_effect=[
                {'items':[]}, {'items':[{'id':{'videoId':'abcdefghijk'}}]}, {'items':[video('Peppers','Bacterial Spot')]}]) as api:
            result = yt.recommendations('bell pepper','bacterial spot','en')
            self.assertEqual(len(result['videos']),1)
            self.assertEqual(api.call_args_list[1].args[1]['q'],
                             'bell pepper general disease management prevention')

    def test_dataset_leaf_suffix_and_rust_aliases(self):
        for label, expected in [('Apple Rust Leaf','rust'), ('Apple Scab Leaf','scab'),
                                ('Tomato Early Blight Leaf','early blight'),
                                ('Apple Leaf Rust','leaf rust')]:
            crop = 'Tomato' if label.startswith('Tomato') else 'Apple'
            c,d,l = yt.normalize(crop,label,'en')
            self.assertEqual(d,expected)
        c,d,l = yt.normalize('Apple','Apple Rust Leaf','en')
        self.assertEqual(yt.query(c,d,l),'apple rust treatment management prevention')
        results = yt.rank([video('Apple','Cedar Apple Rust'),
                           video('Wheat','Rust',vid='bcdefghijkl')],c,d,l)
        self.assertEqual(len(results),1)
        self.assertNotEqual(yt.query(c,d,l),yt.query(c,d,l,alternative=True))

    def test_tomato_leaf_mold_aliases_and_general_management_fallback(self):
        self.assertEqual(yt.normalize('Tomato', 'Tomato Leaf Mold', 'en'),
                         ('tomato', 'leaf mold', 'en'))
        mold = video('Tomato', 'Leaf Mould', topic='symptoms identification management prevention')
        with patch.object(yt, 'api', side_effect=[
                {'items': [{'id': {'videoId': 'abcdefghijk'}}]}, {'items': [mold]}]) as api:
            result = yt.recommendations('tomato', 'leaf mold', 'en')
        self.assertEqual(len(result['videos']), 1)
        self.assertEqual(result['matchScope'], 'exact_condition')
        self.assertIn('tomato leaf mold', api.call_args_list[0].args[1]['q'])

    def test_recognized_condition_can_fall_back_to_same_crop_management(self):
        broad = video('Tomato', 'Disease', topic='management prevention')
        broad['snippet']['title'] = 'Tomato crop care management prevention'
        other_condition = video('Tomato', 'Early Blight', vid='bcdefghijkl')
        yt.cache().delete('videos:' + yt.recommendation_identity('tomato', 'leaf mold', 'en'))
        with override_settings(YOUTUBE_MAX_SEARCHES=2), patch.object(yt, 'api', side_effect=[
                {'items': []}, {'items': [{'id': {'videoId': 'abcdefghijk'}}]},
                {'items': [broad, other_condition]}]):
            result = yt.recommendations('tomato', 'leaf mold', 'en')
        self.assertEqual(result['matchScope'], 'crop_management')
        self.assertEqual([v['videoId'] for v in result['videos']], ['abcdefghijk'])
        self.assertEqual(result['disease'], 'Leaf Mold')

    def test_treatment_search_normalizes_crop_condition_and_care(self):
        self.assertEqual(yt.parse_search('Apple Rust Leaf treatment'), ('apple','rust','en'))
        self.assertEqual(yt.parse_search('Tomato early blight treatment'), ('tomato','early blight','en'))
        self.assertEqual(yt.parse_search('early blight','tomato'), ('tomato','early blight','en'))
        self.assertEqual(yt.parse_search('Apple'), ('apple','healthy','en'))
        for search,crop in [('rust',''), ('Tomato rust','apple'), ('Apple potato blight',''), ('Apple | cats','')]:
            with self.assertRaises(ValueError): yt.parse_search(search,crop)

    def test_treatment_search_endpoint_uses_existing_recommendation_service(self):
        request=RequestFactory().get('/api/youtube/recommendations',{'q':'Apple Rust Leaf treatment'})
        with patch.object(yt,'recommendations',return_value={'videos':[]}) as service:
            self.assertEqual(yt.youtube_recommendations(request).status_code,200)
            service.assert_called_once_with('apple','rust','en',scientific_name='')

    def test_treatment_video_page_opens_empty_despite_latest_prediction(self):
        from vedanta.views import user_videos_view
        from django.contrib.auth import get_user_model
        request=RequestFactory().get('/user/videos/')
        request.user=get_user_model()(username='test')
        request.session={'last_result':{'species':'Apple','disease_name':'Apple Rust Leaf'}}
        html=user_videos_view.__wrapped__(request).content.decode()
        self.assertIn('Treatment Video',html)
        self.assertNotIn('Treatment video center',html)
        self.assertIn('data-youtube-form',html)
        self.assertIn('id="videoSearchVocabulary"',html)
        self.assertIn('role="combobox"',html)
        self.assertIn('role="listbox"',html)
        self.assertIn('Search plant diseases and treatment videos...',html)
        self.assertIn('data-initial-query=""',html)
        self.assertNotIn('Apple Rust Leaf',html)
        self.assertNotIn('data-video-search',html)
        self.assertNotIn('Video content can be connected',html)
        self.assertNotIn('videoLesson',html)

    def test_latest_feed_filters_unrelated_and_sorts_by_publication_date(self):
        older = video('Tomato','Early Blight')
        newer = video('Apple','Rust',vid='bcdefghijkl')
        newer['snippet']['publishedAt']='2026-11-20T12:00:00Z'
        unrelated = video('Travel','Beach Holiday',vid='cdefghijklm',topic='')
        unavailable = video('Potato','Late Blight',vid='defghijklmn')
        unavailable['status']['privacyStatus']='private'
        human = video('Plant','metformin diabetes disease',vid='efghijklmno')
        output = yt.rank([older,newer,unrelated,unavailable,newer,human],'','','en',newest=True)
        self.assertEqual([v['videoId'] for v in output],['bcdefghijkl','abcdefghijk'])

    def test_latest_feed_uses_date_search_and_cache_without_diagnosis(self):
        with patch.object(yt,'api',side_effect=[{'items':[{'id':{'videoId':'abcdefghijk'}}]}, {'items':[video()]}]) as api:
            output=yt.recommendations('','','en',newest=True)
            self.assertEqual(output['feed'],'latest')
            self.assertEqual(yt.recommendations('','','en',newest=True),output)
            self.assertEqual(api.call_count,2)
            params=api.call_args_list[0].args[1]
            self.assertEqual(params['order'],'date')
            self.assertEqual(params['maxResults'],25)
        request=RequestFactory().get('/api/youtube/recommendations',{'feed':'latest'})
        self.assertEqual(yt.youtube_recommendations(request).status_code,200)
        invalid=RequestFactory().get('/api/youtube/recommendations',{'feed':'latest','language':'bad'})
        self.assertEqual(yt.youtube_recommendations(invalid).status_code,400)

    def test_groundnut_aliases_and_unrelated_peanut_rust_content(self):
        self.assertEqual(yt.normalize('Peanut','Groundnut Late Leafspot','en'),('groundnut','late leaf spot','en'))
        agricultural=video('Peanut','Rust Disease')
        gaming=video('Peanut','Rust Gaming Casino',vid='bcdefghijkl')
        medical=video('Peanuts','Pills AR101 Breakthrough',vid='cdefghijklm')
        for item in (gaming,medical):item['snippet']['description'] += ' peanut rust plant disease'
        ranked=yt.rank([agricultural,gaming,medical],'groundnut','rust','en')
        self.assertEqual([v['videoId'] for v in ranked],['abcdefghijk'])

    def test_broader_rust_fallback_is_explicit_and_keeps_original_condition(self):
        with override_settings(YOUTUBE_MAX_SEARCHES=2), patch.object(yt,'api',side_effect=[
                {'items':[]},{'items':[{'id':{'videoId':'abcdefghijk'}}]},{'items':[video('Peanut','Rust Disease')]}]) as api:
            output=yt.recommendations('groundnut','early rust','en')
        self.assertEqual(output['disease'],'Early Rust')
        self.assertEqual(output['matchedDisease'],'Rust')
        self.assertEqual(output['matchScope'],'broader_condition')
        self.assertEqual(len(output['videos']),1)
        self.assertIn('peanut rust disease',api.call_args_list[1].args[1]['q'])
        self.assertIsNone(yt.broader_condition('early blight'))
        self.assertIsNone(yt.broader_condition('late leaf spot'))

    def test_empty_cache_is_short_and_retry_refreshes_only_empty_results(self):
        with patch.object(yt,'api',return_value={'items':[]}) as api, patch.object(yt.YouTubeCache,'set') as saved:
            output=yt.recommendations('apple','scab','en')
        self.assertEqual(saved.call_args.kwargs['timeout'],300)
        with patch.object(yt,'api',return_value={'items':[]}) as api:
            yt.recommendations('apple','scab','en')
            self.assertEqual(api.call_count,1)
            yt.recommendations('apple','scab','en')
            self.assertEqual(api.call_count,1)
            yt.recommendations('apple','scab','en',refresh=True)
            self.assertEqual(api.call_count,2)

    def test_diagnosis_recommendations_prioritize_treatment_for_same_condition(self):
        identification=video('Tomato','Early Blight',topic='identification',vid='bcdefghijkl')
        treatment=video('Tomato','Early Blight',topic='treatment')
        wrong=video('Apple','Scab',topic='treatment',vid='cdefghijklm')
        ranked=yt.rank([identification,treatment,wrong],'tomato','early blight','en',treatment_focus=True)
        self.assertEqual([v['videoId'] for v in ranked],['abcdefghijk','bcdefghijkl'])
        self.assertTrue(ranked[0]['treatmentRelevant'])
        self.assertFalse(ranked[1]['treatmentRelevant'])
        self.assertEqual(ranked[0]['category'],'Treatment & Disease Management')
        self.assertIn('early blight',yt.query('tomato','early blight','en'))
        self.assertIn('treatment',yt.query('tomato','early blight','en'))
        self.assertNotIn('treatment',yt.query('tomato','healthy','en'))

    def test_rare_label_can_show_explicit_general_crop_management_not_other_disease(self):
        broad=video('Banana','Disease',topic='management prevention')
        wrong_disease=video('Banana','Panama Disease',vid='bcdefghijkl')
        wrong_crop=video('Tomato','Disease',vid='cdefghijklm')
        with override_settings(YOUTUBE_MAX_SEARCHES=2), patch.object(yt,'api',side_effect=[
                {'items':[]}, {'items':[{'id':{'videoId':'abcdefghijk'}}]},
                {'items':[broad,wrong_disease,wrong_crop]}]) as api:
            result=yt.recommendations('banana','pestalotiopsis','en')
        self.assertEqual(result['disease'],'Pestalotiopsis')
        self.assertEqual(result['matchScope'],'crop_management')
        self.assertEqual(result['matchedDisease'],'General Disease Management')
        self.assertEqual([v['videoId'] for v in result['videos']],['abcdefghijk'])
        self.assertEqual(api.call_args_list[1].args[1]['q'],'banana general disease management prevention')

    def test_cached_recommendations_render_cards_in_result_without_javascript_or_network(self):
        from django.template.loader import render_to_string
        metadata=yt.rank([video('Banana','Disease',topic='management prevention')],'banana','', 'en',
                         search_context={'intent':('management','prevention')},treatment_focus=True)
        data={'crop':'Banana','disease':'Pestalotiopsis','videos':metadata,'matchScope':'crop_management',
              'recommendationFocus':'treatment'}
        yt.cache().set('videos:'+yt.recommendation_identity('banana','pestalotiopsis','en'),data,86400)
        with patch.object(yt,'api') as api:
            html=render_to_string('user/result_content.html',{'result_data':{'species':'Banana','disease_name':'Banana Pestalotiopsis'}})
        api.assert_not_called()
        self.assertIn('Banana Disease management prevention',html)
        self.assertIn('https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg',html)
        self.assertIn('https://www.youtube.com/watch?v=abcdefghijk',html)
        self.assertIn('not specific to Pestalotiopsis',html)
        self.assertNotIn('Watch treatment videos on YouTube',html)
        self.assertNotIn('Retry videos',html)

    def test_healthy_unknown_crop_gets_explicit_general_care_without_inventing_crop(self):
        self.assertEqual(yt.normalize('Crop','Healthy Leaf','en'),('general plant','healthy','en'))
        self.assertEqual(yt.normalize('Crop','Apple Rust Leaf','en'),('','apple rust','en'))
        self.assertNotIn('treatment',yt.query('general plant','healthy','en'))
        care=video('Plants','Healthy',topic='soil nutrition watering crop care prevention')
        diseased=video('Tomato','Early Blight',vid='bcdefghijkl')
        with patch.object(yt,'api',side_effect=[{'items':[{'id':{'videoId':'abcdefghijk'}}]}, {'items':[care,diseased]}]):
            result=yt.recommendations('general plant','healthy','en')
        self.assertEqual(result['matchScope'],'general_care')
        self.assertEqual(len(result['videos']),1)
        self.assertNotIn('Chemical Treatment',result['videos'][0]['categories'])

    def test_missing_unknown_invalid_inputs(self):
        for crop,disease,language in [('Apple','','en'),('Apple','unknown','en'),('Apple','x'*121,'en'),('Apple','scab','xx'),('Apple','scab | cats','en')]:
            with self.assertRaises(ValueError): yt.normalize(crop,disease,language)

    def test_recommendation_crop_aliases_and_missing_values(self):
        for alias in ('Bell Pepper', 'Pepper', 'Capsicum'):
            self.assertEqual(yt.normalize(alias, 'Bacterial Spot', 'en'),
                             ('bell pepper', 'bacterial spot', 'en'))
        self.assertEqual(yt.normalize('Tomato', 'Early Blight', 'en'),
                         ('tomato', 'early blight', 'en'))
        self.assertEqual(yt.normalize('Potato', 'Late Blight', 'en'),
                         ('potato', 'late blight', 'en'))
        for crop in ('', 'Crop', 'Unknown'):
            request = RequestFactory().get('/api/youtube/recommendations',
                                           {'crop': crop, 'disease': 'Bacterial Spot', 'language': 'en'})
            with patch.object(yt, 'recommendations', return_value={'crop':'','disease':'Bacterial Spot','videos':[]}) as service:
                response = yt.youtube_recommendations(request)
            self.assertEqual(response.status_code, 200)
            service.assert_called_once_with('', 'bacterial spot', 'en', scientific_name='')
        for crop, disease in [('Unknown', ''), ('Unknown', 'Unknown'), ('Mystery Plant', 'Bacterial Spot')]:
            request = RequestFactory().get('/api/youtube/recommendations',
                                           {'crop': crop, 'disease': disease, 'language': 'en'})
            response = yt.youtube_recommendations(request)
            self.assertEqual(response.status_code, 400)
            self.assertTrue(json.loads(response.content)['message'])

    def test_recommendations_endpoint_normalizes_valid_crop_disease_pairs(self):
        for crop, disease, canonical_crop, canonical_disease in [
                ('Pepper', 'Bacterial Spot', 'bell pepper', 'bacterial spot'),
                ('Tomato', 'Early Blight', 'tomato', 'early blight'),
                ('Potato', 'Late Blight', 'potato', 'late blight')]:
            request = RequestFactory().get('/api/youtube/recommendations', {
                'crop': crop, 'disease': disease, 'language': 'en'})
            with patch.object(yt, 'recommendations', return_value={
                    'crop': canonical_crop.title(), 'disease': canonical_disease.title(), 'videos': []}) as service:
                response = yt.youtube_recommendations(request)
            self.assertEqual(response.status_code, 200)
            service.assert_called_once_with(canonical_crop, canonical_disease, 'en', scientific_name='')

    def test_unknown_crop_uses_general_disease_search_and_returns_videos(self):
        request = RequestFactory().get('/api/youtube/recommendations', {
            'crop': 'Unknown', 'disease': 'Bacterial Spot', 'scientific_name': 'Xanthomonas spp.',
            'language': 'en'})
        bacterial_spot = video('Tomato', 'Bacterial Spot', topic='symptoms treatment management')
        with patch.object(yt, 'api', side_effect=[
                {'items': [{'id': {'videoId': 'abcdefghijk'}}]}, {'items': [bacterial_spot]}]) as upstream:
            response = yt.youtube_recommendations(request)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['crop'], '')
        self.assertEqual(payload['disease'], 'Bacterial Spot')
        self.assertEqual(payload['matchScope'], 'general_condition')
        self.assertEqual([item['videoId'] for item in payload['videos']], ['abcdefghijk'])
        self.assertEqual(upstream.call_args_list[0].args[1]['q'],
                         'bacterial spot disease symptoms treatment')

    def test_unknown_crop_alternate_search_can_use_scientific_name_hint(self):
        with override_settings(YOUTUBE_MAX_SEARCHES=2), patch.object(yt, 'api', side_effect=[
                {'items': []}, {'items': []}]) as upstream:
            result = yt.recommendations('', 'bacterial spot', 'en', scientific_name='xanthomonas spp')
        self.assertEqual(result['matchScope'], 'general_condition')
        self.assertEqual(upstream.call_args_list[0].args[1]['q'],
                         'bacterial spot disease symptoms treatment')
        self.assertIn('xanthomonas spp', upstream.call_args_list[1].args[1]['q'])

    def test_youtube_result_template_resolves_inputs_from_detection_data(self):
        from django.template.loader import render_to_string
        html = render_to_string('user/youtube_section.html', {'result_data': {
            'species': 'Crop', 'disease_name': 'Bacterial Spot',
            'bounding_boxes': [{'species': 'Pepper', 'disease': 'Bacterial Spot'}]}})
        self.assertIn('data-crop="Bell Pepper"', html)
        self.assertIn('data-disease="Bacterial Spot"', html)
        self.assertIn('<strong>Crop:</strong> Bell Pepper', html)
        self.assertIn('<strong>Diagnosed Condition:</strong> Bacterial Spot', html)
        self.assertNotIn('data-crop="Crop"', html)
        prefixed = render_to_string('user/youtube_section.html', {'result_data': {
            'species': 'Crop', 'disease_name': 'Bacterial Spot',
            'bounding_boxes': [{'species': 'Crop', 'disease': 'Pepper Bacterial Spot'}]}})
        self.assertIn('data-crop=""', prefixed)
        self.assertIn('data-youtube-crop-select', prefixed)
        missing = render_to_string('user/youtube_section.html', {'result_data': {
            'species': 'Crop', 'disease_name': 'Bacterial Spot'}})
        self.assertIn('data-crop=""', missing)
        self.assertIn('data-youtube-crop-select', missing)
        self.assertIn('data-scientific-name=""', missing)

    def test_alias_and_language_queries(self):
        self.assertEqual(yt.normalize('Pepper Bell','Pepper Bell Bacterial Spot','en'), ('bell pepper','bacterial spot','en'))
        for language,term in [('en','bell pepper'),('hi','शिमला मिर्च'),('gu','કેપ્સિકમ')]:
            self.assertIn(term,yt.query('bell pepper','bacterial spot',language))
        self.assertNotIn('healthy', yt.query('tomato','healthy','en'))

    def test_healthy_only_care_and_nutrition(self):
        good = video('Tomato','Healthy',topic='crop care soil nutrition prevention')
        bad = video('Tomato','Late Blight',vid='bcdefghijkl')
        output = yt.rank([good,bad], 'tomato','healthy','en')
        self.assertEqual(len(output),1)
        self.assertNotIn('Chemical Treatment',output[0]['categories'])

    def test_unavailable_duplicate_wrong_disease_and_unsafe_thumbnail(self):
        good = video(); private = copy.deepcopy(good); private['status']['privacyStatus']='private'
        badthumb = copy.deepcopy(good); badthumb['snippet']['thumbnails']['high']['url']='https://evil.test/a'
        noembed = copy.deepcopy(good); noembed['status']['embeddable']=False
        wrong = video('Bell Pepper','Early Blight',vid='bcdefghijkl')
        self.assertEqual(len(yt.rank([private,noembed,badthumb,wrong,good,good],'bell pepper','bacterial spot','en')),1)

    def test_cache_dedup_and_search_parameters(self):
        with patch.object(yt,'api',side_effect=[{'items':[{'id':{'videoId':'abcdefghijk'}},{'id':{'videoId':'abcdefghijk'}}]}, {'items':[video()]}]) as api:
            first = yt.recommendations('bell pepper','bacterial spot','en')
            self.assertEqual(first,yt.recommendations('bell pepper','bacterial spot','en'))
            self.assertEqual(api.call_count,2)
            self.assertEqual(api.call_args_list[0].args[1]['safeSearch'],'strict')
            self.assertEqual(api.call_args_list[1].args[1]['id'],'abcdefghijk')
            self.assertFalse(first['diagnosisConfirmed'])

    def test_empty_results_and_english_fallback(self):
        with override_settings(YOUTUBE_MAX_SEARCHES=2), patch.object(yt,'api',side_effect=[{'items':[]}, {'items':[{'id':{'videoId':'abcdefghijk'}}]}, {'items':[video()]}]):
            output=yt.recommendations('bell pepper','bacterial spot','hi')
            self.assertEqual(output['fallbackLanguage'],'en')
        with patch.object(yt,'api',return_value={'items':[]}):
            self.assertEqual(yt.recommendations('apple','scab','en')['videos'],[])

    def test_atomic_cache_claims_and_counters(self):
        def claim(_): return yt.cache().add('claim',True,60)
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(claim,range(12))),1)
        yt.cache().add('counter',0,60)
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(max(pool.map(lambda _:yt.cache().incr('counter'),range(12))),12)

    def test_pending_does_not_search(self):
        identity=yt.recommendation_identity('apple','scab','en')
        yt.cache().add('lock:'+identity,True,90)
        with patch.object(yt,'api') as api, self.assertRaises(yt.YouTubeError) as caught:
            yt.recommendations('apple','scab','en')
        self.assertEqual(caught.exception.status,202); api.assert_not_called()

    def test_error_codes_timeout_and_no_key_leak(self):
        for reason,expected in [('quotaExceeded','quota_exceeded'),('keyInvalid','invalid_credentials'),('accessNotConfigured','api_disabled')]:
            error=HTTPError('https://example.test',403,'error',{},io.BytesIO(json.dumps({'error':{'errors':[{'reason':reason}]}}).encode()))
            with patch.object(yt,'urlopen',side_effect=error), self.assertRaises(yt.YouTubeError) as caught:
                yt.api('search',{})
            self.assertEqual(caught.exception.code,expected)
            self.assertNotIn('fixture-secret',str(caught.exception))
        with patch.object(yt,'urlopen',side_effect=URLError('timeout')) as api, self.assertRaises(yt.YouTubeError) as caught:
            yt.api('search',{})
        self.assertEqual(caught.exception.code,'network_timeout'); self.assertEqual(api.call_count,1)
        with override_settings(YOUTUBE_API_KEY=''), self.assertRaises(yt.YouTubeError): yt.api('search',{})

    def test_endpoint_errors_rate_limit_and_failure_cache(self):
        request=RequestFactory().get('/api/youtube/recommendations',{'crop':'Apple','disease':'Scab'})
        with patch.object(yt,'api',side_effect=yt.YouTubeError('quota_exceeded')) as api:
            self.assertEqual(yt.youtube_recommendations(request).status_code,503)
            self.assertEqual(yt.youtube_recommendations(request).status_code,503)
            self.assertEqual(api.call_count,1)
        with override_settings(YOUTUBE_RATE_LIMIT=1):
            self.assertEqual(yt.youtube_recommendations(request).status_code,429)
        self.assertEqual(yt.youtube_recommendations(RequestFactory().post('/')).status_code,405)

    def test_section_position_and_uncertainty(self):
        from django.template.loader import render_to_string
        html=render_to_string('user/result_content.html',{'result_data':{'species':'Bell Pepper','disease_name':'Bacterial Spot','confidence_score':43.4}})
        self.assertLess(html.index('Long-Term Prevention Checklist'),html.index('Recommended YouTube Videos'))
        self.assertIn('<strong>Diagnosed Condition:</strong> Bacterial Spot',html)
        self.assertIn('data-youtube-section',html)
        self.assertIn('data-inline-recommendations="true"',html)
        self.assertIn('data-crop="Bell Pepper" data-disease="Bacterial Spot"',html)
        self.assertIn('data-youtube-results',html)
        self.assertNotIn('Watch treatment videos on YouTube',html)
        self.assertNotIn('Retry videos',html)
        self.assertNotIn('No matching videos',html)
        self.assertNotIn('Search this condition on YouTube',html)
        self.assertIn('diagnosis is not confirmed',html)
        self.assertIn('43.4%',html)


if __name__=='__main__': unittest.main()
