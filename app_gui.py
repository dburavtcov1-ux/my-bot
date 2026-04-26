"""
GigaChat GUI клиент на CustomTkinter
- Синяя цветовая схема (синий, белый, голубой)
- Текстовое поле ввода и поле вывода
- Кнопка «Отправить сообщение»
"""

import os
import threading
from dotenv import load_dotenv
from gigachat import GigaChat
import customtkinter as ctk

# Загрузка переменных окружения
load_dotenv()

CERT_PATH = "russian_trusted_root_ca_pem.crt"
API_KEY = os.getenv("GIGACHAT_API_KEY")
MODEL = "GigaChat-2"

# Цветовая схема
COLORS = {
    "bg_main": "#0A1929",       # тёмно-синий фон
    "bg_frame": "#0D2137",      # чуть светлее для рамок
    "entry_bg": "#132D4A",      # фон поля ввода
    "text_bg": "#0F2440",       # фон поля вывода
    "blue_primary": "#1E90FF",  # основной голубой
    "blue_hover": "#4DA6FF",    # голубой при наведении
    "white": "#FFFFFF",
    "light_blue": "#B0D4F1",    # светло-голубой текст
    "accent": "#0066CC",        # насыщенный синий
}


class GigaChatApp(ctk.CTk):
    """Главное окно приложения"""

    def __init__(self):
        super().__init__()

        # Настройка окна
        self.title("GigaChat Клиент")
        self.geometry("700x600")
        self.minsize(500, 400)
        self.configure(fg_color=COLORS["bg_main"])

        # Инициализация GigaChat
        self.giga = GigaChat(
            credentials=API_KEY,
            model=MODEL,
            ca_bundle_file=CERT_PATH
        )

        self._build_ui()
        self._bind_events()

    def _build_ui(self):
        """Построение интерфейса"""

        # --- Заголовок ---
        self.header = ctk.CTkLabel(
            self,
            text="GigaChat 2 Lite",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color=COLORS["white"],
            bg_color=COLORS["bg_main"]
        )
        self.header.pack(pady=(15, 5))

        # --- Поле вывода (история чата) ---
        self.output_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_frame"], corner_radius=12)
        self.output_frame.pack(pady=(5, 10), padx=20, fill="both", expand=True)

        self.chat_output = ctk.CTkTextbox(
            self.output_frame,
            font=ctk.CTkFont(size=14),
            text_color=COLORS["light_blue"],
            fg_color=COLORS["text_bg"],
            corner_radius=8,
            state="normal",
            wrap="word"
        )
        self.chat_output.pack(pady=8, padx=10, fill="both", expand=True)

        # --- Поле ввода ---
        self.input_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_main"])
        self.input_frame.pack(pady=(0, 10), padx=20, fill="x")

        self.user_input = ctk.CTkEntry(
            self.input_frame,
            font=ctk.CTkFont(size=15),
            text_color=COLORS["white"],
            fg_color=COLORS["entry_bg"],
            border_color=COLORS["accent"],
            border_width=2,
            corner_radius=10,
            placeholder_text="Введите ваш вопрос...",
            height=45
        )
        self.user_input.pack(side="left", padx=(0, 10), fill="x", expand=True)

        # --- Кнопка «Отправить сообщение» ---
        self.send_button = ctk.CTkButton(
            self.input_frame,
            text="Отправить сообщение",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=COLORS["blue_primary"],
            hover_color=COLORS["blue_hover"],
            text_color=COLORS["white"],
            corner_radius=10,
            width=180,
            height=45,
            command=self._on_send
        )
        self.send_button.pack(side="right")

        # --- Статус-бар ---
        self.status_label = ctk.CTkLabel(
            self,
            text="Подключено к GigaChat",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["light_blue"],
            bg_color=COLORS["bg_main"]
        )
        self.status_label.pack(pady=(0, 8))

    def _bind_events(self):
        """Привязка горячих клавиш"""
        self.user_input.bind("<Return>", lambda e: self._on_send())

    def _on_send(self):
        """Обработка нажатия кнопки отправки"""
        message = self.user_input.get().strip()
        if not message:
            return

        # Очистить поле ввода
        self.user_input.delete(0, "end")

        # Вывести сообщение пользователя
        self._append_text(f"Вы: {message}", tag="user")

        # Отключить кнопку на время запроса
        self.send_button.configure(state="disabled")
        self.status_label.configure(text="Отправка запроса...")

        # Запуск запроса в отдельном потоке
        threading.Thread(target=self._send_request, args=(message,), daemon=True).start()

    def _send_request(self, message: str):
        """Отправка запроса к GigaChat в отдельном потоке"""
        try:
            response = self.giga.chat(message)
            answer = response.choices[0].message.content
            self.after(0, self._append_text, f"GigaChat: {answer}", "bot")
            self.after(0, self.status_label.configure, {"text": "Подключено к GigaChat"})
        except Exception as e:
            error_msg = f"Ошибка: {e}"
            self.after(0, self._append_text, error_msg, "error")
            self.after(0, self.status_label.configure, {"text": "Ошибка подключения"})
        finally:
            self.after(0, self.send_button.configure, {"state": "normal"})

    def _append_text(self, text: str, tag: str = "info"):
        """Добавление текста в поле вывода с прокруткой вниз"""
        self.chat_output.configure(state="normal")

        if tag == "user":
            self.chat_output.insert("end", f"\n{text}\n\n")
        elif tag == "error":
            self.chat_output.insert("end", f"\n❌ {text}\n")
        else:
            self.chat_output.insert("end", f"\n{text}\n")

        self.chat_output.see("end")
        self.chat_output.configure(state="disabled")

    def destroy(self):
        """Корректное закрытие"""
        self.giga.__exit__(None, None, None)
        super().destroy()


def main():
    app = GigaChatApp()
    app.mainloop()


if __name__ == "__main__":
    main()
