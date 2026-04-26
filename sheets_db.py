"""
Модуль для работы с Google Sheets через сервисный аккаунт.
"""

import gspread
import json
import os
from google.oauth2.service_account import Credentials
from datetime import datetime
from dotenv import load_dotenv

# Загружаем переменные окружения
load_dotenv()


class SheetsDB:
    def __init__(self, credentials_file=None):
        """
        Инициализация подключения к Google Sheets
        
        :param credentials_file: путь к файлу с учетными данными сервисного аккаунта (опционально)
        """
        # Пытаемся получить учетные данные из переменной окружения
        creds_json_str = os.getenv('GOOGLE_CREDENTIALS')
        
        if creds_json_str:
            # Преобразуем строку JSON в словарь
            self.creds_dict = json.loads(creds_json_str)
            
            # Определение области действия
            self.scope = [
                "https://spreadsheets.google.com/feeds",
                "https://www.googleapis.com/auth/drive"
            ]
            
            # Создание учетных данных из словаря
            self.creds = Credentials.from_service_account_info(self.creds_dict, scopes=self.scope)
            
            # Авторизация с помощью gspread
            self.client = gspread.authorize(self.creds)
        elif credentials_file:
            # Если учетные данные не найдены в переменных окружения, используем файл
            self.credentials_file = credentials_file
            
            # Определение области действия
            self.scope = [
                "https://spreadsheets.google.com/feeds",
                "https://www.googleapis.com/auth/drive"
            ]
            
            # Загрузка учетных данных из файла сервисного аккаунта
            self.creds = Credentials.from_service_account_file(self.credentials_file, scopes=self.scope)
            
            # Авторизация с помощью gspread
            self.client = gspread.authorize(self.creds)
        else:
            raise ValueError("Учетные данные Google не найдены ни в переменной окружения, ни в файле")
    
    def open_sheet_by_id(self, spreadsheet_id):
        """
        Открывает доступ к таблице по ID
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :return: объект таблицы
        """
        try:
            spreadsheet = self.client.open_by_key(spreadsheet_id)
            return spreadsheet.sheet1  # используем первый лист
        except gspread.SpreadsheetNotFound:
            raise Exception(f"Таблица с ID '{spreadsheet_id}' не найдена")

    def add_log_entry(self, spreadsheet_id, entry_id, username, telegram_id, user_message, ai_response, status, category=None, summary=None):
        """
        Добавляет запись в таблицу Google Sheets
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param entry_id: ID записи
        :param username: имя пользователя
        :param telegram_id: Telegram ID пользователя
        :param user_message: текст сообщения пользователя
        :param ai_response: ответ ИИ
        :param status: статус
        :param category: категория обращения (опционально)
        :param summary: резюме (опционально)
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        
        # Проверяем, является ли таблица пустой (нужно добавить заголовки)
        records = sheet.get_all_values()
        if len(records) == 0:
            # Добавляем заголовки столбцов
            headers = ['ID записи', 'Дата и время', 'Имя пользователя', 'Telegram ID', 
                      'Текст сообщения пользователя', 'Ответ ИИ', 'Статус', 'Категория', 'Резюме']
            sheet.append_row(headers)
        
        # Подготовка строки данных
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        row_data = [
            entry_id,           # ID записи
            timestamp,          # Дата и время
            username,           # Имя пользователя
            telegram_id,        # Telegram ID
            user_message,       # Текст сообщения пользователя
            ai_response,        # Ответ ИИ
            status,             # Статус
            category or '',     # Категория (если есть)
            summary or ''       # Резюме (если есть)
        ]
        
        # Добавляем строку в таблицу
        sheet.append_row(row_data)
    
    def move_to_archive(self, spreadsheet_id, entry_id, archive_sheet_name="archive"):
        """
        Перемещает запись с указанным ID в архивный лист
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param entry_id: ID записи для перемещения
        :param archive_sheet_name: название архивного листа
        """
        spreadsheet = self.client.open_by_key(spreadsheet_id)
        
        # Открываем основной лист и архивный лист
        main_sheet = spreadsheet.sheet1
        try:
            archive_sheet = spreadsheet.worksheet(archive_sheet_name)
        except gspread.exceptions.WorksheetNotFound:
            # Создаем архивный лист, если он не существует
            archive_sheet = spreadsheet.add_worksheet(title=archive_sheet_name, rows="1000", cols="20")
            
            # Добавляем заголовки в архивный лист
            headers = ['ID записи', 'Дата и время', 'Имя пользователя', 'Telegram ID', 
                      'Текст сообщения пользователя', 'Ответ ИИ', 'Статус', 'Категория', 'Резюме']
            archive_sheet.append_row(headers)
        
        # Находим запись с указанным ID
        all_rows = main_sheet.get_all_values()
        
        # Ищем индекс строки с указанным ID (первый столбец - ID записи)
        target_row_idx = None
        target_row_data = None
        for i, row in enumerate(all_rows):
            if len(row) > 0 and row[0] == entry_id:
                target_row_idx = i
                target_row_data = row
                break
        
        if target_row_idx is None:
            raise ValueError(f"Запись с ID {entry_id} не найдена в основной таблице")
        
        # Добавляем запись в архивный лист
        archive_sheet.append_row(target_row_data)
        
        # Удаляем запись из основного листа
        main_sheet.delete_rows(target_row_idx + 1)  # +1 потому что индексы начинаются с 1 в gspread
        
        return True
    
    def archive_old_entries(self, spreadsheet_id, days_threshold=30, archive_sheet_name="archive"):
        """
        Автоматически перемещает записи старше заданного количества дней в архивный лист
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param days_threshold: порог в днях для архивирования
        :param archive_sheet_name: название архивного листа
        :return: количество перемещенных записей
        """
        from datetime import datetime, timedelta
        
        spreadsheet = self.client.open_by_key(spreadsheet_id)
        
        # Открываем основной лист и архивный лист
        main_sheet = spreadsheet.sheet1
        try:
            archive_sheet = spreadsheet.worksheet(archive_sheet_name)
        except gspread.exceptions.WorksheetNotFound:
            # Создаем архивный лист, если он не существует
            archive_sheet = spreadsheet.add_worksheet(title=archive_sheet_name, rows="1000", cols="20")
            
            # Добавляем заголовки в архивный лист
            headers = ['ID записи', 'Дата и время', 'Имя пользователя', 'Telegram ID', 
                      'Текст сообщения пользователя', 'Ответ ИИ', 'Статус', 'Категория', 'Резюме']
            archive_sheet.append_row(headers)
        
        # Получаем все строки из основного листа
        all_rows = main_sheet.get_all_values()
        
        # Определяем пороговую дату
        threshold_date = datetime.now() - timedelta(days=days_threshold)
        
        # Список индексов строк для удаления (в обратном порядке)
        rows_to_delete = []
        
        # Проходим по всем строкам, начиная со второй (первая - заголовки)
        for i in range(1, len(all_rows)):
            row = all_rows[i]
            if len(row) > 1:  # Проверяем, что есть дата (второй столбец)
                date_str = row[1]  # Предполагаем, что дата находится во втором столбце
                
                # Парсим дату из строки в формате 'YYYY-MM-DD HH:MM:SS'
                try:
                    row_date = datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
                    
                    # Если дата в строке раньше пороговой, добавляем в список на архивацию
                    if row_date < threshold_date:
                        # Добавляем запись в архив
                        archive_sheet.append_row(row)
                        
                        # Сохраняем индекс строки для последующего удаления
                        rows_to_delete.append(i)
                except ValueError:
                    # Если формат даты некорректный, пропускаем строку
                    continue
        
        # Удаляем архивированные строки из основного листа (в обратном порядке, чтобы индексы не смещались)
        for idx in reversed(rows_to_delete):
            main_sheet.delete_rows(idx + 1)  # +1 потому что индексы в gspread начинаются с 1
        
        return len(rows_to_delete)  # Возвращаем количество перемещенных записей
    
    def add_comment_to_entry(self, spreadsheet_id, entry_id, comment, admin_username):
        """
        Добавляет комментарий к записи в таблице
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param entry_id: ID записи
        :param comment: текст комментария
        :param admin_username: имя администратора, оставившего комментарий
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        
        # Получаем все строки
        all_rows = sheet.get_all_values()
        
        # Находим нужную запись
        for i, row in enumerate(all_rows):
            if len(row) > 0 and row[0] == entry_id:
                # Добавляем комментарий к записи
                # Комментарии будем хранить в отдельной строке с пометкой
                timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                comment_row = ['', f'Comment from {admin_username}', '', '', '', '', '', '', f'[{timestamp}] {comment}']
                # Вставляем комментарий после найденной строки
                sheet.insert_row(comment_row, i + 2)
                return True
        
        return False

    def get_all_records(self, spreadsheet_id):
        """
        Получает все записи из таблицы по ID
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :return: список записей
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        return sheet.get_all_records()
    
    def update_cell(self, spreadsheet_id, cell_address, value):
        """
        Обновляет значение в определенной ячейке
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param cell_address: адрес ячейки (например, 'A1')
        :param value: новое значение
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        sheet.update_acell(cell_address, value)
        
    def get_active_requests_count(self, spreadsheet_id):
        """
        Возвращает количество активных обращений
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :return: количество активных обращений
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        all_rows = sheet.get_all_values()
        
        active_count = 0
        for row in all_rows:
            if len(row) > 6:  # Проверяем, что строка имеет достаточно колонок
                status = row[6]  # Статус находится в 7-й колонке (индекс 6)
                if status.lower() in ['active', 'pending', 'processing', 'new']:
                    active_count += 1
        
        return active_count
        
    def get_last_requests(self, spreadsheet_id, count=10):
        """
        Возвращает последние N обращений
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param count: количество обращений для возврата
        :return: список последних обращений
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        all_rows = sheet.get_all_values()
        
        # Пропускаем заголовки и берем последние count обращений
        if len(all_rows) > 1:
            last_requests = all_rows[-count:] if len(all_rows) >= count else all_rows[1:]
            # Исключаем строки с комментариями (это строки, где первая ячейка пустая)
            filtered_requests = [row for row in last_requests if len(row) > 0 and row[0] != '']
            return filtered_requests
        return []
        
    def get_active_requests(self, spreadsheet_id, count=10):
        """
        Возвращает активные обращения
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param count: количество обращений для возврата
        :return: список активных обращений
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        all_rows = sheet.get_all_values()
        
        active_requests = []
        for row in all_rows:
            if len(row) > 6:  # Проверяем, что строка имеет достаточно колонок
                status = row[6]  # Статус находится в 7-й колонке (индекс 6)
                if status.lower() in ['active', 'pending', 'processing', 'new']:
                    active_requests.append(row)
        
        # Возвращаем последние count активных обращений
        return active_requests[-count:] if len(active_requests) >= count else active_requests
        
    def update_request_status(self, spreadsheet_id, entry_id, new_status):
        """
        Обновляет статус обращения
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param entry_id: ID записи
        :param new_status: новый статус
        :return: успех операции
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        all_rows = sheet.get_all_values()
        
        # Находим нужную запись
        for i, row in enumerate(all_rows):
            if len(row) > 0 and row[0] == entry_id:
                # Обновляем статус (колонка 7, индекс 6)
                cell_addr = f'G{i+1}'  # Колонка G - это 7-я колонка (статус)
                sheet.update_acell(cell_addr, new_status)
                return True
        
        return False
    
    def get_worksheet_data(self, spreadsheet_id):
        """
        Получает все данные с первого рабочего листа
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :return: двумерный массив значений
        """
        sheet = self.open_sheet_by_id(spreadsheet_id)
        return sheet.get_all_values()

    def add_client(self, spreadsheet_id, telegram_id, phone_number, username=None, full_name=None):
        """
        Добавляет нового клиента в лист 'clients' (База клиентов)
        
        :param spreadsheet_id: ID таблицы Google Sheets
        :param telegram_id: уникальный Telegram ID клиента
        :param phone_number: номер телефона клиента
        :param username: имя пользователя (опционально)
        :param full_name: полное имя клиента (опционально)
        """
        spreadsheet = self.client.open_by_key(spreadsheet_id)
        
        # Открываем лист 'clients' (если не существует, создаем)
        try:
            clients_sheet = spreadsheet.worksheet('clients')
        except gspread.exceptions.WorksheetNotFound:
            # Создаем лист 'clients', если он не существует
            clients_sheet = spreadsheet.add_worksheet(title='clients', rows="1000", cols="20")
            
            # Добавляем заголовки в лист 'clients'
            headers = ['Telegram ID', 'Имя пользователя', 'Полное имя', 'Номер телефона', 'Дата регистрации']
            clients_sheet.append_row(headers)
        
        # Проверяем, существует ли уже клиент с таким Telegram ID
        all_values = clients_sheet.get_all_values()
        for row in all_values[1:]:  # Пропускаем заголовки
            if len(row) > 0 and str(row[0]) == str(telegram_id):
                # Клиент с таким Telegram ID уже существует
                return False
        
        # Подготовка строки данных
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        row_data = [
            telegram_id,      # Telegram ID
            username or '',   # Имя пользователя
            full_name or '',  # Полное имя
            phone_number,     # Номер телефона
            timestamp         # Дата регистрации
        ]
        
        # Добавляем строку в таблицу
        clients_sheet.append_row(row_data)
        return True

# Пример использования
if __name__ == "__main__":
    # Инициализация подключения
    db = SheetsDB()
    
    # Пример: добавление записи в таблицу с указанным ID
    # db.add_log_entry(
    #     spreadsheet_id='1CwI2O16EYyhMp-xoofKgwcPKpmecuqtYJ7bwZRm0dV4',
    #     entry_id='1',
    #     username='test_user',
    #     telegram_id='123456789',
    #     user_message='Привет!',
    #     ai_response='Привет, пользователь!',
    #     status='completed',
    #     category='greeting',
    #     summary='Пользователь поприветствовал бота'
    # )
    
    print("Подключение к Google Sheets успешно установлено!")