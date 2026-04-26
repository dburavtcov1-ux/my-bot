"""
Консольная программа для работы с GigaChat API
- Использует официальную библиотеку GigaChat
- Читает учётные данные из файла .env
- Использует сертификат Минцифры
- Модель: GigaChat-2 (GigaChat 2 Lite)
"""

import os
from dotenv import load_dotenv
from gigachat import GigaChat

# Загрузка переменных окружения из файла .env
load_dotenv()

# Путь к сертификату Минцифры
CERT_PATH = "russian_trusted_root_ca_pem.crt"

# API ключ из .env
API_KEY = os.getenv("GIGACHAT_API_KEY")
MODEL = "GigaChat-2"  # GigaChat 2 Lite


def main():
    """Основной цикл программы"""
    print("=" * 60)
    print("GigaChat 2 Lite - Консольный клиент")
    print("=" * 60)
    print("Введите ваш вопрос (или 'выход' для завершения)\n")

    # Инициализация клиента GigaChat с использованием API-ключа
    with GigaChat(
        credentials=API_KEY,
        model=MODEL,
        ca_bundle_file=CERT_PATH
    ) as giga:
        print("Подключение к GigaChat установлено.\n")

        while True:
            # Чтение вопроса пользователя
            user_input = input("Вы: ").strip()

            # Проверка на выход
            if user_input.lower() in ("выход", "exit", "quit"):
                print("\nЗавершение работы...")
                break

            # Проверка на пустой ввод
            if not user_input:
                continue

            try:
                # Отправка запроса в GigaChat
                response = giga.chat(user_input)
                
                # Вывод ответа
                answer = response.choices[0].message.content
                print(f"\nGigaChat: {answer}\n")
                print("-" * 60)

            except Exception as e:
                print(f"\nОшибка при запросе: {e}\n")


if __name__ == "__main__":
    main()
