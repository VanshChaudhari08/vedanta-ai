"""Session-bound OTP recovery. Only hashes and encrypted delivery jobs reach storage."""
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
from datetime import timedelta
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model,logout
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render,redirect
from django.template.loader import render_to_string
from django.utils.translation import get_language
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET,require_POST
from .recovery_models import PasswordRecoveryFlow as Flow,RecoveryDelivery,RecoveryRateLimit
from .templatetags.ui_language import translate_ui as ui

OTP_SECONDS=300
RESET_SECONDS=600
MAX_ATTEMPTS=5
COOLDOWN=60
SESSION_KEY='password_recovery'
CONFIRMATION='If an active account uses that email address, a verification code will be sent. Check your spam folder too.'


def digest(scope,value):
    return hmac.new(settings.RECOVERY_SECRET.encode(),(scope+':'+value).encode(),hashlib.sha256).hexdigest()


def cipher():
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256((settings.RECOVERY_SECRET+':otp-email').encode()).digest()))


def response(data,status=200):
    result=JsonResponse(data,status=status)
    result['Cache-Control']='no-store, private'
    result['Referrer-Policy']='no-referrer'
    if status==429:result['Retry-After']=str(data.get('retry_after',900))
    return result


def error(message,status=400,next_url=None):
    return response(dict(error=ui(message),**({'next_url':next_url} if next_url else {})),status)


def values(request):
    if request.content_type=='application/json':
        try:
            body=json.loads(request.body)
            return body if isinstance(body,dict) else {}
        except (ValueError,UnicodeError):return {}
    return request.POST


def allowed(scope,value,limit,seconds=900):
    now=timezone.now()
    with transaction.atomic():
        row,_=RecoveryRateLimit.objects.select_for_update().get_or_create(key=digest(scope,str(value)),defaults={'expires_at':now+timedelta(seconds=seconds)})
        if row.expires_at<=now:row.count=0;row.expires_at=now+timedelta(seconds=seconds)
        if row.count>=limit:return False
        row.count+=1;row.save(update_fields=['count','expires_at'])
    return True


def flow_for(request,lock=False):
    saved=request.session.get(SESSION_KEY,{})
    if not isinstance(saved,dict) or not saved.get('id') or not saved.get('binding'):return None
    try:
        query=Flow.objects.select_for_update() if lock else Flow.objects
        flow=query.filter(pk=saved['id']).first()
    except (ValueError,forms.ValidationError):return None
    if flow and constant_time_compare(flow.binding_hash,digest('binding',saved['binding'])):return flow
    return None


def account(flow,lock=False):
    query=get_user_model().objects
    if lock:query=query.select_for_update()
    user=query.filter(pk=flow.user_id or 0,is_active=True).first()
    if user and user.has_usable_password() and constant_time_compare(flow.account_hash,digest('account',user.password)):return user
    return None


def reset_allowed(request,flow):
    raw=request.session.get(SESSION_KEY,{}).get('authorization','')
    return bool(flow and flow.verified_at and not flow.consumed_at and flow.reset_expires_at and flow.reset_expires_at>timezone.now() and raw and constant_time_compare(flow.reset_hash,digest('reset',raw)))


def enqueue(flow,code,user):
    # Encrypt the OTP-containing message; plaintext OTPs never enter the database.
    payload={'recipient':user.email if user else None,'subject':ui('Your Vedanta.ai verification code'),
        'body':ui('Your Vedanta.ai verification code')+': '+code+'\n\n'+ui('This code expires in 5 minutes. Do not share it.')+'\n'+ui('If you did not request a password reset, ignore this email. Your password will remain unchanged.')}
    payload['html']=render_to_string('authentication/otp_email.html',{'code':code,'language':get_language() or 'en'})
    RecoveryDelivery.objects.create(flow=flow,version=flow.otp_version,encrypted_payload=cipher().encrypt(json.dumps(payload).encode()).decode(),available_at=timezone.now())
    from .recovery_delivery import wake_worker
    transaction.on_commit(wake_worker)


@never_cache
@require_GET
def forgot_page(request):
    return render(request,'authentication/forgot_password.html',{'otp_recovery':True})


@never_cache
@require_GET
def verify_page(request):
    flow=flow_for(request)
    if not flow or flow.consumed_at:return redirect('/forgot-password')
    if reset_allowed(request,flow):return redirect('/reset-password')
    return render(request,'authentication/verify_otp.html',{'expires_at':flow.expires_at.isoformat(),'resend_at':(flow.last_sent_at+timedelta(seconds=COOLDOWN)).isoformat(),'confirmation':ui(CONFIRMATION)})


@never_cache
@require_GET
def reset_page(request):
    flow=flow_for(request)
    if not reset_allowed(request,flow) or not account(flow):return redirect('/forgot-password')
    return render(request,'authentication/reset_password.html',{'validlink':True,'otp_recovery':True})


