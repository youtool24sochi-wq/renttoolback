from django import forms
from document.models import Contract
from order.models import Order
from tool.models import Tool
from account.models import User, UserProfile
from django.core.validators import RegexValidator
from django.contrib.auth.models import User
from django.db.models import Q
from django.utils.html import format_html
from django.urls import reverse
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.views import View
from decimal import Decimal
import json
import logging

logger = logging.getLogger(__name__)

class UserSearchWidget(forms.Select):
    """Кастомный виджет для поиска пользователей по ФИО"""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.attrs.update({
            'class': 'user-search-widget',
            'placeholder': 'Начните вводить ФИО для поиска...',
            'style': 'width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;'
        })

class ToolForm(forms.Form):
    """Подформа для одного инструмента"""
    tool_id = forms.ModelChoiceField(
        queryset=Tool.objects.filter(status='available'),
        required=False,
        label="Выбрать инструмент",
        empty_label="Инструмент из базы"
    )
    tool_name = forms.CharField(max_length=200, label="Название инструмента", required=False)
    tool_price = forms.DecimalField(
        label="Цена за сутки", 
        decimal_places=2,
        min_value=0.01
    )
    tool_quantity = forms.IntegerField(
        label="Количество", 
        initial=1, 
        min_value=1,
        max_value=100
    )

