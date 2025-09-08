from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import datetime, timedelta
import random
import logging

from account.models import UserProfile, Cart, CartItem
from tool.models import Tool, Category, ToolImage
from order.models import Order, OrderItem, OrderStatusLog, Review, Location
from document.models import Contract, DocumentTemplate
from payment.models import Payment, Deposit
from analytics.models import DailyMetrics

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Populate database with test data for all models'

    def add_arguments(self, parser):
        parser.add_argument(
            '--users',
            type=int,
            default=10,
            help='Number of test users to create'
        )
        parser.add_argument(
            '--tools',
            type=int,
            default=20,
            help='Number of test tools to create'
        )
        parser.add_argument(
            '--orders',
            type=int,
            default=30,
            help='Number of test orders to create'
        )

    def handle(self, *args, **options):
        self.stdout.write('Starting test data population...')
        
        try:
            # Create categories
            categories = self.create_categories()
            
            # Create tools
            tools = self.create_tools(categories, options['tools'])
            
            # Create locations
            locations = self.create_locations()
            
            # Create users and profiles
            users = self.create_users(options['users'])
            
            # Create orders
            orders = self.create_orders(users, tools, locations, options['orders'])
            
            # Create payments and deposits
            self.create_payments_and_deposits(users, orders)
            
            # Create contracts and documents
            self.create_contracts(orders)
            
            # Create analytics data
            self.create_analytics_data()
            
            # Create test payments for analytics
            self.create_test_payments()
            
            self.stdout.write(
                self.style.SUCCESS('Successfully populated test data!')
            )
            
        except Exception as e:
            logger.error(f"Error populating test data: {e}")
            self.stdout.write(
                self.style.ERROR(f'Error: {e}')
            )

    def create_categories(self):
        categories_data = [
            {'name': 'Электроинструменты', 'description': 'Дрели, шуруповерты, болгарки'},
            {'name': 'Садовая техника', 'description': 'Газонокосилки, триммеры'},
            {'name': 'Строительные инструменты', 'description': 'Молотки, пилы, уровни'},
            {'name': 'Измерительные приборы', 'description': 'Нивелиры, теодолиты'},
            {'name': 'Компрессоры', 'description': 'Воздушные компрессоры'},
        ]
        
        categories = []
        for cat_data in categories_data:
            category, created = Category.objects.get_or_create(
                name=cat_data['name'],
                defaults={'description': cat_data['description']}
            )
            categories.append(category)
            if created:
                self.stdout.write(f'Created category: {category.name}')
        
        return categories

    def create_tools(self, categories, count):
        tools_data = [
            'Дрель ударная', 'Шуруповерт', 'Болгарка', 'Перфоратор',
            'Газонокосилка', 'Триммер', 'Бензопила', 'Компрессор',
            'Нивелир', 'Теодолит', 'Молоток отбойный', 'Пила циркулярная',
            'Генератор', 'Сварочный аппарат', 'Краскопульт', 'Лебедка'
        ]
        
        brands = ['Bosch', 'Makita', 'DeWalt', 'Hitachi', 'Milwaukee', 'Ryobi']
        
        tools = []
        for i in range(count):
            tool_name = random.choice(tools_data)
            brand = random.choice(brands)
            
            tool, created = Tool.objects.get_or_create(
                name=f"{brand} {tool_name} {random.randint(1000, 9999)}",
                defaults={
                    'description': f'Профессиональный {tool_name.lower()} от {brand}',
                    'category': random.choice(categories),
                    'brand': brand,
                    'price_per_day': random.randint(500, 3000),
                    'stock_quantity': random.randint(1, 5),
                    'status': 'available',
                    'discount': random.randint(0, 20),
                    'appraisal_value': random.randint(5000, 50000),
                    'specs': {
                        'Мощность': f'{random.randint(500, 2000)} Вт',
                        'Вес': f'{random.randint(1, 10)} кг',
                        'Гарантия': f'{random.randint(6, 24)} месяцев'
                    }
                }
            )
            tools.append(tool)
            if created:
                self.stdout.write(f'Created tool: {tool.name}')
        
        return tools

    def create_locations(self):
        locations_data = [
            {'name': 'Центральный склад', 'address': 'ул. Ленина, 1, Сочи', 'phone': '+78622401234'},
            {'name': 'Склад Адлер', 'address': 'ул. Мира, 10, Сочи', 'phone': '+78622405678'},
            {'name': 'Склад Лазаревское', 'address': 'ул. Победы, 5, Сочи', 'phone': '+78622409012'},
        ]
        
        locations = []
        for loc_data in locations_data:
            location, created = Location.objects.get_or_create(
                name=loc_data['name'],
                defaults={
                    'address': loc_data['address'],
                    'phone': loc_data['phone']
                }
            )
            locations.append(location)
            if created:
                self.stdout.write(f'Created location: {location.name}')
        
        return locations

    def create_users(self, count):
        users = []
        for i in range(count):
            username = f'testuser{i+1}'
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    'email': f'{username}@test.com',
                    'first_name': f'Тест{i+1}',
                    'last_name': f'Пользователь{i+1}',
                    'is_active': True
                }
            )
            
            if created:
                user.set_password('testpass123')
                user.save()
                
                # Create user profile
                profile, profile_created = UserProfile.objects.get_or_create(
                    user=user,
                    defaults={
                        'phone': f'+7900123{i:04d}',
                        'first_name': user.first_name,
                        'last_name': user.last_name,
                        'email': user.email,
                        'email_verified': True
                    }
                )
                
                # Create cart
                Cart.objects.get_or_create(user=user)
                
                self.stdout.write(f'Created user: {username}')
            
            users.append(user)
        
        return users

    def create_orders(self, users, tools, locations, count):
        order_types = ['rental']  # Убираем purchase, оставляем только rental
        statuses = ['pending', 'confirmed', 'in_progress', 'completed']
        
        orders = []
        for i in range(count):
            user = random.choice(users)
            order, created = Order.objects.get_or_create(
                id=i+1,
                defaults={
                    'user': user,
                    'order_type': random.choice(order_types),
                    'status': random.choice(statuses),
                    'total_price': random.randint(1000, 50000),
                    'location': random.choice(locations),
                    'created_at': timezone.now() - timedelta(days=random.randint(0, 30))
                }
            )
            
            if created:
                # Create order items
                order_tools = random.sample(tools, random.randint(1, 3))
                for tool in order_tools:
                    days = random.randint(1, 7) if order.order_type == 'rental' else 1
                    OrderItem.objects.create(
                        order=order,
                        tool=tool,
                        quantity=random.randint(1, 2),
                        price=tool.price_per_day,
                        rental_days=days if order.order_type == 'rental' else None,
                        daily_rate=tool.price_per_day if order.order_type == 'rental' else None
                    )
                
                # Create status log
                OrderStatusLog.objects.create(
                    order=order,
                    old_status='draft',
                    new_status=order.status,
                    changed_by=user,
                    comment='Автоматически создано при тестировании'
                )
                
                self.stdout.write(f'Created order: {order.id}')
            
            orders.append(order)
        
        return orders

    def create_payments_and_deposits(self, users, orders):
        payment_methods = ['card', 'cash', 'online']
        payment_statuses = ['completed', 'pending']
        
        for user in users[:5]:  # Create deposits for first 5 users
            amount = random.randint(5000, 50000)
            Deposit.add_operation(
                user=user,
                amount=amount,
                operation_type='deposit',
                description='Начальный депозит для тестирования',
                created_by=user
            )
        
        for order in orders[:10]:  # Create payments for first 10 orders
            Payment.objects.get_or_create(
                order=order,
                defaults={
                    'user': order.user,
                    'amount': order.total_price,
                    'payment_method': random.choice(payment_methods),
                    'status': random.choice(payment_statuses),
                    'description': f'Платеж за заказ #{order.id}',
                    'completed_at': order.created_at + timedelta(hours=1) if random.choice([True, False]) else None
                }
            )

    def create_contracts(self, orders):
        for order in orders[:5]:  # Create contracts for first 5 orders
            if order.order_type == 'rental':
                contract, created = Contract.objects.get_or_create(
                    order=order,
                    defaults={
                        'status': 'draft'
                    }
                )
                
                if created:
                    self.stdout.write(f'Created contract for order: {order.id}')

    def create_analytics_data(self):
        # Create analytics data for last 30 days
        for i in range(30):
            date = timezone.now().date() - timedelta(days=i)
            
            DailyMetrics.objects.get_or_create(
                date=date,
                defaults={
                    'total_orders': random.randint(0, 10),
                    'completed_orders': random.randint(0, 8),
                    'cancelled_orders': random.randint(0, 2),
                    'total_revenue': random.randint(0, 100000),
                    'daily_revenue': random.randint(0, 50000),
                    'active_rentals': random.randint(0, 20),
                    'new_customers': random.randint(0, 5),
                    'total_deposits': random.randint(0, 200000),
                    'deposit_operations': random.randint(0, 15)
                }
            )
        
        self.stdout.write('Created analytics data for last 30 days')

    def create_test_payments(self):
        """Создать тестовые платежи для демонстрации статистики"""
        from payment.models import Payment
        from order.models import Order
        from django.contrib.auth import get_user_model
        
        User = get_user_model()
        
        # Получаем существующие заказы и пользователей
        orders = list(Order.objects.all())
        users = list(User.objects.all())
        
        if not orders or not users:
            self.stdout.write('No orders or users found for creating payments')
            return
        
        payment_methods = ['card', 'cash', 'online', 'deposit']
        payment_statuses = ['completed', 'pending', 'failed', 'cancelled']
        
        # Создаем платежи за последние 30 дней
        for i in range(50):
            # Случайная дата за последние 30 дней
            days_ago = random.randint(0, 30)
            created_at = timezone.now() - timedelta(days=days_ago)
            
            # Случайные данные
            order = random.choice(orders)
            user = random.choice(users)
            amount = random.randint(1000, 50000)
            payment_method = random.choice(payment_methods)
            status = random.choice(payment_statuses)
            
            Payment.objects.create(
                order=order,
                user=user,
                amount=amount,
                payment_method=payment_method,
                status=status,
                description=f'Тестовый платеж #{i+1}',
                created_at=created_at
            )
        
        self.stdout.write('Created 50 test payments') 