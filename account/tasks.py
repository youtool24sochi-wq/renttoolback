from celery import shared_task
from django.core.mail import send_mail
from django.conf import settings
from django.contrib.auth import get_user_model
from .services import AuthService, UserService, TokenCleanupService
import logging

User = get_user_model()
logger = logging.getLogger('account.tasks')

@shared_task(bind=True, max_retries=3)
def send_verification_email(self, user_id):
    """Отправка email для подтверждения регистрации"""
    try:
        user = User.objects.get(id=user_id)
        
        # Создаем токен через сервис
        auth_token = AuthService.create_verification_token(user)
        
        # ИСПРАВЛЕННАЯ ССЫЛКА - теперь ведет на прямое подтверждение
        verification_url = f"{settings.SITE_URL}/account/verify-email/{auth_token.token}/"
        
        # Отправляем email
        subject = '🎉 Добро пожаловать в RentToolSpeed! Подтвердите ваш email'
        message = f'''
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
                
                * {{
                    margin: 0;
                    padding: 0;
                    box-sizing: border-box;
                }}
                
                body {{
                    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    line-height: 1.6;
                    color: #1a1a1a;
                    background-color: #fafafa;
                    font-weight: 400;
                }}
                
                .container {{
                    max-width: 600px;
                    margin: 0 auto;
                    background-color: #ffffff;
                    border-radius: 16px;
                    overflow: hidden;
                    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
                }}
                
                .header {{
                    background: linear-gradient(135deg, #ff6b35 0%, #f7931e 100%);
                    color: white;
                    padding: 40px 30px;
                    text-align: center;
                }}
                
                .header h1 {{
                    font-size: 24px;
                    font-weight: 600;
                    margin-bottom: 16px;
                    letter-spacing: -0.025em;
                }}
                
                .content {{
                    padding: 40px 30px;
                }}
                
                .button {{
                    display: inline-block;
                    background: linear-gradient(135deg, #ff6b35 0%, #f7931e 100%);
                    color: white;
                    padding: 16px 32px;
                    text-decoration: none;
                    border-radius: 12px;
                    font-weight: 600;
                    margin: 24px 0;
                    font-size: 16px;
                    transition: all 0.2s ease;
                    box-shadow: 0 4px 12px rgba(255, 107, 53, 0.3);
                }}
                
                .button:hover {{
                    transform: translateY(-2px);
                    box-shadow: 0 6px 20px rgba(255, 107, 53, 0.4);
                }}
                
                .highlight {{
                    background: #fff7ed;
                    padding: 20px;
                    border-radius: 12px;
                    border-left: 4px solid #ff6b35;
                    margin: 24px 0;
                }}
                
                .highlight strong {{
                    color: #c2410c;
                }}
                
                .footer {{
                    text-align: center;
                    margin-top: 32px;
                    color: #6b7280;
                    font-size: 14px;
                    padding-top: 24px;
                    border-top: 1px solid #e5e7eb;
                }}
                
                .link-box {{
                    background: #f3f4f6;
                    padding: 16px;
                    border-radius: 8px;
                    margin: 16px 0;
                    word-break: break-all;
                    font-size: 12px;
                    font-family: 'Courier New', monospace;
                    border: 1px solid #e5e7eb;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>🎉 Добро пожаловать в RentToolSpeed!</h1>
                    <p>Подтвердите ваш email для завершения регистрации</p>
                </div>
                <div class="content">
                    <h2 style="color: #1a1a1a; margin-bottom: 16px; font-weight: 600;">Привет, {user.username}! 👋</h2>
                    
                    <p style="margin-bottom: 20px; color: #374151;">Спасибо за регистрацию в нашем сервисе аренды инструментов! Для завершения регистрации необходимо подтвердить ваш email адрес.</p>
                    
                    <div style="text-align: center;">
                        <a href="{verification_url}" class="button">✅ Подтвердить Email</a>
                    </div>
                    
                    <div class="highlight">
                        <strong>⏰ Важно:</strong> Ссылка действительна 24 часа. После подтверждения вы будете автоматически перенаправлены в приложение.
                    </div>
                    
                    <p style="margin-bottom: 16px; color: #374151;">Если кнопка не работает, скопируйте эту ссылку в браузер:</p>
                    <div class="link-box">{verification_url}</div>
                </div>
                <div class="footer">
                    <p>С уважением, команда RentToolSpeed 🛠️</p>
                    <p>Если вы не регистрировались в нашем сервисе, просто проигнорируйте это письмо.</p>
                </div>
            </div>
        </body>
        </html>
        '''
        
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
            html_message=message,
        )
        
        logger.info(f"Email подтверждения отправлен пользователю {user.id} ({user.email})")
        
    except User.DoesNotExist:
        logger.error(f"Пользователь {user_id} не найден для отправки email подтверждения")
    except Exception as e:
        logger.error(f"Ошибка отправки email подтверждения для пользователя {user_id}: {e}")
        raise self.retry(countdown=60, exc=e)

