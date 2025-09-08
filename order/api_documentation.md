# Checkout API Documentation

## Обзор процесса checkout

Checkout процесс состоит из 7 основных этапов:
1. **Создание черновика** (c=1) - POST /checkout/
2. **Обновление профиля** - PATCH /users/update_data/ или PUT users/me_legal
3. **Установка типа данных заказчика** (c=2) - PATCH /checkout/{id}/update_customer_data/
4. **Получение договора** - GET /checkout/{id}/get_contract/
5. **Завершение checkout** (c=3) - PATCH /checkout/{id}/finalize/
6. **Загрузка чека** - POST /checkout/{id}/upload_receipt/
7. **Создание финального заказа** (order=3) - POST /checkout/{id}/create_order/

## API Endpoints

### 1. Создание черновика заказа
```
POST /checkout/
Content-Type: application/json
Authorization: Bearer <token>

Request:
{
  "start_date": "2024-01-15",
  "tool_ids": [
    {
      "tool_id": "TOOL001",
      "end_date": 7,
      "quantity": 2
    }
  ]
}

Response: 201 Created
{
  "id": 123,
  "status": "draft",
  "checkout_step": "draft",
  "start_date": "2024-01-15T00:00:00Z",
  "total_price": 1500.00,
  "items": [...]
}
```

### 2. Получение текущего состояния заказа
```
GET /checkout/{id}/
Authorization: Bearer <token>

Response: 200 OK
{
  "id": 123,
  "checkout_step": "draft",
  "status": "draft",
  "start_date": "2024-01-15T00:00:00Z",
  "total_price": 1500.00,
  "items": [...]
}
```

### 3. Обновление данных заказчика
```
PATCH /checkout/{id}/update_customer_data/
Content-Type: application/json
Authorization: Bearer <token>

Request:
{
  "customer_data_type": "individual" // или "legal"
}

Response: 200 OK
{
  "id": 123,
  "checkout_step": "customer_data",
  "customer_data_type": "individual",
  "contract": {...}
}
```

### 4. Получение договора
```
GET /checkout/{id}/get_contract/
Authorization: Bearer <token>

Response: 200 OK
{
  "contract_id": 456,
  "contract_number": "CON-2024-001",
  "contract_file_url": "https://...",
  "status": "pending",
  "created_at": "2024-01-15T10:00:00Z"
}
```

### 5. Завершение checkout
```
PATCH /checkout/{id}/finalize/
Content-Type: application/json
Authorization: Bearer <token>

Request:
{
  "agreement_accepted": true,
  "contract_accepted": true
}

Response: 200 OK
{
  "message": "Checkout завершен, платеж создан, реквизиты отправлены",
  "payment_id": "PAY789",
  "amount": 1500.00,
  "checkout_step": "finished"
}
```

### 6. Загрузка чека об оплате
```
POST /checkout/{id}/upload_receipt/
Content-Type: multipart/form-data
Authorization: Bearer <token>

Request:
Form data: receipt=<file>

Response: 200 OK
{
  "message": "Чек успешно загружен и отправлен на проверку",
  "payment_id": "PAY789",
  "status": "pending_verification"
}
```

### 7. Создание финального заказа
```
POST /checkout/{id}/create_order/
Authorization: Bearer <token>

Response: 201 Created
{
  "id": 123,
  "status": "confirmed",
  "order_number": "ORD-2024-001",
  "payment": {...}
}
```

### 8. Отмена черновика
```
DELETE /checkout/{id}/cancel/
Authorization: Bearer <token>

Response: 204 No Content
```

### 9. Получение текущего черновика
```
GET /checkout/current_draft/
Authorization: Bearer <token>

Response: 200 OK
{
  "id": 123,
  "status": "draft",
  "checkout_step": "draft",
  ...
}
```

## Модели данных

### Order
- `id` - ID заказа
- `status` - Статус (draft, pending, confirmed, completed, cancelled)
- `checkout_step` - Этап checkout (draft, customer_data, ready, finished)
- `customer_data_type` - Тип данных заказчика (individual, legal)
- `agreement_accepted` - Принятие оферты
- `contract_accepted` - Принятие договора
- `start_date` - Дата начала аренды
- `total_price` - Общая стоимость

### OrderItem
- `tool` - Ссылка на инструмент
- `quantity` - Количество
- `rental_days` - Количество дней аренды
- `start_date` - Дата начала

### Contract
- `contract_number` - Номер договора
- `contract_file` - Файл договора
- `status` - Статус (pending, signed)
- `signed_at` - Дата подписания

### Payment
- `payment_id` - ID платежа
- `amount` - Сумма
- `status` - Статус (pending, pending_verification, confirmed)
- `receipt_upload` - Загруженный чек

## Статусы и переходы

### Checkout Steps
1. `draft` → `customer_data` (после update_customer_data)
2. `customer_data` → `finished` (после finalize)
3. `finished` → `ready` (после проверки чека менеджером)
4. `ready` → завершение (после create_order)

### Order Status
1. `DRAFT` → `PENDING` (после update_customer_data)
2. `PENDING` → `CONFIRMED` (после create_order)

## Обработка ошибок

Все endpoints возвращают стандартные HTTP статусы:
- `400` - Ошибка валидации
- `401` - Не авторизован
- `404` - Не найден
- `500` - Внутренняя ошибка сервера

## Логирование

Все операции логируются с использованием Django logger:
- Создание/обновление заказов
- Изменения статусов
- Ошибки валидации
- Ошибки бизнес-логики
