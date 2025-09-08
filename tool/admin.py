from django.contrib import admin
from django.utils.html import format_html
from django import forms
from django.db import models
from .models import Category, Tool
from django.utils import timezone
from datetime import timedelta
        



class ToolSpecsForm(forms.ModelForm):
    """Форма с динамическими характеристиками"""
    
    specs_json = forms.CharField(
        label='Характеристики',
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 8,
            'cols': 60,
            'placeholder': 'Введите характеристики в формате:\nмощность: 1000 Вт\nвес: 2.5 кг\nгарантия: 1 год\n\nИли в JSON:\n{"мощность": "1000 Вт", "вес": "2.5 кг"}',
            'style': 'font-family: monospace; font-size: 12px;'
        }),
        help_text='Введите характеристики в любом удобном формате. Система автоматически преобразует в JSON.'
    )
    
    class Meta:
        model = Tool
        fields = '__all__'
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'name': 'Название',
            'description': 'Описание',
            'category': 'Категория',
            'brand': 'Бренд',
            'price_per_day': 'Цена за день',
            'views_count': 'Количество просмотров',
            'stock_quantity': 'Количество на складе',
            'status': 'Статус',
            'created_at': 'Дата создания',
            'discount': 'Скидка (%)',
            'appraisal_value': 'Оценочная стоимость',
            'specs': 'Характеристики',
            'badge': 'Бейдж',
            'final_price': 'Итоговая цена',
            'main_image': 'Главное изображение',
            'image_2': 'Изображение 2',
            'image_3': 'Изображение 3',
            'image_4': 'Изображение 4',
            'image_5': 'Изображение 5',
            'acceptance_act_file': 'Акт приема-передачи',
        }
        
        for field_name, label in field_labels.items():
            if field_name in self.fields:
                self.fields[field_name].label = label
        
        if self.instance and self.instance.pk and self.instance.specs:
            try:
                # specs уже словарь Python, не нужно json.loads
                specs = self.instance.specs
                if isinstance(specs, dict) and specs:
                    # Показываем в удобном формате
                    formatted_specs = []
                    for key, value in specs.items():
                        formatted_specs.append(f"{key}: {value}")
                    self.initial['specs_json'] = '\n'.join(formatted_specs)
                else:
                    # Если specs пустой или None, оставляем поле пустым
                    self.initial['specs_json'] = ''
            except Exception as e:
                print(f"Ошибка при форматировании характеристик: {e}")
                self.initial['specs_json'] = ''
        else:
            # Если нет характеристик, поле остается пустым
            self.initial['specs_json'] = ''
    
    def clean_specs_json(self):
        """Преобразуем любой формат в словарь Python"""
        specs_text = self.cleaned_data.get('specs_json', '').strip()
        
        if not specs_text:
            return None  # Возвращаем None вместо пустого словаря
        
        try:
            # Сначала пробуем как JSON
            import json
            specs_dict = json.loads(specs_text)
            if isinstance(specs_dict, dict):
                # Если словарь пустой, возвращаем None
                if not specs_dict:
                    return None
                return specs_dict  # Возвращаем словарь, а не JSON строку
        except (json.JSONDecodeError, TypeError):
            pass
        
        # Если не JSON, парсим как ключ: значение
        specs_dict = {}
        lines = specs_text.split('\n')
        for line in lines:
            line = line.strip()
            if ':' in line:
                key, value = line.split(':', 1)
                key = key.strip()
                value = value.strip()
                if key and value:
                    specs_dict[key] = value
        
        # Если после парсинга словарь пустой, возвращаем None
        if not specs_dict:
            return None
            
        return specs_dict  # Возвращаем словарь, а не JSON строку
    
    def save(self, commit=True):
        instance = super().save(commit=False)
        
        # Сохраняем характеристики
        if 'specs_json' in self.cleaned_data:
            specs_value = self.cleaned_data['specs_json']
            print(f"DEBUG: Сохраняем в specs: {specs_value}")
            # specs_value теперь может быть None или словарь Python
            instance.specs = specs_value
        else:
            print("DEBUG: specs_json не найден в cleaned_data")
            instance.specs = None
        
        if commit:
            instance.save()
            print(f"DEBUG: Инструмент сохранен, specs = {instance.specs}")
        return instance


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'description', 'tools_count']
    search_fields = ['name']
    ordering = ['name']
    
    class Meta:
        verbose_name = 'Категория'
        verbose_name_plural = 'Категории'
    
    def tools_count(self, obj):
        return obj.tool_set.count()
    tools_count.short_description = 'Количество инструментов'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'name': 'Название',
            'description': 'Описание',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form