@shared_task(bind=True, max_retries=3)
def send_password_reset_email(self, user_id):
    """Отправка email для сброса пароля с PIN-кодом"""
    try:
        user = User.objects.get(id=user_id)
        
        # Создаем PIN-код через сервис
        auth_token = AuthService.create_password_reset_token(user)
        
        subject = '🔐 Сброс пароля - Ваш PIN-код'
        message = f'''
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
                
                * {{
                    margin: 0;
                    padding: 0;
                    box-sizing: border-box;
                }}
                
                body {{
                    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    line-height: 1.6;
                    color: #1a1a1a;
                    background-color: #fafafa;
                    font-weight: 400;
                }}
                
                .container {{
                    max-width: 600px;
                    margin: 0 auto;
                    background-color: #ffffff;
                    border-radius: 16px;
                    overflow: hidden;
                    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
                }}
                
                .header {{
                    background: linear-gradient(135deg, #dc2626 0%, #ef4444 100%);
                    color: white;
                    padding: 40px 30px;
                    text-align: center;
                }}
                
                .header h1 {{
                    font-size: 24px;
                    font-weight: 600;
                    margin-bottom: 16px;
                    letter-spacing: -0.025em;
                }}
                
                .content {{
                    padding: 40px 30px;
                }}
                
                .pin-code {{
                    background: linear-gradient(135deg, #ff6b35 0%, #f7931e 100%);
                    color: white;
                    padding: 32px;
                    border-radius: 16px;
                    text-align: center;
                    margin: 32px 0;
                    font-size: 32px;
                    font-weight: 700;
                    letter-spacing: 8px;
                    box-shadow: 0 8px 24px rgba(255, 107, 53, 0.3);
                }}
                
                .warning {{
                    background: #fff7ed;
                    padding: 24px;
                    border-radius: 12px;
                    border-left: 4px solid #ff6b35;
                    margin: 24px 0;
                }}
                
                .warning strong {{
                    color: #c2410c;
                }}
                
                .warning ul {{
                    margin: 16px 0 0 20px;
                    color: #7c2d12;
                }}
                
                .warning li {{
                    margin-bottom: 8px;
                }}
                
                .footer {{
                    text-align: center;
                    margin-top: 32px;
                    color: #6b7280;
                    font-size: 14px;
                    padding-top: 24px;
                    border-top: 1px solid #e5e7eb;
                }}
                
                .security-note {{
                    background: #f0f9ff;
                    padding: 20px;
                    border-radius: 12px;
                    border: 1px solid #0ea5e9;
                    margin: 24px 0;
                }}
                
                .security-note strong {{
                    color: #0369a1;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>🔐 Сброс пароля</h1>
                    <p>Используйте PIN-код для восстановления доступа</p>
                </div>
                <div class="content">
                    <h2 style="color: #1a1a1a; margin-bottom: 16px; font-weight: 600;">Привет, {user.username}! 👋</h2>
                    
                    <p style="margin-bottom: 20px; color: #374151;">Мы получили запрос на сброс пароля для вашего аккаунта. Используйте PIN-код ниже для восстановления доступа:</p>
                    
                    <div class="pin-code">
                        {auth_token.pin_code}
                    </div>
                    
                    <div class="warning">
                        <strong>⚠️ Важная информация:</strong>
                        <ul>
                            <li>PIN-код действителен только 1 час</li>
                            <li>Не передавайте PIN-код третьим лицам</li>
                            <li>Если вы не запрашивали сброс пароля, просто проигнорируйте это письмо</li>
                        </ul>
                    </div>
                    
                    <div class="security-note">
                        <strong>🔒 Безопасность:</strong> После входа в аккаунт рекомендуется сменить пароль на новый.
                    </div>
                </div>
                <div class="footer">
                    <p>С уважением, команда RentToolSpeed 🛠️</p>
                    <p>Если у вас возникли вопросы, обратитесь к мен.</p>
                </div>
            </div>
        </body>
        </html>
        '''
        
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
            html_message=message,
        )
        
        logger.info(f"Email сброса пароля с PIN-кодом отправлен пользователю {user.id} ({user.email})")
        
    except User.DoesNotExist:
        logger.error(f"Пользователь {user_id} не найден для отправки email сброса пароля")
    except Exception as e:
        logger.error(f"Ошибка отправки email сброса пароля для пользователя {user_id}: {e}")
        raise self.retry(countdown=60, exc=e)

