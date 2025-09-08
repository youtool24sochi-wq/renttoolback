#!/bin/bash

# Create necessary directories
mkdir -p logs media/contracts media/documents media/avatars media/tool_images

# Create log files with proper permissions
touch logs/django.log logs/auth.log logs/celery.log
chmod 666 logs/django.log logs/auth.log logs/celery.log

# Create database file with proper permissions
touch db.sqlite3
chmod 666 db.sqlite3

# Set proper ownership for Docker volumes
sudo chown -R 1000:1000 logs media db.sqlite3

echo "Permissions set up successfully!" 