import os
import datetime
import json
import time
from pathlib import Path
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login as django_login, logout as django_logout, update_session_auth_hash
from django.contrib.auth import get_user_model
from django.conf import settings
from django.core import signing
from django.db.models import Q, Avg, Count
from django.db import transaction, IntegrityError
from django.core.paginator import Paginator
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from urllib.parse import urlencode
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.views.decorators.debug import sensitive_post_parameters
from django.http import HttpResponseForbidden, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse

from .ai_engine import analyze_plant_leaf_image, get_image_guidance, unavailable_guidance, get_registered_models_metadata
from .guidance_localization import localized_guidance
from .treatments import treatment_guidance, save_ai_treatment, without_treatment
from .templatetags.ui_language import translate_ui as ui
from .admin_listings import date_filter,return_to_list
from .regions import DEFAULT_GROWING_REGION, INDIA_REGION_GROUPS, INDIA_REGIONS
from .models import (
    DetectionSession,
    DetectionResult,
    Disease,
    PlantSpecies,
    DiagnosticReport,
    Feedback,
    AdminLog,
    AIModel
)

USER_COOKIE = "vedanta_user"


def _signed_user(request):
    token = request.COOKIES.get(USER_COOKIE)
    if not token:
        return False
    try:
        return signing.loads(token, salt="vedanta-user", max_age=60 * 60 * 24 * 7)
    except signing.BadSignature:
        return False


def auth_context(request):
    if request.user.is_authenticated:
        name = f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username.split("@")[0] or "Plant lover"
        return {
            "user_authenticated": True,
            "user_name": name,
            "user_email": request.user.email or request.user.username,
            "is_admin": request.user.is_staff,
            "profile_photo_storage_key": f"vedanta-profile-photo-{request.user.pk}",
        }
    return {
        "user_authenticated": False,
        "user_name": "Plant lover",
        "user_email": "",
        "is_admin": False,
    }


def page(template_name, **context):
    def view(request, *args, **kwargs):
        return render(request, template_name, context)
    return view


def user_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated or not request.user.is_active:
            return redirect(f"/login/?next={request.path}")
        if request.user.is_staff:
            return redirect('/admin/dashboard/')
        return view(request, *args, **kwargs)
    return wrapped


def user_page(template_name):
    return user_required(page(template_name))


def user_login(request):
    User = get_user_model()
    if request.user.is_authenticated:
        return redirect('/admin/dashboard/' if request.user.is_staff else '/user/dashboard/')

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")

        if not email or not password:
            return render(request, "authentication/login.html", {"login_error": "Please enter both email and password."}, status=400)

        user = User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).first()

        demo_email = os.environ.get("VEDANTA_USER_EMAIL", "").strip().lower()
        demo_password = os.environ.get("VEDANTA_USER_PASSWORD", "")
        if settings.DEBUG and settings.ENABLE_DEMO_LOGIN and demo_email and demo_password and not user and email == demo_email and password == demo_password:
            user = User.objects.create_user(
                username=email,
                email=email,
                password=password,
                first_name="Vedanta",
                last_name="User",
                is_active=True,
            )

        if user and user.check_password(password):
            if not user.is_active:
                return render(request, "authentication/login.html", {"login_error": "This account has been deactivated. Please contact support."}, status=403)
            
            django_login(request, user)
            if user.is_staff:
                return redirect('/admin/dashboard/')
            target = request.GET.get("next", "/user/dashboard/")
            response = redirect(target if target.startswith("/user/") else "/user/dashboard/")
            name = f"{user.first_name} {user.last_name}".strip() or user.username.split("@")[0]
            response.set_cookie(USER_COOKIE, signing.dumps({"email": user.email, "name": name}, salt="vedanta-user"), max_age=604800, httponly=True, samesite="Lax", secure=request.is_secure())
            return response

        return render(request, "authentication/login.html", {"login_error": "Incorrect email address or password."}, status=401)
    
    reset_success=request.session.pop("password_reset_success",False)
    return render(request, "authentication/login.html",{"password_reset_success":reset_success})


