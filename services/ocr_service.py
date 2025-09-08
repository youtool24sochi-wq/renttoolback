"""
OCR сервис для распознавания паспортов через Yandex Vision API
"""
import logging
import requests
import base64
from typing import Dict, Optional, Any
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from PIL import Image
import io

logger = logging.getLogger(__name__)


class OCRServiceError(Exception):
    """Исключение для ошибок OCR сервиса"""
    pass


class PassportOCRService:
    """Сервис для распознавания паспортов через Yandex Vision API"""
    
    # Константы
    YANDEX_VISION_URL = 'https://vision.api.cloud.yandex.net/vision/v1/batchAnalyze'
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
    SUPPORTED_FORMATS = ['JPEG', 'PNG', 'PDF']
    MAX_RESOLUTION = 20 * 1024 * 1024  # 20 мегапикселей
    
    def __init__(self):
        """Инициализация сервиса"""
        self.api_key = getattr(settings, 'YANDEX_VISION_API_KEY', '')
        self.folder_id = getattr(settings, 'YANDEX_FOLDER_ID', '')
        
        if not self.api_key:
            logger.warning("YANDEX_VISION_API_KEY не установлен в настройках")
        if not self.folder_id:
            logger.warning("YANDEX_FOLDER_ID не установлен в настройках")
    
    def process_passport(self, image_file: UploadedFile) -> Dict[str, Any]:
        """
        Обработать изображение паспорта и извлечь данные
        
        Args:
            image_file: Загруженный файл изображения
            
        Returns:
            Словарь с извлеченными данными паспорта
        """
        try:
            if not self.api_key or not self.folder_id:
                raise OCRServiceError("API ключи Yandex Vision не настроены")
            
            # Валидируем файл
            self._validate_file(image_file)
            
            # Подготавливаем изображение
            processed_image = self._prepare_image(image_file)
            
            # Кодируем в base64
            image_base64 = self._encode_image_to_base64(processed_image)
            
            # Вызываем Yandex Vision API
            ocr_result = self._call_yandex_vision_api(image_base64)
            
            # Парсим результат
            passport_data = self._parse_passport_data(ocr_result)
            
            logger.info(f"Успешно обработан паспорт через OCR")
            
            return {
                'success': True,
                'data': passport_data,
                'confidence': passport_data.get('confidence', 0),
                'source': 'yandex_vision'
            }
            
        except OCRServiceError as e:
            logger.error(f"Ошибка OCR сервиса: {e}")
            return {
                'success': False,
                'error': str(e),
                'source': 'yandex_vision'
            }
        except Exception as e:
            logger.error(f"Неожиданная ошибка в OCR сервисе: {e}")
            return {
                'success': False,
                'error': 'Внутренняя ошибка сервиса',
                'source': 'yandex_vision'
            }
    
    def _validate_file(self, image_file: UploadedFile) -> None:
        """Валидация загруженного файла"""
        
        # Проверяем размер файла
        if image_file.size > self.MAX_FILE_SIZE:
            raise OCRServiceError(f"Размер файла превышает {self.MAX_FILE_SIZE // 1024 // 1024} МБ")
        
        # Проверяем формат файла
        try:
            with Image.open(image_file) as img:
                if img.format not in self.SUPPORTED_FORMATS:
                    raise OCRServiceError(f"Неподдерживаемый формат файла. Поддерживаются: {', '.join(self.SUPPORTED_FORMATS)}")
                
                # Проверяем разрешение
                width, height = img.size
                if width * height > self.MAX_RESOLUTION:
                    raise OCRServiceError("Разрешение изображения слишком высокое")
                    
        except Exception as e:
            if isinstance(e, OCRServiceError):
                raise
            raise OCRServiceError("Невозможно обработать файл изображения")
    
    def _prepare_image(self, image_file: UploadedFile) -> bytes:
        """Подготовка изображения для OCR"""
        try:
            # Сбрасываем указатель файла в начало
            image_file.seek(0)
            
            with Image.open(image_file) as img:
                # Конвертируем в RGB если нужно
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                
                # Оптимизируем размер для OCR (максимум 1920x1080)
                max_width, max_height = 1920, 1080
                
                if img.width > max_width or img.height > max_height:
                    img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
                
                # Сохраняем в буфер как JPEG
                buffer = io.BytesIO()
                img.save(buffer, format='JPEG', quality=95, optimize=True)
                
                return buffer.getvalue()
                
        except Exception as e:
            raise OCRServiceError(f"Ошибка обработки изображения: {e}")
    
    def _encode_image_to_base64(self, image_bytes: bytes) -> str:
        """Кодирование изображения в base64"""
        return base64.b64encode(image_bytes).decode('utf-8')
    
    def _call_yandex_vision_api(self, image_base64: str) -> Dict[str, Any]:
        """Вызов Yandex Vision API"""
        
        headers = {
            'Authorization': f'Api-Key {self.api_key}',
            'Content-Type': 'application/json'
        }
        
        # Данные для запроса
        data = {
            "analyze_specs": [{
                "content": image_base64,
                "features": [{
                    "type": "TEXT_DETECTION",
                    "text_detection_config": {
                        "language_codes": ["ru", "en"],
                        "model": "passport"  # Специальная модель для паспортов
                    }
                }]
            }],
            "folder_id": self.folder_id
        }
        
        try:
            logger.info("Отправка запроса к Yandex Vision API")
            
            response = requests.post(
                self.YANDEX_VISION_URL,
                headers=headers,
                json=data,
                timeout=30
            )
            
            if response.status_code != 200:
                logger.error(f"Ошибка Yandex Vision API: {response.status_code} - {response.text}")
                raise OCRServiceError(f"Ошибка API: {response.status_code}")
            
            result = response.json()
            
            # ВРЕМЕННОЕ ЛОГИРОВАНИЕ: Полный ответ от Yandex
            logger.info(f"=== YANDEX VISION RESPONSE ===")
            logger.info(f"Response size: {len(str(result))} characters")
            logger.info(f"Full response: {result}")
            
            # Проверяем наличие ошибок в ответе
            if 'error' in result:
                logger.error(f"Ошибка в ответе Yandex Vision: {result['error']}")
                raise OCRServiceError("Ошибка распознавания текста")
            
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Ошибка запроса к Yandex Vision API: {e}")
            raise OCRServiceError("Ошибка соединения с сервисом распознавания")
    
    def _parse_passport_data(self, ocr_result: Dict[str, Any]) -> Dict[str, Any]:
        """Парсинг результатов OCR и извлечение данных паспорта"""
        
        try:
            # Извлекаем текстовые блоки
            results = ocr_result.get('results', [])
            if not results:
                raise OCRServiceError("Нет результатов распознавания")
            
            text_annotation = results[0].get('results', [{}])[0].get('textDetection', {})
            pages = text_annotation.get('pages', [])
            
            if not pages:
                raise OCRServiceError("Текст не обнаружен на изображении")
            
            # Собираем весь распознанный текст
            all_text = []
            confidence_scores = []
            
            for page in pages:
                for block in page.get('blocks', []):
                    for line in block.get('lines', []):
                        line_text = ""
                        line_confidence = []
                        
                        for word in line.get('words', []):
                            word_text = word.get('text', '')
                            word_confidence = word.get('confidence', 0)
                            
                            line_text += word_text + " "
                            line_confidence.append(word_confidence)
                        
                        if line_text.strip():
                            all_text.append(line_text.strip())
                            if line_confidence:
                                confidence_scores.append(sum(line_confidence) / len(line_confidence))
            
            # Вычисляем среднюю уверенность
            avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0
            
            # ВРЕМЕННОЕ ЛОГИРОВАНИЕ: Распознанный текст
            logger.info(f"=== EXTRACTED TEXT ===")
            logger.info(f"Lines count: {len(all_text)}")
            logger.info(f"Average confidence: {avg_confidence:.4f}")
            logger.info("Text lines:")
            for i, line in enumerate(all_text):
                logger.info(f"  Line {i+1}: '{line}'")
            
            # Парсим данные паспорта из текста
            passport_data = self._extract_passport_fields(all_text)
            passport_data['confidence'] = avg_confidence
            passport_data['raw_text'] = "\n".join(all_text)
            
            # ВРЕМЕННОЕ ЛОГИРОВАНИЕ: Результаты парсинга
            logger.info(f"=== PARSED PASSPORT DATA ===")
            for key, value in passport_data.items():
                if key not in ['confidence', 'raw_text']:
                    logger.info(f"  {key}: '{value}'")
            
            return passport_data
            
        except Exception as e:
            logger.error(f"Ошибка парсинга результатов OCR: {e}")
            raise OCRServiceError("Ошибка обработки результатов распознавания")
    
    def _extract_passport_fields(self, text_lines: list) -> Dict[str, str]:
        """Извлечение полей паспорта из распознанного текста"""
        
        import re
        from datetime import datetime
        
        # Объединяем все строки в один текст для поиска
        full_text = " ".join(text_lines).upper()
        
        # Словарь для результатов
        fields = {
            'first_name': '',
            'last_name': '',
            'middle_name': '',
            'birth_date': '',
            'birth_place': '',
            'passport_series': '',
            'passport_number': '',
            'passport_issued_by': '',
            'passport_issued_date': '',
            'passport_department': ''
        }
        
        try:
            # ВРЕМЕННОЕ ЛОГИРОВАНИЕ: Полный текст для анализа
            logger.info(f"=== PARSING ANALYSIS ===")
            logger.info(f"Full text for parsing: '{full_text[:500]}...'")
            
            # Поиск серии и номера паспорта (формат: 12 34 567890)
            passport_pattern = r'(\d{2})\s*(\d{2})\s*(\d{6})'
            passport_match = re.search(passport_pattern, full_text)
            if passport_match:
                fields['passport_series'] = passport_match.group(1) + passport_match.group(2)
                fields['passport_number'] = passport_match.group(3)
                logger.info(f"Found passport: series={fields['passport_series']}, number={fields['passport_number']}")
            
            # Поиск дат (формат: ДД.ММ.ГГГГ)
            date_pattern = r'(\d{2})\.(\d{2})\.(\d{4})'
            dates = re.findall(date_pattern, full_text)
            logger.info(f"Found dates: {dates}")
            
            # Сортируем даты по годам - меньшая дата всегда дата рождения
            if len(dates) >= 1:
                parsed_dates = []
                for day, month, year in dates:
                    try:
                        date_obj = datetime.strptime(f"{day}.{month}.{year}", '%d.%m.%Y')
                        parsed_dates.append((date_obj, f"{day}.{month}.{year}"))
                    except ValueError:
                        continue
                
                if parsed_dates:
                    # Сортируем по дате - самая ранняя это дата рождения
                    parsed_dates.sort(key=lambda x: x[0])
                    fields['birth_date'] = parsed_dates[0][1]
                    logger.info(f"Birth date: {fields['birth_date']}")
                    
                    # Если есть вторая дата, это дата выдачи паспорта
                    if len(parsed_dates) >= 2:
                        fields['passport_issued_date'] = parsed_dates[1][1]
                        logger.info(f"Passport issued date: {fields['passport_issued_date']}")
            
            # Поиск кода подразделения (формат: 123-456)
            department_pattern = r'(\d{3}-\d{3})'
            department_match = re.search(department_pattern, full_text)
            if department_match:
                fields['passport_department'] = department_match.group(1)
                logger.info(f"Found department: {fields['passport_department']}")
            
            # Извлечение ФИО (улучшенная логика)
            # Ищем ФИО в разных частях текста
            name_found = False
            logger.info(f"=== NAME EXTRACTION ===")
            logger.info(f"Processing {len(text_lines)} text lines for names")
            
            # Сначала пытаемся найти ФИО как отдельные слова в тексте
            for line in text_lines:
                line_upper = line.upper().strip()
                
                # Пропускаем строки с цифрами, служебным текстом и короткие строки
                if (any(x in line_upper for x in ['ПАСПОРТ', 'ВЫДАН', 'КОД', 'МЕСТО РОЖДЕНИЯ', 'УВД', 'ОТДЕЛЕНИЕ', 'МУЖ', 'ЖЕН', 'RUS']) 
                    or re.search(r'\d', line_upper) 
                    or len(line_upper) < 3):
                    continue
                
                # Если строка содержит только буквы и пробелы
                if re.match(r'^[А-ЯЁ\s]+$', line_upper) and len(line_upper.split()) >= 1:
                    name_parts = line_upper.split()
                    
                    # Проверяем, что это похоже на имя (длина слов от 2 до 15 символов)
                    valid_name_parts = [part for part in name_parts if 2 <= len(part) <= 15]
                    
                    if len(valid_name_parts) >= 1:
                        logger.info(f"Found name line: '{line_upper}' -> parts: {valid_name_parts}")
                        
                        # Если в строке несколько частей (полное ФИО в одной строке)
                        if len(valid_name_parts) >= 2:
                            if not fields['last_name']:
                                fields['last_name'] = valid_name_parts[0].title()
                            if not fields['first_name'] and len(valid_name_parts) >= 2:
                                fields['first_name'] = valid_name_parts[1].title()
                            if not fields['middle_name'] and len(valid_name_parts) >= 3:
                                fields['middle_name'] = valid_name_parts[2].title()
                            name_found = True
                            logger.info(f"Name found in one line: {fields['last_name']} {fields['first_name']} {fields['middle_name']}")
                            break  # Выходим только если нашли полное ФИО в одной строке
                        else:
                            # Если только одно слово в строке, может быть часть ФИО - не прерываем поиск
                            logger.info(f"Single name part found: '{valid_name_parts[0]}' - continuing search")
            
            # Если не нашли ФИО построчно, пытаемся собрать из отдельных строк
            if not name_found:
                logger.info("Trying to collect names from separate lines...")
                name_lines = []
                
                for line in text_lines:
                    line_upper = line.upper().strip()
                    
                    # Пропускаем служебные строки и строки с цифрами
                    if (any(x in line_upper for x in ['ПАСПОРТ', 'ВЫДАН', 'КОД', 'МЕСТО', 'УВД', 'ОТДЕЛЕНИЕ', 'МУЖ', 'ЖЕН', 'RUS', 'РОССИИ']) 
                        or re.search(r'\d', line_upper) 
                        or len(line_upper) < 3
                        or line_upper == '-'):
                        continue
                    
                    # Если строка содержит только буквы (может быть имя)
                    if re.match(r'^[А-ЯЁ]+$', line_upper) and 3 <= len(line_upper) <= 15:
                        name_lines.append(line_upper.title())
                        logger.info(f"Potential name part: '{line_upper.title()}'")
                
                # Назначаем найденные части имени
                if len(name_lines) >= 1:
                    fields['last_name'] = name_lines[0]
                if len(name_lines) >= 2:
                    fields['first_name'] = name_lines[1]
                if len(name_lines) >= 3:
                    fields['middle_name'] = name_lines[2]
                    
                logger.info(f"Collected names: {fields['last_name']} {fields['first_name']} {fields['middle_name']}")
                
                # Если все еще не нашли, используем старый метод
                if not fields['last_name']:
                    # Ищем русские слова длиной от 3 до 15 символов
                    russian_words = re.findall(r'[А-ЯЁ]{3,15}', full_text)
                    
                    # Фильтруем служебные слова
                    service_words = {'ПАСПОРТ', 'ВЫДАН', 'МЕСТО', 'РОЖДЕНИЯ', 'ГРАЖДАНИН', 'РОССИИ', 'МУЖ', 'ЖЕН', 'ОТДЕЛЕНИЕМ', 'УФМС'}
                    name_candidates = [word for word in russian_words if word not in service_words and len(word) >= 3]
                    
                    # Берем первые 3 как потенциальные ФИО
                    if len(name_candidates) >= 1:
                        fields['last_name'] = name_candidates[0].title()
                    if len(name_candidates) >= 2:
                        fields['first_name'] = name_candidates[1].title()
                    if len(name_candidates) >= 3:
                        fields['middle_name'] = name_candidates[2].title()
            
            # Извлечение "Кем выдан" и места рождения
            for i, line in enumerate(text_lines):
                line_lower = line.lower().strip()
                
                # Поиск органа, выдавшего паспорт (содержит "уфмс", "отделение", "мвд" и т.д.)
                if not fields['passport_issued_by'] and any(word in line_lower for word in ['уфмс', 'отделение', 'мвд', 'по', 'области', 'районе']):
                    if len(line.strip()) > 10:  # Достаточно длинная строка
                        fields['passport_issued_by'] = line.strip()
                        logger.info(f"Found issued_by: '{fields['passport_issued_by']}'")
                
                # Поиск места рождения (обычно содержит географические названия)
                if not fields['birth_place']:
                    # Ищем строки с географическими указателями
                    geo_indicators = ['обл', 'край', 'респ', 'р-н', 'район', 'город', 'село', 'сср', 'рсфср']
                    if any(word in line_lower for word in geo_indicators) and not any(word in line_lower for word in ['уфмс', 'отделение', 'мвд']):
                        if len(line.strip()) > 5:
                            fields['birth_place'] = line.strip()
                            logger.info(f"Found birth_place: '{fields['birth_place']}'")
            
            logger.info(f"Извлечены поля паспорта: {list(fields.keys())}")
            
        except Exception as e:
            logger.error(f"Ошибка извлечения полей паспорта: {e}")
        
        return fields


