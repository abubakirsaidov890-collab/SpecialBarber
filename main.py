
import asyncio
import os
from datetime import date, datetime
from uuid import uuid4

from dotenv import load_dotenv

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)


# =========================
# НАСТРОЙКИ
# =========================

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")

if not TOKEN or not ADMIN_ID:
    raise SystemExit("Заполни BOT_TOKEN и ADMIN_ID в .env")

ADMIN_ID = int(ADMIN_ID)

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Временное хранилище заявок
pending_bookings = {}


# =========================
# СОСТОЯНИЯ
# =========================

class Booking(StatesGroup):
    name = State()
    booking_date = State()
    booking_time = State()
    confirm = State()


# =========================
# ГЛАВНОЕ МЕНЮ
# =========================

main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="💈 Записаться")],
        [KeyboardButton(text="📍 Адрес")],
        [KeyboardButton(text="ℹ️ О нас")]
    ],
    resize_keyboard=True
)


# =========================
# КНОПКИ АДМИНИСТРАТОРА
# =========================

def admin_keyboard(booking_id):

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Принять",
                    callback_data=f"accept:{booking_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"reject:{booking_id}"
                )
            ]
        ]
    )


# =========================
# START
# =========================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):

    await state.clear()

    await message.answer(
        "Добро пожаловать в SpecialBarber! 💈\n\n"
        "Запишись к нам на стрижку!\n"
        "Выбирай нужную кнопку 👇",
        reply_markup=main_menu
    )


# =========================
# МОЙ ID
# =========================

@dp.message(Command("myid"))
async def my_id(message: Message):

    await message.answer(
        f"Твой Telegram ID: {message.from_user.id}"
    )


# =========================
# ОТМЕНА
# =========================

@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):

    await state.clear()

    await message.answer(
        "❌ Запись отменена.",
        reply_markup=main_menu
    )


# =========================
# НАЧАЛО ЗАПИСИ
# =========================

@dp.message(lambda m: m.text == "💈 Записаться")
async def booking_start(message: Message, state: FSMContext):

    await state.clear()
    await state.set_state(Booking.name)

    await message.answer(
        "💈 SPECIAL BARBER\n\n"
        "Как тебя зовут?"
    )


# =========================
# ИМЯ
# =========================

@dp.message(Booking.name)
async def get_name(message: Message, state: FSMContext):

    name = (message.text or "").strip()

    if not name or len(name) > 50:
        await message.answer("Введи корректное имя.")
        return

    await state.update_data(name=name)

    await state.set_state(Booking.booking_date)

    await message.answer(
        "📅 На какую дату записать тебя?\n\n"
        "Например: 2026-12-20"
    )


# =========================
# ДАТА
# =========================

@dp.message(Booking.booking_date)
async def get_date(message: Message, state: FSMContext):

    try:
        booking_date = date.fromisoformat(
            (message.text or "").strip()
        )

        if booking_date < date.today():
            await message.answer("Эта дата уже прошла.")
            return

    except ValueError:
        await message.answer(
            "Неверная дата!\n"
            "Формат: ГГГГ-ММ-ДД"
        )
        return

    await state.update_data(
        booking_date=booking_date.isoformat()
    )

    await state.set_state(Booking.booking_time)

    await message.answer(
        "🕒 На какое время записать тебя?\n\n"
        "Например: 15:30"
    )


# =========================
# ВРЕМЯ
# =========================

@dp.message(Booking.booking_time)
async def get_time(message: Message, state: FSMContext):

    try:
        booking_time = datetime.strptime(
            (message.text or "").strip(),
            "%H:%M"
        ).strftime("%H:%M")

    except ValueError:
        await message.answer(
            "Неверное время!\n"
            "Например: 15:30"
        )
        return

    await state.update_data(booking_time=booking_time)

    data = await state.get_data()

    await state.set_state(Booking.confirm)

    await message.answer(
        "📋 ПРОВЕРЬ ЗАПИСЬ\n\n"
        f"👤 Имя: {data['name']}\n"
        f"📅 Дата: {data['booking_date']}\n"
        f"🕒 Время: {data['booking_time']}\n\n"
        "Напиши «Да» для отправки заявки.\n"
        "Или /cancel для отмены."
    )


# =========================
# ПОДТВЕРЖДЕНИЕ ЗАЯВКИ
# =========================

