
import asyncio
import os
from datetime import date, datetime
from uuid import uuid4

from dotenv import load_dotenv
from aiohttp import web

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message, CallbackQuery,
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.webhook.aiohttp_server import (
    SimpleRequestHandler,
    setup_application
)

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS_RAW = os.getenv("ADMIN_IDS")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

if not TOKEN or not ADMIN_IDS_RAW or not WEBHOOK_SECRET:
    raise SystemExit(
        "Не заданы BOT_TOKEN, ADMIN_IDS или WEBHOOK_SECRET"
    )

ADMIN_IDS = [
    int(admin_id.strip())
    for admin_id in ADMIN_IDS_RAW.split(",")
    if admin_id.strip()
]

if not ADMIN_IDS:
    raise SystemExit("Список ADMIN_IDS пуст")

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())

pending_bookings = {}

WEBHOOK_PATH = "/telegram-webhook"


class Booking(StatesGroup):
    name = State()
    booking_date = State()
    booking_time = State()
    confirm = State()


main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="💈 Записаться")],
        [KeyboardButton(text="📍 Адрес")],
        [KeyboardButton(text="ℹ️ О нас")]
    ],
    resize_keyboard=True
)


def admin_keyboard(booking_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="✅ Принять",
                callback_data=f"accept:{booking_id}"
            ),
            InlineKeyboardButton(
                text="❌ Отклонить",
                callback_data=f"reject:{booking_id}"
            )
        ]]
    )


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Добро пожаловать в SpecialBarber! 💈\n\n"
        "Запишись к нам на стрижку!\n"
        "Выбирай нужную кнопку 👇",
        reply_markup=main_menu
    )


@dp.message(Command("myid"))
async def my_id(message: Message):
    await message.answer(
        f"Твой Telegram ID: {message.from_user.id}"
    )


@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "❌ Запись отменена.",
        reply_markup=main_menu
    )


@dp.message(lambda m: m.text == "💈 Записаться")
async def booking_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Booking.name)
    await message.answer("💈 SPECIAL BARBER\n\nКак тебя зовут?")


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
            "Неверная дата! Формат: ГГГГ-ММ-ДД"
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


@dp.message(Booking.booking_time)
async def get_time(message: Message, state: FSMContext):
    try:
        booking_time = datetime.strptime(
            (message.text or "").strip(), "%H:%M"
        ).strftime("%H:%M")
    except ValueError:
        await message.answer(
            "Неверное время! Например: 15:30"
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


@dp.message(Booking.confirm)
async def confirm_booking(message: Message, state: FSMContext):
    if (message.text or "").strip().lower() != "да":
        await message.answer("Напиши «Да» или /cancel.")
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
    username = f"@{username}" if username else "Не указан"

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
        for admin_id in ADMIN_IDS:
            await bot.send_message(
                admin_id,
                notification,
                reply_markup=admin_keyboard(booking_id)
            )
    except Exception:
        pending_bookings.pop(booking_id, None)
        await message.answer(
            "Не удалось отправить заявку всем администраторам. "
            "Попробуй позже."
        )
        await state.clear()
        return

    await state.clear()
    await message.answer(
        "✅ Заявка отправлена администраторам!\n\n"
        "Ожидай подтверждения записи 💈",
        reply_markup=main_menu
    )


@dp.callback_query(lambda c: c.data.startswith("accept:"))
async def accept_booking(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer(
            "У тебя нет доступа!", show_alert=True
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

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Запись принята!")


@dp.callback_query(lambda c: c.data.startswith("reject:"))
async def reject_booking(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer(
            "У тебя нет доступа!", show_alert=True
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

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Заявка отклонена!")


@dp.message(lambda m: m.text == "ℹ️ О нас")
async def about(message: Message):
    await message.answer(
        "💈 SPECIAL BARBER\n\n"
        "Добро пожаловать в наш барбершоп!\n\n"
        "Профессиональные барберы, "
        "качественный сервис и стильные стрижки.\n\n"
        "Будем рады видеть тебя!"
    )


@dp.message(lambda m: m.text == "📍 Адрес")
async def address(message: Message):
    await message.answer(
        "📍 Адрес SpecialBarber:\n"
        "Богишамол; ул. Гагарина. 83"
    )


@dp.message()
async def other_messages(message: Message):
    await message.answer(
        "Выбери действие в главном меню 👇",
        reply_markup=main_menu
    )


async def on_startup(bot: Bot):
    hostname = os.getenv("RENDER_EXTERNAL_HOSTNAME")

    if not hostname:
        raise RuntimeError("Render hostname не найден")

    webhook_url = f"https://{hostname}{WEBHOOK_PATH}"

    await bot.set_webhook(
        url=webhook_url,
        secret_token=WEBHOOK_SECRET
    )

    print("SpecialBarber запущен через webhook!")


async def on_shutdown(bot: Bot):
    await bot.delete_webhook()
    await bot.session.close()


async def main():
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    app = web.Application()

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET
    ).register(app, path=WEBHOOK_PATH)

    setup_application(app, dp, bot=bot)

    runner = web.AppRunner(app)
    await runner.setup()

    port = int(os.getenv("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)

    await site.start()

    print(f"SpecialBarber запущен на порту {port}!")

    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
