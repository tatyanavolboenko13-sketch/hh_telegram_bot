import os
import json
import logging
from typing import List, Dict

import httpx
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    CallbackContext,
)

# Настройки логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO
)
logger = logging.getLogger(__name__)

# Ваши данные (замените на свои!)
TELEGRAM_BOT_TOKEN = "8464459717:AAH6nJVEQ1RaXj1HdU3vfZP_2VUY_8hA8Ho"  # Замените на токен вашего бота
HH_API_URL = "https://api.hh.ru/vacancies"
FAVORITES_FILE = "favorites.json"
PAGE_SIZE = 5  # Количество вакансий на одной странице

# Функция для загрузки избранных вакансий из JSON-файла
def load_favorites() -> List[Dict]:
    try:
        if os.path.exists(FAVORITES_FILE):
            with open(FAVORITES_FILE, "r") as f:
                return json.load(f)
        else:
            logger.info("Файл favorites.json уже существует.")
            return []
    except (FileNotFoundError, json.JSONDecodeError):
        logger.warning("Файл favorites.json поврежден. Возвращаю пустой список.")
        return []

# Функция для сохранения избранных вакансий в JSON-файл
def save_favorites(favorites: List[Dict]):
    with open(FAVORITES_FILE, "w") as f:
        json.dump(favorites, f, indent=4, ensure_ascii=False)

# Инициализация списка избранных вакансий
favorites = load_favorites()

# Функция для поиска вакансий на hh.ru
async def search_vacancies(query: str, page: int = 0) -> Dict:
    params = {"text": query, "page": page, "per_page": PAGE_SIZE}
    async with httpx.AsyncClient() as client:
        response = await client.get(HH_API_URL, params=params)
        response.raise_for_status()  # Проверка на ошибки HTTP
        return response.json()

# Функция для форматирования вакансии для отображения в Telegram
def format_vacancy(vacancy: Dict) -> str:
    name = vacancy.get('name', 'Название не указано')
    employer_name = vacancy['employer'].get('name', 'Компания не указана') if vacancy.get('employer') else 'Компания не указана'
    area_name = vacancy['area'].get('name', 'Регион не указан') if vacancy.get('area') else 'Регион не указан'
    url = vacancy.get('alternate_url', '#')  # Ссылка на вакансию
    salary_info = vacancy.get('salary')
    salary_text = "Зарплата не указана"
    if salary_info:
        salary_from = salary_info.get('from')
        salary_to = salary_info.get('to')
        salary_currency = salary_info.get('currency')
        if salary_from and salary_to:
            salary_text = f"Зарплата: от {salary_from} до {salary_to} {salary_currency}"
        elif salary_from:
            salary_text = f"Зарплата: от {salary_from} {salary_currency}"
        elif salary_to:
            salary_text = f"Зарплата: до {salary_to} {salary_currency}"

    return f"<b>{name}</b>\nКомпания: {employer_name}\nРегион: {area_name}\n{salary_text}\n<a href=\"{url}\">Подробнее</a>"

# Обработчик команды /start
async def start(update: Update, context: CallbackContext):
    await update.message.reply_text("Привет! Я бот для поиска вакансий на hh.ru.  Используйте /search <ключевые слова> для поиска.")

# Обработчик команды /search
async def search(update: Update, context: CallbackContext):
    query = " ".join(context.args)
    if not query:
        await update.message.reply_text("Пожалуйста, укажите ключевые слова для поиска.")
        return

    context.user_data["search_query"] = query
    context.user_data["current_page"] = 0
    results = await search_vacancies(query)
    context.user_data["total_results"] = results["found"]

    if results["items"]:
        await display_vacancies(update, context, results["items"])
    else:
        await update.message.reply_text("Не найдено вакансий по вашему запросу.")

