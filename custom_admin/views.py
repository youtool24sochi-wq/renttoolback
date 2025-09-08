from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.conf import settings
from django.utils import timezone
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.views.decorators.csrf import csrf_exempt
from docx import Document
from docx.shared import Inches
from io import BytesIO
import os
from datetime import datetime, date, time, timedelta
import csv
import logging
import json
from decimal import Decimal

# Настройка логгера
logger = logging.getLogger(__name__)

# Импорт сервисов
from services.deposit_service import DepositService
from services.analytics_service import AnalyticsService
from analytics.services import AnalyticsQueryService
from services.order_service import OrderService
from services.document_service import DocumentService

# Импорт моделей
from tool.models import Tool, Category
from account.models import UserProfile, LegalProfile, Cart, CartItem
from order.models import Order, OrderItem, OrderStatusLog, Review, Location
from document.models import Contract, DocumentTemplate
from payment.models import Payment, Deposit
from analytics.models import DailyMetrics
from .forms import ManualContractForm, ManualLegalContractForm

User = get_user_model()

@transaction.atomic
def manual_contract(request):
    """Ручная генерация договора для физического лица"""
    if request.method == 'POST':
        form = ManualContractForm(request.POST)
        if form.is_valid():
            try:
                # Получаем данные из формы
                user = form.cleaned_data.get('user_id')
                client_name = form.cleaned_data.get('client_name')
                client_phone = form.cleaned_data.get('client_phone')
                work_address = form.cleaned_data.get('work_address')
                total_amount = form.cleaned_data.get('total_amount')
                contract_number = form.cleaned_data.get('contract_number')
                discount = form.cleaned_data.get('discount', 0)
                
                # Конвертируем скидку в Decimal для корректной работы
                if discount:
                    discount = Decimal(str(discount))
                else:
                    discount = Decimal('0')
                
                logger.info(f"DEBUG: Скидка из формы: {discount} (тип: {type(discount)})")
                
                # Если пользователь не выбран, создаем временного
                if not user and client_name:
                    # Создаем понятный username на основе имени и телефона
                    logger.info("Прошли первую проверку.")
                    
                    # Правильный парсинг ФИО: Фамилия Имя Отчество
                    client_parts = client_name.strip().split() if client_name else ['Клиент', 'Временный']
                    
                    if len(client_parts) == 1:
                        # Только имя
                        first_name = client_parts[0]
                        last_name = ''
                        middle_name = ''
                    elif len(client_parts) == 2:
                        # Фамилия Имя
                        last_name = client_parts[0]
                        first_name = client_parts[1]
                        middle_name = ''
                    elif len(client_parts) >= 3:
                        # Фамилия Имя Отчество (и возможно что-то еще)
                        last_name = client_parts[0]
                        first_name = client_parts[1]
                        middle_name = client_parts[2]
                    else:
                        first_name = 'Клиент'
                        last_name = 'Временный'
                        middle_name = ''
                    
                    # Создаем username: имя+телефон (убираем + и пробелы)
                    clean_phone = client_phone.replace('+', '').replace(' ', '').replace('-', '') if client_phone else '000'
                    base_username = f"{first_name.lower()}{clean_phone}"
                    
                    # Добавляем номер, если username уже существует
                    counter = 1
                    username = base_username
                    while User.objects.filter(username=username).exists():
                        username = f"{base_username}{counter}"
                        counter += 1
                    
                    user = User.objects.create(
                        username=username,
                        first_name=first_name,
                        last_name=last_name
                    )
                    
                    # Создаем профиль пользователя (используем get_or_create для избежания дублирования)
                    profile, created = UserProfile.objects.get_or_create(
                        user=user,
                        defaults={
                            'phone': client_phone,
                            'first_name': first_name,
                            'last_name': last_name,
                            'middle_name': middle_name,
                            'address': work_address,
                            'passport_series': form.cleaned_data['passport_series'],
                            'passport_number': form.cleaned_data['passport_number'],
                            'passport_issued_by': form.cleaned_data['passport_issued'],
                            'passport_issued_date': form.cleaned_data['passport_date'],
                            'passport_department': form.cleaned_data['passport_department']
                        }
                    )
                    
                    if not created:
                        # Обновляем существующий профиль
                        profile.phone = client_phone
                        profile.first_name = first_name
                        profile.last_name = last_name
                        profile.middle_name = middle_name
                        profile.address = work_address
                        profile.passport_series = form.cleaned_data['passport_series']
                        profile.passport_number = form.cleaned_data['passport_number']
                        profile.passport_issued_by = form.cleaned_data['passport_issued']
                        profile.passport_issued_date = form.cleaned_data['passport_date']
                        profile.passport_department = form.cleaned_data['passport_department']
                        profile.save()
                else:
                    # Если пользователь уже выбран, получаем его профиль
                    profile = getattr(user, 'profile', None)
                    if not profile:
                        # Создаем профиль если его нет
                        profile, created = UserProfile.objects.get_or_create(
                            user=user,
                            defaults={
                                'phone': client_phone or '',
                                'first_name': user.first_name or '',
                                'last_name': user.last_name or '',
                                'address': work_address or '',
                                'passport_series': form.cleaned_data.get('passport_series', ''),
                                'passport_number': form.cleaned_data.get('passport_number', ''),
                                'passport_issued_by': form.cleaned_data.get('passport_issued', ''),
                                'passport_issued_date': form.cleaned_data.get('passport_date'),
                                'passport_department': form.cleaned_data.get('passport_department', '')
                            }
                        )
                logger.info("Перешли к заказу.")
                # Создаем заказ
                start_date = form.cleaned_data.get('start_date')
                logger.info("Прошли заказ")
                
                if start_date:
                    if isinstance(start_date, date):
                        # Используем текущее время вместо 00:00
                        current_time = timezone.now().time()
                        start_date = datetime.combine(start_date, current_time)
                    if timezone.is_naive(start_date):
                        start_date = timezone.make_aware(start_date)
                logger.info("Перешли к созданию")
                # Создаем заказ с корректными данными
                order = Order.objects.create(
                    user=user,
                    user_profile=profile,  # Устанавливаем profile сразу
                    customer_data_type='individual',
                    order_type='rental',
                    status='pending',
                    final_discount=discount,
                    work_address=work_address,
                    start_date=start_date,
                    end_date=None,  # end_date будет рассчитан автоматически на основе позиций
                    agreement_accepted=True,
                    contract_accepted=True
                )
                
                # Убираем лишнее сохранение user_profile
                logger.info(f"Заказ {order.id} создан с профилем пользователя {profile.id if profile else 'Не найден'}")
                
                # Отправляем уведомление о создании заказа
                try:
                    from order.tasks import send_order_created_notification
                    logger.info(f"Отправляем уведомление о создании заказа {order.id} через manual_contract")
                    send_order_created_notification.delay(order.id)
                except Exception as e:
                    logger.error(f"Ошибка отправки уведомления о создании заказа {order.id}: {e}")
                
                # Добавляем инструменты из JSON
                tools_data = json.loads(form.cleaned_data.get('tools', '[]'))
                
                if not tools_data:
                    messages.error(request, 'Не выбрано ни одного инструмента')
                    return redirect('/admin/manual_contract/')
                
                # Переменная для отслеживания максимальной даты окончания
                max_end_date = None
                
                for tool_data in tools_data:
                    tool_id = tool_data.get('tool_id')
                    tool_name = tool_data.get('tool_name')
                    tool_price = tool_data.get('tool_price')
                    tool_quantity = tool_data.get('tool_quantity')
                    tool_end_date = tool_data.get('tool_end_date')
                    
                    if tool_id:
                        # Инструмент из базы
                        try:
                            tool = Tool.objects.get(tool_id=tool_id)
                        except Tool.DoesNotExist:
                            messages.warning(request, f'Инструмент с ID {tool_id} не найден')
                            continue
                        
                        # Проверяем доступность инструмента
                        if tool.status != 'available':
                            messages.warning(request, f'Инструмент "{tool.name}" недоступен (статус: {tool.get_status_display()})')
                        
                        # Рассчитываем период аренды для конкретного инструмента
                        rental_days = 1
                        tool_end_datetime = None
                        logger.info(f"DEBUG: Проверяем условие: start_date = {start_date}, tool_end_date = {tool_end_date}")
                        logger.info(f"DEBUG: start_date is None = {start_date is None}, tool_end_date is None = {tool_end_date is None}")
                        
                        if start_date and tool_end_date:
                            logger.info(f"DEBUG: Условие выполнено, начинаем расчет")
                            try:
                                # Конвертируем tool_end_date в datetime
                                if isinstance(tool_end_date, str):
                                    tool_end_datetime = datetime.combine(date.fromisoformat(tool_end_date), time.max)
                                else:
                                    tool_end_datetime = tool_end_date
                                
                                # Убеждаемся что обе даты в одном timezone
                                if timezone.is_naive(tool_end_datetime):
                                    tool_end_datetime = timezone.make_aware(tool_end_datetime)
                                
                                # Приводим к одной timezone для корректного расчета
                                if start_date.tzinfo != tool_end_datetime.tzinfo:
                                    if timezone.is_naive(start_date):
                                        start_date = timezone.make_aware(start_date)
                                    if timezone.is_naive(tool_end_datetime):
                                        tool_end_datetime = timezone.make_aware(tool_end_datetime)
                                
                                # Рассчитываем разность в днях
                                delta = tool_end_datetime.date() - start_date.date()
                                rental_days = max(delta.days, 1)
                                
                                logger.info(f"Инструмент {tool.name}: период аренды {rental_days} дней (с {start_date.date()} по {tool_end_datetime.date()})")
                                logger.info(f"DEBUG: start_date.date() = {start_date.date()}, tool_end_datetime.date() = {tool_end_datetime.date()}")
                                logger.info(f"DEBUG: delta.days = {delta.days}, rental_days = {rental_days} (исправленный расчет)")
                            except (ValueError, TypeError) as e:
                                logger.warning(f"Ошибка расчета периода аренды для инструмента {tool.name}: {e}")
                                rental_days = 1
                                tool_end_datetime = None
                        
                        OrderItem.objects.create(
                            order=order,
                            tool=tool,
                            quantity=tool_quantity,
                            rental_days=rental_days,
                            start_date=start_date,
                            end_date=tool_end_datetime
                        )
                        
                        # Отслеживаем максимальную дату окончания
                        if tool_end_datetime:
                            if max_end_date is None or tool_end_datetime > max_end_date:
                                max_end_date = tool_end_datetime
                                logger.info(f"DEBUG: Обновлена максимальная дата окончания: {max_end_date}")
                
                # Устанавливаем end_date заказа на основе максимальной даты из всех инструментов
                if max_end_date:
                    order.end_date = max_end_date
                    order.save(update_fields=['end_date'])
                    logger.info(f"DEBUG: Установлен end_date заказа: {order.end_date}")
                elif start_date:
                    # Если даты инструментов не заданы, устанавливаем минимальный период (1 день)
                    order.end_date = start_date + timedelta(days=1)
                    order.save(update_fields=['end_date'])
                    logger.info(f"DEBUG: Установлен минимальный end_date заказа: {order.end_date}")

                # Обновляем total_price заказа на основе позиций
                logger.info(f"DEBUG: До update_total_price: order.final_discount = {order.final_discount}, order.total_price = {order.total_price}")
                
                # Принудительно обновляем заказ из базы данных, чтобы связанные объекты были доступны
                order.refresh_from_db()
                logger.info(f"DEBUG: После refresh_from_db order.id = {order.id}")
                
                order.update_total_price()
                logger.info(f"DEBUG: После update_total_price: order.total_price = {order.total_price}")
                
                # Проверяем, что скидка применилась корректно
                if order.final_discount and order.final_discount > 0:
                    logger.info(f"DEBUG: Скидка {order.final_discount}% применена к заказу {order.id}")
                    logger.info(f"DEBUG: Итоговая сумма с учетом скидки: {order.total_price}")
                else:
                    logger.info(f"DEBUG: Скидка не применялась, итоговая сумма: {order.total_price}")
                
                payment = Payment.objects.create(
                    order=order,
                    user=user,
                    amount=order.total_price,
                    payment_method='online',
                    status='pending',
                    description=f"Оплата заказа #{order.id}"
                )
                logger.info(f"Платеж {payment.payment_id} создан для заказа {order.id}: {payment.amount} ₽")
                
                # Проверяем, что платеж создался
                if payment and hasattr(payment, 'payment_id'):
                    logger.info(f"Платеж {payment.payment_id} успешно создан для заказа {order.id}: {payment.amount} ₽")
                else:
                    logger.warning(f"Платеж создан, но не имеет payment_id для заказа {order.id}")
                
                # Генерируем договор
                contract = DocumentService.generate_contract_for_order(order)
                
                if contract:
                    messages.success(request, f'Договор №{contract.contract_number} успешно создан!')
                    return redirect('/admin/document/contract/')
                else:
                    messages.error(request, 'Ошибка при создании договора')
                    return redirect('/admin/manual_contract/')
            except Exception as e:
                logger.error(f"Ошибка в manual_contract: {e}")
                messages.error(request, f'Ошибка: {str(e)}')
                return redirect('/admin/manual_contract/')
    else:
        form = ManualContractForm()
    
    # Генерируем номер договора
    base_number = 1850101
    total_contracts = Contract.objects.count()
    contract_number = f"{base_number + total_contracts + 1:04d}"
    
    # Добавляем доступные инструменты для шаблона
    available_tools = Tool.objects.filter(status='available')
    return render(request, 'admin/manual_contract_form.html', {
        'form': form, 
        'title': 'Ручная генерация договора',
        'available_tools': available_tools,
        'contract_number': contract_number
    })

