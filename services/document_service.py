"""
Сервис для генерации документов (договоры, акты приема-передачи)
"""
from typing import Optional, Dict, Any, List
from docx import Document
from docx.document import Document as DocumentType
from docx.table import Table
from docx.text.paragraph import Paragraph
import os
import logging
from datetime import datetime, timedelta

# Django imports
from django.conf import settings
from django.utils import timezone
from django.http import HttpResponse
from django.core.files.base import ContentFile
import pytz

# Local imports
from document.models import Contract
from order.models import Order, OrderItem
from tool.models import Tool

logger = logging.getLogger(__name__)


class DocumentGenerationError(Exception):
    """Исключение для ошибок генерации документов"""
    pass


class DocumentService:
    """Сервис для генерации документов"""
    
    # Константы
    BASE_CONTRACT_NUMBER = 1850101
    DEFAULT_TEMPLATE_DIR = 'documents'
    OUTPUT_DIR = 'contracts'
    
    @classmethod
    def _get_template_path(cls, template_name: str) -> str:
        """Получить путь к шаблону документа"""
        template_path = os.path.join(settings.MEDIA_ROOT, cls.DEFAULT_TEMPLATE_DIR, template_name)
        
        if not os.path.exists(template_path):
            logger.warning(f"Шаблон {template_name} не найден: {template_path}")
            # Пробуем найти альтернативный шаблон
            fallback_template = 'template.docx'
            fallback_path = os.path.join(settings.MEDIA_ROOT, cls.DEFAULT_TEMPLATE_DIR, fallback_template)
            
            if os.path.exists(fallback_path):
                logger.info(f"Используем альтернативный шаблон: {fallback_path}")
                return fallback_path
            else:
                raise DocumentGenerationError(f"Шаблон не найден: {template_path}")
        
        return template_path
    
    @classmethod
    def _create_output_directory(cls) -> str:
        """Создать директорию для выходных файлов"""
        output_dir = os.path.join(settings.MEDIA_ROOT, cls.OUTPUT_DIR)
        os.makedirs(output_dir, exist_ok=True)
        return output_dir
    
    @classmethod
    def _generate_filename(cls, order_id: int, prefix: str = "contract") -> str:
        """Сгенерировать имя файла для документа"""
        timestamp = timezone.now().strftime("%Y%m%d%H%M%S")
        return f"{prefix}_{order_id}_{timestamp}.docx"
    
    @classmethod
    def _get_contract_number(cls) -> str:
        """Получить номер договора"""
        from django.db import transaction
        from document.models import Contract
        
        # Используем блокировку для избежания дублирования номеров
        with transaction.atomic():
            # Блокируем таблицу договоров для чтения
            last_contract = Contract.objects.select_for_update().order_by('-contract_number').first()
            
            if last_contract:
                try:
                    last_number = int(last_contract.contract_number)
                    new_number = last_number + 1
                except (ValueError, TypeError):
                    new_number = cls.BASE_CONTRACT_NUMBER + 1
            else:
                new_number = cls.BASE_CONTRACT_NUMBER + 1
            
            return str(new_number)
    
    @classmethod
    def _safe_get_attribute(cls, obj: Any, attr_name: str, default: Any = None) -> Any:
        """Безопасно получить атрибут объекта"""
        try:
            return getattr(obj, attr_name, default)
        except AttributeError:
            return default
    
    @classmethod
    def _format_price(cls, price: float) -> str:
        """Форматировать цену для отображения"""
        if price is None:
            return "0"
        try:
            # Форматируем с разделителями тысяч и двумя знаками после запятой
            return f"{price:,.2f}".replace(",", " ").replace(".", ",")
        except (ValueError, TypeError):
            return "0"
    
    @classmethod
    def _format_price_rub(cls, price: float) -> str:
        """Форматировать цену в рублях с валютой"""
        formatted_price = cls._format_price(price)
        return f"{formatted_price} руб."
    
    @classmethod
    def _format_date(cls, date_obj: Optional[datetime]) -> str:
        """Форматировать дату для отображения"""
        if date_obj:
            # Если дата имеет timezone, конвертируем в локальное время (UTC+3)
            if date_obj.tzinfo:
                # Конвертируем в UTC+3 (Москва)
                local_tz = pytz.timezone('Europe/Moscow')
                local_date = date_obj.astimezone(local_tz)
                return local_date.strftime('%d.%m.%Y')
            else:
                # Если timezone не указан, считаем что это уже локальное время
                return date_obj.strftime('%d.%m.%Y')
        return timezone.now().strftime('%d.%m.%Y')
    
    @classmethod
    def _calculate_rental_period(cls, start_date: Optional[datetime], end_date: Optional[datetime]) -> str:
        """Рассчитать период аренды"""
        if start_date and end_date:
            rental_days = max((end_date - start_date).days, 1)
            return f"{rental_days} сут."
        return "1 сут."
    
    @classmethod
    def _update_order_total_price(cls, order: Order) -> float:
        """Обновить общую стоимость заказа"""
        try:
            total_price = order.calculate_total_price()
            order.total_price = total_price
            order.save(update_fields=['total_price'])
            logger.info(f"Обновлена стоимость заказа {order.id}: {total_price}")
            return total_price
        except Exception as e:
            logger.error(f"Ошибка обновления стоимости заказа {order.id}: {e}")
            return order.total_price or 0
    
    @classmethod
    def _replace_placeholders_in_paragraphs(cls, doc: DocumentType, context: Dict[str, Any], 
                                          bold_fields: List[str]) -> None:
        """Заменить плейсхолдеры в параграфах документа"""
        for paragraph in doc.paragraphs:
            if '{{' not in paragraph.text or '}}' not in paragraph.text:
                continue
                
            for key, value in context.items():
                placeholder = f'{{{{ {key} }}}}'
                if placeholder in paragraph.text:
                    if key in bold_fields:
                        # Сохраняем форматирование для жирных полей
                        for run in paragraph.runs:
                            if placeholder in run.text:
                                run.text = run.text.replace(placeholder, str(value))
                                run.bold = True
                                run.underline = False
                    else:
                        # Обычная замена
                        paragraph.text = paragraph.text.replace(placeholder, str(value))
    
    @classmethod
    def _replace_placeholders_in_tables(cls, doc: DocumentType, context: Dict[str, Any]) -> None:
        """Заменить плейсхолдеры в таблицах документа"""
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if '{{' not in cell.text or '}}' not in cell.text:
                        continue
                    
                    for key, value in context.items():
                        placeholder = f'{{{{ {key} }}}}'
                        if placeholder in cell.text:
                            cell.text = cell.text.replace(placeholder, str(value))
    
    @classmethod
    def _process_items_table(cls, table: Table, order_items: List[OrderItem], 
                           order: Order) -> None:
        """Обработать таблицу с товарами заказа"""
        # Проверяем, что в таблице есть хотя бы заголовки
        if len(table.rows) < 1:
            logger.error("Таблица пустая, нечего обрабатывать")
            return
        logger.info(f"=== ДЕБАГ ЗАКАЗА {order.id} ===")
        logger.info(f"Всего товаров: {len(order_items)}")
        logger.info(f"Обрабатываем таблицу с {len(table.rows)} строками, {len(order_items)} товарами")
        
        # Ищем строку-шаблон (пробуем разные варианты)
        # Пропускаем первую строку (заголовки) и ищем шаблон со второй строки
        template_row_index = None
        for i, row in enumerate(table.rows[1:], 1):  # Начинаем со второй строки (индекс 1)
            logger.info(f"Товар {i+1}: ID={item.id}, инструмент={item.tool.name if item.tool else 'НЕТ'}, дата возврата={item.end_date}")
            row_text = ' '.join(cell.text for cell in row.cells).lower()
            if any(template in row_text for template in [
                '{{ tool.name }}', '{{tool.name}}', '{{ tool_name }}', 
                '{{tool_name}}', '{{ item.name }}', '{{item.name}}',
                'инструмент', 'наименование', '{{', '}}'  # Ищем любые плейсхолдеры
            ]):
                template_row_index = i
                logger.info(f"Найдена шаблонная строка {i}: {row_text}")
                break
        
        if template_row_index is None:
            logger.warning("Шаблонная строка для товаров не найдена в таблице. Добавляем после заголовков.")
            # Если шаблон не найден, добавляем строки после заголовков (после первой строки)
            template_row_index = 0  # Используем первую строку (заголовки) как шаблон
            
        # Логируем структуру таблицы для отладки
        logger.info(f"Структура таблицы:")
        for i, row in enumerate(table.rows):
            row_text = ' '.join(cell.text.strip() for cell in row.cells if cell.text.strip())
            logger.info(f"  Строка {i}: {row_text}")
        logger.info(f"Шаблонная строка будет на позиции {template_row_index}")
        
        # Получаем скидку
        discount_percent = getattr(order, 'final_discount', 0) or 0
        
                # Обрабатываем все товары по порядку
        for item_num, item in enumerate(order_items, 1):
            tool = item.tool
            if not tool:
                continue
                
            # Рассчитываем период аренды для конкретного инструмента
            if hasattr(item, 'end_date') and item.end_date and order.start_date:
                # Конвертируем время в МСК (UTC+3)
                from datetime import timezone as dt_timezone
                msk_start = order.start_date.replace(tzinfo=dt_timezone.utc).astimezone(dt_timezone(timedelta(hours=3)))
                msk_end = item.end_date.replace(tzinfo=dt_timezone.utc).astimezone(dt_timezone(timedelta(hours=3)))
                rental_days = max((msk_end.date() - msk_start.date()).days, 1)
            else:
                rental_days = item.rental_days if hasattr(item, 'rental_days') and item.rental_days else 1
            
            # Рассчитываем стоимость за весь период С УЧЕТОМ скидки
            daily_price = tool.final_price or 0
            total_cost = daily_price * (item.quantity or 1) * rental_days
            
            if item_num == 1:
                # Первый товар - добавляем новую строку после заголовков
                row_cells = table.add_row().cells
                # Заполняем ячейки в правильном порядке согласно схеме таблицы
                row_cells[0].text = "1"  # N п/п
                row_cells[1].text = tool.name  # Наименование оборудования
                row_cells[2].text = "шт."  # Единица (шт.)
                row_cells[3].text = str(item.quantity or 1)  # Количество
                row_cells[4].text = f"{rental_days} сут."  # Срок пользования
                row_cells[5].text = cls._format_price(daily_price)  # Цена/сутки (руб.)
                row_cells[6].text = cls._format_price(total_cost)  # Стоимость за период БЕЗ скидки (руб.)
                row_cells[7].text = cls._format_price(tool.appraisal_value or 0)  # Оценочная стоимость (руб.)
                
                logger.info(f"Добавлен первый товар: {tool.name}, {rental_days} сут., {cls._format_price(total_cost)} руб.")
            else:
                # Остальные товары - добавляем новые строки
                row_cells = table.add_row().cells
                
                # Заполняем ячейки в правильном порядке согласно схеме таблицы:
                # N п/п, Наименование, Единица, Кол-во, Срок пользования, Цена/сутки, Стоимость за период, Оценочная стоимость
                row_cells[0].text = str(item_num)  # N п/п
                row_cells[1].text = tool.name  # Наименование оборудования
                row_cells[2].text = "шт."  # Единица (шт.)
                row_cells[3].text = str(item.quantity or 1)  # Количество
                row_cells[4].text = f"{rental_days} сут."  # Срок пользования
                row_cells[5].text = cls._format_price(daily_price)  # Цена/сутки (руб.)
                row_cells[6].text = cls._format_price(total_cost)  # Стоимость за период БЕЗ скидки (руб.)
                row_cells[7].text = cls._format_price(tool.appraisal_value or 0)  # Оценочная стоимость (руб.)
                

        

        
        total_without_discount = sum(
            (item.tool.final_price or 0) * (item.quantity or 1) * 
            (item.rental_days if hasattr(item, 'rental_days') and item.rental_days else 1)
            for item in order_items if item.tool
        )
    
        if discount_percent > 0:
            # Рассчитываем общую скидку по всем позициям
            total_discount_amount = 0
            for item in order_items:
                if item.tool:
                    daily_price = item.tool.final_price or 0
                    rental_days = item.rental_days if hasattr(item, 'rental_days') and item.rental_days else 1
                    item_total = daily_price * (item.quantity or 1) * rental_days
                    item_discount = item_total * (discount_percent / 100)
                    total_discount_amount += item_discount
            
            # Строка со скидкой
            discount_row = table.add_row()
            discount_cells = discount_row.cells
            discount_cells[0].text = ""  # N п/п
            discount_cells[1].text = ""  # Наименование
            discount_cells[2].text = ""  # Единица
            discount_cells[3].text = ""  # Количество
            discount_cells[4].text = f"Скидка {discount_percent}%"  # В колонке "Срок пользования"
            discount_cells[5].text = ""  # Цена/сутки (руб.)
            discount_cells[6].text = cls._format_price(total_discount_amount)  # Сумма скидки
            discount_cells[7].text = ""  # Оценочная стоимость
            
            # Строка с итоговой суммой со скидкой
            final_row = table.add_row()
            final_cells = final_row.cells
            final_cells[0].text = ""  # N п/п
            final_cells[1].text = ""  # Наименование
            final_cells[2].text = ""  # Единица
            final_cells[3].text = ""  # Количество
            final_cells[4].text = "Итого:"  # В колонке "Срок пользования"
            final_cells[5].text = ""  # Цена/сутки (руб.)
            final_cells[6].text = cls._format_price(total_without_discount - total_discount_amount)  # Итоговая сумма
            final_cells[7].text = ""  # Оценочная стоимость
        else:
            # Если скидки нет, добавляем только итоговую строку
            final_row = table.add_row()
            final_cells = final_row.cells
            final_cells[0].text = ""  # N п/п
            final_cells[1].text = ""  # Наименование
            final_cells[2].text = ""  # Единица
            final_cells[3].text = ""  # Количество
            final_cells[4].text = "Итого:"  # В колонке "Срок пользования"
            final_cells[5].text = ""  # Цена/сутки (руб.)
            final_cells[6].text = cls._format_price(total_without_discount)  # Итоговая сумма
            final_cells[7].text = ""  # Оценочная стоимость
        
        logger.info(f"Таблица обработана: добавлено {len(order_items)} товаров, скидка: {discount_percent}%")
    
    @classmethod
    def _add_discount_row(cls, table: Table, discount_percent: float, discount_amount: float) -> None:
        """Добавить строку со скидкой в таблицу"""
        discount_row = table.add_row()
        discount_cells = discount_row.cells
        
        # Заполняем строку скидки
        for i in range(8):
            if i == 4:  # Срок пользования
                discount_cells[i].text = f"Скидка {discount_percent}%"
            elif i == 5:  # Цена в рублях сутки
                discount_cells[i].text = cls._format_price(discount_amount)
            elif i == 6:  # Стоимость за весь срок аренды
                discount_cells[i].text = cls._format_price(discount_amount)
            else:
                discount_cells[i].text = ""
    
    @classmethod
    def _add_total_row(cls, table: Table, total_price: float) -> None:
        """Добавить итоговую строку в таблицу"""
        total_row = table.add_row()
        total_cells = total_row.cells
        
        # Заполняем итоговую строку
        for i in range(8):
            if i == 4:  # Срок пользования
                total_cells[i].text = "Итого:"
            elif i == 6:  # Стоимость за весь срок аренды
                total_cells[i].text = cls._format_price(total_price)
            else:
                total_cells[i].text = ""
    
    @classmethod
    def _save_document(cls, doc: DocumentType, output_path: str) -> None:
        """Сохранить документ в файл"""
        try:
            doc.save(output_path)
            logger.info(f"Документ сохранен: {output_path}")
        except Exception as e:
            logger.error(f"Ошибка сохранения документа: {e}")
            raise DocumentGenerationError(f"Не удалось сохранить документ: {e}")
    
    @classmethod
    def _create_contract_record(cls, order: Order, file_path: str) -> Contract:
        """Создать запись договора в базе данных"""
        try:
            rel_path = os.path.relpath(file_path, settings.MEDIA_ROOT)
            
            # Проверяем, есть ли уже договор для этого заказа
            existing_contract = Contract.objects.filter(order=order).first()
            if existing_contract:
                # Обновляем существующий договор
                existing_contract.contract_file.name = rel_path
                
                # Если у существующего договора нет номера, генерируем его
                if not existing_contract.contract_number:
                    contract_number = cls._get_contract_number()
                    existing_contract.contract_number = contract_number
                    existing_contract.save(update_fields=['contract_file', 'contract_number'])
                    logger.info(f"Обновлен существующий договор {existing_contract.id} с номером {contract_number} для заказа {order.id}")
                else:
                    existing_contract.save(update_fields=['contract_file'])
                    logger.info(f"Обновлен существующий договор {existing_contract.id} для заказа {order.id}: {rel_path}")
                
                return existing_contract
            
            # Создаем новый договор с номером
            contract_number = cls._get_contract_number()
            contract = Contract.objects.create(
                order=order,
                status='draft',
                contract_number=contract_number
            )
            
            contract.contract_file.name = rel_path
            contract.save()
            
            logger.info(f"Создан новый договор {contract.id} для заказа {order.id}: {rel_path}")
            return contract
            
        except Exception as e:
            logger.error(f"Ошибка создания записи договора для заказа {order.id}: {e}")
            raise DocumentGenerationError(f"Не удалось создать запись договора: {e}")
    
    @classmethod
    def generate_contract_for_order(cls, order: Order) -> Optional[Contract]:
        """Генерировать договор для заказа (автоматически определяет тип клиента)"""
        try:
            logger.info(f"Начинаем генерацию договора для заказа {order.id}")
            
            # Автоматически определяем тип клиента
            if order.customer_data_type == 'legal':
                logger.info(f"Заказ {order.id} - юридическое лицо, используем generate_contract_for_legal_order")
                return cls.generate_contract_for_legal_order(order)
            else:
                logger.info(f"Заказ {order.id} - физическое лицо, используем generate_contract_for_individual")
                return cls.generate_contract_for_individual(order)
                
        except DocumentGenerationError:
            raise
        except Exception as e:
            logger.error(f"Неожиданная ошибка генерации договора для заказа {order.id}: {e}")
            raise DocumentGenerationError(f"Ошибка генерации договора: {e}")
    
    @classmethod
    def generate_contract_for_individual(cls, order: Order) -> Optional[Contract]:
        """Генерировать договор для физического лица"""
        try:
            logger.info(f"Начинаем генерацию договора для физического лица, заказ {order.id}")
            
            # Проверяем наличие товаров
            order_items = list(order.items.all())
            if not order_items:
                raise DocumentGenerationError(f"Заказ {order.id} не содержит товаров")
            
            # Получаем шаблон
            template_path = cls._get_template_path('template.docx')
            
            # Создаем выходную директорию
            output_dir = cls._create_output_directory()
            output_filename = cls._generate_filename(order.id, "contract_individual")
            output_path = os.path.join(output_dir, output_filename)
            
            # Открываем шаблон
            try:
                doc = Document(template_path)
            except Exception as e:
                raise DocumentGenerationError(f"Ошибка открытия шаблона: {e}")
            
            # Обновляем стоимость заказа
            total_price = cls._update_order_total_price(order)
            
            # Генерируем номер договора
            contract_number = cls._get_contract_number()
            
            # Получаем данные пользователя
            user_profile = cls._safe_get_attribute(order, 'user_profile')
            if not user_profile:
                user_profile = cls._safe_get_attribute(order.user, 'profile') if hasattr(order.user, 'profile') else None
            
            # Подготавливаем контекст для замены
            context = cls._prepare_individual_context(order, user_profile, contract_number, total_price)
            
            # Заменяем плейсхолдеры
            bold_fields = ['FIO', 'contract_number', 'total_price']
            logger.info(f"Контекст для замены: {list(context.keys())}")
            cls._replace_placeholders_in_paragraphs(doc, context, bold_fields)
            cls._replace_placeholders_in_tables(doc, context)
            
            # Обрабатываем таблицы
            logger.info(f"Найдено таблиц в документе: {len(doc.tables)}")
            for i, table in enumerate(doc.tables):
                logger.info(f"Обрабатываем таблицу {i+1} с {len(table.rows)} строками")
                cls._process_items_table(table, order_items, order)
            
            # Сохраняем документ
            cls._save_document(doc, output_path)
            
            # Создаем запись в базе
            contract = cls._create_contract_record(order, output_path)
            
            logger.info(f"Договор для физического лица успешно сгенерирован для заказа {order.id}")
            return contract
            
        except DocumentGenerationError:
            raise
        except Exception as e:
            logger.error(f"Неожиданная ошибка генерации договора для физического лица, заказ {order.id}: {e}")
            raise DocumentGenerationError(f"Ошибка генерации договора: {e}")
    
    @classmethod
    def _prepare_individual_context(cls, order: Order, user_profile: Any, 
                                  contract_number: str, total_price: float) -> Dict[str, Any]:
        """Подготовить контекст для договора физического лица"""
        # Получаем скидку из заказа (если есть)
        discount_percent = getattr(order, 'final_discount', 0) or 0
        discount_amount = order.get_discount_amount() if hasattr(order, 'get_discount_amount') else 0
        
        # Получаем данные о позициях заказа для плейсхолдеров
        order_items = list(order.items.all())
        first_item = order_items[0] if order_items else None
        
        # Получаем период аренды для каждого инструмента ФИЗИЧЕСКОЕ ЛИЦО
        tool_details = []
        items_data = []
        for item in order_items:
            if hasattr(item, 'tool_end_date') and item.tool_end_date:
                rental_days = max((item.tool_end_date - order.start_date).days, 1) if order.start_date else 1
            else:
                rental_days = item.rental_days if hasattr(item, 'rental_days') and item.rental_days else 1
            
            daily_price = item.tool.final_price if item.tool else 0
            total_cost = daily_price * (item.quantity or 1) * rental_days
            
            tool_details.append({
                'name': item.tool.name if item.tool else 'Инструмент',
                'quantity': item.quantity,
                'price': daily_price,
                'rental_days': rental_days,
                'total': total_cost
            })
            
            # Данные для плейсхолдеров в таблице ФИЗИЧЕСКОЕ ЛИЦО
            items_data.append({
                'row_number': len(items_data) + 1,  # N п/п
                'name': item.tool.name if item.tool else 'Инструмент',  # Наименование оборудования/услуги
                'unit': 'шт.',  # Единица
                'quantity': item.quantity or 1,  # Кол-во
                'rental_period': f"{rental_days} сут.",  # Срок пользования
                'daily_price': cls._format_price(daily_price),  # Цена в рублях сутки
                'total_cost': cls._format_price(total_cost),  # Стоимость за весь срок аренды
                'appraisal_value': cls._format_price(item.tool.appraisal_value if item.tool else 0),  # Оценочная стоимость
                # Дополнительные поля для удобства
                'rental_days': rental_days,
                'daily_price_raw': daily_price,
                'total_cost_raw': total_cost
            })
        
        # Рассчитываем общую стоимость без скидки для плейсхолдеров
        total_without_discount = total_price + discount_amount
        
        return {
            'contract_number': contract_number,
            'current_date': cls._format_date(timezone.now()),
            
            # Основные данные клиента
            'FIO': f"{order.user.first_name} {order.user.last_name}".strip() or 'Иванов Иван Иванович',
            'fio': f"{order.user.first_name} {order.user.last_name}".strip() or 'Иванов Иван Иванович',
            'client_name': f"{order.user.first_name} {order.user.last_name}".strip() or 'Иванов Иван Иванович',
            
            # Паспортные данные (множественные варианты плейсхолдеров)
            'passport_series': cls._safe_get_attribute(user_profile, 'passport_series', '1234'),
            'passport_number': cls._safe_get_attribute(user_profile, 'passport_number', '567890'),
            'passport_series_number': f"{cls._safe_get_attribute(user_profile, 'passport_series', '1234')} {cls._safe_get_attribute(user_profile, 'passport_number', '567890')}".strip(),
            'passport_series_number_raw': f"{cls._safe_get_attribute(user_profile, 'passport_series', '1234')} {cls._safe_get_attribute(user_profile, 'passport_number', '567890')}".strip(),
            'passport_full': f"{cls._safe_get_attribute(user_profile, 'passport_series', '1234')} {cls._safe_get_attribute(user_profile, 'passport_number', '567890')}".strip(),
            
            # Дополнительные паспортные данные
            'issued_by': cls._safe_get_attribute(user_profile, 'passport_issued_by', 'ОВД г. Сочи'),
            'passport_issued_by': cls._safe_get_attribute(user_profile, 'passport_issued_by', 'ОВД г. Сочи'),
            'passport_issued_date': cls._safe_get_attribute(user_profile, 'passport_issued_date', '01.01.2020'),
            'passport_date': cls._safe_get_attribute(user_profile, 'passport_issued_date', '01.01.2020'),
            'passport_department': cls._safe_get_attribute(user_profile, 'passport_department', '123-456'),
            'passport_code': cls._safe_get_attribute(user_profile, 'passport_department', '123-456'),
            
            # Контактные данные
            'phone': cls._safe_get_attribute(user_profile, 'phone', '+79991234567'),
            'telephone': cls._safe_get_attribute(user_profile, 'phone', '+79991234567'),
            'contact_phone': cls._safe_get_attribute(user_profile, 'phone', '+79991234567'),
            
            # Адрес
            'work_address': order.work_address or 'г. Сочи, ул. Ленина, д. 1, кв. 5',
            'work_adress': order.work_address or 'г. Сочи, ул. Ленина, д. 1, кв. 5',
            'address': order.work_address or 'г. Сочи, ул. Ленина, д. 1, кв. 5',
            
            # Финансовые данные
            'total_price': cls._format_price(total_price),
            'total_amount': cls._format_price(total_price),
            'amount': cls._format_price(total_price),
            'price': cls._format_price(total_price),
            
            # Даты
            'start_date': cls._format_date(order.start_date),
            'end_date': cls._format_date(order.end_date),
            'rental_start': cls._format_date(order.start_date),
            'rental_end': cls._format_date(order.end_date),
            'current_time': (timezone.now() + timedelta(hours=3)).strftime('%H:%M'),
            
            # Плейсхолдеры для скидки
            'discount': f"{discount_percent}%",
            'discount_percent': f"{discount_percent}%",
            'discount_amount': cls._format_price(discount_amount),
            'discount_amount_rub': cls._format_price_rub(discount_amount),
            
            # Плейсхолдеры для ежедневной ставки (для текста о продлении аренды)
            # Суммируем ежедневную стоимость всех инструментов
            'total_daily_rate': sum(
                (item.tool.final_price or 0) * (item.quantity or 1) 
                for item in order_items if item.tool
            ),
            'daily_rate': cls._format_price(sum(
                (item.tool.final_price or 0) * (item.quantity or 1) 
                for item in order_items if item.tool
            )),
            'daily_rate_rub': cls._format_price_rub(sum(
                (item.tool.final_price or 0) * (item.quantity or 1) 
                for item in order_items if item.tool
            )),
            'daily_price': cls._format_price(sum(
                (item.tool.final_price or 0) * (item.quantity or 1) 
                for item in order_items if item.tool
            )),
            'daily_price_rub': cls._format_price_rub(sum(
                (item.tool.final_price or 0) * (item.quantity or 1) 
                for item in order_items if item.tool
            )),
            
            # Данные для таблицы инструментов
            'items_data': items_data,
            'tools_data': items_data,
            'order_items': items_data,
            
            # Плейсхолдер для даты возврата оборудования (все инструменты)
            'equipment_return_date': " и ".join(
                f"{item.end_date.strftime('%d.%m.%Y')} в {(timezone.now() + timedelta(hours=3)).strftime('%H:%M')}"
                for item in order_items if item.end_date
            ),
            
            # Плейсхолдеры для отдельных позиций (первая позиция)
            'item1_name': items_data[0]['name'] if items_data else 'Инструмент',
            'item1_quantity': items_data[0]['quantity'] if items_data else 1,
            'item1_rental_period': items_data[0]['rental_period'] if items_data else '1 сут.',
            'item1_daily_price': items_data[0]['daily_price'] if items_data else '0',
            'item1_total_cost': items_data[0]['total_cost'] if items_data else '0',
            'item1_appraisal_value': items_data[0]['appraisal_value'] if items_data else '0',
            
            # Плейсхолдеры для итоговых расчетов
            'total_without_discount': cls._format_price(total_without_discount),
            'total_price_rub': cls._format_price_rub(total_price),
            'total_amount_rub': cls._format_price_rub(total_price),
        }
    
    @classmethod
    def generate_contract_for_legal_order(cls, order: Order) -> Optional[Contract]:
        """Генерировать договор для юридического лица"""
        try:
            logger.info(f"Начинаем генерацию договора для юридического лица, заказ {order.id}")
            
            # Проверяем наличие товаров
            order_items = list(order.items.all())
            if not order_items: 
                raise DocumentGenerationError(f"Заказ {order.id} не содержит товаров")
            
            # Получаем шаблон
            template_path = cls._get_template_path('template_legal.docx')
            
            # Создаем выходную директорию
            output_dir = cls._create_output_directory()
            output_filename = cls._generate_filename(order.id, "contract_legal_order")
            output_path = os.path.join(output_dir, output_filename)
            
            # Открываем шаблон
            try:
                doc = Document(template_path)
            except Exception as e:
                raise DocumentGenerationError(f"Ошибка открытия шаблона: {e}")
            
            # Обновляем стоимость заказа
            total_price = cls._update_order_total_price(order)
            
            # Генерируем номер договора
            contract_number = cls._get_contract_number()
            
            # Получаем данные юридического лица
            user_profile = cls._safe_get_attribute(order, 'user_profile')
            legal_profile = cls._safe_get_attribute(user_profile, 'legal_profile') if user_profile else None
            
            # Подготавливаем контекст для замены
            context = cls._prepare_legal_context(order, user_profile, legal_profile, contract_number, total_price)
            
            # Заменяем плейсхолдеры
            bold_fields = ['company_name', 'contract_number', 'director_full_name']
            cls._replace_placeholders_in_paragraphs(doc, context, bold_fields)
            cls._replace_placeholders_in_tables(doc, context)
            
            # Обрабатываем таблицы
            for table in doc.tables:
                cls._process_items_table(table, order_items, order)
            
            # Сохраняем документ
            cls._save_document(doc, output_path)
            
            # Создаем запись в базе
            contract = cls._create_contract_record(order, output_path)
            
            logger.info(f"Договор для юридического лица успешно сгенерирован для заказа {order.id}")
            return contract
            
        except DocumentGenerationError:
            raise
        except Exception as e:
            logger.error(f"Неожиданная ошибка генерации договора для юридического лица, заказ {order.id}: {e}")
            raise DocumentGenerationError(f"Ошибка генерации договора: {e}")
    
    @classmethod
    def _prepare_legal_context(cls, order: Order, user_profile: Any, legal_profile: Any,
                              contract_number: str, total_price: float) -> Dict[str, Any]:
        """Подготовить контекст для договора юридического лица"""
        # Получаем тип организации
        org_type = cls._safe_get_attribute(legal_profile, 'organization_type', 'LLC') if legal_profile else 'LLC'
        
        # Формируем название компании в зависимости от типа
        if org_type == 'IP':
            director_name = cls._safe_get_attribute(legal_profile, 'director_full_name', 'Иванов Иван Иванович') if legal_profile else 'Иванов Иван Иванович'
            company_name = f"ИП {director_name}"
        else:
            company_name = cls._safe_get_attribute(legal_profile, 'company_name', 'ООО Компания') if legal_profile else 'ООО Компания'
        
        # Получаем скидку из заказа (если есть)
        discount_percent = getattr(order, 'final_discount', 0) or 0
        discount_amount = order.get_discount_amount() if hasattr(order, 'get_discount_amount') else 0
        
        # Получаем данные о позициях заказа для плейсхолдеров
        order_items = list(order.items.all())
        first_item = order_items[0] if order_items else None
        
        # Получаем период аренды для каждого инструмента ЮРИДИЧЕСКОЕ ЛИЦО
        tool_details = []
        items_data = []
        for item in order_items:
            if hasattr(item, 'tool_end_date') and item.tool_end_date:
                rental_days = max((item.tool_end_date - order.start_date).days, 1) if order.start_date else 1
            else:
                rental_days = item.rental_days if hasattr(item, 'rental_days') and item.rental_days else 1
            
            daily_price = item.tool.final_price if item.tool else 0
            total_cost = daily_price * (item.quantity or 1) * rental_days
            
            tool_details.append({
                'name': item.tool.name if item.tool else 'Инструмент',
                'quantity': item.quantity,
                'price': daily_price,
                'rental_days': rental_days,
                'total': total_cost
            })
            
            # Данные для плейсхолдеров в таблице ЮРИДИЧЕСКОЕ ЛИЦО
            items_data.append({
                'row_number': len(items_data) + 1,  # N п/п
                'name': item.tool.name if item.tool else 'Инструмент',  # Наименование оборудования/услуги
                'unit': 'шт.',  # Единица
                'quantity': item.quantity or 1,  # Кол-во
                'rental_period': f"{rental_days} сут.",  # Срок пользования
                'daily_price': cls._format_price(daily_price),  # Цена в рублях сутки
                'total_cost': cls._format_price(total_cost),  # Стоимость за весь срок аренды
                'appraisal_value': cls._format_price(item.tool.appraisal_value if item.tool else 0),  # Оценочная стоимость
                # Дополнительные поля для удобства
                'rental_days': rental_days,
                'daily_price_raw': daily_price,
                'total_cost_raw': total_cost
            })
        
        # Рассчитываем общую стоимость без скидки для плейсхолдеров
        total_without_discount = total_price + discount_amount
        
        return {
            'contract_number': contract_number,
            'current_date': cls._format_date(timezone.now()),
            'company_name': company_name,
            'legal_address': cls._safe_get_attribute(legal_profile, 'legal_address', 'г. Москва, ул. Примерная, 1') if legal_profile else 'г. Москва, ул. Примерная, 1',
            'inn': cls._safe_get_attribute(legal_profile, 'inn', '1234567890') if legal_profile else '1234567890',
            'kpp': cls._safe_get_attribute(legal_profile, 'kpp', '123456789') if legal_profile else '123456789',
            'bank_account': cls._safe_get_attribute(legal_profile, 'bank_account', '12345678901234567890') if legal_profile else '12345678901234567890',
            'director_full_name': cls._safe_get_attribute(legal_profile, 'director_full_name', 'Иванов Иван Иванович') if legal_profile else 'Иванов Иван Иванович',
            'organization_type': cls._safe_get_attribute(legal_profile, 'get_organization_type_display', 'ООО') if legal_profile else 'ООО',
            'contact_phone': cls._safe_get_attribute(user_profile, 'phone', '+79991234567') if user_profile else '+79991234567',
            'work_address': order.work_address or 'г. Москва, ул. Примерная, 1',
            'total_price': cls._format_price(total_price),
            'start_date': cls._format_date(order.start_date),
            'end_date': cls._format_date(order.end_date),
            'current_time': (timezone.now() + timedelta(hours=3)).strftime('%H:%M'),
            
            # Плейсхолдеры для скидки
            'discount': f"{discount_percent}%",
            'discount_percent': f"{discount_percent}%",
            'discount_amount': cls._format_price(discount_amount),
            'discount_amount_rub': cls._format_price_rub(discount_amount),
            
            # Плейсхолдеры для ежедневной ставки (для текста о продлении аренды)
            'daily_rate': cls._format_price(first_item.tool.final_price if first_item and first_item.tool else 0),
            'daily_rate_rub': cls._format_price_rub(first_item.tool.final_price if first_item and first_item.tool else 0),
            
            # Данные для таблицы инструментов ЮРИДИЧЕСКОЕ ЛИЦО
            'items_data': items_data,  # Основные данные для таблицы
            
            # Плейсхолдер для даты возврата оборудования (все инструменты)
            'equipment_return_date': " и ".join(
                f"{item.end_date.strftime('%d.%m.%Y')} в {(timezone.now() + timedelta(hours=3)).strftime('%H:%M')}"
                for item in order_items if item.end_date
            ),
            
            # Плейсхолдеры для отдельных позиций (первая позиция)
            'item1_name': items_data[0]['name'] if items_data else 'Инструмент',
            'item1_quantity': items_data[0]['quantity'] if items_data else 1,
            'item1_rental_period': items_data[0]['rental_period'] if items_data else '1 сут.',
            'item1_daily_price': items_data[0]['daily_price'] if items_data else '0',
            'item1_total_cost': items_data[0]['total_cost'] if items_data else '0',
            'item1_appraisal_value': items_data[0]['appraisal_value'] if items_data else '0',
            
            # Плейсхолдеры для итоговых расчетов
            'total_without_discount': cls._format_price(total_without_discount),
            'total_price_rub': cls._format_price_rub(total_price),
        }
    
    @classmethod
    def create_document_response(cls, doc: DocumentType, filename: str) -> Optional[HttpResponse]:
        """Создать HTTP ответ с документом"""
        if doc is None:
            return None
            
        try:
            response = HttpResponse(
                content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}.docx"'
            doc.save(response)
            return response 
        except Exception as e:
            logger.error(f"Ошибка создания HTTP ответа для документа {filename}: {e}")
            return None
        

# Утилитарные функции для тестирования
def test_document_generation():
    """Тестирование генерации документов (только для разработки)"""
    import django
    import sys
    
    # Настройка Django для тестирования
    project_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, project_path)
    
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'DjangoRestApi.settings')
    django.setup()
    
    try:
        logger.info("=== Тестирование генерации документов ===")
        # Здесь можно добавить тестовый код
        logger.info("Тестирование завершено успешно")
    except Exception as e:
        logger.error(f"Ошибка тестирования: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    test_document_generation()