@never_cache
@require_POST
@sensitive_post_parameters('email')
def forgot_api(request):
    data=values(request)
    try:email=forms.EmailField(max_length=254).clean(data.get('email','')).strip().casefold()
    except forms.ValidationError:return error('Please enter a valid email address.')
    if not allowed('forgot-ip',request.META.get('REMOTE_ADDR',''),10) or not allowed('forgot-email',email,3):
        return error('Too many requests. Please try again later.',429)
    # Identical recovery state, encrypted queue write, response and redirect for unknown accounts.
    matches=[u for u in get_user_model().objects.filter(email__iexact=email,is_active=True)[:2] if u.has_usable_password()]
    user=matches[0] if len(matches)==1 else None
    binding=secrets.token_urlsafe(32);code=f'{secrets.randbelow(1000000):06d}';now=timezone.now()
    request.session.cycle_key()
    with transaction.atomic():
        flow=Flow.objects.create(user=user,binding_hash=digest('binding',binding),account_hash=digest('account',user.password) if user else '',expires_at=now+timedelta(seconds=OTP_SECONDS),last_sent_at=now)
        flow.otp_hash=digest('otp',str(flow.pk)+':'+code);flow.save(update_fields=['otp_hash'])
        enqueue(flow,code,user)
    request.session[SESSION_KEY]={'id':str(flow.pk),'binding':binding}
    return response({'message':ui(CONFIRMATION),'next_url':'/verify-otp'})


@never_cache
@require_POST
@sensitive_post_parameters('otp')
def verify_api(request):
    if not allowed('verify-ip',request.META.get('REMOTE_ADDR',''),30):return error('Too many requests. Please try again later.',429)
    code=values(request).get('otp','')
    if not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):return error('Invalid verification code.')
    with transaction.atomic():
        flow=flow_for(request,lock=True)
        if not flow or flow.consumed_at or flow.verified_at:return error('Invalid verification code.')
        if flow.expires_at<=timezone.now():return error('OTP expired. Please request a new code.')
        if flow.attempts>=MAX_ATTEMPTS:return error('Too many incorrect attempts. Start password recovery again.',429)
        user=account(flow)
        matches=constant_time_compare(flow.otp_hash,digest('otp',str(flow.pk)+':'+code))
        flow.attempts+=1
        if not matches or not user:
            flow.save(update_fields=['attempts']);return error('Invalid verification code.')
        authorization=secrets.token_urlsafe(32)
        flow.verified_at=timezone.now();flow.otp_hash='';flow.reset_hash=digest('reset',authorization);flow.reset_expires_at=timezone.now()+timedelta(seconds=RESET_SECONDS)
        flow.save(update_fields=['attempts','verified_at','otp_hash','reset_hash','reset_expires_at'])
        RecoveryDelivery.objects.filter(flow=flow,status='pending').update(status='cancelled',encrypted_payload='')
        saved=dict(request.session[SESSION_KEY]);saved['authorization']=authorization;request.session[SESSION_KEY]=saved
    return response({'next_url':'/reset-password'})


@never_cache
@require_POST
def resend_api(request):
    if not allowed('resend-ip',request.META.get('REMOTE_ADDR',''),10):return error('Too many requests. Please try again later.',429)
    with transaction.atomic():
        flow=flow_for(request,lock=True)
        if not flow or flow.consumed_at or flow.verified_at:return error('Start password recovery again.',403,'/forgot-password')
        if flow.attempts>=MAX_ATTEMPTS:return error('Too many incorrect attempts. Start password recovery again.',429)
        now=timezone.now();remaining=COOLDOWN-int((now-flow.last_sent_at).total_seconds())
        if remaining>0:return response({'error':ui('Please wait before requesting another code.'),'retry_after':remaining},429)
        if not allowed('resend-flow',flow.pk,4):return error('Too many requests. Please try again later.',429)
        code=f'{secrets.randbelow(1000000):06d}'
        flow.otp_version+=1;flow.otp_hash=digest('otp',str(flow.pk)+':'+code);flow.expires_at=now+timedelta(seconds=OTP_SECONDS);flow.last_sent_at=now
        flow.save(update_fields=['otp_version','otp_hash','expires_at','last_sent_at'])
        RecoveryDelivery.objects.filter(flow=flow,status='pending').update(status='cancelled',encrypted_payload='')
        enqueue(flow,code,account(flow))
    return response({'message':ui(CONFIRMATION),'expires_at':flow.expires_at.isoformat(),'resend_at':(now+timedelta(seconds=COOLDOWN)).isoformat()})


@never_cache
@require_POST
@sensitive_post_parameters('new_password1','new_password2','password','confirm_password')
def reset_api(request):
    if not allowed('reset-ip',request.META.get('REMOTE_ADDR',''),20):return error('Too many requests. Please try again later.',429)
    data=values(request)
    with transaction.atomic():
        flow=flow_for(request,lock=True)
        if not reset_allowed(request,flow):return error('Start password recovery again.',403,'/forgot-password')
        user=account(flow,lock=True)
        if not user:return error('Start password recovery again.',403,'/forgot-password')
        form=SetPasswordForm(user,data)
        if not form.is_valid():return response({'errors':{key:[ui(message) for message in value] for key,value in form.errors.items()},'error':ui('Please correct the password errors below.')},400)
        # Django's bcrypt-SHA256 avoids bcrypt's input-length truncation and remains login-compatible.
        user.password=make_password(form.cleaned_data['new_password1'],hasher='bcrypt_sha256');user.save(update_fields=['password'])
        flow.consumed_at=timezone.now();flow.otp_hash='';flow.reset_hash='';flow.save(update_fields=['consumed_at','otp_hash','reset_hash'])
        RecoveryDelivery.objects.filter(flow=flow).update(status='cancelled',encrypted_payload='')
    logout(request)
    request.session['password_reset_success']=True
    result=response({'message':ui('Password reset successfully.'),'next_url':'/login/'})
    result.delete_cookie('vedanta_user',samesite='Lax')
    return result
