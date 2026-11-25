"""Durable encrypted OTP outbox. HTTP responses never wait for SMTP delivery."""
import json
import logging
import threading
from email.mime.image import MIMEImage
from functools import lru_cache
from pathlib import Path
import time
from datetime import timedelta
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import close_old_connections
from django.utils import timezone
from .recovery_models import RecoveryDelivery

logger=logging.getLogger(__name__)
_worker_lock=threading.Lock()



@lru_cache(maxsize=2)
def email_image(name):
    import resvg_py
    asset=Path(__file__).resolve().parent.parent/'static/icons'/name
    return resvg_py.svg_to_bytes(svg_path=str(asset),width=256,height=256,skip_system_fonts=True)


def attach_email_design(mail,html):
    mail.attach_alternative(html,'text/html')
    mail.mixed_subtype='related'
    for name,content_id in [('plant_logo.svg','vedanta-logo'),('mail-verify.svg','vedanta-mail-icon')]:
        image=MIMEImage(email_image(name),_subtype='png')
        image.add_header('Content-ID','<'+content_id+'>')
        image.add_header('Content-Disposition','inline',filename=content_id+'.png')
        mail.attach(image)


def process_pending(limit=100):
    from .otp_recovery import cipher,account
    now=timezone.now()
    RecoveryDelivery.objects.filter(status='sending',claimed_at__lt=now-timedelta(seconds=90)).update(status='pending',available_at=now)
    processed=0
    for job in RecoveryDelivery.objects.filter(status='pending',available_at__lte=now).order_by('pk')[:limit]:
        if not RecoveryDelivery.objects.filter(pk=job.pk,status='pending').update(status='sending',claimed_at=timezone.now()):continue
        try:
            flow=job.flow
            if flow.expires_at<=timezone.now() or flow.consumed_at or flow.verified_at or flow.otp_version!=job.version:
                RecoveryDelivery.objects.filter(pk=job.pk).update(status='cancelled',encrypted_payload='');continue
            payload=json.loads(cipher().decrypt(job.encrypted_payload.encode()))
            if not payload['recipient'] or not account(flow):
                RecoveryDelivery.objects.filter(pk=job.pk).update(status='cancelled',encrypted_payload='');continue
            mail=EmailMultiAlternatives(payload['subject'],payload['body'],settings.DEFAULT_FROM_EMAIL,[payload['recipient']])
            if payload.get('html'):attach_email_design(mail,payload['html'])
            mail.send(fail_silently=False)
            RecoveryDelivery.objects.filter(pk=job.pk).update(status='sent',encrypted_payload='')
        except Exception as error:
            attempts=job.attempts+1
            logger.error('OTP mail delivery failed type=%s',type(error).__name__)
            RecoveryDelivery.objects.filter(pk=job.pk).update(attempts=attempts,status='failed' if attempts>=3 else 'pending',available_at=timezone.now()+timedelta(seconds=5*attempts),encrypted_payload='' if attempts>=3 else job.encrypted_payload)
        processed+=1
    return processed


def wake_worker():
    if not settings.RECOVERY_INLINE_WORKER or not _worker_lock.acquire(blocking=False):return
    def run():
        close_old_connections()
        try:
            deadline=time.monotonic()+310
            while time.monotonic()<deadline:
                process_pending()
                if not RecoveryDelivery.objects.filter(status='pending').exists():break
                time.sleep(1)
        except Exception as error:logger.error('OTP outbox worker failed type=%s',type(error).__name__)
        finally:
            close_old_connections();_worker_lock.release()
            try:
                pending=RecoveryDelivery.objects.filter(status='pending').exists()
                close_old_connections()
                if pending:wake_worker()
            except Exception as error:logger.error('OTP outbox wakeup failed type=%s',type(error).__name__)
    threading.Thread(target=run,name='otp-mail-outbox',daemon=True).start()
