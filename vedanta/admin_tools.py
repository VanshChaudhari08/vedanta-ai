"""Read-only audit log browsing for administrators."""
from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import render
from django.core.paginator import Paginator
from django.utils.http import urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .views import admin_required
from .models import AdminLog
from .templatetags.ui_language import translate_ui as ui, admin_action

class AuditFilters(forms.Form):
    q=forms.CharField(max_length=200,required=False,label='Search audit logs')
    actor=forms.ModelChoiceField(queryset=get_user_model().objects.none(),required=False,label='Administrator')
    action=forms.CharField(max_length=150,required=False,label='Action')
    from_date=forms.DateField(required=False,label='From date',widget=forms.DateInput(attrs={'type':'date'}))
    to_date=forms.DateField(required=False,label='To date',widget=forms.DateInput(attrs={'type':'date'}))
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['action']=forms.ChoiceField(required=False,label='Action',choices=[('',ui('All actions'))]+[(code,admin_action(code)) for code in AdminLog.objects.order_by('action_type').values_list('action_type',flat=True).distinct()])
        self.fields['actor'].queryset=get_user_model().objects.filter(pk__in=AdminLog.objects.values('admin_user_id')).order_by('username')
        for field in self.fields.values():field.widget.attrs['class']='form-select' if isinstance(field.widget,forms.Select) else 'form-control'
    def clean(self):
        data=super().clean()
        if data.get('from_date') and data.get('to_date') and data['from_date']>data['to_date']:
            raise forms.ValidationError('Enter valid dates, with the start date before the end date.')
        return data

@admin_required
@never_cache
@require_GET
def audit_logs(request):
    form=AuditFilters(request.GET)
    logs=AdminLog.objects.select_related('admin_user').order_by('-timestamp','-pk')
    valid=form.is_valid()
    if valid:
        data=form.cleaned_data
        if data['q']:logs=logs.filter(Q(details__icontains=data['q'])|Q(admin_user__email__icontains=data['q']))
        if data['actor']:logs=logs.filter(admin_user=data['actor'])
        if data['action']:logs=logs.filter(action_type=data['action'])
        if data['from_date']:logs=logs.filter(timestamp__date__gte=data['from_date'])
        if data['to_date']:logs=logs.filter(timestamp__date__lte=data['to_date'])
    else:logs=logs.none()
    page=Paginator(logs,25).get_page(request.GET.get('page'))
    query={key:request.GET.get(key,'') for key in form.fields if request.GET.get(key)}
    return render(request,'admin_panel/audit_logs.html',{'audit_form':form,'logs':page,'page_obj':page,'filter_query':urlencode(query)},status=200 if valid else 400)
