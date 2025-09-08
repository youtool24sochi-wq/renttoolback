from django.contrib.auth.models import AnonymousUser
from account.models import CartItem, Favorite


class ToolStatusService:
    """Сервис для проверки статуса инструмента у пользователя"""
    
    @staticmethod
    def get_tool_status_for_user(tool, user):
        """
        Получить статус инструмента для пользователя
        
        Args:
            tool: Объект Tool
            user: Пользователь (может быть AnonymousUser)
            
        Returns:
            dict: Словарь со статусами
        """
        if not user or isinstance(user, AnonymousUser):
            return {
                'is_in_cart': False,
                'is_in_favorite': False
            }
        
        # Проверяем корзину
        is_in_cart = CartItem.objects.filter(
            cart__user=user,
            tool=tool
        ).exists()
        
        # Проверяем избранное
        is_in_favorite = Favorite.objects.filter(
            user=user,
            tool=tool
        ).exists()
        
        return {
            'is_in_cart': is_in_cart,
            'is_in_favorite': is_in_favorite
        }
    
    @staticmethod
    def get_tools_status_for_user(tools, user):
        """
        Получить статусы для списка инструментов
        
        Args:
            tools: QuerySet или список инструментов
            user: Пользователь
            
        Returns:
            dict: Словарь {tool_id: status_dict}
        """
        if not user or isinstance(user, AnonymousUser):
            return {}
        
        # Получаем все ID инструментов
        tool_ids = [tool.tool_id for tool in tools]
        
        # Проверяем корзину
        cart_tool_ids = set(
            CartItem.objects.filter(
                cart__user=user,
                tool_id__in=tool_ids
            ).values_list('tool_id', flat=True)
        )
        
        # Проверяем избранное
        favorite_tool_ids = set(
            Favorite.objects.filter(
                user=user,
                tool_id__in=tool_ids
            ).values_list('tool_id', flat=True)
        )
        
        # Формируем результат
        result = {}
        for tool in tools:
            result[tool.tool_id] = {
                'is_in_cart': tool.tool_id in cart_tool_ids,
                'is_in_favorite': tool.tool_id in favorite_tool_ids
            }
        
        return result
