## Возможности

В проекте реализованы:

- чат с историей и независимыми сессиями
- потоковые ответы через SSE
- структурированные ответы и проверка через Pydantic
- версионируемые промпты и evaluation-наборы
- Tool Calling с подтверждением изменяющих операций
- анализ документов, таблиц и изображений
- HTTP API на FastAPI
- автоматические тесты через `pytest`
- ограничение одновременных LLM-запросов
- подсчёт токенов и приблизительной стоимости
- структурированные логи
- метрики Prometheus и дашборд Grafana
- запуск через Docker Compose

## Структура проекта

```text
ai-support-desk/
├── app/
│   ├── api/              HTTP API на FastAPI
│   ├── files/            проверка и обработка файлов
│   ├── llm/              интеграция с языковой моделью
│   ├── models/           прикладные Pydantic-модели
│   ├── observability/    логи и наблюдение за LLM-вызовами
│   ├── prompts/          версии промптов
│   ├── services/         основные сценарии приложения
│   └── tools/            инструменты и их выполнение
├── evals/                проверки поведения модели
├── tests/                автоматические тесты
├── monitoring/           конфигурация Prometheus
├── sample_files/         учебные файлы
├── main.py               консольный чат
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Настройка

Создайте файл `.env` из подготовленного примера:

```bash
cp .env.example .env
```

Откройте `.env` и укажите API-ключ:

```text
LLM_API_KEY=ваш_ключ
```

Остальные параметры уже содержат учебные значения и при необходимости могут быть изменены.

Файл `.env` содержит секретные данные и не должен попадать в репозиторий.

## Локальный запуск

Создайте и активируйте виртуальное окружение:

```bash
python -m venv .venv
source .venv/bin/activate
```

Установите зависимости:

```bash
pip install -r requirements.txt
```

Запустите FastAPI:

```bash
fastapi dev app/api/main.py
```

После запуска откройте Swagger UI:

```text
http://127.0.0.1:8000/docs
```

Консольный чат запускается отдельно:

```bash
python main.py
```

## Основные эндпоинты

| Метод и адрес | Назначение |
|---|---|
| `GET /health` | проверка состояния приложения |
| `POST /support-requests/analyze` | структурированный анализ обращения |
| `POST /chat/sessions` | создание чат-сессии для клиента (customer_id, необязательный order_id) |
| `GET /chat/sessions/{session_id}` | получение истории сессии |
| `POST /chat/sessions/{session_id}/messages` | отправка сообщения |
| `POST /chat/sessions/{session_id}/messages/stream` | потоковый ответ |
| `POST /chat/sessions/{session_id}/confirm` | подтверждение действия |
| `POST /chat/sessions/{session_id}/cancel` | отмена действия |
| `POST /files/analyze` | загрузка и анализ файла |

Точные модели запросов и ответов доступны в Swagger UI.

## Проверки

Запуск автоматических тестов:

```bash
pytest -q
```

Тесты используют подготовленные ответы и не расходуют баланс ProxyAPI.

Запуск evaluation-набора:

```bash
python -m evals.run_chat_evals
```

Evals обращаются к настоящей модели, требуют API-ключ и расходуют баланс провайдера.

## Запуск через Docker Compose

Перед первым запуском создайте постоянные тома:

```bash
docker volume create monitoring_prometheus_data
docker volume create monitoring_grafana_data
```

Запустите все компоненты:

```bash
docker compose up --build -d
```

После запуска будут доступны:

- Swagger UI — http://127.0.0.1:8000/docs
- Prometheus — http://127.0.0.1:9090
- Grafana — http://127.0.0.1:3000

Посмотреть журналы AI-бэкенда:

```bash
docker compose logs -f api
```

Остановить контейнеры:

```bash
docker compose down
```

## Миграции MySQL

SQL-миграции находятся в `app/migrations/`. Для применения новых
миграций к базе из конфигурации приложения выполните:

```bash
docker compose exec api python -m app.migrations
```

История применённых миграций хранится в таблице `schema_migrations`.
Начальные миграции создают таблицы, если они ещё отсутствуют.