# Функция для отображения вакансий с кнопками
async def display_vacancies(update: Update, context: CallbackContext, vacancies: List[Dict]):
    keyboard = []
    for i, vacancy in enumerate(vacancies):
        vacancy_text = format_vacancy(vacancy)
        is_favorite = vacancy["id"] in [fav["id"] for fav in favorites]
        favorite_button_text = "⭐️ В избранное" if not is_favorite else "Удалить из избранного ❌"
        keyboard.append([InlineKeyboardButton(favorite_button_text, callback_data=f"fav_{vacancy['id']}")])
        await update.message.reply_html(vacancy_text, reply_markup=None)  # Отправляем каждую вакансию отдельно

    # Кнопка "Показать еще"
    current_page = context.user_data.get("current_page", 0)
    total_results = context.user_data.get("total_results", 0)
    next_page = current_page + 1
    if (next_page * PAGE_SIZE) < total_results:
        keyboard.append([InlineKeyboardButton("Показать еще", callback_data="next_page")])

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Выберите действие:", reply_markup=reply_markup)


# Обработчик нажатия на кнопку "В избранное" / "Удалить из избранного"
async def toggle_favorite(update: Update, context: CallbackContext):
    query = update.callback_query
    await query.answer()  # Обязательно нужно ответить на callback_query

    vacancy_id = query.data.split("_")[1]
    vacancy = next((item for item in query.message.entities if item.url and vacancy_id in item.url), None) # Ищем вакансию
    if not vacancy:
      await query.edit_message_text("Вакансия не найдена.")
      return


    is_favorite = vacancy_id in [fav["id"] for fav in favorites]
    if not is_favorite:
        # Добавляем в избранное
        # Retrieve vacancy details from hh.ru API
        async with httpx.AsyncClient() as client:
            response = await client.get(f"https://api.hh.ru/vacancies/{vacancy_id}")
            response.raise_for_status()
            vacancy_data = response.json()
            favorites.append(vacancy_data)
        await query.edit_message_text("Вакансия добавлена в избранное!")
    else:
        # Удаляем из избранного
        favorites[:] = [fav for fav in favorites if fav["id"] != vacancy_id]
        await query.edit_message_text("Вакансия удалена из избранного!")
    save_favorites(favorites) # Сохраняем изменения

# Обработчик нажатия на кнопку "Показать еще"
async def next_page(update: Update, context: CallbackContext):
    query = update.callback_query
    await query.answer()

    context.user_data["current_page"] += 1
    query_text = context.user_data["search_query"]
    results = await search_vacancies(query_text, context.user_data["current_page"])

    if results["items"]:
        await display_vacancies(update, context, results["items"])
    else:
        await query.edit_message_text("Больше вакансий не найдено.")

# Обработчик команды /favorites
async def show_favorites(update: Update, context: CallbackContext):
    if not favorites:
        await update.message.reply_text("В вашем списке избранного пока нет вакансий.")
        return

    keyboard = []
    for vacancy in favorites:
        vacancy_text = format_vacancy(vacancy)
        keyboard.append([InlineKeyboardButton(f"Удалить {vacancy['name']}", callback_data=f"remove_{vacancy['id']}")])
        await update.message.reply_html(vacancy_text, reply_markup=None)
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Ваши избранные вакансии:", reply_markup=reply_markup)

# Обработчик удаления из избранного (из списка избранного)
async def remove_favorite(update: Update, context: CallbackContext):
    query = update.callback_query
    await query.answer()

    vacancy_id = query.data.split("_")[1]
    favorites[:] = [fav for fav in favorites if fav["id"] != vacancy_id]
    save_favorites(favorites)

    await query.edit_message_text("Вакансия удалена из избранного!")
    await show_favorites(update, context) # Обновляем список избранного

# Обработчик ошибок
async def error_handler(update: Update, context: CallbackContext):
    logger.error(msg=f"Update: {update} \nОшибка: {context.error}")

def main():
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("search", search))
    application.add_handler(CommandHandler("favorites", show_favorites))
    application.add_handler(CallbackQueryHandler(toggle_favorite, pattern="^fav_"))
    application.add_handler(CallbackQueryHandler(next_page, pattern="^next_page$"))
     # Обработчик удаления из избранного (из списка избранного)
    application.add_handler(CallbackQueryHandler(remove_favorite, pattern="^remove_"))
    application.add_error_handler(error_handler)

    # Запуск бота
    application.run_polling()
    # Для webhook (production):
    # application.run_webhook(listen="0.0.0.0", port=8000, webhook_url="https://your_webhook_url")

if __name__ == "__main__":
    main()
