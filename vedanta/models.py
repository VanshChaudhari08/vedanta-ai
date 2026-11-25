from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.contrib.auth import get_user_model

User = get_user_model()


class UserPreferences(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='preferences')
    retain_images = models.BooleanField(default=True)


class PlantSpecies(models.Model):
    """Catalog of plant species supported by the AI detection system."""
    common_name = models.CharField(max_length=150)
    scientific_name = models.CharField(max_length=200, blank=True, null=True)
    category = models.CharField(max_length=100, default="Crop")
    description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Plant Species"
        ordering = ["common_name"]

    def __str__(self):
        return self.common_name


class Disease(models.Model):
    """Catalog of plant diseases and infections."""
    species = models.ForeignKey(PlantSpecies, on_delete=models.CASCADE, related_name="diseases")
    disease_name = models.CharField(max_length=200)
    scientific_name = models.CharField(max_length=200, blank=True, null=True)
    symptoms = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["disease_name"]

    def __str__(self):
        return f"{self.disease_name} ({self.species.common_name})"


class Treatment(models.Model):
    """AI care stored once per scan in response_json."""
    result = models.OneToOneField('DetectionResult', on_delete=models.CASCADE, null=True, blank=True, related_name='ai_treatment')
    response_json = models.JSONField(default=dict, blank=True)
    disease = models.ForeignKey(Disease, on_delete=models.CASCADE, related_name="treatments")
    title = models.CharField(max_length=200)
    def __str__(self):
        return f"Treatment for {self.disease.disease_name}"


class DetectionSession(models.Model):
    """Upload session for plant leaf image or video detection."""
    INPUT_CHOICES = [
        ("Image", "Image"),
        ("Video", "Video"),
    ]
    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Completed", "Completed"),
        ("Failed", "Failed"),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="detection_sessions")
    input_type = models.CharField(max_length=20, choices=INPUT_CHOICES, default="Image")
    image_path = models.CharField(max_length=500, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="Completed")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Session #{self.id} - {self.input_type} ({self.status})"


class AIModel(models.Model):
    """Metadata for AI Computer Vision model versions."""
    model_name = models.CharField(max_length=150)
    version = models.CharField(max_length=50)
    architecture = models.CharField(max_length=150, default="ResNet50 / Vision Transformer")
    accuracy_score = models.FloatField(default=0.0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    is_active = models.BooleanField(default=True)
    deployed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(check=models.Q(accuracy_score__gte=0, accuracy_score__lte=100), name='ai_accuracy_0_100')]

    def __str__(self):
        return f"{self.model_name} v{self.version}"


class DetectionResult(models.Model):
    """Result produced by AI model for a detection session."""
    session = models.OneToOneField(DetectionSession, on_delete=models.CASCADE, related_name="result")
    disease = models.ForeignKey(Disease, on_delete=models.SET_NULL, null=True, blank=True, related_name="detection_results")
    model = models.ForeignKey(AIModel, on_delete=models.SET_NULL, null=True, blank=True, related_name="predictions")
    severity = models.TextField(blank=True, default="")
    confidence_score = models.FloatField(help_text="Confidence percentage between 0 and 100", validators=[MinValueValidator(0), MaxValueValidator(100)])
    affected_percentage = models.FloatField(default=0.0, help_text="Percentage of leaf area affected", validators=[MinValueValidator(0), MaxValueValidator(100)])
    analysis_json = models.JSONField(default=dict, blank=True, help_text="Image-specific diagnosis and Groq guidance")
    detected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(check=models.Q(confidence_score__gte=0, confidence_score__lte=100), name='confidence_0_100'),
            models.CheckConstraint(check=models.Q(affected_percentage__gte=0, affected_percentage__lte=100), name='affected_0_100'),
        ]

    def __str__(self):
        disease_label = self.disease.disease_name if self.disease else "Healthy / Unknown"
        return f"Result #{self.id}: {disease_label} ({self.confidence_score:.1f}%)"


class DiagnosticReport(models.Model):
    """Exportable PDF diagnostic report for a detection session."""
    result = models.OneToOneField(DetectionResult, on_delete=models.CASCADE, related_name="report")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="diagnostic_reports")
    generated_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    download_count = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"Report #{self.id} for Result #{self.result_id}"


class Feedback(models.Model):
    """User evaluation and feedback on AI prediction accuracy."""
    session = models.OneToOneField(DetectionSession, on_delete=models.CASCADE, related_name="feedback")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="feedbacks")
    TOPICS=[('detection','Detection quality'),('usability','Ease of use'),('treatment','Treatment content')]
    STATUSES=[('unreviewed','Unreviewed'),('reviewed','Reviewed'),('resolved','Resolved')]
    topic=models.CharField(max_length=20,choices=TOPICS,default='detection')
    status=models.CharField(max_length=20,choices=STATUSES,default='unreviewed')
    rating = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(5)])
    is_accurate = models.BooleanField(default=True)
    comments = models.TextField(blank=True, null=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(check=models.Q(rating__gte=1, rating__lte=5), name='feedback_rating_1_5')]

    def __str__(self):
        return f"Feedback #{self.id} - Rating {self.rating}/5"


class AdminLog(models.Model):
    """Audit log for administrator actions."""
    admin_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="admin_logs")
    action_type = models.CharField(max_length=150)
    details = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"[{self.timestamp}] {self.admin_user.username}: {self.action_type}"

from .recovery_models import PasswordRecoveryFlow, RecoveryDelivery, RecoveryRateLimit

class PlatformSettings(models.Model):
    id=models.PositiveSmallIntegerField(primary_key=True,default=1,editable=False)
    support_email=models.EmailField(default='support@vedanta.ai')
    default_language=models.CharField(max_length=2,choices=[('en','English'),('hi','Hindi'),('gu','Gujarati')],default='en')
    max_upload_mb=models.PositiveSmallIntegerField(choices=[(5,'5 MB'),(10,'10 MB'),(15,'15 MB')],default=10)
    updated_at=models.DateTimeField(auto_now=True)
    @property
    def max_upload_bytes(self):return self.max_upload_mb*1024*1024
    @classmethod
    def load(cls):return cls.objects.get_or_create(pk=1)[0]