@transaction.atomic
def manual_legal_contract(request):
    """Создание договора с юридическим лицом"""
    
    # Генерируем номер договора в начале функции
    base_number = 1850101
    total_contracts = Contract.objects.count()
    contract_number = f"{base_number + total_contracts + 1:04d}"
    
    if request.method == 'POST':
        form = ManualLegalContractForm(request.POST)
        
        if not form.is_valid():
            # Показываем ошибки пользователю
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"Ошибка в поле {field}: {error}")
            for error in form.non_field_errors():
                messages.error(request, f"Ошибка формы: {error}")
            return render(request, 'admin/manual_contract_legal_form.html', {
                'form': form,
                'title': 'Ручная генерация договора с юридическим лицом',
                'available_tools': Tool.objects.filter(status='available'),
                'contract_number': contract_number
            })
        
        if form.is_valid():
            try:
                # Получаем данные из формы
                user = form.cleaned_data.get('user_id')
                company_name = form.cleaned_data.get('company_name')
                legal_address = form.cleaned_data.get('legal_address')
                inn = form.cleaned_data.get('inn')
                kpp = form.cleaned_data.get('kpp')
                bank_account = form.cleaned_data.get('bank_account')
                director_full_name = form.cleaned_data.get('director_full_name')
                organization_type_display = form.cleaned_data.get('organization_type')
                contact_phone = form.cleaned_data.get('contact_phone')
                work_address = form.cleaned_data.get('work_address')
                total_amount = form.cleaned_data.get('total_amount')
                discount = form.cleaned_data.get('discount', 0)
                
                # Конвертируем скидку в Decimal для корректной работ
                if discount:
                    discount = Decimal(str(discount))
                else:
                    discount = Decimal('0')
                
                logger.info(f"DEBUG: Скидка из формы: {discount} (тип: {type(discount)})")
                
                # Конвертируем русские названия в коды для модели
                organization_type_map = {
                    'ООО': 'LLC',
                    'ИП': 'IP'
                }
                organization_type = organization_type_map.get(organization_type_display, 'LLC')
                
                # Если пользователь не выбран, создаем временного
                if not user and company_name:
                    # Правильно парсим ФИО директора: Фамилия Имя Отчество
                    director_parts = director_full_name.strip().split() if director_full_name else ['Директор', 'Компании']
                    
                    if len(director_parts) == 1:
                        # Только имя
                        first_name = director_parts[0]
                        last_name = ''
                        middle_name = ''
                    elif len(director_parts) == 2:
                        # Фамилия Имя
                        last_name = director_parts[0]
                        first_name = director_parts[1]
                        middle_name = ''
                    elif len(director_parts) >= 3:
                        # Фамилия Имя Отчество
                        last_name = director_parts[0]
                        first_name = director_parts[1]
                        middle_name = director_parts[2]
                    else:
                        first_name = 'Директор'
                        last_name = 'Компании'
                        middle_name = ''
                    
                    # Создаем понятный username на основе имени директора и телефона
                    clean_phone = contact_phone.replace('+', '').replace(' ', '').replace('-', '') if contact_phone else '000'
                    base_username = f"{first_name.lower()}{clean_phone}"
                    
                    # Добавляем номер, если username уже существует
                    counter = 1
                    username = base_username
                    while User.objects.filter(username=username).exists():
                        username = f"{base_username}{counter}"
                        counter += 1
                    
                    user = User.objects.create(
                        username=username,
                        first_name=first_name,
                        last_name=last_name
                    )
                    
                    # Создаем профиль пользователя для юр. лица с полными данными
                    user_profile, created = UserProfile.objects.get_or_create(
                        user=user,
                        defaults={
                            'phone': contact_phone,
                            'address': work_address,
                            'inn': inn,  # Добавляем ИНН
                            'first_name': first_name,
                            'last_name': last_name,
                            'middle_name': middle_name
                        }
                    )
                    
                    if not created:
                        # Обновляем существующий профиль
                        user_profile.phone = contact_phone
                        user_profile.address = work_address
                        user_profile.inn = inn
                        user_profile.first_name = first_name
                        user_profile.last_name = last_name
                        user_profile.middle_name = middle_name
                        user_profile.save()
                    
                    # Создаем профиль юридического лица
                    legal_profile, created = LegalProfile.objects.get_or_create(
                        user_profile=user_profile,
                        defaults={
                            'company_name': company_name,
                            'legal_address': legal_address,
                            'inn': inn,
                            'kpp': kpp,
                            'bank_account': bank_account,
                            'director_full_name': director_full_name,
                            'organization_type': organization_type
                        }
                    )
                    
                    if not created:
                        # Обновляем существующий профиль
                        legal_profile.company_name = company_name
                        legal_profile.legal_address = legal_address
                        legal_profile.inn = inn
                        legal_profile.kpp = kpp
                        legal_profile.bank_account = bank_account
                        legal_profile.director_full_name = director_full_name
                        legal_profile.organization_type = organization_type
                        legal_profile.save()
                else:
                    # Если пользователь выбран, получаем или создаем профиль
                    user_profile, created = UserProfile.objects.get_or_create(
                        user=user,
                        defaults={
                            'phone': contact_phone,
                            'address': work_address
                        }
                    )
                    
                    if created or not hasattr(user_profile, 'legal_profile'):
                        # Создаем или обновляем профиль юридического лица
                        legal_profile, created = LegalProfile.objects.get_or_create(
                            user_profile=user_profile,
                            defaults={
                                'company_name': company_name,
                                'legal_address': legal_address,
                                'inn': inn,
                                'kpp': kpp,
                                'bank_account': bank_account,
                                'director_full_name': director_full_name,
                                'organization_type': organization_type
                            }
                        )
                        
                        if not created:
                            # Обновляем существующий профиль
                            legal_profile.company_name = company_name
                            legal_profile.legal_address = legal_address
                            legal_profile.inn = inn
                            legal_profile.kpp = kpp
                            legal_profile.bank_account = bank_account
                            legal_profile.director_full_name = director_full_name
                            legal_profile.organization_type = organization_type
                            legal_profile.save()
                
                # Создаем заказ
                start_date = form.cleaned_data.get('start_date')
                end_date = form.cleaned_data.get('end_date')
                
                # Конвертируем date в datetime и добавляем timezone если нужно
                if start_date:
                    if isinstance(start_date, date):
                        # Используем текущее время вместо 00:00
                        current_time = timezone.now().time()
                        start_date = datetime.combine(start_date, current_time)
                    if timezone.is_naive(start_date):
                        start_date = timezone.make_aware(start_date)
                
                # Устанавливаем end_date если не задан
                if start_date and not end_date:
                    end_date = start_date + timedelta(days=1)
                elif end_date:
                    if isinstance(end_date, date):
                        end_date = datetime.combine(end_date, time.max)
                    if timezone.is_naive(end_date):
                        end_date = timezone.make_aware(end_date)
                
                # Создаем заказ с корректными данными
                order = Order.objects.create(
                    user=user,
                    user_profile=user_profile,
                    customer_data_type='legal',
                    order_type='rental',
                    status='pending',
                    final_discount=discount,
                    work_address=work_address,
                    start_date=start_date,
                    end_date=end_date,  # Теперь end_date всегда установлен
                    agreement_accepted=True,
                    contract_accepted=True
                )
                
                logger.info(f"Создан заказ {order.id} для юридического лица: {company_name}")
                
                # Отправляем уведомление о создании заказа
                try:
                    from order.tasks import send_order_created_notification
                    logger.info(f"Отправляем уведомление о создании заказа {order.id} через manual_legal_contract")
                    send_order_created_notification.delay(order.id)
                except Exception as e:
                    logger.error(f"Ошибка отправки уведомления о создании заказа {order.id}: {e}")
                
                # Добавляем инструменты из JSON
                tools_data = json.loads(form.cleaned_data.get('tools', '[]'))
                
                if not tools_data:
                    messages.error(request, 'Не выбрано ни одного инструмента')
                    return redirect('/admin/manual_contract/')
                logger.info(f"DEBUG: tools_data = {tools_data}")
                logger.info(f"DEBUG: start_date = {start_date}")
                
                # Переменная для отслеживания максимальной даты окончания
                max_end_date = None
                
                for tool_data in tools_data:
                    tool_id = tool_data.get('tool_id')
                    tool_name = tool_data.get('tool_name')
                    tool_price = tool_data.get('tool_price')
                    tool_quantity = tool_data.get('tool_quantity')
                    tool_end_date = tool_data.get('tool_end_date')
                    
                    logger.info(f"DEBUG: Обрабатываем инструмент {tool_name}")
                    logger.info(f"DEBUG: tool_end_date из формы = {tool_end_date} (тип: {type(tool_end_date)})")
                    
                    if tool_id:
                        # Инструмент из базы
                        try:
                            tool = Tool.objects.get(tool_id=tool_id)
                        except Tool.DoesNotExist:
                            messages.warning(request, f'Инструмент с ID {tool_id} не найден')
                            continue
                        
                        # Проверяем доступность инструмента
                        if tool.status != 'available':
                            messages.warning(request, f'Инструмент "{tool.name}" недоступен (статус: {tool.get_status_display()})')
                        
                        # Рассчитываем период аренды для конкретного инструмента
                        rental_days = 1
                        tool_end_datetime = None
                        logger.info(f"DEBUG: Проверяем условие: start_date = {start_date}, tool_end_date = {tool_end_date}")
                        logger.info(f"DEBUG: start_date is None = {start_date is None}, tool_end_date is None = {tool_end_date is None}")
                        
                        if start_date and tool_end_date:
                            logger.info(f"DEBUG: Условие выполнено, начинаем расчет")
                            try:
                                # Конвертируем tool_end_date в datetime
                                if isinstance(tool_end_date, str):
                                    tool_end_datetime = datetime.combine(date.fromisoformat(tool_end_date), time.max)
                                else:
                                    tool_end_datetime = tool_end_date
                                
                                # Убеждаемся что обе даты в одном timezone
                                if timezone.is_naive(tool_end_datetime):
                                    tool_end_datetime = timezone.make_aware(tool_end_datetime)
                                
                                # Приводим к одной timezone для корректного расчета
                                if start_date.tzinfo != tool_end_datetime.tzinfo:
                                    if timezone.is_naive(start_date):
                                        start_date = timezone.make_aware(start_date)
                                    if timezone.is_naive(tool_end_datetime):
                                        tool_end_datetime = timezone.make_aware(tool_end_datetime)
                                
                                # Рассчитываем разность в днях
                                delta = tool_end_datetime.date() - start_date.date()
                                rental_days = max(delta.days, 1)
                                
                                logger.info(f"Инструмент {tool.name}: период аренды {rental_days} дней (с {start_date.date()} по {tool_end_datetime.date()})")
                                logger.info(f"DEBUG: start_date.date() = {start_date.date()}, tool_end_datetime.date() = {tool_end_datetime.date()}")
                                logger.info(f"DEBUG: delta.days = {delta.days}, rental_days = {rental_days} (исправленный расчет)")
                            except (ValueError, TypeError) as e:
                                logger.warning(f"Ошибка расчета периода аренды для инструмента {tool.name}: {e}")
                                rental_days = 1
                                tool_end_datetime = None
                        
                        OrderItem.objects.create(
                            order=order,
                            tool=tool,
                            quantity=tool_quantity,
                            rental_days=rental_days,
                            start_date=start_date,
                            end_date=tool_end_datetime
                        )
                        
                        # Отслеживаем максимальную дату окончания
                        if tool_end_datetime:
                            if max_end_date is None or tool_end_datetime > max_end_date:
                                max_end_date = tool_end_datetime
                                logger.info(f"DEBUG: Обновлена максимальная дата окончания: {max_end_date}")
                        
                        # НЕ меняем статус инструмента - он будет забронирован только после оплаты
                        # tool.status = 'rented'
                        # tool.save(update_fields=['status'])
                
                # Устанавливаем end_date заказа на основе максимальной даты из всех инструментов
                if max_end_date:
                    order.end_date = max_end_date
                    order.save(update_fields=['end_date'])
                    logger.info(f"DEBUG: Установлен end_date заказа: {order.end_date}")
                elif start_date:
                    # Если даты инструментов не заданы, устанавливаем минимальный период (1 день)
                    order.end_date = start_date + timedelta(days=1)
                    order.save(update_fields=['end_date'])
                    logger.info(f"DEBUG: Установлен минимальный end_date заказа: {order.end_date}")
                
                # Обновляем total_price заказа на основе позиций
                logger.info(f"DEBUG: До update_total_price: order.final_discount = {order.final_discount}, order.total_price = {order.total_price}")
                
                # Принудительно обновляем заказ из базы данных, чтобы связанные объекты были доступны
                order.refresh_from_db()
                logger.info(f"DEBUG: После refresh_from_db order.id = {order.id}")
                
                order.update_total_price()
                logger.info(f"DEBUG: После update_total_price: order.total_price = {order.total_price}")
                
                # Проверяем, что скидка применилась корректно
                if order.final_discount and order.final_discount > 0:
                    logger.info(f"DEBUG: Скидка {order.final_discount}% применена к заказу {order.id}")
                    logger.info(f"DEBUG: Итоговая сумма с учетом скидки: {order.total_price}")
                else:
                    logger.info(f"DEBUG: Скидка не применялась, итоговая сумма: {order.total_price}")
                
                payment = Payment.objects.create(
                    order=order,
                    user=user,
                    amount=order.total_price,
                    payment_method='online',
                    status='pending',
                    description=f"Оплата заказа #{order.id}, создано через функцию ручной генерации договора"
                )
                logger.info(f"Платеж {payment.payment_id} создан для заказа {order.id}: {payment.amount} ₽")
                
                # Проверяем, что платеж создался
                if payment and hasattr(payment, 'payment_id'):
                    logger.info(f"Платеж {payment.payment_id} успешно создан для заказа {order.id}: {payment.amount} ₽")
                else:
                    logger.warning(f"Платеж создан, но не имеет payment_id для заказа {order.id}")
                
                # Генерируем договор для юридического лица
                contract = DocumentService.generate_contract_for_legal_order(order)
                
                if contract:
                    messages.success(request, f'Договор №{contract.contract_number} для юридического лица успешно создан!')
                    return redirect('/admin/document/contract/')
                else:
                    messages.error(request, 'Ошибка при создании договора для юридического лица')
                    return redirect('/admin/manual_legal_contract/')
                
            except Exception as e:
                messages.error(request, f'Ошибка: {str(e)}')
                logger.error(f"Ошибка в manual_legal_contract: {e}")
                return redirect('/admin/manual_legal_contract/')
    else:
        form = ManualLegalContractForm()
    
    # Генерируем номер договора
    base_number = 1850101
    total_contracts = Contract.objects.count()
    contract_number = f"{base_number + total_contracts + 1:04d}"
    
    # Добавляем доступные инструменты для шаблона
    available_tools = Tool.objects.filter(status='available')
    return render(request, 'admin/manual_contract_legal_form.html', {
        'form': form, 
        'title': 'Ручная генерация договора с юридическим лицом',
        'available_tools': available_tools,
        'contract_number': contract_number
    })

