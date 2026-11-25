import uuid
from django.conf import settings
from django.db import models

class PasswordRecoveryFlow(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    user=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.CASCADE)
    binding_hash=models.CharField(max_length=64)
    account_hash=models.CharField(max_length=64,blank=True)
    otp_hash=models.CharField(max_length=64,blank=True)
    otp_version=models.PositiveIntegerField(default=1)
    expires_at=models.DateTimeField()
    last_sent_at=models.DateTimeField()
    attempts=models.PositiveSmallIntegerField(default=0)
    verified_at=models.DateTimeField(null=True)
    reset_hash=models.CharField(max_length=64,blank=True)
    reset_expires_at=models.DateTimeField(null=True)
    consumed_at=models.DateTimeField(null=True)
    created_at=models.DateTimeField(auto_now_add=True)

class RecoveryDelivery(models.Model):
    flow=models.ForeignKey(PasswordRecoveryFlow,on_delete=models.CASCADE)
    version=models.PositiveIntegerField()
    encrypted_payload=models.TextField()
    status=models.CharField(max_length=12,default='pending',db_index=True)
    attempts=models.PositiveSmallIntegerField(default=0)
    available_at=models.DateTimeField()
    claimed_at=models.DateTimeField(null=True)
    created_at=models.DateTimeField(auto_now_add=True)

class RecoveryRateLimit(models.Model):
    key=models.CharField(max_length=64,primary_key=True)
    count=models.PositiveIntegerField(default=0)
    expires_at=models.DateTimeField()
