import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from vedanta.recovery_delivery import process_pending
from vedanta.recovery_models import PasswordRecoveryFlow,RecoveryRateLimit
from django.utils import timezone
from datetime import timedelta

class Command(BaseCommand):
    help='Deliver encrypted OTP email jobs. Run continuously under a process supervisor in production.'
    def add_arguments(self,parser):parser.add_argument('--once',action='store_true')
    def handle(self,*args,**options):
        while True:
            close_old_connections()
            count=process_pending()
            PasswordRecoveryFlow.objects.filter(created_at__lt=timezone.now()-timedelta(days=1)).delete()
            RecoveryRateLimit.objects.filter(expires_at__lt=timezone.now()).delete()
            if options['once']:
                self.stdout.write('Processed '+str(count)+' recovery delivery jobs.');return
            time.sleep(1)
