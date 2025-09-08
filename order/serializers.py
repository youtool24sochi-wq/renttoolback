from rest_framework import serializers
from .models import Order, OrderItem, Review
from tool.serializers import ToolListSerializer
from .business_logic.validators import ToolValidator, CustomerDataValidator, OrderFinalValidator, FileValidator, FinalOrderCreateValidator, CheckoutDataValidator, CheckoutPendingOrdersValidator
import logging
# Базовый сериализатор для всех заказов
class BaseOrderSerializer(serializers.ModelSerializer):
    checkout_step_display = serializers.CharField(source='get_checkout_step_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    
    class Meta:
        model = Order
        fields = [
            'id', 'status', 'status_display', 'created_at', 'updated_at',
            'order_type', 'checkout_step', 'checkout_step_display'
        ]

# Сериализатор для позиций заказа
class OrderItemSerializer(serializers.ModelSerializer):
    tool = ToolListSerializer(read_only=True)
    price = serializers.ReadOnlyField()  # Добавляем как ReadOnlyField для вычисляемого свойства
    
    class Meta:
        model = OrderItem
        fields = ['id', 'tool', 'quantity', 'rental_days', 'start_date', 'end_date', 'price']

# Сериализатор для создания черновика заказа c = 1
class OrderDraftSerializer(BaseOrderSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    total_price = serializers.ReadOnlyField()
    
    class Meta(BaseOrderSerializer.Meta):
        fields = BaseOrderSerializer.Meta.fields + [
            'start_date', 'end_date', 'work_address', 'items', 'total_price'
        ]

# Сериализатор для данных заказа c = 2
class OrderCustomerDataSerializer(BaseOrderSerializer):
    items = OrderItemSerializer(many=True, read_only=True)  # Добавляем поле items
    total_price = serializers.ReadOnlyField()  # Добавляем поле total_price
    
    customer_data_type = serializers.ChoiceField(
        choices=[
            ('individual', 'Паспортные данные (физ. лицо)'),
            ('legal', 'Данные организации (юр. лицо)'),
        ],
        help_text='Тип данных заказчика'
    )
    work_address = serializers.CharField(
        required=False, 
        allow_blank=True,
        help_text='Адрес использования инструмента'
    )
    payment_method = serializers.ChoiceField(
        choices=[
            ('cash', 'Наличные'),
            ('online', 'Онлайн'),
        ],
        help_text='Способ оплаты'
    )
    
    # Для физических лиц
    first_name = serializers.CharField(max_length=50, required=False)
    middle_name = serializers.CharField(max_length=50, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=50, required=False)
    phone = serializers.CharField(max_length=20, required=False)
    address = serializers.CharField(required=False, allow_blank=True)
    inn = serializers.CharField(max_length=12, required=False, allow_blank=True)
    
    # Паспортные данные
    passport_series = serializers.CharField(max_length=4, required=False, allow_blank=True)
    passport_number = serializers.CharField(max_length=6, required=False, allow_blank=True)
    passport_issued_by = serializers.CharField(required=False, allow_blank=True)
    passport_issued_date = serializers.DateField(required=False, allow_null=True)
    passport_department = serializers.CharField(max_length=10, required=False, allow_blank=True)
    birth_date = serializers.DateField(required=False, allow_null=True)
    birth_place = serializers.CharField(required=False, allow_blank=True)
    
    # Для юридических лиц
    organization_type = serializers.ChoiceField(
        choices=[
            ('LLC', 'ООО'),
            ('IP', 'ИП'),
        ],
        required=False
    )
    company_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    legal_address = serializers.CharField(required=False, allow_blank=True)
    legal_inn = serializers.CharField(max_length=12, required=False, allow_blank=True)
    kpp = serializers.CharField(max_length=9, required=False, allow_blank=True)
    bank_account = serializers.CharField(max_length=20, required=False, allow_blank=True)
    director_full_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    
    class Meta(BaseOrderSerializer.Meta):
        fields = BaseOrderSerializer.Meta.fields + [
            'start_date', 'end_date', 'work_address', 'items', 'total_price',  # Добавляем start_date, end_date, items, total_price
            'customer_data_type', 'first_name', 'middle_name', 'last_name', 'phone',
            'address', 'inn', 'passport_series', 'passport_number', 'passport_issued_by',
            'passport_issued_date', 'passport_department', 'birth_date', 'birth_place',
            'organization_type', 'company_name', 'legal_address', 'legal_inn', 'kpp',
            'bank_account', 'director_full_name', 'payment_method'
        ]
    
    def to_representation(self, instance):
        """Переопределяем сериализацию для получения данных из профиля пользователя"""
        logger = logging.getLogger(__name__)
        
        data = super().to_representation(instance)
        logger.info(f"Начинаем сериализацию заказа {instance.id} с checkout_step: {instance.checkout_step}")
        
        # Получаем данные заказчика из профиля
        customer_data = instance.get_customer_data()
        logger.info(f"Получены данные заказчика: {customer_data}")
        
        if customer_data and customer_data.get('type') == 'individual':
            # Заполняем поля физического лица
            # Получаем данные напрямую из профиля пользователя
            if instance.user_profile:
                profile = instance.user_profile
                data['first_name'] = profile.first_name or ''
                data['middle_name'] = profile.middle_name or ''
                data['last_name'] = profile.last_name or ''
                data['phone'] = profile.phone or ''
                data['address'] = profile.address or ''
                data['inn'] = profile.inn or ''
                data['passport_series'] = profile.passport_series or ''
                data['passport_number'] = profile.passport_number or ''
                data['passport_issued_by'] = profile.passport_issued_by or ''
                data['passport_issued_date'] = profile.passport_issued_date
                data['passport_department'] = profile.passport_department or ''
                data['birth_date'] = profile.birth_date
                data['birth_place'] = profile.birth_place or ''
            else:
                # Fallback на данные из customer_data
                data['first_name'] = customer_data.get('full_name', '').split()[0] if customer_data.get('full_name') else ''
                data['last_name'] = customer_data.get('full_name', '').split()[-1] if customer_data.get('full_name') else ''
                data['middle_name'] = ' '.join(customer_data.get('full_name', '').split()[1:-1]) if customer_data.get('full_name') and len(customer_data.get('full_name', '').split()) > 2 else ''
                data['phone'] = customer_data.get('phone', '')
                data['address'] = customer_data.get('address', '')
                data['inn'] = customer_data.get('inn', '')
                data['passport_series'] = customer_data.get('passport_series', '')
                data['passport_number'] = customer_data.get('passport_number', '')
                data['passport_issued_by'] = customer_data.get('passport_issued_by', '')
                data['passport_issued_date'] = customer_data.get('passport_issued_date')
                data['passport_department'] = customer_data.get('passport_department', '')
                data['birth_date'] = customer_data.get('birth_date')
                data['birth_place'] = customer_data.get('birth_place', '')
            
            logger.info(f"Заполнены данные физического лица: passport_series={data['passport_series']}, birth_date={data['birth_date']}")
            
        elif customer_data and customer_data.get('type') == 'legal':
            # Заполняем поля юридического лица
            data['organization_type'] = customer_data.get('organization_type', '')
            data['company_name'] = customer_data.get('company_name', '')
            data['legal_address'] = customer_data.get('legal_address', '')
            data['legal_inn'] = customer_data.get('inn', '')
            data['kpp'] = customer_data.get('kpp', '')
            data['bank_account'] = customer_data.get('bank_account', '')
            data['director_full_name'] = customer_data.get('director_full_name', '')
            # Контактные данные
            data['first_name'] = customer_data.get('contact_name', '').split()[0] if customer_data.get('contact_name') else ''
            data['last_name'] = customer_data.get('contact_name', '').split()[-1] if customer_data.get('contact_name') else ''
            data['phone'] = customer_data.get('contact_phone', '')
            
            logger.info(f"Заполнены данные юридического лица: company_name={data['company_name']}")
        
        logger.info(f"Финальные данные сериализации: {data}")
        return data
    
    def validate(self, data):
        """Валидация данных заказчика"""
        # Получаем order из контекста для валидации
        order = self.context.get('order')
        if order:
            # Валидируем готовность профиля для checkout
            CheckoutDataValidator.validate_customer_data_type(data, order)
        
        return data

# Сериализатор финализации заказа c = 3
class OrderFinalSerializer(BaseOrderSerializer):
    items = OrderItemSerializer(many=True, read_only=True)  # Добавляем поле items
    total_price = serializers.ReadOnlyField()  # Добавляем поле total_price
    
    agreement_accepted = serializers.BooleanField(help_text="Согласие с офертой")
    contract_accepted = serializers.BooleanField(help_text="Согласие с договором")
    receipt = serializers.FileField(required=False, help_text="Чек об оплате (обязателен для онлайн оплаты)")
    
    class Meta(BaseOrderSerializer.Meta):
        fields = BaseOrderSerializer.Meta.fields + [
            'start_date', 'end_date', 'work_address', 'items', 'total_price',
            'agreement_accepted', 'contract_accepted', 'receipt'
        ]
    
    def validate(self, data):
        """Валидация финализации"""
        # Проверяем что пользователь принял оферту и договор
        if not data.get('agreement_accepted'):
            raise serializers.ValidationError("прими оферту")
        
        if not data.get('contract_accepted'):
            raise serializers.ValidationError("прими договор")
        
        # Проверяем обязательность чека в зависимости от способа оплаты
        order = self.context.get('order')
        if order and order.payment_method == 'online':
            receipt = data.get('receipt')
            if not receipt:
                raise serializers.ValidationError("Для онлайн оплаты необходимо загрузить чек об оплате")
        
        # Дополнительная валидация через OrderFinalValidator
        validated_data = OrderFinalValidator.validate_finalization(data)
        
        # Проверяем готовность заказа к финализации
        if order:
            # Проверяем что заказ в правильном статусе и checkout_step
            if order.status != 'draft':
                raise serializers.ValidationError("Заказ должен быть в статусе черновика")
            
            if order.checkout_step != 'customer_data':
                raise serializers.ValidationError("Сначала нужно заполнить данные заказчика")
        
        return validated_data

# Сериализатор для создания заказа (ваш формат)
class CreateOrderSerializer(serializers.Serializer):
    tool_ids = serializers.ListField(
        child=serializers.DictField(),
        min_length=1,
        help_text="Список инструментов с количеством дней и количеством"
    )
    start_date = serializers.DateField(
        input_formats=['%d/%m/%Y'],
        help_text="Дата начала аренды в формате DD/MM/YYYY"
    )
    
    def validate_tool_ids(self, value):
        return ToolValidator.validate_tool_ids(value)
    
    def validate_start_date(self, value):
        return ToolValidator.validate_start_date(value)
    
    def validate(self, data):
        """Валидация создания checkout - проверяем отсутствие заказов в статусе pending"""
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            # Проверяем, что у пользователя нет заказов в статусе pending
            CheckoutPendingOrdersValidator.validate_no_pending_orders(request.user)
        
        return data

# Сериализатор для отзывов
class ReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = Review
        fields = ['id', 'tool', 'order', 'rating', 'comment']
        read_only_fields = ['id']
    
    def validate(self, data):
        user = self.context['request'].user
        order = data.get('order')
        
        if order and order.user != user:
            raise serializers.ValidationError("Вы можете оставить отзыв только на свои заказы")
        
        return data