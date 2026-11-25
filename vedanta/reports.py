"""Real, access-controlled report listing, preview and on-demand PDF downloads."""
from io import BytesIO
from functools import lru_cache
import logging
from pathlib import Path
import re
from urllib.parse import quote
from xml.sax.saxutils import escape

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import F
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_http_methods
from django.core import signing
from django.views.decorators.clickjacking import xframe_options_sameorigin

from .models import DetectionResult, DiagnosticReport
from .treatments import treatment_guidance, without_treatment
from .templatetags.ui_language import translate_ui as ui
from .views import user_required

logger = logging.getLogger(__name__)


def owned_results(request):
    results=DetectionResult.objects.filter(session__status='Completed')
    if request.user.is_authenticated:
        return results.filter(session__user=request.user)
    return results.none()


def owned_reports(request):
    return DiagnosticReport.objects.filter(result__in=owned_results(request),deleted_at__isnull=True).select_related(
        'result','result__session','result__disease','result__disease__species','result__model')


def ensure_reports(request, results=None):
    """Backfill report metadata for existing owned scans; never generate PDFs here."""
    missing=(owned_results(request) if results is None else results).filter(report__isnull=True).values_list('pk','session__user_id')
    pending=[]
    for result_id,user_id in missing.iterator(chunk_size=200):
        pending.append(DiagnosticReport(result_id=result_id,user_id=user_id))
        if len(pending)>=200:
            DiagnosticReport.objects.bulk_create(pending,ignore_conflicts=True);pending=[]
    if pending:DiagnosticReport.objects.bulk_create(pending,ignore_conflicts=True)


def safe_image(path):
    """Resolve private scan images or public demonstration images for PDF generation."""
    if not isinstance(path, str):
        return None
    if path.startswith('/scan-images/'):
        from .private_uploads import image_path
        try:
            candidate = image_path(path)
        except ValueError:
            return None
    elif path.startswith('/static/images/'):
        base = (Path(settings.BASE_DIR) / 'static/images').resolve()
        candidate = (Path(settings.BASE_DIR) / path.lstrip('/')).resolve()
        if not candidate.is_relative_to(base):
            return None
    else:
        return None
    return candidate if candidate.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp') and candidate.is_file() else None



def items(value):
    if isinstance(value,(list,tuple)):return [text for v in value for text in items(v)]
    if isinstance(value,dict):return [text for k,v in value.items() for text in [str(k),*items(v)]]
    if isinstance(value,str) and value.strip():return [value]
    return []


def report_payload(report, localize=False, include_treatments=True):
    result=report.result
    analysis=treatment_guidance(result) if include_treatments else without_treatment(result.analysis_json)
    if localize:
        from .guidance_localization import localized_guidance
        analysis=localized_guidance(analysis)
    disease=result.disease
    data={
        'disease_name':analysis.get('disease_name') or (disease.disease_name if disease else 'Unconfirmed'),
        'species':analysis.get('species') or (disease.species.common_name if disease and disease.species else 'Not recorded'),
        'scientific_name':analysis.get('scientific_name') or (disease.scientific_name if disease else '') or 'Not confirmed / Not available',
        'display_disease_name':analysis.get('display_disease_name',''),
        'confidence_score':result.confidence_score,'affected_percentage':result.affected_percentage,
        'severity':result.severity or analysis.get('severity') or 'Unknown',
        'model_name':analysis.get('model_name') or analysis.get('detecting_model') or (result.model.model_name if result.model else '') or 'Not recorded',
        'symptoms':items(analysis.get('symptoms')),'causes':items(analysis.get('causes')),
        'organic_treatment':analysis.get('organic_treatment') or '',
        'chemical_treatment':analysis.get('chemical_treatment') or '',
        'fertilizer':analysis.get('fertilizer') or '', 'prevention':items(analysis.get('prevention')),
        'application_guide': analysis.get('application_guide') or '',
    }
    pending=analysis.get('guidance_source') in ('pending','loading')
    # Pending guidance placeholders are not a scientific name or care recommendation.
    if pending:data['scientific_name']='Not confirmed / Not available'
    image=safe_image(analysis.get('annotated_image_path'))
    if not image and '/annotated/' in str(result.session.image_path):image=safe_image(result.session.image_path)
    image_url=(analysis.get('annotated_image_path') or result.session.image_path) if image else ''
    code=f"V-{report.generated_at.year}-{report.pk:06d}"
    return {'report':report,'code':code,'data':data,'image_path':image,'image_url':image_url,
        'guidance_pending':pending,'scan_time':result.session.created_at,'generated_time':timezone.now(),
        'disclaimer':'Based on the predicted condition; not confirmed by laboratory testing.',
        'category':analysis.get('category',''),'translation_notice':analysis.get('translation_notice',''),
        'sections':[
            ('1. Symptoms',data['symptoms']+(['Possible Causes']+data['causes'] if data['causes'] else [])),
            *([('2. Organic Treatment',items(data['organic_treatment'])),
               ('3. Chemical Treatment',items(data['chemical_treatment'])),
               ('4. Fertilizer & Nutrition',items(data['fertilizer'])),
               ('5. Prevention Checklist',data['prevention'])] if include_treatments else []),
            *([('Application Guide', items(data['application_guide']))] if data['application_guide'] else []),
        ]}


