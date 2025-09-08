import os
from django.conf import settings
from rest_framework import serializers


class VideoSerializer(serializers.Serializer):
    video_url = serializers.SerializerMethodField()
    
    def get_video_url(self, obj):
        """ищет видео в media папке"""
        media_path = settings.MEDIA_ROOT
        video_extensions = ['.mp4', '.avi', '.mov', '.mkv']

        for root, dirs, files in os.walk(media_path):
            for file in files:
                if 'background_main' in file.lower():
                    for ext in video_extensions:
                        if file.lower().endswith(ext):
                            relative_path = os.path.relpath(os.path.join(root, file), media_path)
                            return f"{settings.MEDIA_URL}{relative_path}"
        
        return None
