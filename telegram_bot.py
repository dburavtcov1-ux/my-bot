"""
Telegram-бот с интеграцией GigaChat API
- Использует aiogram 3.x
- Два режима работы: Простой чат и Классификация сообщений
- Подключается к GigaChat для генерации ответов
- Читает токены из файла .env
"""

import os
import logging
import asyncio
from dotenv import load_dotenv
import gspread
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    BotCommand, BotCommandScopeDefault,
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from gigachat import GigaChat

# Импорт модуля для работы с Google Sheets
from sheets_db import SheetsDB

# Константы
CERT_PATH = "russian_trusted_root_ca_pem.crt"
MODEL = "GigaChat-2"

# Режимы работы
MODE_CHAT = "chat"
MODE_CLASSIFY = "classify"

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Главное меню с кнопками
main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="/help"), KeyboardButton(text="/mode")],
        [KeyboardButton(text="/about"), KeyboardButton(text="/reset")],
    ],
    resize_keyboard=True,
    input_field_placeholder="Выберите команду или отправьте сообщение..."
)

# Меню выбора режима
mode_menu = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="💬 Простой чат", callback_data="set_mode_chat")],
        [InlineKeyboardButton(text="📊 Классификация", callback_data="set_mode_classify")],
    ]
)


async def setup_commands(bot: Bot):
    """Настройка команд бота для отображения в меню"""
    commands = [
        BotCommand(command="start", description="🚀 Запустить бота"),
        BotCommand(command="help", description="❓ Справка по командам"),
        BotCommand(command="mode", description="⚙️ Выбрать режим работы"),
        BotCommand(command="about", description="ℹ️ О боте"),
        BotCommand(command="reset", description="🔄 Сбросить контекст"),
        BotCommand(command="archive", description="📦 Архивировать старые записи"),
        BotCommand(command="clients", description="📋 Просмотр базы клиентов (админ)"),
        BotCommand(command="admin", description="🔐 Админ-панель (админ)")
    ]
    await bot.set_my_commands(commands, scope=BotCommandScopeDefault())
    logger.info("Команды бота настроены")


# Системные промпты для разных режим
SYSTEM_PROMPTS = {
    MODE_CHAT: (
        "Ты — дружелюбный собеседник. Отвечай на вопросы, поддерживай беседу, "
        "будь полезным и информативным. Отвечай на русском языке."
    ),
    MODE_CLASSIFY: (
        "Ты — классификатор тональности сообщений. Для каждого входящего сообщения "
        "определи его тональность и выдай результат в строгом формате:\n\n"
        "📝 Текст: <цитата>\n"
        "🏷 Категория: <ПОЗИТИВ / НЕГАТИВ / НЕЙТРАЛЬ>\n"
        "📊 Уверенность: <0-100%>\n"
        "💡 Пояснение: <краткое объяснение>\n\n"
        "Отвечай только в этом формате, без лишних комментариев."
    ),
}


async def log_to_sheets(user_id, username, user_message, ai_response, status, category=None, summary=None):
    """Функция для записи данных в Google Sheets"""
    try:
        sheets_db = SheetsDB()
        # Генерируем ID записи как комбинацию user_id и времени
        import uuid
        entry_id = str(uuid.uuid4())
        
        # Получаем ID таблицы из переменной окружения
        spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
        
        sheets_db.add_log_entry(
            spreadsheet_id=spreadsheet_id,
            entry_id=entry_id,
            username=username,
            telegram_id=user_id,
            user_message=user_message,
            ai_response=ai_response,
            status=status,
            category=category,
            summary=summary
        )
        logger.info(f"Данные успешно записаны в Google Sheets для пользователя {user_id}")
    except Exception as e:
        logger.error(f"Ошибка при записи в Google Sheets: {e}")


