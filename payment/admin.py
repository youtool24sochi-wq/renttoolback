from django.contrib import admin
from .models import Payment, Deposit
from django.contrib import admin
from django.utils.html import format_html
from django.urls import path
from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.template.loader import render_to_string
from docx import Document
from docx.shared import Inches
from io import BytesIO


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ['payment_id', 'order', 'user', 'amount', 'payment_method', 'status', 'created_at']
    list_filter = ['status', 'payment_method', 'created_at']
    search_fields = [
        'payment_id', 
        'user__username', 
        'user__first_name', 
        'user__last_name',
        'order__id',
        'order__user_profile__first_name',
        'order__user_profile__last_name', 
        'order__user_profile__phone',
        'order__user_profile__inn'
    ]
    readonly_fields = ['payment_id', 'created_at', 'completed_at']
    
    fieldsets = (
        ('Основная информация', {
            'fields': ('order', 'user', 'amount', 'payment_method', 'status')
        }),
        ('Дополнительно', {
            'fields': ('transaction_id', 'description')
        }),
        ('Система', {
            'fields': ('payment_id', 'created_at', 'completed_at'),
            'classes': ('collapse',)
        }),
    )
    
    def get_queryset(self, request):
        """Оптимизация запросов для поиска по связанным полям"""
        return super().get_queryset(request).select_related(
            'user', 
            'order', 
            'order__user_profile'
        )


@admin.register(Deposit)
class DepositAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'amount', 'operation_type', 'balance_after', 'created_at']
    list_filter = ['operation_type', 'created_at']
    search_fields = ['user__username', 'description']
    readonly_fields = ['created_at']
    
    fieldsets = (
        ('Основная информация', {
            'fields': ('user', 'amount', 'operation_type', 'balance_after', 'description')
        }),
        ('Связи', {
            'fields': ('related_order', 'related_payment', 'created_by'),
            'classes': ('collapse',)
        }),
        ('Система', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )
