from decimal import Decimal
from typing import Optional
from tool.models import Tool
import logging

logger = logging.getLogger(__name__)


class PriceCalculationService:
    """Сервис для расчета цен инструментов"""
    
    @staticmethod
    def calculate_final_price(base_price: Decimal, discount: Decimal) -> Decimal:
        """
        Рассчитать финальную цену с учетом скидки
        
        Args:
            base_price: Базовая цена
            discount: Скидка в процентах (0-100)
            
        Returns:
            Финальная цена с учетом скидки
        """
        if not isinstance(base_price, Decimal):
            base_price = Decimal(str(base_price))
        
        if not isinstance(discount, Decimal):
            discount = Decimal(str(discount))
        
        if discount <= 0:
            return base_price
        
        if discount >= 100:
            return Decimal('0')
        
        # Рассчитываем скидку: base_price * (1 - discount/100)
        discount_multiplier = Decimal('1') - (discount / Decimal('100'))
        final_price = base_price * discount_multiplier
        
        # Округляем до целых чисел для упрощения расчетов
        return final_price.quantize(Decimal('1'))
    
    @staticmethod
    def update_tool_final_price(tool: Tool) -> None:
        """
        Обновить финальную цену инструмента
        
        Args:
            tool: Инструмент для обновления цены
        """
        try:
            old_final_price = tool.final_price
            
            # Рассчитываем новую финальную цену
            new_final_price = PriceCalculationService.calculate_final_price(
                tool.price_per_day, 
                tool.discount
            )
            
            # Обновляем поле final_price
            tool.final_price = new_final_price
            
            # Логируем изменение если цена изменилась
            if old_final_price != new_final_price:
                logger.info(
                    f"Tool {tool.tool_id}: final_price updated from {old_final_price} to {new_final_price} "
                    f"(base: {tool.price_per_day}, discount: {tool.discount}%)"
                )
                
        except Exception as e:
            logger.error(f"Error updating final price for tool {tool.tool_id}: {e}")
    
    @staticmethod
    def bulk_update_tools_final_price() -> int:
        """
        Обновить финальные цены для всех инструментов
        
        Returns:
            Количество обновленных инструментов
        """
        updated_count = 0
        
        for tool in Tool.objects.all():
            try:
                old_final_price = tool.final_price
                new_final_price = PriceCalculationService.calculate_final_price(
                    tool.price_per_day, 
                    tool.discount
                )
                
                if old_final_price != new_final_price:
                    tool.final_price = new_final_price
                    tool.save(update_fields=['final_price'])
                    updated_count += 1
                    
            except Exception as e:
                logger.error(f"Error updating final price for tool {tool.tool_id}: {e}")
        
        logger.info(f"Bulk update completed: {updated_count} tools updated")
        return updated_count