def user_register(request):
    User = get_user_model()
    if request.user.is_authenticated:
        return redirect('/admin/dashboard/' if request.user.is_staff else '/user/dashboard/')

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        confirm = request.POST.get("confirm_password", "")

        if not name or not email or not password:
            return render(request, "authentication/register.html", {"register_error": "Please complete all fields."}, status=400)

        try:
            validate_email(email)
            if len(email) > 150:
                raise ValidationError("Email is too long.")
        except ValidationError:
            return render(request, "authentication/register.html", {"register_error": "Please enter a valid email address."}, status=400)

        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError
        candidate=User(username=email,email=email,first_name=name.split(' ',1)[0],last_name=name.split(' ',1)[1] if ' ' in name else '')
        try:
            validate_password(password,user=candidate)
        except ValidationError as error:
            return render(request,"authentication/register.html",{"register_errors":error.messages},status=400)

        if password != confirm:
            return render(request, "authentication/register.html", {"register_error": "Passwords do not match."}, status=400)

        if User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).exists():
            return render(request, "authentication/register.html", {"register_error": "An account with this email address already exists. Please log in."}, status=400)

        name_parts = name.split(" ", 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ""

        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    is_active=True,
                )
        except IntegrityError:
            return render(request, "authentication/register.html", {"register_error": "An account with this email address already exists. Please log in."}, status=400)

        django_login(request, user)
        target = request.GET.get("next", "/user/dashboard/")
        response = redirect(target if target.startswith("/user/") else "/user/dashboard/")
        response.set_cookie(USER_COOKIE, signing.dumps({"email": email, "name": name}, salt="vedanta-user"), max_age=604800, httponly=True, samesite="Lax", secure=request.is_secure())
        messages.success(request, f"Account created successfully! Welcome, {first_name}.")
        return response

    return render(request, "authentication/register.html")


@user_required
def user_dashboard_view(request):
    """Real database metrics and recent scans for user dashboard."""
    user_sessions = DetectionSession.objects.filter(user=request.user)

    total_detections = user_sessions.count()
    avg_confidence = user_sessions.filter(result__isnull=False).aggregate(avg_conf=Avg('result__confidence_score'))['avg_conf']
    from .reports import owned_results
    saved_reports = owned_results(request).exclude(report__deleted_at__isnull=False).count()
    recent_detections = user_sessions.select_related("result", "result__disease").order_by("-created_at")[:6]

    context = {
        "total_detections": total_detections,
        "recent_confidence": round(avg_confidence, 1) if avg_confidence is not None else None,
        "saved_reports": saved_reports,
        "recent_detections": recent_detections,
        "user_display_name": request.user.first_name or request.user.username.split('@')[0] if request.user.is_authenticated else "Plant lover"
    }
    return render(request, "user/dashboard.html", context)


@user_required
def user_detect_view(request):
    from .detection_uploads import detect
    return detect(request, analyze_plant_leaf_image)