def analytics_dashboard(request):
    """Дашборд аналитики"""
    try:
        # Получаем данные с кэшированием
        analytics_data = AnalyticsService.get_dashboard_data()
        # Простой период для внешних источников: последние 7 дней, без кампаний и формы
        source_filter = 'all'
        campaign = None
        days = 7
        today = timezone.now().date()
        date_from = today - timedelta(days=days - 1)

        def build_source_payload(src: str):
            counters = AnalyticsQueryService.fetch_counters(date_from, today, source=src, campaign=campaign)
            per_day_map = {row['date']: int(row['total'] or 0) for row in counters.get('per_day', [])}
            days_arr = []
            for i in range(days):
                d = date_from + timedelta(days=i)
                days_arr.append(per_day_map.get(d, 0))
            return {
                'total': int(counters.get('total_clicks', 0) or 0),
                'days': days_arr,
            }

        # Собираем структуру под шаблон
        traffic_sources = {
            'yandex': build_source_payload('yandex') if source_filter in ('all', 'yandex') else {'total': 0, 'days': []},
            'avito': build_source_payload('avito') if source_filter in ('all', 'avito') else {'total': 0, 'days': []},
            'meta': {
                'source': source_filter,
                'campaign': campaign or '',
                'days': days,
            }
        }
        analytics_data['traffic_sources'] = traffic_sources
        
        context = {
            'title': 'Аналитика RTS',
            'total_revenue': analytics_data.get('total_revenue', 0),
            'monthly_revenue': analytics_data.get('monthly_stats', [{}])[0].get('revenue', 0) if analytics_data.get('monthly_stats') else 0,
            'total_deposits': analytics_data.get('total_deposits', 0),
            'active_rentals': analytics_data.get('active_rentals', 0),
            'completed_rentals': analytics_data.get('completed_rentals', 0),
            'total_orders': analytics_data.get('total_orders', 0),
            'top_tools': analytics_data.get('popular_tools', []),
            'monthly_stats': analytics_data.get('monthly_stats', []),
            'payment_stats': analytics_data.get('payment_stats', {}),
            'traffic_sources': analytics_data.get('traffic_sources', {}),
            'last_updated': analytics_data.get('last_updated', ''),
        }
        return render(request, 'admin/analytics_dashboard_changelist.html', context)
    except Exception as e:
        logger.error(f"Ошибка загрузки аналитики: {e}")
        return HttpResponse(f"Ошибка загрузки аналитики: {e}")

