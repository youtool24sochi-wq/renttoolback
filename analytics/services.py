import hmac
import hashlib
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import AnalyticsEvent, DailySourceCounter


class SignatureService:
    """Проверка HMAC-подписи для callback-запросов."""

    @staticmethod
    def verify_signature(source, campaign, ts, sig):
        secret = getattr(settings, 'ANALYTICS_CALLBACK_SECRET', None)
        if not secret:
            # Если секрет не задан — считаем, что подпись недоступна, отклоняем
            return False
        try:
            ts_int = int(ts)
        except (TypeError, ValueError):
            return False

        # Дополнительная защита по окну времени (по умолчанию 10 минут)
        max_skew_seconds = getattr(settings, 'ANALYTICS_CALLBACK_MAX_SKEW', 600)
        now_ts = int(timezone.now().timestamp())
        if abs(now_ts - ts_int) > max_skew_seconds:
            return False

        payload = f"{source}|{campaign or ''}|{ts}".encode('utf-8')
        expected = hmac.new(str(secret).encode('utf-8'), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, str(sig))


class LandingService:
    """Определяет безопасный URL для редиректа."""

    @staticmethod
    def resolve_redirect(next_url: str | None) -> str:
        default_front = getattr(settings, 'FRONTEND_URL', '/')
        if not next_url:
            return default_front

        try:
            parsed = urlparse(next_url)
            allowed_host = urlparse(default_front).netloc
            # Разрешаем только ссылки на тот же домен, что FRONTEND_URL
            if parsed.netloc and parsed.netloc != allowed_host:
                return default_front
            # Разрешаем относительные пути
            if not parsed.scheme and not parsed.netloc:
                return default_front.rstrip('/') + '/' + next_url.lstrip('/')
            return next_url
        except Exception:
            return default_front


class AnalyticsRecorder:
    """Отвечает за запись события и инкремент агрегата."""

    @staticmethod
    @transaction.atomic
    def record_click(source: str, campaign: str | None, utm_medium: str | None,
                     utm_content: str | None, request) -> None:
        ip = AnalyticsRecorder._get_ip(request)
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        referrer = request.META.get('HTTP_REFERER')

        AnalyticsEvent.objects.create(
            source=source,
            campaign=campaign or None,
            utm_medium=utm_medium or None,
            utm_content=utm_content or None,
            ip=ip,
            user_agent=user_agent[:1024] if user_agent else None,
            referrer=referrer[:2048] if referrer else None,
        )

        DailySourceCounter.increment(
            date=timezone.now().date(),
            source=source,
            campaign=campaign or None,
        )

    @staticmethod
    def _get_ip(request) -> str | None:
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        if xff:
            # Берем первый IP из цепочки
            return xff.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR')

class AnalyticsQueryService:
    """Запросы агрегатов для пользовательской панели аналитики."""

    @staticmethod
    def fetch_counters(date_from, date_to, source: str | None = None, campaign: str | None = None):
        """Возвращает агрегаты DailySourceCounter по дням и итог за период."""
        qs = DailySourceCounter.objects.filter(date__gte=date_from, date__lte=date_to)
        if source:
            qs = qs.filter(source=source)
        if campaign:
            qs = qs.filter(campaign=campaign)

        per_day = list(
            qs.order_by('date').values('date', 'source', 'campaign').annotate(total=Sum('total_clicks'))
        )
        totals = qs.aggregate(total_clicks=Sum('total_clicks'))
        return {
            'per_day': per_day,
            'total_clicks': totals.get('total_clicks') or 0,
        }

    @staticmethod
    def fetch_recent_events(limit: int = 100, source: str | None = None):
        qs = AnalyticsEvent.objects.all().order_by('-created_at')
        if source:
            qs = qs.filter(source=source)
        return list(qs[:limit].values('source', 'campaign', 'utm_medium', 'utm_content', 'ip', 'created_at'))

 