@shared_task
def cleanup_expired_tokens():
    """Очистка истекших токенов"""
    try:
        expired_count = TokenCleanupService.cleanup_expired_tokens()
        used_count = TokenCleanupService.cleanup_used_tokens()
        
        if expired_count or used_count:
            logger.info(f"Очистка токенов завершена: {expired_count} истекших, {used_count} использованных")
        
    except Exception as e:
        logger.error(f"Ошибка очистки токенов: {e}")

@shared_task
def send_welcome_email(user_id):
    """Отправка приветственного email после подтверждения"""
    try:
        user = User.objects.get(id=user_id)
        
        subject = '🎉 Добро пожаловать в RentToolSpeed! Ваш аккаунт активирован'
        message = f'''
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
                
                * {{
                    margin: 0;
                    padding: 0;
                    box-sizing: border-box;
                }}
                
                body {{
                    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    line-height: 1.6;
                    color: #1a1a1a;
                    background-color: #fafafa;
                    font-weight: 400;
                }}
                
                .container {{
                    max-width: 600px;
                    margin: 0 auto;
                    background-color: #ffffff;
                    border-radius: 16px;
                    overflow: hidden;
                    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
                }}
                
                .header {{
                    background: linear-gradient(135deg, #059669 0%, #10b981 100%);
                    color: white;
                    padding: 40px 30px;
                    text-align: center;
                }}
                
                .header h1 {{
                    font-size: 24px;
                    font-weight: 600;
                    margin-bottom: 16px;
                    letter-spacing: -0.025em;
                }}
                
                .content {{
                    padding: 40px 30px;
                }}
                
                .success {{
                    background: #ecfdf5;
                    padding: 24px;
                    border-radius: 12px;
                    border-left: 4px solid #10b981;
                    margin: 24px 0;
                }}
                
                .success strong {{
                    color: #047857;
                }}
                
                .features {{
                    background: #f0f9ff;
                    padding: 24px;
                    border-radius: 12px;
                    margin: 24px 0;
                    border: 1px solid #0ea5e9;
                }}
                
                .features h3 {{
                    color: #0369a1;
                    margin-bottom: 16px;
                    font-weight: 600;
                }}
                
                .features ul {{
                    margin: 0;
                    padding-left: 20px;
                }}
                
                .features li {{
                    margin-bottom: 12px;
                    color: #1e40af;
                }}
                
                .cta-button {{
                    display: inline-block;
                    background: linear-gradient(135deg, #ff6b35 0%, #f7931e 100%);
                    color: white;
                    padding: 16px 32px;
                    text-decoration: none;
                    border-radius: 12px;
                    font-weight: 600;
                    margin: 24px 0;
                    font-size: 16px;
                    transition: all 0.2s ease;
                    box-shadow: 0 4px 12px rgba(255, 107, 53, 0.3);
                }}
                
                .cta-button:hover {{
                    transform: translateY(-2px);
                    box-shadow: 0 6px 20px rgba(255, 107, 53, 0.4);
                }}
                
                .footer {{
                    text-align: center;
                    margin-top: 32px;
                    color: #6b7280;
                    font-size: 14px;
                    padding-top: 24px;
                    border-top: 1px solid #e5e7eb;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>🎉 Добро пожаловать в RentToolSpeed!</h1>
                    <p>Ваш аккаунт успешно активирован</p>
                </div>
                <div class="content">
                    <h2 style="color: #1a1a1a; margin-bottom: 16px; font-weight: 600;">Привет, {user.first_name}! 👋</h2>
                    
                    <div class="success">
                        <strong>✅ Поздравляем!</strong> Ваш аккаунт успешно подтвержден и активирован.
                    </div>
                    
                    <p style="margin-bottom: 20px; color: #374151;">Теперь вы можете пользоваться всеми возможностями нашего сервиса аренды инструментов:</p>
                    
                    <div class="features">
                        <h3>🛠️ Что вы можете делать:</h3>
                        <ul>
                            <li>🛒 Бронируйте инструменты онлайн</li>
                            <li>📱 Теперь стройка стала еще проще!</li>
                            <li>⭐ Ищите в каталоге нужный инструмент по выгодным скидкам!</li>
                            <li>💳 Безопасно оплачивайте аренду!</li>
                        </ul>
                    </div>
                    
                    <div style="text-align: center;">
                        <a href="https://renttoolspeed.ru" class="cta-button">Готовы к аренде?</a>
                    </div>
                </div>
                <div class="footer">
                    <p>С уважением, команда RentToolSpeed 🛠️</p>
                    <p>Желаем приятного использования нашего сервиса!</p>
                </div>
            </div>
        </body>
        </html>
        '''
        
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
            html_message=message,
        )
        
        logger.info(f"Приветственный email отправлен пользователю {user.id} ({user.email})")
        
    except User.DoesNotExist:
        logger.error(f"Пользователь {user_id} не найден для отправки приветственного email")
    except Exception as e:
        logger.error(f"Ошибка отправки приветственного email для пользователя {user_id}: {e}") 