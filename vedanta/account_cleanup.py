"""Remove an account's saved scan data and its private upload files."""
from .models import DetectionSession, DiagnosticReport, Feedback
from .private_uploads import scan_images, delete_images_after_commit


def delete_saved_information(user):
    scans = DetectionSession.objects.filter(user=user)
    images = scan_images(scans)
    scans.delete()
    DiagnosticReport.objects.filter(user=user).delete()
    Feedback.objects.filter(user=user).delete()
    user.first_name = ''
    user.last_name = ''
    user.save(update_fields=['first_name', 'last_name'])
    delete_images_after_commit(images)
