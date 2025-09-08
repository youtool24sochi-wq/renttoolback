from django.apps import AppConfig


class PaymentConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'payment'
    
    def ready(self):
        """Импортируем сигналы при запуске приложения"""
        import payment.models  # noqa