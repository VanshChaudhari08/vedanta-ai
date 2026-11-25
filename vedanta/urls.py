from django.urls import path
from django.views.generic import RedirectView
from .views import (
    user_videos_view, admin_dashboard, admin_login, admin_page, admin_profile, 
    admin_user_delete, admin_user_toggle, admin_users, logout_view, page, 
    user_delete_account, user_delete_information, user_login, user_page, 
    user_profile, user_register, user_detect_view, user_result_view, user_result_guidance, user_history_view,
    user_history_delete, user_history_clear_all, user_dashboard_view, user_reports_view, user_feedback_view,
    admin_history_view, admin_reports_view, admin_feedback_view, admin_models_view
)

from .account_settings import user_settings
from .private_uploads import scan_image
from .homepage import home

PUBLIC_PAGES = {"": "home", "features/": "features", "how-it-works/": "how_it_works", "faq/": "faq", "contact/": "contact"}
AUTH_PAGES = {}
STATIC_USER_PAGES = []
STATIC_ADMIN_PAGES = []

urlpatterns = [path(route, home if name == 'home' else page(f"public/{name}.html"), name=f"public_{name}") for route, name in PUBLIC_PAGES.items()]
urlpatterns += [path('scan-images/<str:kind>/<str:filename>', scan_image, name='scan_image')]
urlpatterns += [path(route, page(f"authentication/{name}.html"), name=name) for route, name in AUTH_PAGES.items()]
urlpatterns += [path("login/", user_login, name="login"), path("register/", user_register, name="register"), path("admin-login/", admin_login, name="admin_login")]

# Dynamic User Module Routes
urlpatterns += [
    path("user/settings/", user_settings, name="user_settings"),
    path("user/videos/", user_videos_view, name="user_videos"),
    path("user/dashboard/", user_dashboard_view, name="user_dashboard"),
    path("user/detect/", user_detect_view, name="user_detect"),
    path("user/result/", user_result_view, name="user_result"),
    path("user/result/<int:session_id>/guidance/", user_result_guidance, name="user_result_guidance"),
    path("user/history/", user_history_view, name="user_history"),
    path("user/history/<int:session_id>/delete/", user_history_delete, name="user_history_delete"),
    path("user/history/clear-all/", user_history_clear_all, name="user_history_clear_all"),
    path("user/reports/", user_reports_view, name="user_reports"),
    path("user/feedback/", user_feedback_view, name="user_feedback"),
]

urlpatterns += [path(f"user/{name}/", user_page(f"user/{name}.html"), name=f"user_{name}") for name in STATIC_USER_PAGES]
urlpatterns += [
    path("user/profile/", user_profile, name="user_profile"),
    path("user/delete-information/", user_delete_information, name="user_delete_information"),
    path("user/delete-account/", user_delete_account, name="user_delete_account"),
]

# Dynamic Admin Module Routes
urlpatterns += [
    path("admin", RedirectView.as_view(pattern_name="admin_login", permanent=False, query_string=True), name="admin_entry"),
    path("admin/", RedirectView.as_view(pattern_name="admin_login", permanent=False, query_string=True)),
]
urlpatterns += [
    path("admin/dashboard/", admin_dashboard, name="admin_dashboard"),
    path("admin/users/", admin_users, name="admin_users"),
    path("admin/users/<int:user_id>/toggle/", admin_user_toggle, name="admin_user_toggle"),
    path("admin/users/<int:user_id>/delete/", admin_user_delete, name="admin_user_delete"),
    path("admin/history/", admin_history_view, name="admin_history"),

    path("admin/feedback/", admin_feedback_view, name="admin_feedback"),
    path("admin/models/", admin_models_view, name="admin_models"),
    path("admin/profile/", admin_profile, name="admin_profile")
]

urlpatterns += [path(f"admin/{name}/", admin_page(f"admin_panel/{name}.html"), name=f"admin_{name}") for name in STATIC_ADMIN_PAGES]
urlpatterns += [path("favicon.ico", RedirectView.as_view(url="/static/icons/plant_logo.svg?v=6", permanent=False)), path("logout/", logout_view, name="logout"), path("admin/logout/", logout_view, name="admin_logout")]

from .youtube import youtube_recommendations
urlpatterns += [path('api/youtube/recommendations', youtube_recommendations, name='youtube_recommendations')]

urlpatterns += [path('api/youtube/search', youtube_recommendations, name='youtube_search')]

from .localization import set_website_language
urlpatterns += [path('i18n/set-language/', set_website_language, name='set_language')]

from .reports import report_detail, report_download, report_scan_download
urlpatterns += [
    path('user/reports/<int:report_id>/', report_detail, name='user_report_detail'),
    path('user/reports/<int:report_id>/download/', report_download, name='user_report_download'),
    path('user/reports/scan/<int:session_id>/download/', report_scan_download, name='user_report_scan_download'),
]

from .password_recovery import RecoveryView,RecoveryConfirmView,RecoveryCompleteView
from django.contrib.auth.views import PasswordResetDoneView
urlpatterns += [

    path('forgot-password/sent/',PasswordResetDoneView.as_view(template_name='authentication/password_reset_done.html'),name='password_reset_done'),

    path('reset-password/<uidb64>/<token>/',RecoveryConfirmView.as_view(),name='password_reset_confirm'),
    path('reset-password/complete/',RecoveryCompleteView.as_view(),name='password_reset_complete'),
]

from . import otp_recovery
urlpatterns += [
    path('forgot-password',otp_recovery.forgot_page,name='forgot_password'),
    path('forgot-password/',otp_recovery.forgot_page),
    path('verify-otp',otp_recovery.verify_page,name='verify_otp'),
    path('verify-otp/',otp_recovery.verify_page),
    path('reset-password',otp_recovery.reset_page,name='reset_password'),
    path('reset-password/',otp_recovery.reset_page),
    path('api/auth/forgot-password',otp_recovery.forgot_api,name='api_forgot_password'),
    path('api/auth/verify-otp',otp_recovery.verify_api,name='api_verify_otp'),
    path('api/auth/resend-otp',otp_recovery.resend_api,name='api_resend_otp'),
    path('api/auth/reset-password',otp_recovery.reset_api,name='api_reset_password'),
]

from . import admin_workspace
urlpatterns += [
    path('admin/settings/',admin_workspace.settings_view,name='admin_settings'),
    path('admin/history/<int:session_id>/',admin_workspace.scan_detail,name='admin_scan_detail'),
    path('admin/history/<int:session_id>/delete/',admin_workspace.guest_scan_delete,name='admin_guest_scan_delete'),
    path('admin/history/<int:session_id>/remove/',admin_workspace.scan_delete,name='admin_scan_delete'),
    path('admin/history/clear/',admin_workspace.history_clear,name='admin_history_clear'),
    path('admin/reports/',admin_workspace.report_list,name='admin_reports'),
    path('admin/reports/<int:report_id>/',admin_workspace.report_detail,name='admin_report_detail'),
    path('admin/reports/<int:report_id>/download/',admin_workspace.report_download,name='admin_report_download'),
    path('admin/reports/<int:report_id>/delete/',admin_workspace.report_delete,name='admin_report_delete'),
]

from . import admin_tools
urlpatterns += [
    path('admin/audit-logs/',admin_tools.audit_logs,name='admin_audit_logs'),
]