def get_user_data(request, user_id, contract_type=None):
    """AJAX: Получить данные пользователя
    contract_type: 'individual' или 'legal' - тип договора (из URL или параметра)"""
    from django.http import JsonResponse
    
    # Если contract_type не передан в URL, пробуем получить из GET параметра
    if contract_type is None:
        contract_type = request.GET.get('contract_type')
    
    logger.info(f"AJAX get_user_data called for user_id: {user_id}, contract_type: {contract_type}")
    
    try:
        user = User.objects.get(pk=user_id)
        profile = getattr(user, 'profile', None)
        
        # Базовые данные
        data = {
            'success': True,
            'full_name': f"{user.first_name} {user.last_name}".strip() or user.username,
            'phone': profile.phone if profile else '',
            'address': profile.address if profile else '',
        }
        
        # Если указан тип договора, принудительно загружаем нужный профиль
        if contract_type == 'legal':
            # Принудительно загружаем юр. профиль
            if profile and not hasattr(profile, 'legal_profile'):
                from account.models import LegalProfile
                LegalProfile.objects.create(
                    user_profile=profile,
                    company_name='', legal_address='', inn='', kpp='', 
                    bank_account='', director_full_name='', organization_type='LLC'
                )
                logger.info(f"Создан пустой юр. профиль для пользователя {user_id}")
            
            # Загружаем данные юр. лица
            if profile and hasattr(profile, 'legal_profile') and profile.legal_profile:
                legal_profile = profile.legal_profile
                data['legal_profile'] = {
                    'company_name': legal_profile.company_name,
                    'legal_address': legal_profile.legal_address,
                    'inn': legal_profile.inn,
                    'kpp': legal_profile.kpp,
                    'bank_account': legal_profile.bank_account,
                    'director_full_name': legal_profile.director_full_name,
                    'organization_type': legal_profile.organization_type,
                }
                data['user_type'] = 'legal'
            else:
                data['legal_profile'] = None
                data['user_type'] = 'individual'
                
        else:
            # Загружаем данные физ. лица
            data['legal_profile'] = None
            data['user_type'] = 'individual'
            
            if profile:
                data.update({
                    'passport_series': profile.passport_series or '',
                    'passport_number': profile.passport_number or '',
                    'passport_issued': profile.passport_issued_by or '',
                    'passport_date': profile.passport_issued_date.strftime('%Y-%m-%d') if profile.passport_issued_date else '',
                    'passport_department': profile.passport_department or '',
                    'birth_date': profile.birth_date.strftime('%Y-%m-%d') if profile.birth_date else '',
                    'birth_place': profile.birth_place or '',
                    'inn': profile.inn or '',
                })
        
        logger.info(f"User data loaded successfully for user {user_id}, type: {data['user_type']}")
        return JsonResponse(data)
        
    except User.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Пользователь не найден'})
    except Exception as e:
        logger.error(f"Error in get_user_data for user {user_id}: {e}")
        return JsonResponse({'success': False, 'error': f'Ошибка загрузки данных: {str(e)}'})

