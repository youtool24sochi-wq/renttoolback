import logging
from django.db.models import Count, Sum, Avg, Q
from django.utils import timezone
from datetime import timedelta, datetime
from order.models import Order
from tool.models import Tool
from payment.models import Payment
from analytics.models import DailyMetrics
from analytics.services import AnalyticsQueryService
from django.core.cache import cache

logger = logging.getLogger(__name__)

class AnalyticsService:
    # Ключ кэша для метрик
    CACHE_KEY_DASHBOARD = 'analytics_dashboard_data'
    CACHE_TIMEOUT = 1800  # 30 минут
    
    @staticmethod
    def get_dashboard_data(force_refresh=False):
        """Получить данные для дашборда с кэшированием"""
        if not force_refresh:
            cached_data = cache.get(AnalyticsService.CACHE_KEY_DASHBOARD)
            if cached_data:
                logger.info("Возвращаем кэшированные данные дашборда")
                return cached_data
        
        try:
            logger.info("Обновляем данные дашборда")
            data = AnalyticsService._generate_dashboard_data()
            
            # Кэшируем данные
            cache.set(AnalyticsService.CACHE_KEY_DASHBOARD, data, AnalyticsService.CACHE_TIMEOUT)
            
            return data
        except Exception as e:
            logger.error(f"Ошибка получения данных дашборда: {e}")
            return AnalyticsService._get_empty_data()
    
    @staticmethod
    def _generate_dashboard_data():
        """Генерировать данные дашборда"""
        # Статистика заказов
        total_orders = Order.objects.count()
        active_orders = Order.objects.filter(status='active').count()
        completed_orders = Order.objects.filter(status='completed').count()
        
        # Статистика аренд
        active_rentals = Order.objects.filter(order_type='rental', status='active').count()
        completed_rentals = Order.objects.filter(order_type='rental', status='completed').count()
        
        # Топ инструментов
        popular_tools = Tool.objects.annotate(
            rental_count=Count('orderitem')
        ).order_by('-rental_count')[:5]
        
        # Финансовая статистика
        total_revenue = Payment.objects.filter(status='completed').aggregate(
            total=Sum('amount')
        )['total'] or 0
        
        # Округляем все денежные значения до 2 знаков
        if total_revenue:
            total_revenue = round(float(total_revenue), 2)
        
        
        # Статистика по месяцам (последние 6 месяцев)
        monthly_stats = AnalyticsService.get_monthly_statistics()
        
        # Статистика платежей
        payment_stats = AnalyticsService.get_payment_statistics()
        
        # Статистика внешних источников (заглушки)
        traffic_sources = AnalyticsService.get_traffic_source_statistics()
        
        return {
            'total_orders': total_orders,
            'active_orders': active_orders,
            'completed_orders': completed_orders,
            'active_rentals': active_rentals,
            'completed_rentals': completed_rentals,
            'popular_tools': [
                {
                    'name': tool.name,
                    'rental_count': tool.rental_count
                } for tool in popular_tools
            ],
            'total_revenue': total_revenue,
            'monthly_stats': monthly_stats,
            'payment_stats': payment_stats,
            'traffic_sources': traffic_sources,
            'last_updated': timezone.now().strftime('%d.%m.%Y %H:%M')
        }
    
    @staticmethod
    def _get_empty_data():
        """Получить пустые данные при ошибке"""
        return {
            'total_orders': 0,
            'active_orders': 0,
            'completed_orders': 0,
            'active_rentals': 0,
            'completed_rentals': 0,
            'popular_tools': [],
            'total_revenue': 0,
            'monthly_stats': [],
            'payment_stats': {},
            'traffic_sources': {},
            'last_updated': timezone.now().strftime('%d.%m.%Y %H:%M')
        }
    
    @staticmethod
    def get_daily_metrics():
        """Получить ежедневные метрики"""
        today = timezone.now().date()
        
        try:
            # Заказы за сегодня
            today_orders = Order.objects.filter(created_at__date=today).count()
            today_rentals = Order.objects.filter(
                order_type='rental', 
                created_at__date=today
            ).count()
            
            # Выручка за сегодня
            today_revenue = Payment.objects.filter(
                status='completed',
                created_at__date=today
            ).aggregate(total=Sum('amount'))['total'] or 0
            
            # Сохранить метрики
            DailyMetrics.objects.update_or_create(
                date=today,
                defaults={
                    'orders_count': today_orders,
                    'rentals_count': today_rentals,
                    'revenue': today_revenue
                }
            )
            
            return {
                'date': today,
                'orders_count': today_orders,
                'rentals_count': today_rentals,
                'revenue': today_revenue
            }
        except Exception as e:
            logger.error(f"Ошибка получения ежедневных метрик: {e}")
            return {
                'date': today,
                'orders_count': 0,
                'rentals_count': 0,
                'revenue': 0
            }

    @staticmethod
    def get_monthly_statistics(months_count=6):
        """Получить статистику по месяцам"""
        try:
            monthly_stats = []
            current_date = timezone.now()
            
            for i in range(months_count):
                # Вычисляем даты для месяца (правильно)
                if i == 0:
                    # Текущий месяц
                    month_start = current_date.replace(day=1)
                    month_end = current_date
                else:
                    # Предыдущие месяцы
                    month_start = (current_date.replace(day=1) - timedelta(days=1)).replace(day=1)
                    for _ in range(i):
                        month_start = (month_start - timedelta(days=1)).replace(day=1)
                    month_end = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
                
                # Статистика заказов за месяц
                month_orders = Order.objects.filter(
                    created_at__gte=month_start,
                    created_at__lte=month_end
                ).count()
                
                month_rentals = Order.objects.filter(
                    order_type='rental',
                    created_at__gte=month_start,
                    created_at__lte=month_end
                ).count()
                
                month_completed = Order.objects.filter(
                    status='completed',
                    created_at__gte=month_start,
                    created_at__lte=month_end
                ).count()
                
                # Выручка за месяц
                month_revenue = Payment.objects.filter(
                    status='completed',
                    created_at__gte=month_start,
                    created_at__lte=month_end
                ).aggregate(total=Sum('amount'))['total'] or 0
                
                # Платежи за месяц
                month_payments = Payment.objects.filter(
                    created_at__gte=month_start,
                    created_at__lte=month_end
                ).count()
                
                # Русские названия месяцев
                month_names = {
                    1: 'Январь', 2: 'Февраль', 3: 'Март', 4: 'Апрель',
                    5: 'Май', 6: 'Июнь', 7: 'Июль', 8: 'Август',
                    9: 'Сентябрь', 10: 'Октябрь', 11: 'Ноябрь', 12: 'Декабрь'
                }
                month_short_names = {
                    1: 'Янв', 2: 'Фев', 3: 'Мар', 4: 'Апр',
                    5: 'Май', 6: 'Июн', 7: 'Июл', 8: 'Авг',
                    9: 'Сен', 10: 'Окт', 11: 'Ноя', 12: 'Дек'
                }
                
                monthly_stats.append({
                    'month': f"{month_names[month_start.month]} {month_start.year}",
                    'month_short': f"{month_short_names[month_start.month]} {month_start.year}",
                    'orders': month_orders,
                    'rentals': month_rentals,
                    'completed': month_completed,
                    'revenue': round(float(month_revenue), 2) if month_revenue else 0,
                    'payments': month_payments
                })
            
            return monthly_stats
        except Exception as e:
            logger.error(f"Ошибка получения месячной статистики: {e}")
            return []

    @staticmethod
    def get_payment_statistics():
        """Получить статистику платежей"""
        try:
            # Статистика по способам оплаты
            payment_methods = Payment.objects.values('payment_method').annotate(
                count=Count('payment_id'),
                total_amount=Sum('amount')
            ).filter(status='completed')
            
            # Статистика по статусам
            payment_statuses = Payment.objects.values('status').annotate(
                count=Count('payment_id')
            )
            
            # Средний чек
            avg_payment = Payment.objects.filter(status='completed').aggregate(
                avg=Avg('amount')
            )['avg'] or 0
            
            # Округляем средний чек
            if avg_payment:
                avg_payment = round(float(avg_payment), 2)
            
            # Статистика по дням недели
            daily_payments = []
            day_names = {
                0: 'Понедельник', 1: 'Вторник', 2: 'Среда', 3: 'Четверг',
                4: 'Пятница', 5: 'Суббота', 6: 'Воскресенье'
            }
            day_short_names = {
                0: 'Пн', 1: 'Вт', 2: 'Ср', 3: 'Чт',
                4: 'Пт', 5: 'Сб', 6: 'Вс'
            }
            
            for i in range(7):
                day_start = timezone.now() - timedelta(days=i)
                day_payments = Payment.objects.filter(
                    created_at__date=day_start.date(),
                    status='completed'
                ).count()
                daily_payments.append({
                    'day': day_names[day_start.weekday()],
                    'day_short': day_short_names[day_start.weekday()],
                    'count': day_payments
                })
            
            return {
                'methods': list(payment_methods),
                'statuses': list(payment_statuses),
                'avg_payment': avg_payment,
                'daily_payments': daily_payments
            }
        except Exception as e:
            logger.error(f"Ошибка получения статистики платежей: {e}")
            return {}

    @staticmethod
    def get_traffic_source_statistics():
        """Получить реальную статистику внешних источников трафика.
        Формат для шаблона:
        {
          'yandex': { 'total': N, 'days': [..7 значений..] },
          'avito':  { 'total': M, 'days': [..7 значений..] }
        }
        Кэшируется отдельно на 60 секунд.
        """
        try:
            cache_key = 'traffic_sources_real_60s'
            cached = cache.get(cache_key)
            if cached is not None:
                return cached

            today = timezone.now().date()
            last7_from = today - timedelta(days=6)
            last30_from = today - timedelta(days=29)

            def build_days(source: str):
                counters = AnalyticsQueryService.fetch_counters(last7_from, today, source=source)
                # Преобразуем в словарь date -> total
                per_day = {row['date']: row['total'] for row in counters.get('per_day', [])}
                # Собираем 7 значений по датам от старой к новой
                days = []
                for i in range(7):
                    d = last7_from + timedelta(days=i)
                    days.append(int(per_day.get(d, 0) or 0))
                return days

            def build_total(source: str):
                counters = AnalyticsQueryService.fetch_counters(last30_from, today, source=source)
                return int(counters.get('total_clicks', 0) or 0)

            result = {
                'yandex': {
                    'total': build_total('yandex'),
                    'days': build_days('yandex'),
                },
                'avito': {
                    'total': build_total('avito'),
                    'days': build_days('avito'),
                }
            }

            cache.set(cache_key, result, 60)
            return result
        except Exception as e:
            logger.error(f"Ошибка получения статистики источников трафика: {e}")
            return {'yandex': {'total': 0, 'days': [0]*7}, 'avito': {'total': 0, 'days': [0]*7}}

    @staticmethod
    def clear_cache():
        """Очистить кэш аналитики"""
        try:
            cache.delete(AnalyticsService.CACHE_KEY_DASHBOARD)
            logger.info("Кэш аналитики очищен")
            return True
        except Exception as e:
            logger.error(f"Ошибка очистки кэша: {e}")
            return False

    @staticmethod
    def force_refresh_data():
        """Принудительно обновить данные дашборда"""
        try:
            # Очищаем кэш и генерируем новые данные
            AnalyticsService.clear_cache()
            data = AnalyticsService.get_dashboard_data(force_refresh=True)
            logger.info("Данные дашборда принудительно обновлены")
            return data
        except Exception as e:
            logger.error(f"Ошибка принудительного обновления: {e}")
            return None

    @staticmethod
    def export_to_excel(period_days=30):
        """Экспорт аналитики в Excel"""
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment
            from io import BytesIO
            
            # Создаем новую книгу Excel
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Аналитика"
            
            # Стили для заголовков
            header_font = Font(bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="1565C0", end_color="1565C0", fill_type="solid")
            header_alignment = Alignment(horizontal="center", vertical="center")
            
            # Заголовки
            headers = [
                "Показатель", "Значение", "Единица измерения", "Описание"
            ]
            
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col, value=header)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_alignment
            
            # Получаем данные
            data = AnalyticsService.get_dashboard_data(force_refresh=True)
            
            # Основные KPI
            row = 2
            kpi_data = [
                ("Общая выручка", data.get('total_revenue', 0), "₽", "Общая выручка за все время"),
                ("Выручка за месяц", data.get('monthly_stats', [{}])[0].get('revenue', 0) if data.get('monthly_stats') else 0, "₽", "Выручка за текущий месяц"),
                ("Всего заказов", data.get('total_orders', 0), "шт", "Общее количество заказов"),
                ("Активных аренд", data.get('active_rentals', 0), "шт", "Текущие активные аренды"),
                ("Завершенных аренд", data.get('completed_rentals', 0), "шт", "Завершенные аренды"),
            ]
            
            for kpi, value, unit, description in kpi_data:
                ws.cell(row=row, column=1, value=kpi)
                ws.cell(row=row, column=2, value=value)
                ws.cell(row=row, column=3, value=unit)
                ws.cell(row=row, column=4, value=description)
                row += 1
            
            # Статистика по месяцам
            row += 1
            ws.cell(row=row, column=1, value="СТАТИСТИКА ПО МЕСЯЦАМ").font = Font(bold=True, size=14)
            row += 1
            
            # Заголовки таблицы месяцев
            month_headers = ["Месяц", "Заказы", "Аренды", "Завершено", "Выручка", "Платежи"]
            for col, header in enumerate(month_headers, 1):
                cell = ws.cell(row=row, column=col, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="E3F2FD", end_color="E3F2FD", fill_type="solid")
            row += 1
            
            # Данные по месяцам
            for month in data.get('monthly_stats', []):
                ws.cell(row=row, column=1, value=month.get('month', ''))
                ws.cell(row=row, column=2, value=month.get('orders', 0))
                ws.cell(row=row, column=3, value=month.get('rentals', 0))
                ws.cell(row=row, column=4, value=month.get('completed', 0))
                ws.cell(row=row, column=5, value=month.get('revenue', 0))
                ws.cell(row=row, column=6, value=month.get('payments', 0))
                row += 1
            
            # Популярные инструменты
            row += 1
            ws.cell(row=row, column=1, value="ПОПУЛЯРНЫЕ ИНСТРУМЕНТЫ").font = Font(bold=True, size=14)
            row += 1
            
            tool_headers = ["Инструмент", "Количество аренд"]
            for col, header in enumerate(tool_headers, 1):
                cell = ws.cell(row=row, column=col, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="E3F2FD", end_color="E3F2FD", fill_type="solid")
            row += 1
            
            for tool in data.get('popular_tools', []):
                ws.cell(row=row, column=1, value=tool.get('name', ''))
                ws.cell(row=row, column=2, value=tool.get('rental_count', 0))
                row += 1
            
            # Автоподбор ширины колонок
            for column in ws.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    try:
                        if len(str(cell.value)) > max_length:
                            max_length = len(str(cell.value))
                    except:
                        pass
                adjusted_width = min(max_length + 2, 50)
                ws.column_dimensions[column_letter].width = adjusted_width
            
            # Сохраняем в BytesIO
            excel_file = BytesIO()
            wb.save(excel_file)
            excel_file.seek(0)
            
            logger.info("Excel отчет успешно сгенерирован")
            return excel_file
            
        except ImportError:
            logger.error("ошибка")
            return None
        except Exception as e:
            logger.error(f"Ошибка экспорта в Excel: {e}")
            return None
