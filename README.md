# Telegram-бот с интеграцией GigaChat API

Этот проект представляет собой Telegram-бота с интеграцией GigaChat API, который позволяет:

- Обрабатывать сообщения пользователей и отвечать с помощью GigaChat
- Вести учет обращений в Google Sheets
- Работать в двух режимах: чат и классификация сообщений
- Архивировать старые записи
- Вести базу данных клиентов

## Установка

1. Клонируйте репозиторий
2. Установите зависимости:

```bash
pip install -r requirements.txt
```

3. Создайте файл `.env` в корневой директории проекта и добавьте в него следующие переменные:

```env
# Telegram Bot Token
TELEGRAM_BOT_TOKEN=ваш_токен_бота_из_BotFather

# GigaChat API Key
GIGACHAT_API_KEY=ваш_api_ключ_gigachat

# Admin User ID (опционально)
ADMIN_USER_ID=ваш_telegram_id

# Учетные данные Google в формате JSON (в одну строку)
GOOGLE_CREDENTIALS={"type":"service_account","project_id":"ваш_project_id",...}

# ID таблицы Google Sheets
GOOGLE_SHEETS_ID=идентификатор_вашей_таблицы
```

## Настройка Google Sheets

1. Создайте проект в Google Cloud Console
2. Включите Google Sheets API
3. Создайте сервисный аккаунт и скачайте JSON-файл с ключами
4. Добавьте email сервисного аккаунта как участника таблицы (с правами редактора)
5. Скопируйте содержимое JSON-файла в переменную `GOOGLE_CREDENTIALS` в файле `.env`, экранировав символы новой строки (`\n`) и кавычки

## Запуск

```bash
python telegram_bot.py
```

## Особенности реализации

- Все учетные данные Google теперь хранятся в переменной окружения `GOOGLE_CREDENTIALS`
- ID таблицы также берется из переменной окружения `GOOGLE_SHEETS_ID`
- Поддержка администраторских функций через переменную `ADMIN_USER_ID`
- Автоматическое логирование всех взаимодействий в Google Sheets