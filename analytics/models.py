from django.db import models
from django.db.models import F
from django.utils import timezone


class DailyMetrics(models.Model):
    """Ежедневные метрики для аналитики"""
    date = models.DateField('Дата', unique=True)
    
    # Финансовые показатели
    total_revenue = models.DecimalField('Общая выручка', max_digits=12, decimal_places=2, default=0)
    daily_revenue = models.DecimalField('Выручка за день', max_digits=10, decimal_places=2, default=0)
    
    # Операционные показатели
    total_orders = models.PositiveIntegerField('Всего заказов', default=0)
    completed_orders = models.PositiveIntegerField('Завершенных заказов', default=0)
    cancelled_orders = models.PositiveIntegerField('Отмененных заказов', default=0)
    
    # Активность
    active_rentals = models.PositiveIntegerField('Активных аренд', default=0)
    new_customers = models.PositiveIntegerField('Новых клиентов', default=0)
    created_at = models.DateTimeField('Создано', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)
    
    class Meta:
        verbose_name = 'Ежедневная метрика'
        verbose_name_plural = 'Ежедневные метрики'
        ordering = ['-date']
    
    def __str__(self):
        return f"Метрики за {self.date}"
    
    @classmethod
    def get_or_create_for_date(cls, date):
        """Получить или создать метрики для даты"""
        return cls.objects.get_or_create(date=date)[0]
    
    @classmethod
    def update_metrics(cls, date=None):
        """Обновить метрики для указанной даты"""
        if date is None:
            date = timezone.now().date()
        
        metrics = cls.get_or_create_for_date(date)
        
        # Здесь будет логика обновления метрик
        # Пока заглушка
        return metrics 


class AnalyticsEvent(models.Model):
    """Событие клика/перехода из внешнего источника (Яндекс, Авито)."""
    SOURCE_YANDEX = 'yandex'
    SOURCE_AVITO = 'avito'
    SOURCE_CHOICES = (
        (SOURCE_YANDEX, 'Yandex'),
        (SOURCE_AVITO, 'Avito'),
    )

    source = models.CharField('Источник', max_length=20, choices=SOURCE_CHOICES)
    campaign = models.CharField('Кампания', max_length=150, null=True, blank=True)
    utm_medium = models.CharField('UTM Medium', max_length=100, null=True, blank=True)
    utm_content = models.CharField('UTM Content', max_length=150, null=True, blank=True)

    ip = models.GenericIPAddressField('IP', null=True, blank=True)
    user_agent = models.TextField('User-Agent', null=True, blank=True)
    referrer = models.TextField('Referrer', null=True, blank=True)

    created_at = models.DateTimeField('Создано', auto_now_add=True)

    class Meta:
        verbose_name = 'Событие аналитики'
        verbose_name_plural = 'События аналитики'
        indexes = [
            models.Index(fields=['source']),
            models.Index(fields=['created_at']),
            models.Index(fields=['campaign']),
        ]

    def __str__(self):
        return f"{self.source} | {self.campaign or '-'} | {self.created_at:%Y-%m-%d %H:%M:%S}"


class DailySourceCounter(models.Model):
    """Агрегированный счетчик кликов по источнику/кампании по дням."""
    SOURCE_YANDEX = AnalyticsEvent.SOURCE_YANDEX
    SOURCE_AVITO = AnalyticsEvent.SOURCE_AVITO
    SOURCE_CHOICES = AnalyticsEvent.SOURCE_CHOICES

    date = models.DateField('Дата', db_index=True)
    source = models.CharField('Источник', max_length=20, choices=SOURCE_CHOICES)
    campaign = models.CharField('Кампания', max_length=150, null=True, blank=True)
    total_clicks = models.PositiveIntegerField('Кликов всего', default=0)
    created_at = models.DateTimeField('Создано', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)

    class Meta:
        verbose_name = 'Счетчик источника за день'
        verbose_name_plural = 'Счетчики источников за день'
        constraints = [
            models.UniqueConstraint(fields=['date', 'source', 'campaign'], name='uniq_daily_source_campaign'),
        ]
        indexes = [
            models.Index(fields=['date', 'source']),
        ]

    def __str__(self):
        return f"{self.date} | {self.source} | {self.campaign or '-'}: {self.total_clicks}"

    @classmethod
    def increment(cls, date, source, campaign=None):
        """Атомарно инкрементирует счетчик для (date, source, campaign)."""
        obj, created = cls.objects.get_or_create(
            date=date,
            source=source,
            campaign=campaign,
            defaults={'total_clicks': 0},
        )
        # Атомарное увеличение
        cls.objects.filter(pk=obj.pk).update(total_clicks=F('total_clicks') + 1)
        # Обновляем значение в экземпляре (не обязательно)
        obj.total_clicks += 1
        return obj