@admin.register(Tool)
class ToolAdmin(admin.ModelAdmin):
    form = ToolSpecsForm  # Используем кастомную форму для характеристик
    
    class Meta:
        verbose_name = 'Инструмент'
        verbose_name_plural = 'Инструменты'
    
    list_display = ['name', 'category', 'price_per_day', 'final_price', 'status', 'appraisal_value', 'main_image_preview', 'get_availability_status']
    
    list_filter = ['category', 'status', 'created_at']
    search_fields = ['name', 'description']  # Для автокомплита
    readonly_fields = ['created_at', 'views_count', 'images_preview', 'get_availability_calendar_display', 'get_rental_periods_display', 'get_specs_display', 'final_price']
    ordering = ['name']  # Сортировка по умолчанию
    
    fieldsets = (
        ('Основная информация', {
            'fields': ('name', 'description', 'category', 'brand', 'badge', 'appraisal_value', 'acceptance_act_file', )
        }),
        ('Цены и статус', {
            'fields': ('price_per_day', 'discount', 'final_price', 'status', 'stock_quantity')
        }),
        ('Изображения', {
            'fields': ('main_image', 'image_2', 'image_3', 'image_4', 'image_5', 'images_preview'),
            'description': 'Загрузите изображения инструмента (до 5 штук)'
        }),
        ('Характеристики', {
            'fields': ('specs_json', 'get_specs_display'),
            'description': 'Введите характеристики в любом удобном формате'
        }),
        ('Дополнительно', {
            'fields': ('views_count', 'created_at'),
        }),
        ('Календарь занятости', {
            'fields': ('get_availability_calendar_display', 'get_rental_periods_display'),
            'classes': ('collapse',),
            'description': 'Информация о доступности инструмента и активных заказах'
        }),
    )
    
    actions = ['mark_available', 'mark_rented', 'mark_maintenance', 'add_discount_10', 'add_discount_20', 'reset_discount', 'duplicate_tool', 'update_statuses_from_availability']
    
    def changelist_view(self, request, extra_context=None):
        """Добавляем контекст для кнопки справки"""
        extra_context = extra_context or {}
        extra_context['show_help'] = True
        extra_context['help_url'] = '/admin/help/'
        return super().changelist_view(request, extra_context)
    
    def mark_available(self, request, queryset):
        queryset.update(status='available')
    mark_available.short_description = "Отметить как доступные"
    
    def mark_rented(self, request, queryset):
        queryset.update(status='rented')
    mark_rented.short_description = "Отметить как арендованные"
    
    def mark_maintenance(self, request, queryset):
        queryset.update(status='maintenance')
    mark_maintenance.short_description = "Отметить как на обслуживании"
    
    def main_image_preview(self, obj):
        """Превью главного изображения в списке"""
        if obj.main_image:
            return format_html(
                '<img src="{}" width="50" height="50" style="object-fit: cover;" />',
                obj.main_image.url
            )
        return "Нет изображения"
    main_image_preview.short_description = 'Главное изображение'
    
    def images_preview(self, obj):
        """Превью всех изображений"""
        images = obj.get_images_list()
        if not images:
            return "Нет изображений"
        
        html = []
        for i, img in enumerate(images):
            url = img.get('url', '')
            alt = img.get('alt_text', '')
            
            html.append(f'''
                <div style="display: inline-block; margin: 5px;">
                    <img src="{url}" width="80" height="80" style="object-fit: cover; border: 1px solid #ddd;" title="{alt}" />
                </div>
            ''')
        
        return format_html(''.join(html))
    images_preview.short_description = 'Все изображения'
    
    def get_availability_status(self, obj):
        """Статус доступности инструмента"""
        from django.utils import timezone
        
        # Сначала проверяем статус из базы данных
        if obj.status == Tool.Status.UNAVAILABLE:
            return format_html('<span style="color: red;">🔴 Недоступен (технически)</span>')
        
        # Если статус AVAILABLE, проверяем реальную доступность
        calendar = obj.get_availability_calendar(days=7)
        available_days = sum(1 for day in calendar if day['is_available'])
        total_days = len(calendar)
        
        if available_days == 0:
            return format_html('<span style="color: orange;">🟠 Занят (100%) - но доступен для бронирования</span>')
        elif available_days < total_days:
            return format_html('<span style="color: blue;">🔵 Частично доступен ({}/{})</span>', available_days, total_days)
        else:
            return format_html('<span style="color: green;">✅ Доступен</span>')
    get_availability_status.short_description = 'Доступность'
    
    def get_availability_calendar_display(self, obj):
        """Отображение календаря доступности"""
        from django.utils import timezone
        from datetime import timedelta
        
        # Получаем календарь на ближайшие 30 дней
        calendar = obj.get_availability_calendar(days=30)
        
        if not calendar:
            return "Нет данных о доступности"
        
        # Создаем HTML-календарь
        html = ['<div style="font-family: monospace; font-size: 12px;">']
        html.append('<h4>Календарь доступности (30 дней)</h4>')
        
        # Заголовки дней недели
        html.append('<div style="display: grid; grid-template-columns: repeat(7, 1fr); gap: 2px; margin-bottom: 10px;">')
        for day in ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']:
            html.append(f'<div style="text-align: center; font-weight: bold; padding: 5px; background: #f0f0f0;">{day}</div>')
        html.append('</div>')
        
        # Календарь
        current_date = timezone.now().date()
        html.append('<div style="display: grid; grid-template-columns: repeat(7, 1fr); gap: 2px;">')
        
        for day_data in calendar:
            date = day_data['date']
            is_available = day_data['is_available']
            available_qty = day_data['available_quantity']
            total_qty = day_data['total_quantity']
            
            # Определяем цвет фона
            if not is_available:
                bg_color = '#ffcccc'  # Красный - занят
                text_color = '#cc0000'
            elif available_qty < total_qty:
                bg_color = '#fff3cd'  # Желтый - частично доступен
                text_color = '#856404'
            else:
                bg_color = '#d4edda'  # Зеленый - полностью доступен
                text_color = '#155724'
            
            html.append(f'<div style="background: {bg_color}; color: {text_color}; padding: 5px; text-align: center; border: 1px solid #ddd; min-height: 40px; display: flex; flex-direction: column; justify-content: center;">')
            html.append(f'<div style="font-weight: bold;">{date.split("-")[2]}</div>')
            html.append(f'<div style="font-size: 10px;">{available_qty}/{total_qty}</div>')
            html.append('</div>')
        
        html.append('</div>')
        html.append('<div style="margin-top: 10px; font-size: 11px; color: #666;">')
        html.append('🟢 Доступен | 🔵 Частично | 🟠 Занят | 🔴 Технически недоступен')
        html.append('</div>')
        html.append('</div>')
        
        return format_html(''.join(html))
    get_availability_calendar_display.short_description = 'Календарь доступности'
    
    def get_rental_periods_display(self, obj):
        """Отображение активных периодов аренды"""
        periods = obj.get_rental_periods()
        
        if not periods:
            return "Нет активных заказов"
        
        html = ['<div style="font-family: Arial, sans-serif;">']
        html.append('<h4>Активные периоды аренды</h4>')
        
        for period in periods:
            status_colors = {
                'pending': '#ffc107',      # Желтый
                'waiting_payment': '#17a2b8',  # Синий
                'paid': '#28a745',         # Зеленый
                'active': '#007bff'        # Синий
            }
            
            status_color = status_colors.get(period['status'], '#6c757d')
            status_display = dict(obj._get_order_model().Status.choices).get(period['status'], period['status'])
            
            html.append('<div style="border: 1px solid #ddd; margin: 5px 0; padding: 10px; border-radius: 5px;">')
            html.append(f'<div style="font-weight: bold; color: {status_color};">Заказ #{period["order_id"]} - {status_display}</div>')
            html.append(f'<div>Период: {period["start_date"].strftime("%d.%m.%Y")} - {period["end_date"].strftime("%d.%m.%Y")}</div>')
            html.append(f'<div>Количество: {period["quantity"]} шт.</div>')
            html.append('</div>')
        
        html.append('</div>')
        
        return format_html(''.join(html))
    get_rental_periods_display.short_description = 'Активные заказы'
    
    def get_specs_display(self, obj):
        """Красивое отображение характеристик"""
        if not obj.specs or obj.specs is None:
            return "Характеристики не указаны"
        
        try:
            # Если specs уже словарь, используем его
            if isinstance(obj.specs, dict):
                specs_dict = obj.specs
            else:
                # Пытаемся распарсить JSON
                import json
                specs_dict = json.loads(obj.specs)
            
            if not specs_dict:
                return "Характеристики пусты"
            
            html = ['<div style="background: #f8f9fa; padding: 15px; border-radius: 8px; border: 1px solid #dee2e6;">']
            html.append('<h4 style="margin: 0 0 15px 0; color: #495057;">📋 Характеристики инструмента</h4>')
            
            for key, value in specs_dict.items():
                try:
                    # Очищаем ключ и значение от лишних кавычек и экранируем HTML
                    clean_key = str(key).strip("'\"")
                    clean_value = str(value).strip("'\"")
                    
                    # Экранируем специальные символы для безопасности
                    from django.utils.html import escape
                    safe_key = escape(clean_key)
                    safe_value = escape(clean_value)
                    
                    # Используем безопасный способ форматирования HTML
                    html.append(
                        '<div style="margin: 8px 0; padding: 8px; background: white; border-radius: 5px; border-left: 4px solid #007bff;">'
                        '<strong style="color: #495057;">' + safe_key + ':</strong> '
                        '<span style="color: #6c757d; margin-left: 8px;">' + safe_value + '</span>'
                        '</div>'
                    )
                except Exception as item_error:
                    # Если не удалось обработать конкретный элемент, пропускаем его
                    html.append(
                        '<div style="margin: 8px 0; padding: 8px; background: #fff3cd; border-radius: 5px; border-left: 4px solid #ffc107;">'
                        '<strong style="color: #856404;">Ошибка обработки элемента:</strong> '
                        '<span style="color: #856404;">' + str(item_error)[:50] + '</span>'
                        '</div>'
                    )
            
            html.append('</div>')
            from django.utils.safestring import mark_safe
            return mark_safe(''.join(html))
            
        except (json.JSONDecodeError, TypeError, AttributeError) as e:
            from django.utils.safestring import mark_safe
            error_html = (
                '<div style="color: red; padding: 10px; background: #f8d7da; border: 1px solid #f5c6cb; border-radius: 5px;">'
                '❌ Ошибка в формате характеристик: ' + str(e) + '<br>'
                'Текущее значение: ' + str(obj.specs)[:100] + ''
                '</div>'
            )
            return mark_safe(error_html)
    
    get_specs_display.short_description = 'Просмотр характеристик'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'name': 'Название',
            'description': 'Описание',
            'category': 'Категория',
            'brand': 'Бренд',
            'price_per_day': 'Цена за день',
            'views_count': 'Количество просмотров',
            'stock_quantity': 'Количество на складе',
            'status': 'Статус',
            'created_at': 'Дата создания',
            'discount': 'Скидка (%)',
            'appraisal_value': 'Оценочная стоимость',
            'specs': 'Характеристики',
            'badge': 'Бейдж',
            'final_price': 'Итоговая цена',
            'main_image': 'Главное изображение',
            'image_2': 'Изображение 2',
            'image_3': 'Изображение 3',
            'image_4': 'Изображение 4',
            'image_5': 'Изображение 5',
            'acceptance_act_file': 'Акт приема-передачи',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form