async def register_new_client(user_id, username, full_name, phone_number=None):
    """Функция для регистрации нового клиента в базе клиентов"""
    try:
        sheets_db = SheetsDB()
        
        # Получаем ID таблицы из переменной окружения
        spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
        
        # Пытаемся зарегистрировать нового клиента
        is_new_client = sheets_db.add_client(
            spreadsheet_id=spreadsheet_id,
            telegram_id=user_id,
            phone_number=phone_number or "не указан",
            username=username,
            full_name=full_name
        )
        
        if is_new_client:
            logger.info(f"Новый клиент зарегистрирован: {user_id}, {username}")
        else:
            logger.info(f"Клиент с ID {user_id} уже зарегистрирован в базе")
            
        return is_new_client
    except Exception as e:
        logger.error(f"Ошибка при регистрации клиента: {e}")
        return False


def parse_classification_result(ai_response):
    """Парсинг результата классификации для извлечения категории и резюме"""
    category = None
    summary = None
    
    # Поиск категории
    for line in ai_response.split('\n'):
        if '🏷 Категория:' in line:
            category = line.replace('🏷 Категория:', '').strip()
        elif '💡 Пояснение:' in line:
            summary = line.replace('💡 Пояснение:', '').strip()
    
    return category, summary


async def main():
    """Запуск бота"""
    load_dotenv(override=True)

    api_key = os.getenv("GIGACHAT_API_KEY")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")

    if not bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN не найден в .env файле!")
    if not api_key:
        raise ValueError("GIGACHAT_API_KEY не найден в .env файле!")

    bot = Bot(token=bot_token)
    dp = Dispatcher()
    await setup_commands(bot)

    # Хранение состояния пользователей
    # {user_id: {"mode": "chat"/"classify", "context": [...]}}
    user_state = {}

    def get_user_state(user_id):
        if user_id not in user_state:
            user_state[user_id] = {
                "mode": MODE_CHAT,
                "context": []
            }
        return user_state[user_id]

    def set_user_mode(user_id, mode):
        state = get_user_state(user_id)
        state["mode"] = mode
        state["context"] = []
        return state

    with GigaChat(
        credentials=api_key,
        model=MODEL,
        ca_bundle_file=CERT_PATH
    ) as giga:

        @dp.message(CommandStart())
        async def cmd_start(message: types.Message):
            user_id = message.from_user.id
            username = message.from_user.username or message.from_user.first_name or "Unknown"
            full_name = f"{message.from_user.first_name} {message.from_user.last_name or ''}".strip()
            
            state = get_user_state(user_id)

            mode_name = "💬 Простой чат" if state["mode"] == MODE_CHAT else "📊 Классификация"

            welcome_text = (
                f"👋 Привет, {message.from_user.first_name}!\n\n"
                "Я бот с искусственным интеллектом на базе GigaChat-2.\n\n"
                f"📌 Текущий режим: {mode_name}\n\n"
                "Могу работать в двух режимах:\n"
                "• 💬 Простой чат — свободное общение на любые темы\n"
                "• 📊 Классификация — определение тональности твоих сообщений\n\n"
                "Используй /mode для смены режима.\n"
                "Используй кнопки меню или просто отправь сообщение."
            )
            await message.answer(welcome_text, reply_markup=main_menu)
            
            # Регистрируем нового клиента в базе
            await register_new_client(
                user_id=user_id,
                username=username,
                full_name=full_name
            )
            
            # Логирование в Google Sheets
            await log_to_sheets(
                user_id=user_id,
                username=username,
                user_message="/start",
                ai_response=welcome_text,
                status="completed",
                category="command",
                summary="Пользователь запустил бота"
            )

        @dp.message(Command(commands=["help"]))
        async def cmd_help(message: types.Message):
            help_text = (
                "📖 <b>Справка по командам бота</b>\n\n"
                "🚀 /start — Запустить бота заново\n"
                "❓ /help — Показать эту справку\n"
                "⚙️ /mode — Выбрать режим работы\n"
                "ℹ️ /about — Информация о боте\n"
                "🔄 /reset — Сбросить контекст диалога\n"
                "📦 /archive — Архивировать старые записи (только для администратора)\n"
                "📋 /clients — Просмотр базы клиентов (только для администратора)\n"
                "🔐 /admin — Открыть админ-панель (только для администратора)\n\n"
                "<b>Режимы работы:</b>\n"
                "💬 <b>Простой чат</b> — свободное общение на любые темы\n"
                "📊 <b>Классификация</b> — анализ тональности сообщений "
                "(позитив/негатив/нейтраль)\n\n"
                "💡 Просто отправь мне любое сообщение!"
            )
            await message.answer(help_text, reply_markup=main_menu)
            
            # Логирование в Google Sheets
            await log_to_sheets(
                user_id=message.from_user.id,
                username=message.from_user.username or message.from_user.first_name or "Unknown",
                user_message="/help",
                ai_response=help_text,
                status="completed",
                category="command",
                summary="Пользователь запросил справку"
            )

        @dp.message(Command(commands=["mode"]))
        async def cmd_mode(message: types.Message):
            user_id = message.from_user.id
            state = get_user_state(user_id)
            current = "💬 Простой чат" if state["mode"] == MODE_CHAT else "📊 Классификация"

            mode_text = (
                f"⚙️ <b>Выбор режима работы</b>\n\n"
                f"📌 Текущий: {current}\n\n"
                "Выберите режим кнопками ниже:"
            )
            await message.answer(mode_text, reply_markup=mode_menu)
            
            # Логирование в Google Sheets
            await log_to_sheets(
                user_id=message.from_user.id,
                username=message.from_user.username or message.from_user.first_name or "Unknown",
                user_message="/mode",
                ai_response=mode_text,
                status="completed",
                category="command",
                summary="Пользователь запросил выбор режима"
            )

        @dp.callback_query(lambda c: c.data.startswith("set_mode_"))
        async def handle_mode_selection(callback: types.CallbackQuery):
            user_id = callback.from_user.id
            action = callback.data.replace("set_mode_", "")

            if action == MODE_CHAT:
                state = set_user_mode(user_id, MODE_CHAT)
                text = (
                    "✅ <b>Режим: Простой чат</b>\n\n"
                    "Теперь я буду отвечать тебе в свободном стиле.\n"
                    "Задавай любые вопросы!"
                )
            elif action == MODE_CLASSIFY:
                state = set_user_mode(user_id, MODE_CLASSIFY)
                text = (
                    "✅ <b>Режим: Классификация сообщений</b>\n\n"
                    "Отправь мне любое сообщение, и я определю его тональность:\n"
                    "• ПОЗИТИВ 😊\n"
                    "• НЕГАТИВ 😠\n"
                    "• НЕЙТРАЛЬ 😐\n\n"
                    "Попробуй прямо сейчас!"
                )
            else:
                text = "⚠️ Неизвестный режим"

            await callback.message.edit_text(text, reply_markup=main_menu)
            await callback.answer("Режим изменён!")
            
            # Логирование в Google Sheets
            await log_to_sheets(
                user_id=user_id,
                username=callback.from_user.username or callback.from_user.first_name or "Unknown",
                user_message=f"set_mode_{action}",
                ai_response=text,
                status="completed",
                category="command",
                summary=f"Пользователь выбрал режим {action}"
            )

        @dp.message(Command(commands=["about"]))
        async def cmd_about(message: types.Message):
            about_text = (
                "ℹ️ <b>О боте</b>\n\n"
                "🧠 Этот бот использует GigaChat-2 — "
                "российскую языковую модель от Сбера.\n\n"
                "📋 <b>Возможности:</b>\n"
                "• 💬 Режим простого чата — общение на любые темы\n"
                "• 📊 Режим классификации — анализ тональности сообщений\n"
                "• 📁 Архивирование старых записей в Google Sheets\n"
                "• 📈 Ведение базы клиентов с уникальными Telegram ID\n\n"
                "🔒 Все запросы передаются через защищённое соединение.\n\n"
                "📅 Дата сборки: 11.04.2026\n"
                "🔧 Версия: 2.0"
            )
            await message.answer(about_text, reply_markup=main_menu)
            
            # Логирование в Google Sheets
            await log_to_sheets(
                user_id=message.from_user.id,
                username=message.from_user.username or message.from_user.first_name or "Unknown",
                user_message="/about",
                ai_response=about_text,
                status="completed",
                category="command",
                summary="Пользователь запросил информацию о боте"
            )

        @dp.message(Command(commands=["reset"]))
        async def cmd_reset(message: types.Message):
            user_id = message.from_user.id
            user_text = "/reset"
            state = get_user_state(user_id)
            current_mode = state["mode"]
            user_state[user_id]["context"] = []

            mode_name = "💬 Простой чат" if current_mode == MODE_CHAT else "📊 Классификация"

            reset_text = (
                f"🔄 <b>Контекст сброшен!</b>\n\n"
                f"Режим: {mode_name}\n"
                "Можешь начать диалог заново!"
            )
            await message.answer(reset_text, reply_markup=main_menu)
            
            # Логирование в Google Sheets
            await log_to_sheets(
                user_id=user_id,
                username=message.from_user.username or message.from_user.first_name or "Unknown",
                user_message=user_text,
                ai_response=reset_text,
                status="completed",
                category="command",
                summary="Пользователь сбросил контекст"
            )

        @dp.message(Command(commands=["archive"]))
        async def cmd_archive(message: types.Message):
            """Команда для архивирования старых записей"""
            # Получаем ID администратора из переменной окружения
            admin_user_id = os.getenv("ADMIN_USER_ID")
            if admin_user_id and str(message.from_user.id) != admin_user_id:
                await message.answer("❌ У вас нет прав для выполнения этой команды.")
                return
            
            try:
                # Создаем экземпляр SheetsDB
                sheets_db = SheetsDB()
                
                # Получаем ID таблицы из переменной окружения
                spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                
                # Архивируем записи старше 30 дней
                archived_count = sheets_db.archive_old_entries(
                    spreadsheet_id=spreadsheet_id,
                    days_threshold=30,
                    archive_sheet_name="archive"
                )
                
                archive_text = f"✅ Архивирование завершено! Перемещено {archived_count} записей в архив."
                await message.answer(archive_text)
                
                logger.info(f"Архивирование завершено: перемещено {archived_count} записей")
                
            except Exception as e:
                logger.error(f"Ошибка при архивировании: {e}")
                await message.answer(f"⚠️ Произошла ошибка при архивировании: {e}")

        @dp.message(Command(commands=["clients"]))
        async def cmd_clients(message: types.Message):
            """Команда для просмотра базы клиентов (только для администратора)"""
            # Получаем ID администратора из переменной окружения
            admin_user_id = os.getenv("ADMIN_USER_ID")
            if admin_user_id and str(message.from_user.id) != admin_user_id:
                await message.answer("❌ У вас нет прав для выполнения этой команды.")
                return
            
            try:
                from google.auth.transport.requests import Request
                sheets_db = SheetsDB()
                
                # Получаем ID таблицы из переменной окружения
                spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                
                # Получаем таблицу
                spreadsheet = sheets_db.client.open_by_key(spreadsheet_id)
                clients_sheet = spreadsheet.worksheet('clients')
                
                # Получаем все записи из листа 'clients'
                all_clients = clients_sheet.get_all_values()
                
                if len(all_clients) <= 1:  # Только заголовки
                    await message.answer("📦 База клиентов пуста.")
                    return
                
                # Формируем сообщение с информацией о клиентах
                clients_text = "📋 <b>База клиентов:</b>\n\n"
                clients_text += "<pre>\n"
                for i, client in enumerate(all_clients):
                    if i == 0:  # Заголовки
                        clients_text += f"{'ID':<12} {'Имя':<20} {'Телефон':<15}\n"
                        clients_text += "-" * 50 + "\n"
                    else:
                        telegram_id = client[0] if len(client) > 0 else ""
                        full_name = client[2] if len(client) > 2 else ""
                        phone_number = client[3] if len(client) > 3 else ""
                        
                        clients_text += f"{str(telegram_id):<12} {full_name:<20} {phone_number:<15}\n"
                
                clients_text += "</pre>"
                
                # Отправляем информацию частями, если она слишком длинная
                max_length = 4000
                if len(clients_text) <= max_length:
                    await message.answer(clients_text)
                else:
                    # Разбиваем на части
                    parts = [clients_text[i:i+max_length] for i in range(0, len(clients_text), max_length)]
                    for part in parts:
                        await message.answer(part)
                
            except gspread.exceptions.WorksheetNotFound:
                await message.answer("📦 База клиентов пока не создана.")
            except Exception as e:
                logger.error(f"Ошибка при получении базы клиентов: {e}")
                await message.answer(f"⚠️ Произошла ошибка при получении базы клиентов: {e}")

        @dp.message(Command(commands=["admin"]))
        async def cmd_admin_panel(message: types.Message):
            """Команда для открытия админ-панели (только для администратора)"""
            admin_user_id = os.getenv("ADMIN_USER_ID")
            if admin_user_id and str(message.from_user.id) != admin_user_id:
                await message.answer("❌ У вас нет прав для доступа к админ-панели.")
                return

            # Создаем админ-панель с кнопками
            admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="1. Добавить комментарий к обращению", callback_data="admin_add_comment")],
                [InlineKeyboardButton(text="2. Проверить количество активных обращений", callback_data="admin_active_count")],
                [InlineKeyboardButton(text="3. Последние обращения", callback_data="admin_last_requests")],
                [InlineKeyboardButton(text="4. Активные обращения", callback_data="admin_active_requests")],
                [InlineKeyboardButton(text="5. Добавить комментарий", callback_data="admin_add_comment")],
                [InlineKeyboardButton(text="6. Изменить обращение", callback_data="admin_update_request")]
            ])

            admin_text = "🔐 <b>Админ-панель</b>\n\nВыберите действие из списка ниже:"
            await message.answer(admin_text, reply_markup=admin_keyboard)

        @dp.callback_query(lambda c: c.data.startswith("admin_"))
        async def handle_admin_actions(callback: types.CallbackQuery):
            """Обработка действий админ-панели"""
            admin_user_id = os.getenv("ADMIN_USER_ID")
            if admin_user_id and str(callback.from_user.id) != admin_user_id:
                await callback.answer("❌ У вас нет прав для выполнения этого действия.", show_alert=True)
                return

            action = callback.data.replace("admin_", "")

            if action == "add_comment":
                await callback.message.answer("Введите ID обращения и комментарий в формате: ID_обращения|ваш_комментарий")
            elif action == "active_count":
                try:
                    sheets_db = SheetsDB()
                    
                    # Получаем ID таблицы из переменной окружения
                    spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                    
                    count = sheets_db.get_active_requests_count(spreadsheet_id)
                    await callback.message.answer(f"📊 Количество активных обращений: {count}")
                except Exception as e:
                    logger.error(f"Ошибка при получении количества активных обращений: {e}")
                    await callback.message.answer(f"⚠️ Ошибка при получении данных: {e}")
            elif action == "last_requests":
                try:
                    sheets_db = SheetsDB()
                    
                    # Получаем ID таблицы из переменной окружения
                    spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                    
                    last_requests = sheets_db.get_last_requests(spreadsheet_id, 10)
                    
                    if not last_requests:
                        await callback.message.answer("📋 Нет доступных обращений.")
                        return
                    
                    response = "📋 Последние обращения:\n\n"
                    for req in last_requests:
                        if len(req) > 5:
                            response += f"ID: {req[0] if len(req) > 0 else 'N/A'}\n"
                            response += f"Пользователь: {req[2] if len(req) > 2 else 'N/A'}\n"
                            response += f"Сообщение: {req[4] if len(req) > 4 else 'N/A'}\n"
                            response += f"Статус: {req[6] if len(req) > 6 else 'N/A'}\n"
                            response += "-" * 20 + "\n"
                    
                    await callback.message.answer(response)
                except Exception as e:
                    logger.error(f"Ошибка при получении последних обращений: {e}")
                    await callback.message.answer(f"⚠️ Ошибка при получении данных: {e}")
            elif action == "active_requests":
                try:
                    sheets_db = SheetsDB()
                    
                    # Получаем ID таблицы из переменной окружения
                    spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                    
                    active_requests = sheets_db.get_active_requests(spreadsheet_id, 10)
                    
                    if not active_requests:
                        await callback.message.answer("📋 Нет активных обращений.")
                        return
                    
                    response = "📋 Активные обращения:\n\n"
                    for req in active_requests:
                        if len(req) > 5:
                            response += f"ID: {req[0] if len(req) > 0 else 'N/A'}\n"
                            response += f"Пользователь: {req[2] if len(req) > 2 else 'N/A'}\n"
                            response += f"Сообщение: {req[4] if len(req) > 4 else 'N/A'}\n"
                            response += f"Статус: {req[6] if len(req) > 6 else 'N/A'}\n"
                            response += "-" * 20 + "\n"
                    
                    await callback.message.answer(response)
                except Exception as e:
                    logger.error(f"Ошибка при получении активных обращений: {e}")
                    await callback.message.answer(f"⚠️ Ошибка при получении данных: {e}")
            elif action == "update_request":
                try:
                    sheets_db = SheetsDB()
                    
                    # Получаем ID таблицы из переменной окружения
                    spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                    
                    success = sheets_db.update_request_status(
                        spreadsheet_id=spreadsheet_id,
                        entry_id=parts[0].strip(),
                        new_status=parts[1].strip()
                    )
                    if success:
                        await message.answer(f"✅ Статус обращения {parts[0].strip()} обновлен на '{parts[1].strip()}'")
                    else:
                        await message.answer(f"❌ Не удалось обновить статус обращения {parts[0].strip()}")
                except Exception as e:
                    logger.error(f"Ошибка при обновлении статуса: {e}")
                    await message.answer(f"⚠️ Ошибка при обновлении статуса: {e}")
                return  # Добавлен return чтобы избежать дальнейшей обработки
            # Если мы дошли сюда, то это не команда админ-панели
            pass
            # Если мы дошли сюда, то это обычное сообщение (администратора или не-администратора)
            # Обрабатываем его как обычно
            pass

        @dp.message()
        async def handle_message(message: types.Message):
            # Проверяем, является ли сообщение командой добавления комментария или обновления статуса
            admin_user_id = os.getenv("ADMIN_USER_ID")
            if admin_user_id and str(message.from_user.id) != admin_user_id:
                # Если это обычное сообщение от не-администратора, обрабатываем как обычно
                pass
            elif "|" in message.text:
                # Проверяем формат сообщения для добавления комментария или обновления статуса
                parts = message.text.split("|", 1)
                if len(parts) == 2:
                    entry_id, content = parts[0].strip(), parts[1].strip()
                    
                    if message.text.startswith(entry_id + "|"):  # Это может быть одна из наших команд
                        # Проверим, может ли ID быть числом или UUID
                        if len(entry_id) > 5:  # Допустим, что это может быть ID обращения
                            # Проверим, является ли сообщение командой добавления комментария
                            known_statuses = ["active", "pending", "processing", "new", "completed", "closed", "resolved"]
                            
                            if content.lower() in known_statuses:
                                # Это команда обновления статуса
                                try:
                                    sheets_db = SheetsDB()
                                    
                                    # Получаем ID таблицы из переменной окружения
                                    spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                                    
                                    success = sheets_db.update_request_status(
                                        spreadsheet_id=spreadsheet_id,
                                        entry_id=entry_id,
                                        new_status=content
                                    )
                                    if success:
                                        await message.answer(f"✅ Статус обращения {entry_id} обновлен на '{content}'")
                                    else:
                                        await message.answer(f"❌ Не удалось обновить статус обращения {entry_id}")
                                except Exception as e:
                                    logger.error(f"Ошибка при обновлении статуса: {e}")
                                    await message.answer(f"⚠️ Ошибка при обновлении статуса: {e}")
                            else:
                                # Это команда добавления комментария
                                try:
                                    sheets_db = SheetsDB()
                                    
                                    # Получаем ID таблицы из переменной окружения
                                    spreadsheet_id = os.getenv("GOOGLE_SHEETS_ID")
                                    
                                    success = sheets_db.add_comment_to_entry(
                                        spreadsheet_id=spreadsheet_id,
                                        entry_id=entry_id,
                                        comment=content,
                                        admin_username=message.from_user.username or message.from_user.first_name
                                    )
                                    if success:
                                        await message.answer(f"✅ Комментарий добавлен к обращению {entry_id}")
                                    else:
                                        await message.answer(f"❌ Не удалось добавить комментарий к обращению {entry_id}")
                                except Exception as e:
                                    logger.error(f"Ошибка при добавлении комментария: {e}")
                                    await message.answer(f"⚠️ Ошибка при добавлении комментария: {e}")
                        else:
                            # Это обычное сообщение от администратора, обрабатываем как обычно
                            pass
                else:
                    # Это обычное сообщение от администратора, обрабатываем как обычно
                    pass
            else:
                # Это обычное сообщение от администратора, обрабатываем как обычно
                pass

            if not message.text or len(message.text.strip()) == 0:
                return

            # Пропускаем обычную обработку, если сообщение уже обработано выше как административное
            if "|" in message.text and admin_user_id and str(message.from_user.id) == admin_user_id:
                parts = message.text.split("|", 1)
                if len(parts) == 2:
                    entry_id, content = parts[0].strip(), parts[1].strip()
                    known_statuses = ["active", "pending", "processing", "new", "completed", "closed", "resolved"]
                    if content.lower() in known_statuses or " " not in content or len(content) > 5:
                        # Это административное сообщение, не обрабатываем как обычное
                        return

            user_id = message.from_user.id
            user_text = message.text.strip()
            state = get_user_state(user_id)
            mode = state["mode"]

            # Формируем запрос в зависимости от режима
            system_prompt = SYSTEM_PROMPTS[mode]

            # Добавляем сообщение в контекст
            state["context"].append({"role": "user", "content": user_text})

            # Отправляем индикатор набора текста
            await bot.send_chat_action(chat_id=message.chat.id, action="typing")

            try:
                # Подготавливаем сообщения для GigaChat
                messages = [{"role": "system", "content": system_prompt}] + state["context"]

                # Импортируем Chat из gigachat, если он доступен
                from gigachat.models import Chat as GigaChatModel
                chat_instance = GigaChatModel(messages=messages)

                # Запрос к GigaChat - передаем экземпляр модели Chat
                response = giga.chat(chat_instance)
                answer = response.choices[0].message.content

                # Добавляем ответ в контекст
                state["context"].append({"role": "assistant", "content": answer})

                # Отправляем ответ бота
                await message.answer(answer, reply_markup=main_menu)

                # Определяем категорию и резюме, если это режим классификации
                category = None
                summary = None
                
                if mode == MODE_CLASSIFY:
                    category, summary = parse_classification_result(answer)

                # Сохраняем данные в Google Sheets
                await log_to_sheets(
                    user_id=user_id,
                    username=message.from_user.username or message.from_user.first_name or "Unknown",
                    user_message=user_text,
                    ai_response=answer,
                    status="completed",
                    category=category,
                    summary=summary
                )

                # Логируем режим
                logger.info(f"[Режим: {mode}] Пользователь {user_id}: {user_text[:50]}...")

            except Exception as e:
                logger.error(f"Ошибка при запросе к GigaChat: {e}")
                
                error_response = (
                    f"⚠️ Произошла ошибка: {e}\n\n"
                    "Попробуй ещё раз или используй /reset."
                )
                
                await message.answer(
                    error_response,
                    reply_markup=main_menu
                )
                
                # Сохраняем ошибку в Google Sheets
                await log_to_sheets(
                    user_id=message.from_user.id,
                    username=message.from_user.username or message.from_user.first_name or "Unknown",
                    user_message=user_text,
                    ai_response=error_response,
                    status="error",
                    category="error",
                    summary=str(e)
                )

        logger.info("Запуск Telegram-бота...")
        try:
            await dp.start_polling(bot)
        finally:
            await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Бот остановлен пользователем")
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")