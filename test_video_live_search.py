import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
os.environ.setdefault('DJANGO_SETTINGS_MODULE','vedanta.settings')
import django
django.setup()
from django.test import SimpleTestCase, RequestFactory, override_settings
from vedanta import youtube as yt
from vedanta import video_search as live
from test_youtube import video


class LiveVideoSearchTests(SimpleTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.override=override_settings(BASE_DIR=Path(self.tmp.name),YOUTUBE_API_KEY='test-key',YOUTUBE_SEARCH_MIN_LENGTH=3)
        self.override.enable();self.addCleanup(self.override.disable);self.addCleanup(self.tmp.cleanup)

    def test_progressive_queries_do_not_assume_specific_disease_or_healthy(self):
        for q in ('t','to','tom','tomato ea','tomato org'):
            self.assertTrue(live.parse(q)['incomplete'],q)
        broad=live.parse('tomato');self.assertFalse(broad['incomplete']);self.assertEqual(broad['disease'],'')
        self.assertEqual(live.parse('tomato blight')['disease'],'blight')
        self.assertEqual(live.parse('tomato blight leaf disease'),live.parse('tomato blight'))
        for q,crop,disease in [('tomato early blight','tomato','early blight'),
                ('pepper bacterial spot','bell pepper','bacterial spot'),
                ('banana panama disease','banana','panama disease'), ('corn rust leaf','corn','rust'), ('corn common rust','corn','common rust')]:
            parsed=live.parse(q);self.assertEqual((parsed['crop'],parsed['disease']),(crop,disease))

    def test_disease_and_treatment_keywords_need_no_guessed_crop(self):
        self.assertEqual(live.parse('early blight treatment')['crop'],'')
        self.assertEqual(live.parse('organic disease management')['intent'],('organic','management'))
        with self.assertRaises(ValueError):live.parse('tomato | cats')
        with self.assertRaises(ValueError):live.parse('tomato apple rust')
        with self.assertRaises(ValueError):live.parse('tomato early blight and late blight')
        with self.assertRaises(ValueError):live.parse('x'*161)
        with self.assertRaises(ValueError):live.parse('tomato','xx')

    def test_local_incomplete_queries_do_not_call_youtube(self):
        with patch.object(yt,'api') as api:
            for q in ('','t','to','tom','tomato ea'):
                self.assertTrue(live.search(q)['incomplete'])
        api.assert_not_called()

    def test_crop_only_bligh_and_exact_disease_filters(self):
        early=video('Tomato','Early Blight')
        late=video('Tomato','Late Blight',vid='bcdefghijkl')
        unrelated=video('Apple','Scab',vid='cdefghijklm')
        for query,count in [('tomato',2),('tomato blight',2),('tomato blight leaf disease',2),('tomato early blight',1)]:
            context=live.parse(query)
            ranked=yt.rank([early,late,unrelated],context['crop'],context['disease'],'en',search_context=context)
            self.assertEqual(len(ranked),count,query)
        context=live.parse('pepper bacterial spot')
        ranked=yt.rank([video('Peppers','Bacterial Spot'),video('Tomato','Bacterial Spot',vid='bcdefghijkl')],
                       context['crop'],context['disease'],'en',search_context=context)
        self.assertEqual(len(ranked),1)
        context=live.parse('banana panama disease')
        self.assertEqual(len(yt.rank([video('Banana','Fusarium Wilt')],'banana','panama disease','en',search_context=context)),1)

    def test_query_cache_alias_normalization_and_dedup(self):
        with patch.object(yt,'api',side_effect=[{'items':[{'id':{'videoId':'abcdefghijk'}},{'id':{'videoId':'abcdefghijk'}}]}, {'items':[video('Tomato','Early Blight')]}]) as api:
            first=live.search('Tomato blight')
            self.assertEqual(first,live.search(' tomato blight leaf disease '))
            self.assertEqual(api.call_count,2)
            self.assertEqual(len(first['videos']),1)
            params=api.call_args_list[0].args[1]
            self.assertEqual(params['order'],'relevance');self.assertEqual(params['type'],'video')
            self.assertEqual(params['safeSearch'],'strict');self.assertEqual(params['q'],'tomato blight identification management')

    def test_live_service_concurrency_and_error_caching(self):
        context=live.parse('tomato blight')
        import hashlib
        identity=hashlib.sha256(('live:v3:'+json.dumps(context,sort_keys=True)).encode()).hexdigest()
        yt.cache().add('lock:'+identity,True,90)
        with patch.object(yt,'api') as api,self.assertRaises(yt.YouTubeError) as caught:
            live.search('tomato blight')
        self.assertEqual(caught.exception.status,202);api.assert_not_called()
        yt.cache().delete('lock:'+identity)
        for code in ('quota_exceeded','network_timeout'):
            yt.cache().delete('videos:'+identity)
            with patch.object(yt,'api',side_effect=yt.YouTubeError(code)) as api:
                for _ in range(2):
                    with self.assertRaises(yt.YouTubeError) as caught:live.search('tomato blight')
                    self.assertEqual(caught.exception.code,code)
                self.assertEqual(api.call_count,1)

    def test_search_endpoint_validation_throttle_and_empty_results(self):
        request=RequestFactory().get('/api/youtube/search',{'q':'tomato'})
        request.resolver_match=SimpleNamespace(url_name='youtube_search')
        with patch.object(yt,'api',return_value={'items':[]}):
            response=yt.youtube_recommendations(request)
        self.assertEqual(response.status_code,200);self.assertEqual(json.loads(response.content)['videos'],[])
        with override_settings(YOUTUBE_RATE_LIMIT=1):
            self.assertEqual(yt.youtube_recommendations(request).status_code,429)

    def test_vocabulary_contains_model_classes_and_no_video_ids(self):
        vocab=live.vocabulary()
        tomato=next(c for c in vocab['crops'] if c['name']=='Tomato')
        self.assertIn('early blight',tomato['diseases']);self.assertIn('late blight',tomato['diseases'])
        self.assertIn('septoria leaf spot',tomato['diseases'])
        self.assertNotIn('videoId',json.dumps(vocab))
        for language,query in [('hi','\u091f\u092e\u093e\u091f\u0930 \u0905\u0917\u0947\u0924\u0940 \u091d\u0941\u0932\u0938\u093e'),
                               ('gu','\u0a95\u0ac7\u0aaa\u0acd\u0ab8\u0abf\u0a95\u0aae \u0aac\u0ac7\u0a95\u0acd\u0a9f\u0ac7\u0ab0\u0abf\u0aaf\u0ab2 \u0ab8\u0acd\u0aaa\u0acb\u0a9f')]:
            context=live.parse(query,language)
            self.assertFalse(context['incomplete']);self.assertTrue(context['crop']);self.assertTrue(context['disease'])
