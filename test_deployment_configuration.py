"""Subprocess tests avoid changing the running application's settings or DB."""
import json
import os
import subprocess
import sys

from django.test import SimpleTestCase


class DeploymentConfigurationTests(SimpleTestCase):
    def settings_snapshot(self, **overrides):
        env = os.environ.copy()
        env.update(DJANGO_DEBUG='0', DJANGO_SECRET_KEY='deployment-test-only-' + 'x' * 64,
                   DJANGO_ALLOWED_HOSTS='example.com', DATABASE_URL='',
                   DB_ENGINE='sqlite3', RENDER_EXTERNAL_HOSTNAME='',
                   SERVE_STATIC_FILES='0', TRUST_HTTPS_PROXY='0',
                   DJANGO_CSRF_TRUSTED_ORIGINS='')
        env.update(overrides)
        result = subprocess.run([sys.executable, '-c',
            'import json; from vedanta import settings as s; '
            'print(json.dumps(dict(db=s.DATABASES["default"], '
            'middleware=s.MIDDLEWARE, hosts=s.ALLOWED_HOSTS, '
            'origins=s.CSRF_TRUSTED_ORIGINS, '
            'proxy=getattr(s, "SECURE_PROXY_SSL_HEADER", None)), default=str))'],
            env=env, capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_local_settings_remain_opt_in(self):
        result = self.settings_snapshot(DJANGO_DEBUG='1')
        self.assertEqual(result['db']['ENGINE'], 'django.db.backends.sqlite3')
        self.assertNotIn('whitenoise.middleware.WhiteNoiseMiddleware', result['middleware'])
        self.assertIsNone(result['proxy'])

    def test_neon_url_and_render_proxy_configuration(self):
        result = self.settings_snapshot(
            DATABASE_URL='postgresql://demo:p%40ss@db.example/neondb?sslmode=require',
            RENDER_EXTERNAL_HOSTNAME='vedanta.onrender.com',
            SERVE_STATIC_FILES='1', TRUST_HTTPS_PROXY='1')
        self.assertEqual(result['db']['PASSWORD'], 'p@ss')
        self.assertEqual(result['db']['OPTIONS']['sslmode'], 'require')
        self.assertTrue(result['db']['DISABLE_SERVER_SIDE_CURSORS'])
        self.assertEqual(result['middleware'][1], 'whitenoise.middleware.WhiteNoiseMiddleware')
        self.assertIn('vedanta.onrender.com', result['hosts'])
        self.assertIn('https://vedanta.onrender.com', result['origins'])
        self.assertEqual(result['proxy'], ['HTTP_X_FORWARDED_PROTO', 'https'])
