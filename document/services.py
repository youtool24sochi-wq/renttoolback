from docx import Document
from docx.shared import Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from io import BytesIO
from datetime import datetime
from .models import Contract, DocumentTemplate


class DocumentGenerator:
    """Сервис для генерации документов"""
    
    @staticmethod
    def generate_contract(contract):
        """Генерация договора аренды"""
        doc = Document()
        
        # Заголовок
        title = doc.add_heading('ДОГОВОР АРЕНДЫ ИНСТРУМЕНТА', 0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        
        # Основная информация
        doc.add_paragraph(f'Номер договора: {contract.contract_number}')
        doc.add_paragraph(f'Дата: {datetime.now().strftime("%d.%m.%Y")}')
        doc.add_paragraph(f'Клиент: {contract.client_name}')
        doc.add_paragraph(f'Телефон: {contract.client_phone}')
        doc.add_paragraph(f'Инструменты: {contract.tool_names}')
        doc.add_paragraph(f'Период аренды: {contract.rental_period}')
        
        # Условия аренды
        doc.add_heading('Условия аренды', level=1)
        doc.add_paragraph('• Инструмент передается в исправном состоянии')
        doc.add_paragraph('• Клиент обязуется вернуть инструмент в том же состоянии')
        doc.add_paragraph('• Стоимость аренды указана за день')
        
        # Сохранение файла
        buffer = BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        
        return buffer


class ContractService:
    """Сервис для работы с договорами"""
    
    @staticmethod
    def create_contract_from_order(order):
        """Создание договора из заказа"""
        contract = Contract.objects.create(
            order=order
        )
        
        # Генерация файла договора
        buffer = DocumentGenerator.generate_contract(contract)
        
        # Сохранение файла
        from django.core.files.base import ContentFile
        contract.contract_file.save(
            f'contract_{contract.contract_number}.docx',
            ContentFile(buffer.getvalue())
        )
        
        return contract 