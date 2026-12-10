import logging
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_protect
from .smart_sales import parse_sales_message
from .forms import SaleDataForm

logger = logging.getLogger(__name__)

@csrf_protect
def parse_sales(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Please sign in.'}, status=401)
    # The existing daily entry page authorizes authenticated users.
    if request.method != 'POST':
        response = JsonResponse({'error': 'POST required.'}, status=405)
        response['Allow'] = 'POST'
        return response
    try:
        result = parse_sales_message(request.POST.get('message'), request.POST.get('reference_date'))
        form = SaleDataForm({'entity': 'Kings Confectionery', **result['fields'], 'create_date': result['date']})
        if not form.is_valid():
            return JsonResponse({'error': ' '.join(str(e) for errors in form.errors.values() for e in errors)}, status=400)
        return JsonResponse(result)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception('Sales extraction failed')
        return JsonResponse({'error': 'Extraction is unavailable. Please try again.'}, status=500)
