"""Validated date filtering and safe navigation for paginated administrator lists."""
from django.utils.dateparse import parse_date
from django.http import HttpResponseRedirect
from urllib.parse import urlencode

def date_filter(query,field,params):
    start_text=params.get('from_date','').strip()[:32];end_text=params.get('to_date','').strip()[:32];error=''
    try:
        start=parse_date(start_text) if start_text else None;end=parse_date(end_text) if end_text else None
        if (start_text and start is None) or (end_text and end is None) or (start and end and start>end):raise ValueError()
    except (ValueError,TypeError):
        start=end=None;query=query.none();error='Enter valid dates, with the start date before the end date.'
    if start:query=query.filter(**{field+'__date__gte':start})
    if end:query=query.filter(**{field+'__date__lte':end})
    return query,{'from_date':start_text,'to_date':end_text,'date_error':error}

def return_to_list(request,path,statuses):
    params={key:request.POST.get('_return_'+key,'')[:200] for key in ('q','status','page','from_date','to_date')}
    if params['status'] not in statuses:params['status']=''
    if not params['page'].isdigit():params['page']=''
    suffix=urlencode({k:v for k,v in params.items() if v})
    return HttpResponseRedirect(path+('?' + suffix if suffix else ''))
