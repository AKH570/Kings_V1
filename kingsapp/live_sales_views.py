from datetime import date
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .sales_portal import PortalClient, PortalError


@login_required(login_url='login')
@require_GET
@never_cache
def live_sales(request):
    return render(request, 'kings/live_sales.html', {
        'today': timezone.localdate(timezone=ZoneInfo('Asia/Dhaka')).isoformat(),
    })


@login_required(login_url='login')
@require_GET
@never_cache
def live_sales_data(request):
    today = timezone.localdate(timezone=ZoneInfo('Asia/Dhaka'))
    try:
        report_date = date.fromisoformat(request.GET.get('date', today.isoformat()))
        if report_date > today:
            raise ValueError
    except ValueError:
        return JsonResponse({'error': 'Choose a valid date on or before today.'}, status=400)
    key = 'kings:portal:daily:' + report_date.isoformat()
    result = cache.get(key)
    if result is not None:
        return JsonResponse(result)
    # Cache failures too, so repeated refreshes do not repeatedly attempt login.
    error = cache.get(key + ':error')
    if error:
        return JsonResponse({'error': error}, status=503)
    if not cache.add(key + ':lock', True, timeout=60):
        return JsonResponse({'error': 'The report is being refreshed. Please try again shortly.'}, status=503)
    try:
        result = PortalClient().fetch(report_date)
        result['fetched_at'] = timezone.now().isoformat()
        cache.set(key, result, timeout=60)
        return JsonResponse(result)
    except PortalError as exc:
        cache.set(key + ':error', str(exc), timeout=60)
        return JsonResponse({'error': str(exc)}, status=503)
    finally:
        cache.delete(key + ':lock')
