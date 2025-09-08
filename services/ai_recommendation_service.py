"""
Простой AI сервис для рекомендации инструментов
"""
import logging
import requests
from typing import Dict
from django.conf import settings
from tool.models import Tool

logger = logging.getLogger(__name__)


class SimpleAIService:
    """Упрощенный AI сервис для рекомендации инструментов"""
    
    def get_recommendation(self, user_question: str) -> Dict:
        """Получить одну рекомендацию на основе вопроса пользователя"""
        
        # Получаем Yandex GPT ключи из настроек
        api_key = getattr(settings, 'YANDEX_GPT_API_KEY', '')
        folder_id = getattr(settings, 'YANDEX_FOLDER_ID', '')
        
        if not api_key or not folder_id:
            return self._get_fallback_answer(user_question)
        
        # Создаем улучшенный промпт
        prompt = f"""Ты - эксперт по строительным инструментам и ремонту. 

Пользователь спрашивает: "{user_question}"

Дай практичный совет (до 150 слов) о том, какие конкретные инструменты понадобятся для этих работ. 
Укажи основные инструменты и кратко объясни, для чего каждый нужен.

Ответ должен быть:
- Конкретным и практичным
- На русском языке  
- Без лишней воды
- С упоминанием 2-4 основных инструментов"""

        try:
            # Вызываем Yandex GPT
            response = self._call_yandex_gpt(prompt, api_key, folder_id)
            
            if response:
                return {
                    'success': True,
                    'question': user_question,
                    'answer': response,
                    'source': 'ai'
                }
            else:
                return self._get_fallback_answer(user_question)
                
        except Exception as e:
            logger.error(f"Ошибка AI сервиса: {e}")
            return self._get_fallback_answer(user_question)
    
    def _call_yandex_gpt(self, prompt: str, api_key: str, folder_id: str) -> str:
        """Вызов Yandex GPT API"""
        
        url = 'https://llm.api.cloud.yandex.net/foundationModels/v1/completion'
        
        headers = {
            'Authorization': f'Api-Key {api_key}',
            'Content-Type': 'application/json'
        }
        
        data = {
            "modelUri": f"gpt://{folder_id}/yandexgpt-lite",
            "completionOptions": {
                "stream": False,
                "temperature": 0.1,
                "maxTokens": 150
            },
            "messages": [
                {
                    "role": "user",
                    "text": prompt
                }
            ]
        }
        
        try:
            logger.info(f"Вызов Yandex GPT:")
            logger.info(f"  Model URI: {data['modelUri']}")
            logger.info(f"  Folder ID: {folder_id}")
            logger.info(f"  API Key: {api_key[:10]}...")
            
            response = requests.post(url, headers=headers, json=data, timeout=30)
            
            logger.info(f"Yandex GPT ответ: status={response.status_code}")
            
            if response.status_code == 200:
                result = response.json()
                text = result.get('result', {}).get('alternatives', [{}])[0].get('message', {}).get('text', '')
                logger.info(f"Получен ответ от GPT: {text[:100]}...")
                return text
            else:
                logger.error(f"Ошибка Yandex GPT: {response.status_code} - {response.text}")
                return None
                
        except requests.exceptions.Timeout:
            logger.error("Таймаут при обращении к Yandex GPT")
            return None
        except requests.exceptions.RequestException as e:
            logger.error(f"Ошибка запроса к Yandex GPT: {e}")
            return None
        except Exception as e:
            logger.error(f"Неожиданная ошибка при вызове Yandex GPT: {e}")
            return None
    
    def _get_fallback_answer(self, user_question: str) -> Dict:
        """Простой fallback ответ"""
        
        # Ключевые слова для разных типов работ
        work_types = {
            'сверление': 'Для сверления понадобится дрель и сверла подходящего диаметра.',
            'сверлить': 'Для сверления понадобится дрель и сверла подходящего диаметра.',
            'дырка': 'Для сверления отверстий понадобится дрель и сверла.',
            'отверстие': 'Для сверления отверстий понадобится дрель и сверла.',
            'полку': 'Для крепления полки нужна дрель, сверла, дюбели и уровень.',
            'повесить': 'Для крепления понадобится дрель, сверла и крепежные элементы.',
            'резка': 'Для резки материалов подойдет болгарка или пила.',
            'резать': 'Для резки материалов подойдет болгарка или пила.',
            'пилить': 'Для распиловки понадобится пила или лобзик.',
            'шлифовка': 'Для шлифовки используйте шлифовальную машину.',
            'шлифовать': 'Для шлифовки используйте шлифовальную машину.',
            'покраска': 'Для покраски нужен краскопульт или валики с кистями.',
            'красить': 'Для покраски нужен краскопульт или валики с кистями.',
            'демонтаж': 'Для демонтажа понадобится перфоратор и отбойный молоток.',
            'сломать': 'Для демонтажа понадобится перфоратор и отбойный молоток.',
            'снести': 'Для демонтажа понадобится перфоратор и отбойный молоток.',
            'штукатурка': 'Для штукатурных работ нужен миксер и шпатели.',
            'штукатурить': 'Для штукатурных работ нужен миксер и шпатели.',
            'плитка': 'Для работы с плиткой понадобится плиткорез и миксер.',
            'кафель': 'Для работы с кафелем используйте плиткорез и крестики.',
            'ремонт': 'Для ремонтных работ могут понадобиться: дрель, шуруповерт, уровень, рулетка.',
            'стройка': 'Для строительных работ: перфоратор, болгарка, миксер, уровень.',
            'пол': 'Для работы с полом: лобзик, шлифмашина, рубанок.',
            'стена': 'Для работы со стенами: дрель, перфоратор, уровень, шпатель.',
            'потолок': 'Для работы с потолком: стремянка, дрель, шуруповерт.',
            'электрика': 'Для электромонтажных работ: дрель, отвертки, тестер.',
            'сантехника': 'Для сантехнических работ: трубные ключи, дрель, герметик.'
        }
        
        question_lower = user_question.lower()
        answer = "Для ваших работ могут понадобиться различные инструменты. Рекомендую посмотреть наш каталог."
        
        for keyword, suggestion in work_types.items():
            if keyword in question_lower:
                answer = suggestion
                break
        
        return {
            'success': True,
            'question': user_question,
            'answer': answer,
            'source': 'fallback'
        }
