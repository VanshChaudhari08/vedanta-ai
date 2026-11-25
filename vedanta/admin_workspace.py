"""Staff-only scan inspection, diagnostic report actions, and platform settings."""
import re
from urllib.parse import urlencode
from django import forms
from django.conf import settings
from django.utils import translation
from .templatetags.ui_language import translate_ui
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from django.views.decorators.clickjacking import xframe_options_sameorigin
from .models import DiagnosticReport,DetectionResult,DetectionSession,PlatformSettings,AdminLog
from .views import admin_required
from . import reports
from .guidance_localization import localized_guidance
from .treatments import without_treatment

class PlatformSettingsForm(forms.ModelForm):
    class Meta:
        model=PlatformSettings
        fields=('support_email','default_language','max_upload_mb')
        labels={'support_email':'Support email','default_language':'Default language','max_upload_mb':'Maximum file size'}


def report_query():
    return DiagnosticReport.objects.filter(deleted_at__isnull=True).select_related('user','result','result__session','result__session__user','result__disease','result__disease__species','result__model')


def report_context(request,report):
    return {**reports.attach_videos(reports.report_payload(report,localize=True,include_treatments=False),request),'admin_workspace':True}


@admin_required
@never_cache
@require_GET
def scan_detail(request,session_id):
    result=get_object_or_404(DetectionResult.objects.select_related('session','disease','disease__species','model'),session_id=session_id)
    data=without_treatment(result.analysis_json)
    data.update(confidence_score=result.confidence_score,affected_percentage=result.affected_percentage, severity=result.severity or data.get("severity") or "Unknown")
    data.setdefault('disease_name',result.disease.disease_name if result.disease else 'Inconclusive')
    data.setdefault('species',result.disease.species.common_name if result.disease and result.disease.species else 'Crop')
    data.setdefault('model_name',result.model.model_name if result.model else 'Vedanta AI Vision')
    data.setdefault('annotated_image_path',result.session.image_path)
    report=report_query().filter(result=result).first()
    return render(request,'admin_panel/scan_detail.html',{'result_data':localized_guidance(data),'admin_inspection':True,'admin_report':report,'scan_session':result.session,
        'report_export_url':reverse('admin_report_download',args=[report.pk]) if report else ''})


@admin_required
@never_cache
@require_POST
def guest_scan_delete(request,session_id):
    from .private_uploads import scan_images, delete_images_after_commit
    with transaction.atomic():
        scan=get_object_or_404(DetectionSession.objects.select_for_update(),pk=session_id,user__isnull=True)
        images=scan_images(DetectionSession.objects.filter(pk=scan.pk))
        scan.delete()
        AdminLog.objects.create(admin_user=request.user,action_type='guest_scan_deleted',details=f'Guest scan {session_id} and linked records deleted.')
        delete_images_after_commit(images)
    messages.success(request,translate_ui('Guest scan and its saved information deleted.'))
    filters={key:request.POST.get('_return_'+key,'').strip()[:200] for key in ('q','from_date','to_date','page')}
    query=urlencode({key:value for key,value in filters.items() if value})
    return redirect(reverse('admin_history')+('?' + query if query else ''))


@admin_required
@never_cache
@require_POST
def scan_delete(request,session_id):
    from .private_uploads import scan_images, delete_images_after_commit
    with transaction.atomic():
        scan=get_object_or_404(DetectionSession.objects.select_for_update(),pk=session_id)
        images=scan_images(DetectionSession.objects.filter(pk=scan.pk))
        scan.delete()
        AdminLog.objects.create(admin_user=request.user,action_type='scan_deleted',details=f'Scan {session_id} and linked records deleted.')
        delete_images_after_commit(images)
    messages.success(request,translate_ui('Scan and its saved information deleted.'))
    filters={key:request.POST.get('_return_'+key,'').strip()[:200] for key in ('q','from_date','to_date','page')}
    query=urlencode({key:value for key,value in filters.items() if value})
    return redirect(reverse('admin_history')+('?' + query if query else ''))


@admin_required
@never_cache
@require_POST
def history_clear(request):
    from .private_uploads import scan_images, delete_images_after_commit
    from django.http import HttpResponseBadRequest
    if request.POST.get('confirm') != 'clear_all_history':
        return HttpResponseBadRequest(translate_ui('Confirm clearing all scan history.'))
    with transaction.atomic():
        ids=list(DetectionSession.objects.select_for_update().values_list('pk',flat=True))
        scans=DetectionSession.objects.filter(pk__in=ids)
        images=scan_images(scans)
        scans.delete()
        AdminLog.objects.create(admin_user=request.user,action_type='history_cleared',details=f'Deleted {len(ids)} saved scans and linked records; user accounts retained.')
        delete_images_after_commit(images)
    messages.success(request,translate_ui('All saved scan history has been cleared. User accounts are unchanged.'))
    return redirect('admin_history')