class ManualContractForm(forms.Form):
    # Скрытое поле для типа договора
    contract_type = forms.CharField(
        widget=forms.HiddenInput(),
        initial='individual',
        required=False
    )
    
    # Выбор пользователя
    user_id = forms.ModelChoiceField(
        queryset=User.objects.all().order_by('first_name', 'last_name'),
        required=False,
        label="Выбрать клиента из базы",
        empty_label="Клиент",
        widget=UserSearchWidget()
    )
    
    # Данные клиента
    client_name = forms.CharField(max_length=200, label="ФИО клиента", required=False)
    client_phone = forms.CharField(
        max_length=20, 
        label="Телефон",
        validators=[
            RegexValidator(
                regex=r'^\+?[1-9]\d{10,14}$',
                message='Введите корректный номер телефона'
            )
        ]
    )
    passport_series = forms.CharField(label="Серия паспорта",)
    passport_number = forms.CharField(
        max_length=6, 
        label="Номер паспорта",
        validators=[
            RegexValidator(
                regex=r'^\d{6}$',
                message='Номер паспорта должен содержать не более 10 цифр'
            )
        ]
    )
    passport_issued = forms.CharField(max_length=200, label="Кем выдан")
    passport_date = forms.DateField(
        label="Дата выдачи",
        widget=forms.DateInput(attrs={'type': 'date'})
    )
    passport_department = forms.CharField(
        max_length=10, 
        label="Код подразделения",
        validators=[
            RegexValidator(
                regex=r'^\d{3}-\d{3}$',
                message='Код подразделения в формате XXX-XXX'
            )
        ]
    )
    work_address = forms.CharField(max_length=200, label="Адрес")
    
    # Период аренды
    start_date = forms.DateField(
        label="Дата начала аренды",
        widget=forms.DateInput(attrs={'type': 'date'}),
        required=False
    )
    
    # Инструменты (множественные)
    tools = forms.CharField(
        widget=forms.HiddenInput(),
        required=False,
        help_text="JSON массив инструментов"
    )
    
    # Общая сумма
    total_amount = forms.DecimalField(
        label="Общая сумма", 
        decimal_places=2,
        min_value=0.01
    )
    
    # Скидка
    discount = forms.DecimalField(
        label="Скидка (%)", 
        decimal_places=2,
        min_value=0,
        max_value=100,
        required=False,
        initial=0,
        help_text="Скидка в процентах, применяемая к итоговой сумме (0-100%)"
    )
    
    # Номер договора
    contract_number = forms.CharField(
        max_length=50, 
        label="Номер договора", 
        required=False,
    )
    
    def clean(self):
        cleaned_data = super().clean()
        user_id = cleaned_data.get('user_id')
        client_name = cleaned_data.get('client_name')
        tools_data = cleaned_data.get('tools')

        if not cleaned_data.get('discount'):
            cleaned_data['discount'] = 0

        if not user_id and not client_name:
            raise forms.ValidationError("Необходимо либо выбрать клиента из базы, либо заполнить данные нового клиента")
        
        if not tools_data:
            raise forms.ValidationError("Необходимо добавить хотя бы один инструмент")
        
        try:
            import json
            from decimal import Decimal
            tools = json.loads(tools_data)
            if not tools:
                raise forms.ValidationError("Необходимо добавить хотя бы один инструмент")
            
            # Проверка каждого инструмента
            total_calculated = Decimal('0')
            start_date = cleaned_data.get('start_date')
            
            for tool in tools:
                if not tool.get('tool_id') and not tool.get('tool_name'):
                    raise forms.ValidationError("Для каждого инструмента необходимо указать название или выбрать из базы")
                if not tool.get('tool_price') or Decimal(str(tool.get('tool_price', 0))) <= 0:
                    raise forms.ValidationError("Цена инструмента должна быть больше нуля")
                if not tool.get('tool_quantity') or int(tool.get('tool_quantity', 0)) <= 0:
                    raise forms.ValidationError("Количество инструмента должно быть больше нуля")
                
                # Проверка даты окончания для инструмента
                tool_end_date = tool.get('tool_end_date')
                if not tool_end_date:
                    raise forms.ValidationError("Для каждого инструмента необходимо указать дату окончания аренды")
                
                # Проверка, что дата окончания не раньше даты начала
                if start_date:
                    try:
                        from datetime import date
                        end_date = date.fromisoformat(tool_end_date)
                        if end_date < start_date:
                            raise forms.ValidationError(f"Дата окончания аренды для инструмента не может быть раньше даты начала ({start_date})")
                        
                        # Рассчитываем стоимость для инструмента с учетом дней аренды
                        rental_days = max((end_date - start_date).days, 1)
                        tool_total = Decimal(str(tool.get('tool_price', 0))) * int(tool.get('tool_quantity', 0)) * rental_days
                        total_calculated += tool_total
                    except ValueError:
                        raise forms.ValidationError("Неверный формат даты окончания аренды")
                else:
                    # Если дата начала не указана, считаем без учета дней аренды
                    total_calculated += Decimal(str(tool.get('tool_price', 0))) * int(tool.get('tool_quantity', 0))
                
                # Проверка доступности инструмента из базы
                if tool.get('tool_id'):
                    from tool.models import Tool
                    try:
                        tool_obj = Tool.objects.get(tool_id=tool.get('tool_id'))
                        if tool_obj.status != 'available':
                            raise forms.ValidationError(f"Инструмент '{tool_obj.name}' недоступен (статус: {tool_obj.get_status_display()})")
                    except Tool.DoesNotExist:
                        raise forms.ValidationError(f"Инструмент с ID {tool.get('tool_id')} не найден в базе")
            
            # Проверка общей суммы с учетом скидки
            total_amount = cleaned_data.get('total_amount', 0)
            discount = cleaned_data.get('discount', 0)
            
            # Используем Decimal для всех вычислений, избегая float
            discount_decimal = Decimal(str(discount))
            discount_multiplier = Decimal('1') - (discount_decimal / Decimal('100'))
            total_with_discount = total_calculated * discount_multiplier
            
            if abs(total_amount - total_with_discount) > Decimal('0.01'):
                raise forms.ValidationError(f"Общая сумма должна быть равна {total_with_discount:.2f} (сумма всех инструментов с учетом скидки {discount}%)")
                
        except json.JSONDecodeError:
            raise forms.ValidationError("Ошибка в данных инструментов")
        
        return cleaned_data

