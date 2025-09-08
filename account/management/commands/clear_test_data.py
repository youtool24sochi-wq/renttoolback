from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
import logging

from account.models import UserProfile, Cart, CartItem
from tool.models import Tool, Category, ToolImage
from order.models import Order, OrderItem, OrderStatusLog, Review, Location
from document.models import Contract, DocumentTemplate, AcceptanceAct
from payment.models import Payment, Deposit
from analytics.models import DailyMetrics

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Clear all test data from database'

    def add_arguments(self, parser):
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Confirm deletion of all test data',
        )

    def handle(self, *args, **options):
        if not options['confirm']:
            self.stdout.write(
                self.style.WARNING(
                    'This will delete ALL test data! Run with --confirm to proceed.'
                )
            )
            return

        self.stdout.write('Clearing test data...')
        
        try:
            # Clear in reverse order to respect foreign key constraints
            DailyMetrics.objects.all().delete()
            AcceptanceAct.objects.all().delete()
            Contract.objects.all().delete()
            Payment.objects.all().delete()
            Deposit.objects.all().delete()
            Review.objects.all().delete()
            OrderStatusLog.objects.all().delete()
            OrderItem.objects.all().delete()
            Order.objects.all().delete()
            CartItem.objects.all().delete()
            Cart.objects.all().delete()
            ToolImage.objects.all().delete()
            Tool.objects.all().delete()
            Category.objects.all().delete()
            Location.objects.all().delete()
            
            # Clear test users (keep superusers)
            UserProfile.objects.filter(user__username__startswith='testuser').delete()
            User.objects.filter(username__startswith='testuser').delete()
            
            self.stdout.write(
                self.style.SUCCESS('Successfully cleared all test data!')
            )
            
        except Exception as e:
            logger.error(f"Error clearing test data: {e}")
            self.stdout.write(
                self.style.ERROR(f'Error: {e}')
            ) 