def private(response):
    response['Cache-Control']='private, no-store'
    response['X-Robots-Tag']='noindex, nofollow'
    return response


def report_list(request):
    ensure_reports(request)
    query=owned_reports(request)
    from_date=request.GET.get('from_date','').strip();to_date=request.GET.get('to_date','').strip()
    error=''
    try:
        start=parse_date(from_date) if from_date else None
        end=parse_date(to_date) if to_date else None
        if (from_date and start is None) or (to_date and end is None):raise ValueError()
        if start and end and start>end:raise ValueError()
    except (ValueError,TypeError):
        start=end=None;error='Enter valid dates, with the start date before the end date.'
    if start:query=query.filter(generated_at__date__gte=start)
    if end:query=query.filter(generated_at__date__lte=end)
    page=Paginator(query.order_by('-generated_at','-pk'),12).get_page(request.GET.get('page'))
    from urllib.parse import urlencode
    return private(render(request,'user/reports.html',{
        'reports':[report_payload(report) for report in page], 'page_obj':page,
        'from_date':from_date,'to_date':to_date,'date_error':error,
        'filter_query':urlencode({k:v for k,v in [('from_date',from_date),('to_date',to_date)] if v}),
    },status=400 if error else 200))


@user_required
@require_GET
def report_detail(request,report_id):
    report=get_object_or_404(owned_reports(request),pk=report_id)
    return private(render(request,'user/report_detail.html',{**attach_videos(report_payload(report,localize=True),request),'print_report':request.GET.get('print')=='1'}))


@lru_cache(maxsize=4)
def pdf_font(configured):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import reportlab
    candidates=[Path(configured)] if configured else [
        Path('C:/Windows/Fonts/Nirmala.ttc'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
        Path(reportlab.__file__).parent/'fonts/Vera.ttf',
    ]
    path=next((p for p in candidates if p.is_file()),None)
    if path is None:raise ValueError('Report font is unavailable')
    import hashlib
    name='VedantaReport'+hashlib.sha256(str(path).encode()).hexdigest()[:8]
    pdfmetrics.registerFont(TTFont(name,str(path),subfontIndex=0))
    pdfmetrics.registerFontFamily(name,normal=name,bold=name,italic=name,boldItalic=name)
    return name


def attach_videos(payload, request):
    from .youtube import cache, normalize, recommendation_identity
    data=payload['data']
    try:
        crop,disease,language=normalize(data.get('species',''),data['disease_name'],getattr(request,'LANGUAGE_CODE','en'))
    except ValueError:
        payload.update(videos=[],video_token='',video_notice='Crop or condition unavailable')
        return payload
    token=request.POST.get('video_token','') if request.method=='POST' else ''
    if token:
        snapshot=signing.loads(token,salt='diagnosis-report-videos',max_age=86400)
        if normalize(snapshot['crop'],snapshot['disease'],language)[:2] != (crop,disease):
            raise ValueError('Video snapshot does not match this diagnosis')
    else:
        try:
            from .youtube import normalize_scientific_name
            scientific_name=normalize_scientific_name(data.get('scientific_name',''))
            snapshot=cache().get('videos:'+recommendation_identity(crop,disease,language,
                              scientific_name=scientific_name)) or {}
        except Exception:
            snapshot={}
    videos=snapshot.get('videos',[])
    for video in videos:
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}',str(video.get('videoId',''))):raise ValueError('Invalid video link')
    payload['videos']=[dict(v,url='https://www.youtube.com/watch?v='+v['videoId']) for v in videos]
    payload['video_token']=signing.dumps(snapshot,salt='diagnosis-report-videos',compress=True) if videos else ''
    payload['video_notice']=snapshot.get('matchScope','').replace('_',' ')
    return payload