class ManualLegalContractForm(forms.Form):
    """Форма для создания договора с юридическим лицом"""
    
    # Скрытое поле для типа договора
    contract_type = forms.CharField(
        widget=forms.HiddenInput(),
        initial='legal',
        required=False
    )
    
    # Выбор пользователя
    user_id = forms.ModelChoiceField(
        queryset=User.objects.all().order_by('first_name', 'last_name'),
        required=False,
        label="Выбрать клиента из базы",
        empty_label="Клиент",
        widget=UserSearchWidget()
    )
    
    # Данные юридического лица
    company_name = forms.CharField(
        max_length=200, 
        label="Название организации", 
        required=False,
        help_text="Например: ООО ТестКомпания"
    )
    legal_address = forms.CharField(
        max_length=500, 
        label="Юридический адрес",
        required=False,
        widget=forms.Textarea(attrs={'rows': 2})
    )
    inn = forms.CharField(
        max_length=12, 
        label="ИНН",
        validators=[
            RegexValidator(
                regex=r'^\d{10,12}$',
                message='ИНН должен содержать 10 или 12 цифр'
            )
        ]
    )
    kpp = forms.CharField(
        max_length=9, 
        label="КПП",
        validators=[
            RegexValidator(
                regex=r'^\d{9}$',
                message='КПП должен содержать 9 цифр'
            )
        ]
    )
    bank_account = forms.CharField(
        max_length=20, 
        label="Расчетный счет",
        validators=[
            RegexValidator(
                regex=r'^\d{20}$',
                message='Расчетный счет должен содержать 20 цифр'
            )
        ]
    )
    director_full_name = forms.CharField(
        max_length=200, 
        label="ФИО директора",
        help_text="Полное имя руководителя организации"
    )
    organization_type = forms.ChoiceField(
        choices=[
            ('ООО', 'ООО'),
            ('ИП', 'ИП'),

        ],
        label="Тип организации",
        initial='ООО'
    )
    contact_phone = forms.CharField(
        max_length=20, 
        label="Контактный телефон",
        validators=[
            RegexValidator(
                regex=r'^\+?[1-9]\d{10,14}$',
                message='Введите корректный номер телефона'
            )
        ]
    )
    work_address = forms.CharField(
        max_length=500, 
        label="Адрес использования",
        widget=forms.Textarea(attrs={'rows': 2}),
        help_text="Адрес, где будут использоваться инструменты"
    )
    
    # Период аренды (только дата начала - общая для всех)
    start_date = forms.DateField(
        label="Дата начала аренды",
        widget=forms.DateInput(attrs={'type': 'date'}),
        required=True,
        help_text="Общая дата начала аренды для всех инструментов"
    )
    
    # Инструменты (множественные)
    tools = forms.CharField(
        widget=forms.HiddenInput(),
        required=False,
        help_text="JSON массив инструментов с индивидуальными датами окончания"
    )
    
    # Общая сумма
    total_amount = forms.DecimalField(
        label="Общая сумма", 
        decimal_places=2,
        min_value=0.01
    )
    
    # Скидка
    discount = forms.DecimalField(
        label="Скидка (%)", 
        decimal_places=2,
        min_value=0,
        max_value=100,
        required=False,
        initial=0,
        help_text="Скидка в процентах, применяемая к итоговой сумме (0-100%)"
    )
    
    # Номер договора
    contract_number = forms.CharField(
        max_length=50, 
        label="Номер договора", 
        required=False,
    )
    
    def clean(self):
        cleaned_data = super().clean()
        user_id = cleaned_data.get('user_id')
        company_name = cleaned_data.get('company_name')
        tools_data = cleaned_data.get('tools')
        start_date = cleaned_data.get('start_date')
        
        # Проверка клиента
        if not user_id and not company_name:
            raise forms.ValidationError("Необходимо либо выбрать клиента из базы, либо заполнить данные организации")
        
        # Проверка обязательных полей для юр. лица
        if not company_name:
            raise forms.ValidationError("Необходимо указать название организации")
        
        if not cleaned_data.get('inn'):
            raise forms.ValidationError("Необходимо указать ИНН")
        
        if not cleaned_data.get('kpp'):
            raise forms.ValidationError("Необходимо указать КПП")
        
        if not cleaned_data.get('bank_account'):
            raise forms.ValidationError("Необходимо указать расчетный счет")
        
        if not cleaned_data.get('director_full_name'):
            raise forms.ValidationError("Необходимо указать ФИО директора")
        
        # Проверка даты начала
        if not start_date:
            raise forms.ValidationError("Необходимо указать дату начала аренды")
        
        # Проверка инструментов
        if not tools_data:
            raise forms.ValidationError("Необходимо добавить хотя бы один инструмент")
        
        try:
            import json
            from decimal import Decimal
            from datetime import date
            tools = json.loads(tools_data)
            if not tools:
                raise forms.ValidationError("Необходимо добавить хотя бы один инструмент")
            
            # Проверка каждого инструмента
            total_calculated = Decimal('0')
            for tool in tools:
                if not tool.get('tool_id') and not tool.get('tool_name'):
                    raise forms.ValidationError("Для каждого инструмента необходимо указать название или выбрать из базы")
                if not tool.get('tool_price') or Decimal(str(tool.get('tool_price', 0))) <= 0:
                    raise forms.ValidationError("Цена инструмента должна быть больше нуля")
                if not tool.get('tool_quantity') or int(tool.get('tool_quantity', 0)) <= 0:
                    raise forms.ValidationError("Количество инструмента должно быть больше нуля")
                
                # Проверка даты окончания для инструмента
                tool_end_date = tool.get('tool_end_date')
                if not tool_end_date:
                    raise forms.ValidationError("Для каждого инструмента необходимо указать дату окончания аренды")
                
                # Проверка, что дата окончания не раньше даты начала
                try:
                    end_date = date.fromisoformat(tool_end_date)
                    if end_date < start_date:
                        raise forms.ValidationError(f"Дата окончания аренды для инструмента не может быть раньше даты начала ({start_date})")
                except ValueError:
                    raise forms.ValidationError("Неверный формат даты окончания аренды")
                
                # Проверка доступности инструмента из базы
                if tool.get('tool_id'):
                    from tool.models import Tool
                    try:
                        tool_obj = Tool.objects.get(tool_id=tool.get('tool_id'))
                        if tool_obj.status != 'available':
                            raise forms.ValidationError(f"Инструмент '{tool_obj.name}' недоступен (статус: {tool_obj.get_status_display()})")
                    except Tool.DoesNotExist:
                        raise forms.ValidationError(f"Инструмент с ID {tool.get('tool_id')} не найден в базе")
                
                # Рассчитываем стоимость для инструмента
                rental_days = max((end_date - start_date).days, 1)
                tool_total = Decimal(str(tool.get('tool_price', 0))) * int(tool.get('tool_quantity', 0)) * rental_days
                total_calculated += tool_total
            
            # Проверка общей суммы с учетом скидки
            total_amount = cleaned_data.get('total_amount', 0)
            discount = cleaned_data.get('discount', 0)
            
            # Используем Decimal для всех вычислений, избегая float
            discount_decimal = Decimal(str(discount))
            discount_multiplier = Decimal('1') - (discount_decimal / Decimal('100'))
            total_with_discount = total_calculated * discount_multiplier
            
            if abs(total_amount - total_with_discount) > Decimal('0.01'):
                raise forms.ValidationError(f"Общая сумма должна быть равна {total_with_discount:.2f} (сумма всех инструментов с учетом скидки {discount}%)")
                
        except json.JSONDecodeError:
            raise forms.ValidationError("Ошибка в данных инструментов")
        
        return cleaned_data

class ManageDepositForm(forms.Form):
    user = forms.ModelChoiceField(queryset=UserProfile.objects.all(), label='Пользователь')
    amount = forms.DecimalField(
        label='Сумма', 
        decimal_places=2,
        min_value=0.01
    )
    operation_type = forms.ChoiceField(
        choices=[('deposit', 'Пополнение'), ('withdraw', 'Списание')], 
        label='Тип операции'
    )
    description = forms.CharField(
        label='Описание', 
        required=False,
        widget=forms.Textarea(attrs={'rows': 3})
    ) 