@dp.message(Booking.confirm)
async def confirm_booking(message: Message, state: FSMContext):

    answer = (message.text or "").strip().lower()

    if answer != "да":
        await message.answer(
            "Напиши «Да» или /cancel."
        )
        return

    data = await state.get_data()

    booking_id = uuid4().hex[:12]

    pending_bookings[booking_id] = {
        "name": data["name"],
        "date": data["booking_date"],
        "time": data["booking_time"],
        "user_id": message.from_user.id,
        "status": "pending"
    }

    username = message.from_user.username

    if username:
        username = f"@{username}"
    else:
        username = "Не указан"

    notification = (
        "🔔 НОВАЯ ЗАЯВКА!\n\n"
        f"👤 Клиент: {data['name']}\n"
        f"📅 Дата: {data['booking_date']}\n"
        f"🕒 Время: {data['booking_time']}\n"
        f"📱 Username: {username}\n"
        f"🆔 ID: {message.from_user.id}\n\n"
        "Выбери действие:"
    )

    try:
        await bot.send_message(
            ADMIN_ID,
            notification,
            reply_markup=admin_keyboard(booking_id)
        )

    except Exception:
        pending_bookings.pop(booking_id, None)

        await message.answer(
            "Не удалось отправить заявку.\n"
            "Попробуй позже."
        )

        await state.clear()
        return

    await state.clear()

    await message.answer(
        "✅ Заявка отправлена владельцу!\n\n"
        "Ожидай подтверждения записи 💈",
        reply_markup=main_menu
    )


# =========================
# ПРИНЯТИЕ ЗАЯВКИ
# =========================

@dp.callback_query(lambda c: c.data.startswith("accept:"))
async def accept_booking(callback: CallbackQuery):

    if callback.from_user.id != ADMIN_ID:
        await callback.answer(
            "У тебя нет доступа!",
            show_alert=True
        )
        return

    booking_id = callback.data.split(":")[1]
    booking = pending_bookings.get(booking_id)

    if not booking or booking["status"] != "pending":
        await callback.answer(
            "Заявка уже обработана или не найдена.",
            show_alert=True
        )
        return

    booking["status"] = "accepted"

    await bot.send_message(
        booking["user_id"],
        "✅ ТВОЯ ЗАПИСЬ ПРИНЯТА!\n\n"
        f"📅 Дата: {booking['date']}\n"
        f"🕒 Время: {booking['time']}\n\n"
        "Ждём тебя в SpecialBarber! 💈"
    )

    await callback.message.edit_reply_markup(
        reply_markup=None
    )

    await callback.message.answer(
        f"✅ Заявка {booking_id} принята."
    )

    await callback.answer("Запись принята!")


# =========================
# ОТКЛОНЕНИЕ ЗАЯВКИ
# =========================

@dp.callback_query(lambda c: c.data.startswith("reject:"))
async def reject_booking(callback: CallbackQuery):

    if callback.from_user.id != ADMIN_ID:
        await callback.answer(
            "У тебя нет доступа!",
            show_alert=True
        )
        return

    booking_id = callback.data.split(":")[1]
    booking = pending_bookings.get(booking_id)

    if not booking or booking["status"] != "pending":
        await callback.answer(
            "Заявка уже обработана или не найдена.",
            show_alert=True
        )
        return

    booking["status"] = "rejected"

    await bot.send_message(
        booking["user_id"],
        "❌ К сожалению, твоя заявка отклонена.\n\n"
        "Попробуй выбрать другое время."
    )

    await callback.message.edit_reply_markup(
        reply_markup=None
    )

    await callback.message.answer(
        f"❌ Заявка {booking_id} отклонена."
    )

    await callback.answer("Заявка отклонена!")


# =========================
# О НАС
# =========================

@dp.message(lambda m: m.text == "ℹ️ О нас")
async def about(message: Message):

    await message.answer(
        "💈 SPECIAL BARBER\n\n"
        "Добро пожаловать в наш барбершоп!\n\n"
        "Профессиональные барберы, "
        "качественный сервис и стильные стрижки.\n\n"
        "Будем рады видеть тебя!"
    )


# =========================
# АДРЕС
# =========================

@dp.message(lambda m: m.text == "📍 Адрес")
async def address(message: Message):

    await message.answer(
        "📍 Адрес SpecialBarber:\n"
        "Богишамол; ул. Гагарина. 83"
    )


# =========================
# ОСТАЛЬНЫЕ СООБЩЕНИЯ
# =========================

@dp.message()
async def other_messages(message: Message):

    await message.answer(
        "Выбери действие в главном меню 👇",
        reply_markup=main_menu
    )


# =========================
# ЗАПУСК
# =========================

async def main():

    print("SpecialBarber_bot запущен! 💈")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())


