# Payment Service

Сервис для обработки платежей с идемпотентностью.

## Запуск
```bash
docker compose up --build
```

## Остановка
```bash
docker compose down
```

## Очистка данных

```bash
docker compose down -v
```

Сервис будет доступен: http://localhost:8080
Swagger документация: http://localhost:8080/docs


```bash 
# Создать операцию
curl -X POST http://localhost:8080/operations \
  -H "Content-Type: application/json" \
  -d '{"operationId":"test-1","amount":"1000.00","currency":"RUB","description":"Тест"}'

# Отправить
curl -X POST http://localhost:8080/operations/test-1/submit

# Проверить статус
curl http://localhost:8080/operations/test-1

# История событий
curl http://localhost:8080/operations/test-1/events

# Health check
curl http://localhost:8080/health

```