def get_tool_data(request, tool_id):
    """AJAX: Получить данные инструмента"""
    from django.http import JsonResponse
    logger.info(f"AJAX get_tool_data called for tool_id: {tool_id}")
    
    try:
        tool = Tool.objects.get(pk=tool_id)
        # Используем final_price напрямую, так как он уже рассчитан с учетом скидки
        data = {
            'success': True,
            'name': tool.name,
            'price': tool.final_price,
            'appraisal_value': tool.appraisal_value if tool.appraisal_value else 0,
            'description': tool.description,
            'brand': tool.brand,
        }
        
        # Добавляем информацию об акте приема-передачи
        if tool.acceptance_act_file:
            data['acceptance_act'] = {
                'has_act': True,
                'file_url': tool.acceptance_act_file.url,
                'file_name': tool.acceptance_act_file.name.split('/')[-1],  # получаем только имя файла
                'display_name': f"Акт приема-передачи для {tool.name}"
            }
        else:
            data['acceptance_act'] = {
                'has_act': False,
                'message': 'Акт приема-передачи отсутствует'
            }
            
        return JsonResponse(data)
    except Tool.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Инструмент не найден'})
    except Exception as e:
        logger.error(f"Error in get_tool_data for tool {tool_id}: {e}")
        return JsonResponse({'success': False, 'error': f'Ошибка загрузки данных: {str(e)}'})

