from django.test import TestCase
from django.core.exceptions import ValidationError
from .models import User, Cart, CartItem
from tool.models import Tool
from django.utils import timezone
from django.urls import reverse
import logging
import os
from django.conf import settings

class CartModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='testuser',
            email='cartuser@example.com',
            password='testpass',
            first_name='Карт',
            last_name='Картов',
        )
        self.cart = Cart.objects.create(user=self.user)

    def test_str(self):
        self.assertIn(self.user.username, str(self.cart))

    def test_cart_session(self):
        cart = Cart.objects.create(session_key='abc123')
        self.assertIn('abc123', str(cart))