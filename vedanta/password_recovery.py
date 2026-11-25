"""Email-based account recovery using Django's single-use, expiring tokens."""
import hashlib
import logging
from django.conf import settings
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.views import PasswordResetView,PasswordResetConfirmView,PasswordResetCompleteView
from django.core.cache.backends.filebased import FileBasedCache
from django.core.mail import EmailMultiAlternatives
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache

logger=logging.getLogger(__name__)

class RecoveryForm(PasswordResetForm):
    def send_mail(self,subject_template_name,email_template_name,context,from_email,to_email,html_email_template_name=None):
        subject=''.join(render_to_string(subject_template_name,context).splitlines())
        body=render_to_string(email_template_name,context)
        email=EmailMultiAlternatives(subject,body,from_email,[to_email])
        try:email.send()
        except Exception as error:
            # Same response for unknown addresses and delivery errors; no secrets in logs.
            logger.error('Password-reset email delivery failed: %s',type(error).__name__)

@method_decorator(never_cache,name='dispatch')
class RecoveryView(PasswordResetView):
    form_class=RecoveryForm
    template_name='authentication/forgot_password.html'
    email_template_name='authentication/password_reset_email.txt'
    subject_template_name='authentication/password_reset_subject.txt'
    success_url=reverse_lazy('password_reset_done')
    def form_valid(self,form):
        cache=FileBasedCache(str(settings.BASE_DIR/'.cache'/'password-reset'),{})
        for scope,value,limit in [('ip',self.request.META.get('REMOTE_ADDR','unknown'),10),('email',form.cleaned_data['email'].strip().casefold(),3)]:
            digest=hashlib.sha256((scope+':'+value).encode()).hexdigest()
            if not any(cache.add(digest+':'+str(slot),True,900) for slot in range(limit)):
                return render(self.request,'authentication/password_reset_done.html')
        return super().form_valid(form)

@method_decorator(never_cache,name='dispatch')
class RecoveryConfirmView(PasswordResetConfirmView):
    template_name='authentication/reset_password.html'
    success_url=reverse_lazy('password_reset_complete')

@method_decorator(never_cache,name='dispatch')
class RecoveryCompleteView(PasswordResetCompleteView):
    template_name='authentication/password_reset_complete.html'