def export_analytics_excel(request):
    """Экспорт аналитики в Excel"""
    try:
        excel_file = AnalyticsService.export_to_excel()
        
        if excel_file:
            response = HttpResponse(
                excel_file.getvalue(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = f'attachment; filename="analytics_report_{timezone.now().strftime("%Y%m%d_%H%M%S")}.xlsx"'
            return response
        else:
            messages.error(request, "Ошибка генерации Excel отчета")
            return redirect('admin:analytics_dashboard')
            
    except Exception as e:
        logger.error(f"Ошибка экспорта аналитики: {e}")
        messages.error(request, f"Ошибка экспорта: {e}")
        return redirect('admin:analytics_dashboard')

def refresh_analytics(request):
    """Принудительно обновить данные аналитики"""
    try:
        # Очищаем кэш и обновляем данные
        AnalyticsService.clear_cache()
        messages.success(request, "Данные обновлены.")
        
    except Exception as e:
        logger.error(f"Ошибка обновления аналитики: {e}")
        messages.error(request, f"Ошибка обновления: {e}")
    
    return redirect('admin:analytics_dashboard')


@csrf_exempt
def process_passport_ocr(request):
    """AJAX эндпоинт для обработки изображения паспорта через OCR"""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Метод не поддерживается'})
    
    if 'passport_image' not in request.FILES:
        return JsonResponse({'success': False, 'error': 'Файл не загружен'})
    
    try:
        image_file = request.FILES['passport_image']
        
        # Валидация файла
        from order.business_logic.validators import FileValidator
        FileValidator.validate_receipt_upload(image_file)
        
        # Обработка через OCR
        from services.ocr_service import PassportOCRService
        ocr_service = PassportOCRService()
        result = ocr_service.process_passport(image_file)
        
        if result['success']:
            # Преобразование данных для формы
            data = result['data']
            form_data = {
                'client_name': f"{data.get('last_name', '')} {data.get('first_name', '')} {data.get('middle_name', '')}".strip(),
                'passport_series': data.get('passport_series', ''),
                'passport_number': data.get('passport_number', ''),
                'passport_issued': data.get('passport_issued_by', ''),
                'passport_date': convert_date_format(data.get('passport_issued_date', '')),
                'passport_department': data.get('passport_department', ''),
                'confidence': result.get('confidence', 0)
            }
            
            return JsonResponse({
                'success': True,
                'data': form_data,
                'confidence': result.get('confidence', 0),
                'raw_text': data.get('raw_text', '')
            })
        else:
            return JsonResponse({
                'success': False,
                'error': result.get('error', 'Ошибка распознавания')
            })
            
    except Exception as e:
        logger.error(f"Ошибка обработки OCR: {e}")
        return JsonResponse({
            'success': False,
            'error': f'Ошибка обработки: {str(e)}'
        })


def convert_date_format(date_str):
    """Конвертирует дату из формата DD.MM.YYYY в YYYY-MM-DD"""
    if not date_str:
        return ''
    try:

        parsed_date = datetime.strptime(date_str, '%d.%m.%Y')
        return parsed_date.strftime('%Y-%m-%d')
    except:
        return ''
