from rest_framework.views import APIView
from django.shortcuts import redirect

from .services import AnalyticsRecorder, LandingService


class CallbackView(APIView):
    throttle_classes = []

    def get(self, request, source: str):
        campaign = request.query_params.get('campaign')
        utm_medium = request.query_params.get('utm_medium')
        utm_content = request.query_params.get('utm_content')
        next_url = request.query_params.get('next')

        # Записываем событие без подписи и ограничений
        AnalyticsRecorder.record_click(
            source=source,
            campaign=campaign,
            utm_medium=utm_medium,
            utm_content=utm_content,
            request=request,
        )

        # Редирект на фронт (с проверкой домена)
        target = LandingService.resolve_redirect(next_url)
        return redirect(target)