@user_required
@never_cache
def user_result_view(request):
    """Renders AI Annotated Leaf Image & Diagnostic details."""
    session_id = request.GET.get("session_id") or request.session.get("last_session_id")
    result_data = request.session.get("image_analysis_results", {}).get(str(session_id)) if session_id else None

    if session_id:
        try:
            sessions = DetectionSession.objects.select_related("result", "result__disease", "result__disease__species", "result__model")
            sessions = sessions.filter(user=request.user)
            session_obj = sessions.filter(pk=session_id).first()
            if session_obj is None:
                return HttpResponseForbidden()
            if session_obj and hasattr(session_obj, "result"):
                res = session_obj.result
                disease = res.disease
                disease_name = disease.disease_name if disease else "Inconclusive"
                guidance = unavailable_guidance(disease_name)

                result_data = res.analysis_json or {
                    "disease_name": disease_name,
                    "scientific_name": "Unconfirmed",
                    "species": disease.species.common_name if disease and disease.species else "Crop",
                    "severity": "Unknown",
                    "category": guidance.get("category", "Guidance unavailable"),
                    "confidence_score": res.confidence_score,
                    "affected_percentage": res.affected_percentage,
                    "annotated_image_path": session_obj.image_path,
                    "model_name": res.model.model_name if res.model else "Vedanta AI Multi-Model Vision",
                    "symptoms": guidance.get("symptoms", []),
                    "causes": guidance.get("causes", []),
                    "organic_treatment": guidance.get("organic_treatment", ""),
                    "chemical_treatment": guidance.get("chemical_treatment", ""),
                    "fertilizer": guidance.get("fertilizer", ""),
                    "prevention": guidance.get("prevention", [])
                }
                result_data.setdefault('disease_name', disease_name)
                stored_species = disease.species.common_name if disease and disease.species else ''
                current_species = str(result_data.get('species') or '').strip()
                if (not current_species or current_species.casefold() in
                        {'crop', 'general crop', 'unknown', 'unknown crop', 'plant', 'none'}):
                    if (stored_species and stored_species.casefold() not in
                            {'crop', 'general crop', 'unknown', 'unknown crop', 'plant', 'none'}):
                        result_data['species'] = stored_species
                result_data = treatment_guidance(res, result_data)
        except Exception as e:
            print("Error retrieving session from DB:", e)

    if not result_data:
        result_data = request.session.get("last_result")

    if not result_data:
        return redirect("/user/detect/")

    can_retry_guidance = False
    if result_data.get('images_retained') is not False:
        from .private_uploads import image_path as resolve_image
        try:
            can_retry_guidance = resolve_image(result_data.get('original_image_path'), kind='original').is_file()
        except ValueError:
            pass
    auto_retry = (can_retry_guidance and result_data.get('guidance_source') == 'unavailable'
                  and result_data.get('guidance_error') in ('gemini_http_502', 'gemini_http_503', 'gemini_http_504', 'connection_or_timeout', 'invalid_response')
                  and time.time() - result_data.get('guidance_failed_at', 0) >= 30)
    result_data=localized_guidance(result_data)
    result_data['guidance_retry_available'] = can_retry_guidance
    if result_data.get('guidance_source') == 'unavailable' and not can_retry_guidance and result_data.get('images_retained') is not False:
        result_data['guidance_error'] = 'image_unavailable'
    return render(request, "user/result.html", {
        "result_data": result_data or {},
        "guidance_auto_retry": auto_retry,
        "guidance_url": reverse("user_result_guidance", args=[session_id]) if session_id else "",
        "report_export_url": reverse("user_report_scan_download",args=[session_id or request.session.get("last_session_id")]) if (session_id or request.session.get("last_session_id")) else "",
    })