if __name__ == "__main__":
    """
    Тестовый блок для проверки OCR сервиса
    Запуск: python services/ocr_service.py
    """
    import os
    import sys
    from pathlib import Path
    
    # Добавляем путь к Django проекту
    BASE_DIR = Path(__file__).resolve().parent.parent
    sys.path.append(str(BASE_DIR))
    
    # Настройка Django
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'DjangoRestApi.settings')
    
    try:
        import django
        django.setup()
        
        print("🚀 Тестирование OCR сервиса...")
        
        # Создаём экземпляр сервиса
        ocr_service = PassportOCRService()
        
        # Проверяем настройки
        print(f"📋 API ключ: {'✅ Установлен' if ocr_service.api_key else '❌ НЕ УСТАНОВЛЕН'}")
        print(f"📁 Folder ID: {'✅ Установлен' if ocr_service.folder_id else '❌ НЕ УСТАНОВЛЕН'}")
        
        if not ocr_service.api_key or not ocr_service.folder_id:
            print("\n❗ Необходимо настроить переменные окружения:")
            print("   YANDEX_VISION_API_KEY=ваш_api_ключ")
            print("   YANDEX_FOLDER_ID=ваш_folder_id")
            print("\n💡 Добавьте их в .env файл или export в терминале")
            sys.exit(1)
        
        # Проверяем доступность API
        print(f"\n🌐 Проверка подключения к Yandex Vision API...")
        test_url = ocr_service.YANDEX_VISION_URL
        
        try:
            # Простой тест доступности (без реального запроса)
            import requests
            headers = {
                'Authorization': f'Api-Key {ocr_service.api_key}',
                'Content-Type': 'application/json'
            }
            
            response = requests.post(test_url, headers=headers, json=test_data, timeout=10)
            
            if response.status_code == 200:
                print("✅ Подключение к API успешно!")
                result = response.json()
                print(f"📄 Ответ получен: {len(str(result))} символов")
            elif response.status_code == 401:
                print("❌ Ошибка авторизации! Проверьте API ключ")
            elif response.status_code == 403:
                print("❌ Доступ запрещён! Проверьте права сервисного аккаунта")
            else:
                print(f"⚠️  API вернул код {response.status_code}: {response.text[:200]}")
                
        except requests.exceptions.Timeout:
            print("⏰ Таймаут соединения с API")
        except requests.exceptions.ConnectionError:
            print("🌐 Ошибка соединения с интернетом")
        except Exception as e:
            print(f"❌ Ошибка при тестировании API: {e}")
        
        # Инструкции по использованию
        print(f"\n📚 Как использовать OCR сервис:")
        print(f"   from services.ocr_service import PassportOCRService")
        print(f"   ")
        print(f"   service = PassportOCRService()")
        print(f"   result = service.process_passport(image_file)")
        print(f"   ")
        print(f"   if result['success']:")
        print(f"       confidence = result['confidence']")
        print(f"       passport_data = result['data']")
        print(f"       print(f'Уверенность: {{confidence:.2f}}')")
        
        # Пример тестирования с реальным файлом
        print(f"\n🖼️  Для тестирования с реальным изображением:")
        print(f"   1. Положите файл паспорта в media/test_passport.jpg")
        print(f"   2. Раскомментируйте блок ниже")
        
        # Закомментированный блок для тестирования с реальным файлом
        test_image_path = BASE_DIR / 'media' / 'test_passport.jpg'
        if test_image_path.exists():
            print(f"\n🔍 Тестирование с файлом: {test_image_path}")
            
            from django.core.files.uploadedfile import SimpleUploadedFile
            
            with open(test_image_path, 'rb') as f:
                image_file = SimpleUploadedFile(
                    name='test_passport.jpg',
                    content=f.read(),
                    content_type='image/jpeg'
                )
            
            result = ocr_service.process_passport(image_file)
            
            if result['success']:
                print(f"✅ OCR успешно! Уверенность: {result['confidence']:.2f}")
                print(f"📋 Найденные данные:")
                for key, value in result['data'].items():
                    if value:
                        print(f"   {key}: {value}")
            else:
                print(f"❌ Ошибка OCR: {result['error']}")
        else:
            print(f"\n📁 Файл {test_image_path} не найден")
            print("💡 Поместите изображение паспорта в media/test_passport.jpg для тестирования")
        
    except ImportError as e:
        print(f"❌ Ошибка импорта Django: {e}")
        print("💡 Убедитесь, что вы запускаете из корня проекта")
    except Exception as e:
        print(f"❌ Неожиданная ошибка: {e}")
        import traceback
        traceback.print_exc()
