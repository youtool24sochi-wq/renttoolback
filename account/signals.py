from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.contrib.auth.models import User
from .models import UserProfile

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        try:
            UserProfile.objects.get(user=instance)
        except UserProfile.DoesNotExist:
            UserProfile.objects.create(
                user=instance,
                first_name=instance.first_name or '',
                last_name=instance.last_name or '',
                middle_name='',
                email_verified=False
            )
            print(f"✅ UserProfile создан для пользователя {instance.username} (ID: {instance.id})")
        except Exception as e:
            print(f"ошибка создания UserProfile для {instance.username}: {e}")

@receiver(post_delete, sender=User)
def delete_user_profile(sender, instance, **kwargs):
    try:
        if hasattr(instance, 'profile') and instance.profile and instance.profile.pk:
            instance.profile.delete()
    except UserProfile.DoesNotExist:
        pass
