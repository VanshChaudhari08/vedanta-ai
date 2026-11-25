"""Authenticated account settings; passwords use Django's validators and hashing."""
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .views import user_required
from .templatetags.ui_language import translate_ui
from .models import UserPreferences

@user_required
@never_cache
@require_http_methods(['GET','POST'])
def user_settings(request):
    preferences, _ = UserPreferences.objects.get_or_create(user=request.user)
    form=None
    if request.method=='POST':
        if request.POST.get('action') == 'privacy':
            preferences.retain_images = request.POST.get('retain_images') == 'on'
            preferences.save(update_fields=['retain_images'])
            messages.success(request, translate_ui('Scan saving preference saved.'))
            return redirect(reverse('user_settings'))
        if not request.user.is_authenticated:
            return render(request,'user/settings.html',{'password_auth_error':True},status=403)
        form=PasswordChangeForm(request.user,request.POST)
        if form.is_valid():
            user=form.save()
            update_session_auth_hash(request,user)
            messages.success(request,translate_ui('Your password has been updated successfully.'))
            return redirect(reverse('user_settings')+'#change-password')
    return render(request,'user/settings.html',{'password_form':form, 'retain_images': preferences.retain_images},status=400 if form is not None else 200)
