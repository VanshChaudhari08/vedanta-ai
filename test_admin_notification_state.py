import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminNotificationsRemovedTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user('admin', is_staff=True)
        self.client.force_login(self.admin)

    def test_notification_routes_are_removed(self):
        for path in ('/admin/notifications/', '/admin/notifications/users/1/open/', '/admin/notifications/feedback/1/open/'):
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(self.client.post(path).status_code, 404)

    def test_admin_and_public_navigation_have_no_notification_links(self):
        for path in ('/admin/dashboard/', '/admin/users/', '/admin/feedback/', '/admin/settings/', '/'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, '/admin/notifications/')
            self.assertNotContains(response, 'data-admin-unread-alert')
        self.assertNotContains(self.client.get('/admin/settings/'), 'name="feedback_alerts"')
        self.assertNotContains(self.client.get('/admin/settings/'), 'name="new_user_alerts"')