@user_required
def user_result_guidance(request, session_id):
    """Load and persist guidance after the diagnosis page has already rendered."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    results = DetectionResult.objects.select_related("session")
    results = results.filter(session__user=request.user)
    result = get_object_or_404(results, session_id=session_id)
    data = dict(result.analysis_json or {})
    if data.get("guidance_source") not in ("gemini_vision", "groq_vision"):
        if data.get('images_retained') is False:
            return JsonResponse({'status': data.get('guidance_source'), 'html': render_to_string('user/result_content.html', {'result_data': localized_guidance(treatment_guidance(result, data))}, request=request)})
        if data.get("guidance_source") == "loading" and time.time() - data.get("guidance_started_at", 0) < 90:
            return JsonResponse({"status": "loading"}, status=202)
        claimed = {**data, "guidance_source": "loading", "guidance_started_at": time.time()}
        # Compare-and-set prevents concurrent tabs from generating duplicate API calls.
        if not DetectionResult.objects.filter(pk=result.pk, analysis_json=result.analysis_json).update(analysis_json=claimed):
            return JsonResponse({"status": "loading"}, status=202)
        started = time.perf_counter()
        try:
            import cv2
            from .private_uploads import image_path as resolve_image
            image_path = resolve_image(data["original_image_path"], kind='original')
            image = cv2.imread(str(image_path))
            if image is None:
                raise ValueError("Stored image unavailable")
            guidance, source, error = get_image_guidance(
                image, data.get("bounding_boxes", []), data["disease_name"], data.get("species"))
        except (KeyError, ValueError, OSError):
            guidance = unavailable_guidance(data.get("disease_name", "Inconclusive"), data.get("species"))
            source, error = "unavailable", "image_unavailable"
        data.update(guidance)
        data.update(guidance_source=source, guidance_error=error)
        if source == 'unavailable':
            data['guidance_failed_at'] = time.time()
        else:
            data.pop('guidance_failed_at', None)
        timings = dict(data.get("timings_seconds", {}))
        timings["gemini_guidance"] = round(time.perf_counter() - started, 3)
        timings["total"] = round(timings.get("model_loading", 0) + timings.get("detection_and_annotation", 0) + timings["gemini_guidance"], 3)
        data["timings_seconds"] = timings
    with transaction.atomic():
        saved_treatment = save_ai_treatment(result, data)
        severity = data.get('severity') or getattr(result, 'severity', '') or 'Unknown'
        saved_analysis = without_treatment(data) if saved_treatment else data
        DetectionResult.objects.filter(pk=result.pk).update(analysis_json=saved_analysis, severity=severity)
        result.severity = severity
    return JsonResponse({
        "status": data.get("guidance_source"),
        "html": render_to_string("user/result_content.html", {"result_data": localized_guidance(treatment_guidance(result, data))}, request=request),
    })


@user_required
def user_history_view(request):
    """Displays real User Detection History with working Date & Search Filters."""
    query_set = DetectionSession.objects.filter(user=request.user).select_related("result", "result__disease")
    query_set, date_context = date_filter(query_set, 'created_at', request.GET)
    from_date = date_context['from_date']
    to_date = date_context['to_date']
    query = request.GET.get("q", "").strip()
    disease_filter = request.GET.get("disease", "").strip()

    if query:
        query_set = query_set.filter(
            Q(result__disease__disease_name__icontains=query) |
            Q(result__disease__species__common_name__icontains=query)
        )
    if disease_filter and disease_filter != "All":
        query_set = query_set.filter(result__disease__disease_name__icontains=disease_filter)

    sessions = query_set.order_by("-created_at")[:50]
    diseases = Disease.objects.values_list("disease_name", flat=True).distinct()

    context = {
        "sessions": sessions,
        "from_date": from_date,
        "to_date": to_date,
        "query": query,
        "diseases": diseases,
        "disease_filter": disease_filter,
        "date_error": date_context['date_error'],
    }
    return render(request, "user/history.html", context, status=400 if date_context['date_error'] else 200)


@user_required
def user_history_delete(request, session_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    session = get_object_or_404(DetectionSession, pk=session_id, user=request.user)
    from .private_uploads import scan_images, delete_images_after_commit
    with transaction.atomic():
        images = scan_images(DetectionSession.objects.filter(pk=session.pk))
        session.delete()
        delete_images_after_commit(images)
    messages.success(request, "Scan history record deleted successfully.")
    return redirect("/user/history/")


@user_required
def user_history_clear_all(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    from .private_uploads import scan_images, delete_images_after_commit
    with transaction.atomic():
        scans = DetectionSession.objects.filter(user=request.user)
        images = scan_images(scans)
        scans.delete()
        delete_images_after_commit(images)
    messages.success(request, "All scan history records have been cleared successfully.")
    return redirect("/user/history/")


@user_required
def user_reports_view(request):
    from .reports import report_list
    return report_list(request)


@user_required
def user_feedback_view(request):
    """User accuracy feedback submission handler and database list."""
    from .reports import owned_results
    from .feedback_forms import FeedbackForm
    user_obj=request.user if request.user.is_authenticated else None
    sessions=DetectionSession.objects.filter(result__in=owned_results(request)).select_related('result').order_by('-created_at')
    form=FeedbackForm(request.POST if request.method=='POST' else None,sessions=sessions)
    if request.method=='POST' and form.is_valid():
        Feedback.objects.update_or_create(session=form.cleaned_data['session_id'],defaults={
            'user':user_obj,'rating':form.cleaned_data['rating'],'topic':form.cleaned_data['topic'],
            'is_accurate':form.cleaned_data['is_accurate'],'comments':form.cleaned_data['comments'],'status':'unreviewed'})
        from .templatetags.ui_language import translate_ui
        messages.success(request,translate_ui('Thank you! Your feedback has been saved in the database.'))
        return redirect('/user/feedback/')
    feedbacks=Feedback.objects.filter(session__in=sessions).select_related('session').order_by('-submitted_at')
    return render(request,'user/feedback.html',{'feedbacks':feedbacks,'scan_sessions':sessions,'feedback_form':form},status=400 if request.method=='POST' else 200)



@user_required
def user_profile(request):
    User = get_user_model()
    user = request.user
    saved_profile = _signed_user(request) or {}
    if not isinstance(saved_profile, dict):
        saved_profile = {}
    if user and str(saved_profile.get("email", "")).lower() not in {str(user.email).lower(), str(user.username).lower()}:
        saved_profile = {}

    if request.method == "POST":
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        region = request.POST.get("region", DEFAULT_GROWING_REGION).strip()

        if not first_name or not email or "@" not in email:
            messages.error(request, "Enter a valid first name and email address.")
            return render(request, "user/profile.html", {"profile_data": {"first_name": first_name, "last_name": last_name, "email": email, "region": region}, "region_groups": INDIA_REGION_GROUPS}, status=400)

        if region not in INDIA_REGIONS:
            messages.error(request, "Select an Indian state or union territory.")
            return render(request, "user/profile.html", {
                "profile_data": {"first_name": first_name, "last_name": last_name, "email": email, "region": DEFAULT_GROWING_REGION},
                "region_groups": INDIA_REGION_GROUPS,
            }, status=400)

        if user:
            profile_data = {"first_name": first_name, "last_name": last_name, "email": email, "region": region}
            try:
                validate_email(email)
                if len(email) > 150:
                    raise ValidationError("Email is too long.")
                if User.objects.exclude(pk=user.pk).filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
                    raise ValidationError("Email already used.")
                with transaction.atomic():
                    user.first_name = first_name
                    user.last_name = last_name
                    user.email = email
                    user.save()
            except (ValidationError, IntegrityError):
                messages.error(request, "Enter a valid and unique email address.")
                return render(request, "user/profile.html", {"profile_data": profile_data, "region_groups": INDIA_REGION_GROUPS}, status=400)

        updated = {"first_name": first_name, "last_name": last_name, "name": f"{first_name} {last_name}".strip(), "email": email, "region": region}
        response = redirect("/user/profile/")
        response.set_cookie(USER_COOKIE, signing.dumps(updated, salt="vedanta-user"), max_age=604800, httponly=True, samesite="Lax", secure=request.is_secure())
        messages.success(request, "Profile details updated successfully.")
        return response

    profile_data = {
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email or user.username,
        "region": saved_profile.get("region") if saved_profile.get("region") in INDIA_REGIONS else DEFAULT_GROWING_REGION,
    }

    return render(request, "user/profile.html", {"profile_data": profile_data, "region_groups": INDIA_REGION_GROUPS})


@user_required
def user_delete_account(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    
    from .account_cleanup import delete_saved_information
    with transaction.atomic():
        user = request.user
        delete_saved_information(user)
        user.delete()
    django_logout(request)

    response = redirect("/")
    response.delete_cookie(USER_COOKIE)
    return response


@user_required
def user_delete_information(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    
    from .account_cleanup import delete_saved_information
    with transaction.atomic():
        delete_saved_information(request.user)
    django_logout(request)
    response = redirect("/")
    response.delete_cookie(USER_COOKIE)
    return response


# =========================================================================
# ADMINISTRATOR MODULE VIEWS (Real Database Data)
# =========================================================================

def admin_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated or not request.user.is_active:
            return redirect(f"/admin-login/?next={request.path}")
        if not request.user.is_staff:
            return HttpResponseForbidden("Forbidden")
        return view(request, *args, **kwargs)
    return wrapped


def admin_page(template_name):
    return admin_required(page(template_name))


def admin_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("/admin/dashboard/")
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        user = authenticate(request, username=email, password=password)
        if user and user.is_staff:
            django_login(request, user)
            target = request.GET.get("next", "/admin/dashboard/")
            return redirect(target if target.startswith("/admin/") else "/admin/dashboard/")
        return render(request, "authentication/admin_login.html", {"login_error": "Invalid credentials or this account is not an administrator."}, status=401)
    return render(request, "authentication/admin_login.html")


@admin_required
def admin_dashboard(request):
    """Admin Dashboard with Real PostgreSQL Database Metrics & Activity."""
    User = get_user_model()
    total_users = User.objects.filter(is_staff=False).count()
    total_detections = DetectionSession.objects.count()
    total_diseases = Disease.objects.count()
    total_feedback = Feedback.objects.count()

    recent_users = User.objects.filter(is_staff=False).order_by("-date_joined","-pk")[:5]
    recent_detections = DetectionSession.objects.select_related("result", "result__disease", "user").order_by("-created_at")[:5]
    recent_feedback = Feedback.objects.select_related("user").order_by("-submitted_at")[:5]
    recent_diseases = Disease.objects.select_related("species").order_by("-created_at")[:5]

    context = {
        "total_users": total_users,
        "total_detections": total_detections,
        "total_diseases": total_diseases,
        "total_feedback": total_feedback,
        "recent_users": recent_users,
        "recent_detections": recent_detections,
        "recent_feedback": recent_feedback,
        "recent_diseases": recent_diseases
    }
    return render(request, "admin_panel/dashboard.html", context)


@admin_required
def admin_users(request):
    """Admin User Management with Real Database Records & Search Filter."""
    User = get_user_model()
    query = request.GET.get("q", "").strip()[:200]
    users = User.objects.filter(is_staff=False).annotate(detection_count=Count("detection_sessions")).order_by("-date_joined", "-pk")
    if request.GET.get('record','').isdigit():users=users.filter(pk=request.GET['record'])
    if query:
        users = users.filter(Q(username__icontains=query) | Q(email__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query))
    status=request.GET.get('status','')
    if status in ('active','inactive'):users=users.filter(is_active=status=='active')
    users,dates=date_filter(users,'date_joined',request.GET)
    page=Paginator(users,20).get_page(request.GET.get('page'))
    return render(request,'admin_panel/users.html',{'managed_users':page,'page_obj':page,'query':query,'status_filter':status,**dates,
        'filter_query':urlencode({k:v for k,v in [('q',query),('status',status),('from_date',dates['from_date']),('to_date',dates['to_date'])] if v})},status=400 if dates['date_error'] else 200)


@admin_required
def admin_user_toggle(request, user_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    with transaction.atomic():
        user = get_object_or_404(get_user_model().objects.select_for_update(), pk=user_id, is_staff=False)
        previous=user.is_active
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        AdminLog.objects.create(admin_user=request.user,action_type='user_activation_changed',details=json.dumps({'user_id':user.pk,'was_active':previous,'is_active':user.is_active}))
    messages.success(request,ui('%(account)s is now active.' if user.is_active else '%(account)s is now inactive.') % {'account':user.email or user.username})
    return return_to_list(request,'/admin/users/',('active','inactive'))


@admin_required
def admin_user_delete(request, user_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    with transaction.atomic():
        user = get_object_or_404(get_user_model().objects.select_for_update(), pk=user_id, is_staff=False)
        label = user.email or user.username
        AdminLog.objects.create(admin_user=request.user,action_type='user_deleted',details=json.dumps({'user_id':user.pk,'account':label}))
        user.delete()
    messages.success(request,ui('%(account)s was deleted.') % {'account':label})
    return return_to_list(request,'/admin/users/',('active','inactive'))


@admin_required
def admin_history_view(request):
    """Validated global history with server-side pagination and stable ordering."""
    sessions_qs=DetectionSession.objects.select_related('user','result','result__disease','result__disease__species')
    from_date=request.GET.get('from_date','').strip()[:32]
    to_date=request.GET.get('to_date','').strip()[:32]
    query=request.GET.get('q','').strip()[:200]
    date_error=''
    try:
        start=parse_date(from_date) if from_date else None
        end=parse_date(to_date) if to_date else None
        if (from_date and start is None) or (to_date and end is None) or (start and end and start>end):raise ValueError()
    except (ValueError,TypeError):
        start=end=None;date_error='Enter valid dates, with the start date before the end date.'
    if start:sessions_qs=sessions_qs.filter(created_at__date__gte=start)
    if end:sessions_qs=sessions_qs.filter(created_at__date__lte=end)
    if query:sessions_qs=sessions_qs.filter(Q(result__disease__disease_name__icontains=query)|Q(result__analysis_json__disease_name__icontains=query)|Q(user__email__icontains=query)|Q(user__first_name__icontains=query))
    page=Paginator(sessions_qs.order_by('-created_at','-pk'),20).get_page(request.GET.get('page'))
    return render(request,'admin_panel/history.html',{'sessions':page,'page_obj':page,'from_date':from_date,'to_date':to_date,'query':query,'date_error':date_error,
        'filter_query':urlencode({k:v for k,v in [('from_date',from_date),('to_date',to_date),('q',query)] if v})},status=400 if date_error else 200)



@admin_required
def admin_reports_view(request):
    """Compatibility entry point for the database-backed administrator report list."""
    from .admin_workspace import report_list
    return report_list(request)



@admin_required
def admin_feedback_view(request):
    """Admin Feedback Review with Real Database Rating Stats."""
    if request.method=='POST':
        if not str(request.POST.get('feedback_id','')).isdigit():return JsonResponse({'error':'Invalid feedback record.'},status=400)
        status=request.POST.get('status')
        if status not in dict(Feedback.STATUSES):
            return JsonResponse({'error':'Invalid feedback status.'},status=400)
        with transaction.atomic():
            feedback=get_object_or_404(Feedback.objects.select_for_update(),pk=request.POST.get('feedback_id'))
            previous=feedback.status
            if previous!=status:
                feedback.status=status;feedback.save(update_fields=['status'])
                AdminLog.objects.create(admin_user=request.user,action_type='feedback_updated',details=json.dumps({'feedback_id':feedback.pk,'previous_status':previous,'status':status}))
        return return_to_list(request,'/admin/feedback/',tuple(dict(Feedback.STATUSES)))
    feedbacks=Feedback.objects.select_related('user','session').order_by('-submitted_at','-pk')
    if request.GET.get('record','').isdigit():feedbacks=feedbacks.filter(pk=request.GET['record'])
    query=request.GET.get('q','').strip()[:200];status=request.GET.get('status','')
    if query:feedbacks=feedbacks.filter(Q(comments__icontains=query)|Q(user__email__icontains=query)|Q(session__result__analysis_json__disease_name__icontains=query))
    if status in dict(Feedback.STATUSES):feedbacks=feedbacks.filter(status=status)
    feedbacks,dates=date_filter(feedbacks,'submitted_at',request.GET)
    average=feedbacks.aggregate(avg=Avg('rating'))['avg'] or 0
    page=Paginator(feedbacks,20).get_page(request.GET.get('page'))
    return render(request,'admin_panel/feedback.html',{'feedbacks':page,'page_obj':page,'total_feedback':page.paginator.count,'query':query,'status_filter':status,**dates,
        'filter_query':urlencode({k:v for k,v in [('q',query),('status',status),('from_date',dates['from_date']),('to_date',dates['to_date'])] if v}),
        'avg_rating':round(average,1),'feedback_statuses':Feedback.STATUSES},status=400 if dates['date_error'] else 200)



@admin_required
@sensitive_post_parameters('current_password','new_password','confirm_password')
def admin_profile(request):
    if request.method=='POST':
        action=request.POST.get('action')
        if action=='profile':
            name=request.POST.get('name','').strip();email=request.POST.get('email','').strip().lower()
            parts=name.split(' ',1)
            first=parts[0];last=parts[1] if len(parts)>1 else ''
            try:
                validate_email(email)
                if not name or len(first)>150 or len(last)>150 or len(email)>150:raise ValidationError('Invalid profile.')
                if get_user_model().objects.exclude(pk=request.user.pk).filter(Q(username__iexact=email)|Q(email__iexact=email)).exists():
                    raise ValidationError('Email already used.')
                with transaction.atomic():
                    user=get_user_model().objects.select_for_update().get(pk=request.user.pk)
                    before={key:getattr(user,key) for key in ('first_name','last_name','email','username')}
                    user.first_name=first;user.last_name=last;user.email=email;user.username=email
                    after={key:getattr(user,key) for key in before}
                    if before!=after:
                        user.save(update_fields=list(before))
                        AdminLog.objects.create(admin_user=user,action_type='admin_profile_updated',details=json.dumps({'before':before,'after':after}))
                messages.success(request,'Administrator profile updated successfully.')
            except (ValidationError,IntegrityError):
                messages.error(request,'Enter a valid name and a unique email address.')
        elif action=='password':
            form=PasswordChangeForm(request.user,{'old_password':request.POST.get('current_password',''),'new_password1':request.POST.get('new_password',''),'new_password2':request.POST.get('confirm_password','')})
            if form.is_valid():
                with transaction.atomic():
                    user=form.save()
                    AdminLog.objects.create(admin_user=user,action_type='admin_password_changed',details='Administrator changed their password.')
                update_session_auth_hash(request,user)
                messages.success(request,'Password updated successfully.')
            else:
                for errors in form.errors.values():
                    for message in errors:messages.error(request,str(message))
        else:messages.error(request,'Invalid profile action.')
        target=request.POST.get('next','/admin/profile/')
        return redirect(target if target in {'/admin/profile/','/admin/settings/'} else '/admin/profile/')
    return render(request,'admin_panel/profile.html')



@admin_required
def admin_models_view(request):
    """Actual model inventory with explicitly scoped, recorded scan timings."""
    import math
    from collections import Counter
    models_display=get_registered_models_metadata()
    repeated=Counter(item['model_name'] for item in models_display)
    for item in models_display:
        if repeated[item['model_name']]>1:
            item['usage_count']=None
        else:
            item['usage_count']=DetectionResult.objects.filter(
                Q(model__model_name=item['model_name'])|
                Q(analysis_json__detecting_model=item['model_name'])|
                Q(analysis_json__model_name=item['model_name'])).count()
    timings=[]
    for analysis in DetectionResult.objects.order_by('-detected_at','-pk').values_list('analysis_json',flat=True)[:200]:
        data=analysis if isinstance(analysis,dict) else {}
        saved=data.get('timings_seconds')
        value=saved.get('detection_and_annotation') if isinstance(saved,dict) else None
        if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0:
            timings.append(value*1000)
    inspected=[item for item in models_display if item['metadata_inspected']]
    available_names={item['model_name'] for item in models_display}
    unavailable=AIModel.objects.exclude(model_name__in=available_names)
    missing_records=list(unavailable.filter(is_active=True).values_list('model_name',flat=True))
    retired_records=list(unavailable.filter(is_active=False).values_list('model_name',flat=True))
    return render(request,'admin_panel/models.html',{
        'models':models_display,'total_models':len(models_display),
        'loaded_models':sum(item['is_loaded'] for item in models_display),
        'inspected_models':len(inspected),
        'total_classes':len({label for item in inspected for label in item['classes']}),
        'total_crops':len({crop for item in inspected for crop in item['crops']}),
        'processing_time_ms':sum(timings)/len(timings) if timings else None,
        'timing_sample_count':len(timings),'missing_records':missing_records,'retired_records':retired_records,
    })



def logout_view(request):
    django_logout(request)
    response = redirect("/")
    response.delete_cookie(USER_COOKIE)
    return response


@user_required
def user_videos_view(request):
    from .video_search import vocabulary
    return render(request, 'user/videos.html', {
        'video_initial_query': request.GET.get('q', ''),
        'video_search_vocabulary': vocabulary(),
        'video_search_min_length': settings.YOUTUBE_SEARCH_MIN_LENGTH,
        'video_search_debounce_ms': settings.YOUTUBE_SEARCH_DEBOUNCE_MS,
    })
