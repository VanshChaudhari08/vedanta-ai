import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()
import unittest
from html.parser import HTMLParser
from pathlib import Path
from django.test import SimpleTestCase, RequestFactory
from django.contrib.auth import get_user_model
from django.template.loader import render_to_string, get_template

class MobileAccountParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.inside = False
        self.links = []
        self.classes = ''
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'div':
            if 'mobile-account-actions' in attrs.get('class', '').split():
                self.inside = True
                self.classes = attrs['class']
                self.depth = 1
            elif self.inside:
                self.depth += 1
        if self.inside and tag == 'a':
            self.links.append(attrs.get('href'))
    def handle_endtag(self, tag):
        if self.inside and tag == 'div':
            self.depth -= 1
            if not self.depth: self.inside = False


class NavigationGroups(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.groups = {}
        self.link = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag not in ('img', 'hr', 'input', 'br', 'meta', 'link'):
            self.stack.append((tag, attrs))
        if tag == 'a':
            groups = []
            for _, ancestor in self.stack:
                for key in ('data-primary-links', 'data-account-links', 'data-auth-links'):
                    if key in ancestor:
                        groups.append((key, ancestor[key]))
            self.link = (attrs.get('href'), [], groups)

    def handle_data(self, data):
        if self.link:
            self.link[1].append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self.link:
            href, text, groups = self.link
            for group in groups:
                self.groups.setdefault(group, []).append((href, ' '.join(''.join(text).split())))
            self.link = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

class ResponsiveTemplatesTests(SimpleTestCase):
    def test_public_navigation_wording_and_features_match_across_devices(self):
        for authenticated, admin in ((False, False), (True, False), (True, True)):
            with self.subTest(authenticated=authenticated, admin=admin):
                html = render_to_string('components/public_navbar.html', {
                    'user_authenticated': authenticated, 'is_admin': admin,
                }, request=self.request)
                parser = NavigationGroups()
                parser.feed(html)
                self.assertEqual(parser.groups[('data-primary-links', 'desktop')],
                                 parser.groups[('data-primary-links', 'mobile')])
                key = 'data-account-links' if authenticated else 'data-auth-links'
                self.assertEqual(parser.groups[(key, 'desktop')], parser.groups[(key, 'mobile')])
                if authenticated:
                    self.assertIn('Feedback', [label for _, label in parser.groups[(key, 'mobile')]])

    def setUp(self):
        self.request = RequestFactory().get('/user/dashboard/')
        self.request.user = get_user_model()(username='mobile-user')

    def test_sign_in_and_sign_up_are_in_visible_mobile_header(self):
        html = render_to_string('components/public_navbar.html', {'user_authenticated':False}, request=self.request)
        parsed = MobileAccountParser()
        parsed.feed(html)
        self.assertEqual(parsed.links, ['/login/', '/register/'])
        self.assertIn('d-flex', parsed.classes)
        self.assertNotIn('d-none', parsed.classes)
        self.assertIn('Sign in', html)
        self.assertIn('Sign up', html)

    def test_signed_in_mobile_header_links_to_correct_dashboard(self):
        for admin, expected in ((False, '/user/dashboard/'), (True, '/admin/dashboard/')):
            html = render_to_string('components/public_navbar.html', {'user_authenticated':True, 'is_admin':admin}, request=self.request)
            parsed = MobileAccountParser()
            parsed.feed(html)
            self.assertEqual(parsed.links, [expected])

    def test_responsive_styles_are_loaded_after_base_styles_in_every_layout(self):
        for name in ('public', 'user', 'admin'):
            html = render_to_string(f'base/{name}_base.html', request=self.request)
            self.assertIn('width=device-width,initial-scale=1', html)
            self.assertGreater(html.index('css/responsive.css'), html.index('css/vedanta.css'))

    def test_profile_menu_and_sidebar_have_mobile_controls(self):
        html = render_to_string('components/app_header.html', {'portal':'Plant Health'}, request=self.request)
        self.assertIn('aria-controls="mobileSidebar"', html)
        self.assertIn('aria-controls="appProfileCard"', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn('bi-house d-lg-none', html)

    def test_all_active_templates_compile(self):
        root = Path(__file__).parent / 'templates'
        checked = 0
        for folder in ('base', 'components', 'authentication', 'public', 'user', 'admin_panel'):
            for path in (root / folder).glob('*.html'):
                with self.subTest(template=str(path)):
                    get_template(path.relative_to(root).as_posix())
                    checked += 1
        self.assertGreater(checked, 50)

if __name__ == '__main__': unittest.main()