@admin_required
@never_cache
@require_GET
def report_list(request):
    reports.ensure_reports(request,DetectionResult.objects.filter(session__status='Completed'))
    query=report_query();q=request.GET.get('q','').strip()[:200]
    start_text=request.GET.get('from_date','').strip();end_text=request.GET.get('to_date','').strip();error=''
    try:
        start=parse_date(start_text) if start_text else None;end=parse_date(end_text) if end_text else None
        if (start_text and not start) or (end_text and not end) or (start and end and start>end):raise ValueError()
    except (ValueError,TypeError):start=end=None;error='Enter valid dates, with the start date before the end date.'
    if start:query=query.filter(generated_at__date__gte=start)
    if end:query=query.filter(generated_at__date__lte=end)
    if q:
        search=Q(user__email__icontains=q)|Q(result__session__user__email__icontains=q)|Q(result__analysis_json__disease_name__icontains=q)|Q(result__disease__disease_name__icontains=q)
        match=re.fullmatch(r'(?:V-\d{4}-)?(\d+)',q)
        if match:search|=Q(pk=int(match[1]))
        query=query.filter(search)
    state=request.GET.get('status','')
    if state=='pending':query=query.filter(result__analysis_json__guidance_source__in=['pending','loading'])
    elif state=='ready':query=query.filter(Q(result__analysis_json__guidance_source__isnull=True)|~Q(result__analysis_json__guidance_source__in=['pending','loading']))
    page=Paginator(query.order_by('-generated_at','-pk'),20).get_page(request.GET.get('page'))
    context={'reports':[reports.report_payload(item,include_treatments=False) for item in page],'page_obj':page,'query':q,'status_filter':state,'from_date':start_text,'to_date':end_text,'date_error':error,
        'filter_query':urlencode({key:value for key,value in [('q',q),('status',state),('from_date',start_text),('to_date',end_text)] if value})}
    return render(request,'admin_panel/reports.html',context,status=400 if error else 200)


@admin_required
@never_cache
@require_GET
def report_detail(request,report_id):
    report=get_object_or_404(report_query(),pk=report_id)
    return reports.private(render(request,'user/report_detail.html',{**report_context(request,report),'print_report':request.GET.get('print')=='1'}))


@admin_required
@never_cache
@require_http_methods(['GET','POST'])
@xframe_options_sameorigin
def report_download(request,report_id):
    report=get_object_or_404(report_query(),pk=report_id)
    if request.POST.get('format')=='print':
        payload=report_context(request,report)
        if payload['guidance_pending'] or payload.get('translation_notice'):
            from django.http import HttpResponse
            return reports.private(HttpResponse('Report information is still loading. Please wait before exporting.',status=409))
        return reports.private(render(request,'user/report_detail.html',{**payload,'print_report':True}))
    return reports.download(request,report,include_treatments=False)


@admin_required
@never_cache
@require_POST
def report_delete(request,report_id):
    with transaction.atomic():
        report=get_object_or_404(report_query().select_for_update(of=('self',)),pk=report_id)
        report.deleted_at=timezone.now();report.save(update_fields=['deleted_at'])
        AdminLog.objects.create(admin_user=request.user,action_type='report_deleted',details=f'Report {report.pk}; scan {report.result.session_id} retained.')
    messages.success(request,'Report removed. The original scan has been retained.')
    return redirect('admin_reports')


@admin_required
@never_cache
@require_http_methods(['GET','POST'])
def settings_view(request):
    current=getattr(request,'platform_settings',None) or PlatformSettings.load()
    form=PlatformSettingsForm(request.POST if request.method=='POST' else None,instance=current)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            form.save()
            AdminLog.objects.create(admin_user=request.user,action_type='platform_settings_updated',details='Updated: '+', '.join(form.changed_data))
        language=form.cleaned_data['default_language']
        translation.activate(language)
        messages.success(request,translate_ui('Platform settings saved successfully.'))
        response=redirect('admin_settings')
        response.set_cookie(settings.LANGUAGE_COOKIE_NAME,language,max_age=settings.LANGUAGE_COOKIE_AGE,
            path=settings.LANGUAGE_COOKIE_PATH,domain=settings.LANGUAGE_COOKIE_DOMAIN,
            secure=settings.LANGUAGE_COOKIE_SECURE,httponly=settings.LANGUAGE_COOKIE_HTTPONLY,samesite=settings.LANGUAGE_COOKIE_SAMESITE)
        return response
    return render(request,'admin_panel/settings.html',{'settings_form':form},status=400 if request.method=='POST' else 200)