def build_pdf(payload):
    """Selectable, shaped text and original image pixels; natural A4 pagination."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Image,Table,TableStyle
    from PIL import Image as PILImage
    font=pdf_font(getattr(settings,'REPORT_PDF_FONT',''))
    from reportlab.pdfbase import pdfmetrics
    import unicodedata
    required=[str(v) for v in payload['data'].values()] + [v for _,values in payload['sections'] for v in values] + [str(v) for video in payload.get('videos',[]) for v in video.values()]
    cmap=pdfmetrics.getFont(font).face.charToGlyph
    def variation_selector(char):
        return 0xFE00<=ord(char)<=0xFE0F or 0xE0100<=ord(char)<=0xE01EF
    # Emoji presentation selectors are invisible formatting, not missing language glyphs.
    if any(ord(c) not in cmap for value in required for c in value if ord(c)>127 and not variation_selector(c) and unicodedata.category(c).startswith(('L','M'))):
        raise RuntimeError('Configured PDF font does not support the report language')
    body=ParagraphStyle('body',fontName=font,fontSize=10.5,leading=16,spaceAfter=7,shaping=1,textColor=colors.HexColor('#25362d'),splitLongWords=True)
    heading=ParagraphStyle('heading',parent=body,fontSize=13,leading=19,spaceBefore=14,spaceAfter=7,keepWithNext=True,textColor=colors.HexColor('#176b4d'))
    title=ParagraphStyle('title',parent=heading,fontSize=20,leading=26)
    small=ParagraphStyle('small',parent=body,fontSize=8.5,leading=12)
    def paragraph(value,style=body):
        text=re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',str(value))
        text=''.join(c for c in text if not variation_selector(c))
        return Paragraph(escape(text).replace('\n','<br/>'),style)
    buf=BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=45,rightMargin=45,topMargin=43,bottomMargin=64,title='Vedanta AI Vision Diagnostic Report',author='Vedanta AI Vision')
    data=payload['data']
    story=[paragraph('Vedanta.ai',title),paragraph(ui('AI SCAN COMPLETE'),small),paragraph(ui('Detection Result & Diagnostic Guidance'),heading),
        paragraph(ui(payload.get('disclaimer','Based on the predicted condition; not confirmed by laboratory testing.')),small)]
    if payload.get('translation_notice'):story.append(paragraph(ui(payload['translation_notice']),small))
    logo=Path(__file__).resolve().parent.parent/'static/icons/plant_logo.svg'
    if logo.is_file():
        import resvg_py
        raster=resvg_py.svg_to_bytes(svg_path=str(logo),width=256,height=256,skip_system_fonts=True)
        brand=Table([[Image(BytesIO(raster),width=34,height=34),paragraph('Vedanta.ai',title)]],colWidths=[44,doc.width-44],hAlign='LEFT')
        brand.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),0),('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
        brand.keepWithNext=True
        story[0]=brand
    story.append(paragraph(ui('Diagnosis Summary'),heading))
    summary=[('Diagnosed Condition',data.get('display_disease_name') or data['disease_name']),('Crop',data['species']),('Scientific Name',data['scientific_name']),('Prediction Confidence',str(data['confidence_score'])+'%'),('Estimated Leaf Affected Area',str(data['affected_percentage'])+'%'),('Severity',data['severity'])]
    if payload.get('category'):summary.append(('Category',payload['category']))
    table=Table([[paragraph(ui(k),small),paragraph(ui(v))] for k,v in summary],colWidths=[doc.width*.38,doc.width*.62],splitInRow=1)
    table.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,-1),.3,colors.HexColor('#dce7df')),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
    story.append(table)
    story.append(paragraph(ui('AI-Annotated Plant Image'),heading))
    if payload['image_path']:
        with PILImage.open(payload['image_path']) as original:
            width,height=original.size
        scale=min(doc.width/width,205/height)
        story.append(Image(str(payload['image_path']),width=width*scale,height=height*scale))
    else:story.append(paragraph(ui('Annotated image unavailable.')))
    for label,values in payload['sections']:
        story.append(paragraph(ui(label),heading))
        for value in values or [ui('Information unavailable.')]:
            story.append(paragraph(('[ ] ' if label.startswith('5.') else '')+ui(value)))
    story.append(paragraph(ui('6. Recommended YouTube Videos'),heading))
    if payload.get('video_notice'):story.append(paragraph(ui('Recommendation scope')+': '+ui(payload['video_notice']),small))
    for index,video in enumerate(payload.get('videos',[]),1):
        story.append(paragraph(str(index)+'. '+video['title'],heading))
        for field,label in [('channelTitle','Channel'),('category','Category'),('publishedAt','Published'),('duration','Duration')]:
            if video.get(field):story.append(paragraph(ui(label)+': '+(ui(video[field]) if field=='category' else str(video[field])),small))
        url=video['url']
        story.append(Paragraph('<link href="'+escape(url,{'"':'&quot;'})+'" color="#176b4d">'+escape(url)+'</link>',body))
    if not payload.get('videos'):story.append(paragraph(ui('YouTube recommendations unavailable at report generation.')))
    def footer(canvas,document):
        canvas.saveState()
        background=Path(__file__).resolve().parent.parent/'static/images/Faint Mint Leaf Watermark Page.png'
        if background.is_file():canvas.drawImage(str(background),0,0,width=A4[0],height=A4[1])
        canvas.setStrokeColor(colors.HexColor('#dce7df'));canvas.line(45,49,A4[0]-45,49)
        canvas.setFont(font,8);canvas.setFillColor(colors.HexColor('#475569'))
        credit=paragraph(ui('Generated by Vedanta AI Vision'),small);credit.wrapOn(canvas,400,20);credit.drawOn(canvas,45,33)
        page_style=ParagraphStyle('page',parent=small,alignment=2)
        page_number=paragraph(ui('Page')+' '+str(document.page),page_style);page_number.wrapOn(canvas,65,20);page_number.drawOn(canvas,A4[0]-110,33)
        notice=paragraph(ui('AI-assisted prediction; not a laboratory-confirmed diagnosis.'),small);notice.wrapOn(canvas,doc.width,24);notice.drawOn(canvas,45,19);canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return buf.getvalue()


def download(request,report, *, include_treatments=True):
    try:
        payload=attach_videos(report_payload(report,localize=True,include_treatments=include_treatments),request)
        if payload.get('translation_notice'):
            return private(HttpResponse(ui('The selected-language report is not ready. Please retry in a moment.'),status=503))
        if payload['guidance_pending']:
            return private(HttpResponse('Guidance is still loading. Wait for completion before exporting.',status=409))
        if request.POST.get('format')=='print':
            return private(render(request,'user/report_detail.html',{**payload,'print_report':True}))
        content=build_pdf(payload)
    except (signing.BadSignature, ValueError, KeyError, TypeError) as exc:
        if request.POST.get('video_token'):
            return private(HttpResponse('The video export snapshot is invalid or expired. Reload the diagnosis and try again.',status=400))
        logger.error('Report PDF failed type=%s',type(exc).__name__)
        return private(HttpResponse('The PDF could not be generated. Open the report and use Print instead.',status=503))
    except Exception as exc:
        logger.error('Report PDF failed type=%s',type(exc).__name__)
        return private(HttpResponse(ui('The PDF could not be generated. Open the report and use Print instead.'),status=503,content_type='text/plain; charset=utf-8'))
    DiagnosticReport.objects.filter(pk=report.pk).update(download_count=F('download_count')+1)
    response=HttpResponse(content,content_type='application/pdf')
    response['Content-Disposition']=f'attachment; filename="Vedanta_AI_Vision_Diagnostic_Report_{timezone.localdate().isoformat()}.pdf"'
    response['X-Content-Type-Options']='nosniff'
    return private(response)


@user_required
@require_http_methods(['GET','POST'])
@xframe_options_sameorigin
def report_download(request,report_id):
    return download(request,get_object_or_404(owned_reports(request),pk=report_id))


@user_required
@require_http_methods(['GET','POST'])
@xframe_options_sameorigin
def report_scan_download(request,session_id):
    report=get_object_or_404(owned_reports(request),result__session_id=session_id)
    return download(request,report)
