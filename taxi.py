"""
Taxi Bot - Toshkent ↔️ Farg'ona
Python 3.10 | aiogram 3.x
"""

import asyncio
import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

BOT_TOKEN = "7829493048:AAFvtGwjVI0f6ngGlhnEv7eudvPXjUFRbBQ"  # O'zingizning bot tokeningizni kiriting
ADMIN_IDS = [8155392986]  # Admin user ID larini kiriting


# --------------------- Keyboard: seat selection ---------------------
def get_seat_selection_keyboard(driver_id: int, route_key: str):
    """
    route_key: 'tashkent_bagdod' yoki 'bagdad_tashkent'
    Callback data format: confirm_book_{driver_id}_{seats}_{route_key}
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👤 1 kishi",
                    callback_data=f"confirm_book_{driver_id}_1_{route_key}"
                ),
                InlineKeyboardButton(
                    text="👥 2 kishi",
                    callback_data=f"confirm_book_{driver_id}_2_{route_key}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="👥👤 3 kishi",
                    callback_data=f"confirm_book_{driver_id}_3_{route_key}"
                ),
                InlineKeyboardButton(
                    text="👥👥 4 kishi",
                    callback_data=f"confirm_book_{driver_id}_4_{route_key}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="👥👥👥 4 kishidan ko‘p",
                    callback_data=f"confirm_book_{driver_id}_more_{route_key}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📍 Joylashuvni yuborish",
                    callback_data=f"send_location_{driver_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Orqaga qaytish",
                    callback_data=f"back_to_main"
                )
            ]
        ]
    )

# --------------------- DB and helpers ---------------------
def init_db():
    """Ma'lumotlar bazasini yaratish"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()

    # Foydalanuvchilar jadvali
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            phone TEXT,
            is_driver INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Haydovchilar jadvali
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS drivers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            car_model TEXT NOT NULL,
            car_number TEXT NOT NULL,
            phone TEXT NOT NULL,
            route TEXT NOT NULL,
            total_seats INTEGER DEFAULT 4,
            available_seats INTEGER DEFAULT 4,
            price INTEGER NOT NULL,
            departure_time TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    """)


    # Buyurtmalar jadvali
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            driver_id INTEGER,
            route TEXT,
            seats_booked INTEGER DEFAULT 1,
            price INTEGER,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES users(user_id),
            FOREIGN KEY (driver_id) REFERENCES drivers(id)
        )
    """)

    # Reytinglar jadvali
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER,
            driver_id INTEGER,
            customer_id INTEGER,
            rating INTEGER CHECK(rating >= 1 AND rating <= 5),
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (booking_id) REFERENCES bookings(id),
            FOREIGN KEY (driver_id) REFERENCES drivers(id),
            FOREIGN KEY (customer_id) REFERENCES users(user_id)
        )
    """)

    conn.commit()
    conn.close()


def add_user(user_id: int, username: str, full_name: str):
    """Yangi foydalanuvchi qo'shish"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO users (user_id, username, full_name)
        VALUES (?, ?, ?)
    """, (user_id, username, full_name))
    conn.commit()
    conn.close()


def update_user_phone(user_id: int, phone: str):
    """Foydalanuvchi telefon raqamini yangilash"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET phone = ? WHERE user_id = ?", (phone, user_id))
    conn.commit()
    conn.close()


def add_driver(user_id: int, car_model: str, car_number: str, phone: str,
               route: str, total_seats: int, price: int, departure_time: str):
    """Yangi haydovchi qo'shish"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO drivers (user_id, car_model, car_number, phone, route,
                               total_seats, available_seats, price, departure_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, car_model, car_number, phone, route, total_seats, total_seats, price, departure_time))
        cursor.execute("UPDATE users SET is_driver = 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def get_drivers_by_route(route: str):
    """Yo'nalish bo'yicha haydovchilarni olish"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, car_model, car_number, phone, available_seats, price, departure_time
        FROM drivers
        WHERE route = ? AND is_active = 1 AND available_seats > 0
        ORDER BY departure_time
    """, (route,))
    drivers = cursor.fetchall()
    conn.close()
    return drivers


def get_driver_by_id(driver_id: int):
    """Haydovchi ma'lumotlarini olish"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, user_id, car_model, car_number, phone, route,
               available_seats, price, departure_time
        FROM drivers WHERE id = ?
    """, (driver_id,))
    driver = cursor.fetchone()
    conn.close()
    return driver


def create_booking(customer_id: int, driver_id: int, route: str, price: int, seats_booked: int = 1):
    """
    Yangi buyurtma yaratish.
    seats_booked bilan tekshiradi va bo'sh joyni shu son bo'yicha kamaytiradi.
    """
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()

    # Haydovchida bo'sh joy borligini tekshirish
    cursor.execute("SELECT available_seats FROM drivers WHERE id = ?", (driver_id,))
    result = cursor.fetchone()


    if result and result[0] >= seats_booked:
        cursor.execute("""
            INSERT INTO bookings (customer_id, driver_id, route, seats_booked, price, status)
            VALUES (?, ?, ?, ?, ?, 'confirmed')
        """, (customer_id, driver_id, route, seats_booked, price))

        # Bo'sh joylar sonini kamaytirish
        cursor.execute("""
            UPDATE drivers SET available_seats = available_seats - ?
            WHERE id = ?
        """, (seats_booked, driver_id))

        booking_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return booking_id

    conn.close()
    return None


def add_rating(booking_id: int, driver_id: int, customer_id: int, rating: int, comment: str = ""):
    """Reyting qo'shish"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO ratings (booking_id, driver_id, customer_id, rating, comment)
        VALUES (?, ?, ?, ?, ?)
    """, (booking_id, driver_id, customer_id, rating, comment))
    conn.commit()
    conn.close()


def get_driver_rating(driver_id: int):
    """Haydovchi reytingini hisoblash"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT AVG(rating), COUNT(rating)
        FROM ratings WHERE driver_id = ?
    """, (driver_id,))
    result = cursor.fetchone()
    conn.close()
    return result if result and result[0] else (0, 0)


def get_statistics():
    """Admin uchun statistika"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()

    # Jami foydalanuvchilar
    cursor.execute("SELECT COUNT(*) FROM users")
    total_users = cursor.fetchone()[0]

    # Jami haydovchilar
    cursor.execute("SELECT COUNT(*) FROM drivers")
    total_drivers = cursor.fetchone()[0]

    # Jami buyurtmalar
    cursor.execute("SELECT COUNT(*) FROM bookings")
    total_bookings = cursor.fetchone()[0]

    # Bugungi buyurtmalar
    cursor.execute("""
        SELECT COUNT(*) FROM bookings
        WHERE DATE(created_at) = DATE('now')
    """)
    today_bookings = cursor.fetchone()[0]

    # Eng faol haydovchi
    cursor.execute("""
        SELECT d.car_model, d.car_number, COUNT(b.id) as trips
        FROM drivers d
        LEFT JOIN bookings b ON d.id = b.driver_id
        GROUP BY d.id
        ORDER BY trips DESC
        LIMIT 1
    """)
    top_driver = cursor.fetchone()

    conn.close()

    return {
        'total_users': total_users,
        'total_drivers': total_drivers,
        'total_bookings': total_bookings,
        'today_bookings': today_bookings,
        'top_driver': top_driver
    }


# --------------------- States ---------------------
class DriverRegistration(StatesGroup):
    car_model = State()
    car_number = State()
    phone = State()
    route = State()
    seats = State()
    price = State()
    departure_time = State()


class BookingProcess(StatesGroup):
    waiting_for_location = State()


class RatingProcess(StatesGroup):
    waiting_for_rating = State()
    waiting_for_comment = State()


# --------------------- Keyboards ---------------------
def get_main_menu():
    """Asosiy menyu"""
    keyboard = [
        [InlineKeyboardButton(text="🚗 Toshkent → Bagʻdod", callback_data="route_tashkent_baghdad")],
        [InlineKeyboardButton(text="🚕 Bagʻdod → Toshkent", callback_data="route_baghdad_tashkent")],
        [InlineKeyboardButton(text="👨‍✈️ Haydovchi", callback_data="driver_menu")],
        [InlineKeyboardButton(text="📊 Mening buyurtmalarim", callback_data="my_bookings")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_driver_menu():
    """Haydovchi menyusi"""
    keyboard = [
        [InlineKeyboardButton(text="➕ Yo'nalish qo'shish", callback_data="add_route")],
        [InlineKeyboardButton(text="📋 Mening yo'nalishlarim", callback_data="my_routes")],
        [InlineKeyboardButton(text="⭐️ Mening reytingim", callback_data="my_rating")],
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_to_main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_route_selection():
    """Yo'nalish tanlash"""
    keyboard = [
        [InlineKeyboardButton(text="Toshkent → Bagʻdod", callback_data="driver_route_tashkent_baghdad")],
        [InlineKeyboardButton(text="Bagʻdod → Toshkent", callback_data="driver_route_baghdad_tashkent")],
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="driver_menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_phone_keyboard():
    """Telefon raqam yuborish tugmasi"""
    keyboard = [[KeyboardButton(text="📱 Telefon raqamni yuborish", request_contact=True)]]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True, one_time_keyboard=True)


def get_location_keyboard():
    """Joylashuv yuborish tugmasi"""
    keyboard = [
        [KeyboardButton(text="📍 Joylashuvni yuborish", request_location=True)],
        [KeyboardButton(text="❌ Bekor qilish")]
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True, one_time_keyboard=True)


def get_rating_keyboard():
    """Reyting tugmalari"""
    keyboard = [
        [
            InlineKeyboardButton(text="⭐️", callback_data="rate_1"),
            InlineKeyboardButton(text="⭐️⭐️", callback_data="rate_2"),
            InlineKeyboardButton(text="⭐️⭐️⭐️", callback_data="rate_3"),
        ],
        [
            InlineKeyboardButton(text="⭐️⭐️⭐️⭐️", callback_data="rate_4"),
            InlineKeyboardButton(text="⭐️⭐️⭐️⭐️⭐️", callback_data="rate_5"),
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --------------------- Bot init ---------------------
logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)
router = Router()


# --------------------- Handlers ---------------------
@router.message(Command("start"))
async def cmd_start(message: Message):
    """Start buyrug'i"""
    user = message.from_user
    add_user(user.id, user.username or "", user.full_name or "")

    await message.answer(
        f"🚖 <b>Assalomu alaykum, {user.first_name}!</b>\n\n"
        "Toshkent ↔️ Bagʻdod taxi botiga xush kelibsiz!\n\n"
        "Quyidagi menyudan kerakli yo'nalishni tanlang:",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    """Admin panel"""
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("❌ Sizda admin huquqi yo'q!")
        return

    stats = get_statistics()

    text = (
        "📊 <b>STATISTIKA</b>\n\n"
        f"👥 Jami foydalanuvchilar: {stats['total_users']}\n"
        f"🚗 Jami haydovchilar: {stats['total_drivers']}\n"
        f"📦 Jami buyurtmalar: {stats['total_bookings']}\n"
        f"📅 Bugungi buyurtmalar: {stats['today_bookings']}\n\n"
    )

    if stats['top_driver']:
        text += (
            f"🏆 <b>Eng faol haydovchi:</b>\n"
            f"🚗 {stats['top_driver'][0]} - {stats['top_driver'][1]}\n"
            f"📊 Safarlar: {stats['top_driver'][2]}"
        )

    await message.answer(text, parse_mode="HTML")


@router.callback_query(F.data.in_(["route_tashkent_baghdad", "route_baghdad_tashkent"]))
async def show_drivers(callback: CallbackQuery):
    """Yo'nalish bo'yicha haydovchilarni ko'rsatish"""
    route = "Toshkent → Bagʻdod" if callback.data == "route_tashkent_baghdad" else "Bagʻdod → Toshkent"
    drivers = get_drivers_by_route(route)


    if not drivers:
        await callback.message.edit_text(
            f"❌ <b>{route}</b> yo'nalishida hozircha haydovchilar yo'q.\n\n"
            "Keyinroq qayta urinib ko'ring.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_to_main")]
            ]),
            parse_mode="HTML"
        )
        return

    text = f"🚖 <b>{route}</b>\n\n" + "Mavjud haydovchilar:\n\n"
    keyboard = []

    for driver in drivers:
        driver_id, car_model, car_number, phone, seats, price, departure = driver
        avg_rating, rating_count = get_driver_rating(driver_id)
        rating_text = f"⭐️ {avg_rating:.1f} ({rating_count})" if rating_count > 0 else "Yangi"

        text += (
            f"🚗 <b>{car_model}</b> - {car_number}\n"
            f"📞 {phone}\n"
            f"💺 {seats} joy bo'sh\n"
            f"💰 {price:,} so'm\n"
            f"🕐 {departure}\n"
            f"⭐️ {rating_text}\n"
            f"{'─' * 30}\n\n"
        )

        keyboard.append([InlineKeyboardButton(
            text=f"🚗 {car_model} - {seats} joy - {price:,} so'm",
            callback_data=f"book_{driver_id}"
        )])

    keyboard.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_to_main")])

    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("book_"))
async def book_driver(callback: CallbackQuery):
    """Haydovchini tanlash va yo'lovchilar sonini so'rash"""
    driver_id = int(callback.data.split("_")[1])
    driver = get_driver_by_id(driver_id)

    if not driver:
        await callback.answer("❌ Haydovchi topilmadi!", show_alert=True)
        return

    _, driver_user_id, car_model, car_number, phone, route, seats, price, departure = driver

    if seats <= 0:
        await callback.answer("❌ Bo'sh joylar qolmagan!", show_alert=True)
        return

    # route_key: short key to include in callback_data (so we don't include whole route text)
    route_key = "tashkent_bagdod" if "Toshkent" in route else "bagdad_tashkent"

    await callback.message.edit_text(
        f"🚖 <b>Taxi ma'lumotlari</b>\n\n"
        f"🚗 Mashina: {car_model}\n"
        f"🔢 Raqam: {car_number}\n"
        f"📞 Telefon: {phone}\n"
        f"📍 Yo'nalish: {route}\n"
        f"💺 Bo'sh joylar: {seats}\n"
        f"💰 Narx: {price:,} so'm\n"
        f"🕐 Chiqish vaqti: {departure}\n\n"
        f"Yo'lovchilar sonini tanlang 👇",
        reply_markup=get_seat_selection_keyboard(driver_id, route_key),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("confirm_book_"))
async def confirm_booking(callback: CallbackQuery):
    """Joy sonini tanlagandan keyin band qilish"""
    parts = callback.data.split("_")
    # expected: ["confirm","book","{driver_id}","{seats or 'more'}","{route_key}"]
    if len(parts) < 5:
        await callback.answer("❌ Noto'g'ri so'rov!", show_alert=True)
        return

    try:
        driver_id = int(parts[2])
    except ValueError:
        await callback.answer("❌ Noto'g'ri haydovchi ID!", show_alert=True)
        return

    seat_token = parts[3]  # '1','2','3','4' yoki 'more'
    route_key = parts[4]

    # seats_booked: agar 'more' bo'lsa katta son deb qabul qilamiz (masalan 5)
    if seat_token == "more":
        seats_booked = 5
    else:
        try:
            seats_booked = int(seat_token)
        except ValueError:
            seats_booked = 1

    driver = get_driver_by_id(driver_id)
    if not driver:
        await callback.answer("❌ Haydovchi topilmadi!", show_alert=True)
        return

    _, driver_user_id, car_model, car_number, phone, route_text, available_seats, price, departure = driver

    # Tekshir: etarli joy bormi?
    if available_seats < seats_booked:
        await callback.answer("❌ Yetarli joy yo'q!", show_alert=True)
        return


    # Booking yaratish (seats_booked bilan)
    booking_id = create_booking(callback.from_user.id, driver_id, route_text, price, seats_booked)
    if not booking_id:
        await callback.answer("❌ Bo'sh joyni aniqlashda xato!", show_alert=True)
        return

    # Mijozga xabar — matn va joylashuv yuborish tugmasi qoladi
    text = (
        f"✅ <b>Joy muvaffaqiyatli band qilindi!</b>\n\n"
        f"🚗 Mashina: {car_model} - {car_number}\n"
        f"📞 Haydovchi: {phone}\n"
        f"📍 Yo'nalish: {route_text}\n"
        f"💺 Band qilingan o'rinlar: {seats_booked}\n"
        f"💰 Narx (bir kishi uchun): {price:,} so'm\n"
        f"🕐 Chiqish: {departure}\n\n"
        f"Haydovchi siz bilan bog'lanadi. Yaxshi yo'l!\n\n"
        f"Agar kerak bo‘lsa, joylashuvingizni yuborishingiz mumkin 👇"
    )

    reply_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📍 Joylashuvni yuborish", callback_data=f"send_location_{driver_id}")],
        [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main")]
    ])

    # Matn + tugmalarni yangilash
    await callback.message.edit_text(text, reply_markup=reply_kb, parse_mode="HTML")

    # Haydovchiga xabar
    customer = callback.from_user
    try:
        await bot.send_message(
            driver_user_id,
            f"📩 <b>Sizga yangi mijoz qo'shildi!</b>\n\n"
            f"👤 Mijoz: {customer.full_name}\n"
            f"📞 Telegram: @{customer.username if customer.username else 'Yoq'}\n"
            f"📍 Yo'nalish: {route_text}\n"
            f"💺 Band qilingan o'rinlar: {seats_booked}\n"
            f"💰 Narx (bir kishi): {price:,} so'm\n\n"
            f"Mijoz bilan bog'laning!",
            parse_mode="HTML"
        )
    except Exception as e:
        logging.error(f"Haydovchiga xabar yuborishda xato: {e}")

    await callback.answer("✅ Joy band qilindi!", show_alert=True)

    # Safar tugagandan keyin reyting so'rash (demo uchun 5 soniyadan keyin)
    await asyncio.sleep(5)
    await bot.send_message(
        callback.from_user.id,
        f"🚗 <b>Sizning safaringiz tugadi!</b>\n\n"
        f"Haydovchiga baho bering:",
        reply_markup=get_rating_keyboard(),
        parse_mode="HTML"
    )


@router.callback_query(F.data.startswith("send_location_"))
async def request_location(callback: CallbackQuery, state: FSMContext):
    """Joylashuv so'rash"""
    # send_location_{driver_id}
    parts = callback.data.split("_")
    if len(parts) < 3:
        await callback.answer("❌ Noto'g'ri so'rov!", show_alert=True)
        return

    try:
        driver_id = int(parts[2])
    except ValueError:
        await callback.answer("❌ Noto'g'ri haydovchi ID!", show_alert=True)
        return

    await state.update_data(driver_id=driver_id)
    await state.set_state(BookingProcess.waiting_for_location)

    await callback.message.answer(
        "📍 Iltimos, joylashuvingizni yuboring:",
        reply_markup=get_location_keyboard()
    )
    await callback.answer()


@router.message(BookingProcess.waiting_for_location, F.location)
async def receive_location(message: Message, state: FSMContext):
    """Joylashuvni qabul qilish"""
    data = await state.get_data()
    driver_id = data.get('driver_id')
    driver = get_driver_by_id(driver_id)

    if driver:
        _, driver_user_id, car_model, _, _, _, _, _, _ = driver

        # Haydovchiga joylashuvni yuborish
        try:
            await bot.send_location(
                driver_user_id,
                latitude=message.location.latitude,
                longitude=message.location.longitude
            )
            await bot.send_message(
                driver_user_id,
                f"📍 Mijoz joylashuvini yubordi!\n"
                f"👤 {message.from_user.full_name}"
            )
        except Exception as e:
            logging.error(f"Joylashuvni yuborishda xato: {e}")


    await message.answer(
        "✅ Joylashuv haydovchiga yuborildi!",
        reply_markup=ReplyKeyboardRemove()
    )
    await message.answer(
        "Yana nima qilishni xohlaysiz?",
        reply_markup=get_main_menu()
    )
    await state.clear()


@router.message(BookingProcess.waiting_for_location, F.text == "❌ Bekor qilish")
async def cancel_location(message: Message, state: FSMContext):
    """Joylashuv yuborishni bekor qilish"""
    await message.answer(
        "❌ Bekor qilindi",
        reply_markup=ReplyKeyboardRemove()
    )
    await message.answer(
        "Bosh menyu:",
        reply_markup=get_main_menu()
    )
    await state.clear()


@router.callback_query(F.data.startswith("rate_"))
async def receive_rating(callback: CallbackQuery, state: FSMContext):
    """Reytingni qabul qilish"""
    rating = int(callback.data.split("_")[1])
    await state.update_data(rating=rating)

    await callback.message.edit_text(
        f"⭐️ Siz {rating} yulduz berdingiz!\n\n"
        f"Izoh qoldiring (yoki /skip yozing):",
        parse_mode="HTML"
    )
    await state.set_state(RatingProcess.waiting_for_comment)
    await callback.answer()


@router.message(RatingProcess.waiting_for_comment)
async def receive_comment(message: Message, state: FSMContext):
    """Izohni qabul qilish"""
    data = await state.get_data()
    rating = data.get('rating', 5)
    comment = message.text if message.text != "/skip" else ""

    await message.answer(
        f"✅ Rahmat! Sizning fikringiz qabul qilindi.\n\n"
        f"⭐️ Baho: {rating}/5\n"
        f"💬 Izoh: {comment if comment else 'Yoq'}",
        reply_markup=get_main_menu()
    )
    await state.clear()


@router.callback_query(F.data == "driver_menu")
async def driver_menu(callback: CallbackQuery):
    """Haydovchi menyusi"""
    await callback.message.edit_text(
        "👨‍✈️ <b>Haydovchi paneli</b>\n\n"
        "Quyidagi amallardan birini tanlang:",
        reply_markup=get_driver_menu(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "add_route")
async def start_driver_registration(callback: CallbackQuery, state: FSMContext):
    """Haydovchi ro'yxatdan o'tish boshlash"""
    await callback.message.edit_text(
        "🚗 <b>Yo'nalish qo'shish</b>\n\n"
        "Yo'nalishni tanlang:",
        reply_markup=get_route_selection(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("driver_route_"))
async def select_driver_route(callback: CallbackQuery, state: FSMContext):
    """Yo'nalishni tanlash"""
    if callback.data == "driver_route_tashkent_farg'ona":
        route = "Toshkent → Farg'ona"
    elif callback.data == "driver_route_farg'ona_tashkent":
        route = "Farg'ona → Toshkent"
    else:
        route = "Noma’lum yo‘nalish"

    await state.update_data(route=route)
    await state.set_state(DriverRegistration.car_model)

    await callback.message.edit_text(
        f"📍 Yo'nalish: <b>{route}</b>\n\n"
        f"🚗 Mashina modelini kiriting:\n"
        f"(Masalan: Nexia 3, Cobalt, Gentra)",
        parse_mode="HTML"
    )
    await callback.answer()


@router.message(DriverRegistration.car_model)
async def get_car_model(message: Message, state: FSMContext):
    """Mashina modelini olish"""
    await state.update_data(car_model=message.text)
    await state.set_state(DriverRegistration.car_number)
    await message.answer("🔢 Mashina raqamini kiriting:\n(Masalan: 01 A 123 BC)")


@router.message(DriverRegistration.car_number)
async def get_car_number(message: Message, state: FSMContext):
    """Mashina raqamini olish"""
    await state.update_data(car_number=message.text)
    await state.set_state(DriverRegistration.phone)
    await message.answer(
        "📱 Telefon raqamingizni yuboring:",
        reply_markup=get_phone_keyboard()
    )


@router.message(DriverRegistration.phone, F.contact)
async def get_phone(message: Message, state: FSMContext):
    """Telefon raqamni olish"""
    phone = message.contact.phone_number
    await state.update_data(phone=phone)
    update_user_phone(message.from_user.id, phone)
    await state.set_state(DriverRegistration.seats)
    await message.answer(
        "💺 Nechta o'rin bor?\n(Masalan: 4)",
        reply_markup=ReplyKeyboardRemove()
    )


@router.message(DriverRegistration.seats)
async def get_seats(message: Message, state: FSMContext):
    """O'rinlar sonini olish"""
    try:
        seats = int(message.text)
        if seats < 1 or seats > 20:
            await message.answer("❌ Noto'g'ri qiymat! 1 dan 20 gacha son kiriting.")
            return
        await state.update_data(seats=seats)
        await state.set_state(DriverRegistration.price)
        await message.answer("💰 Narxni kiriting (so'mda):\n(Masalan: 60000)")
    except ValueError:
        await message.answer("❌ Iltimos, faqat raqam kiriting!")


@router.message(DriverRegistration.price)
async def get_price(message: Message, state: FSMContext):
    """Narxni olish"""
    try:
        price = int(message.text)
        if price < 1000:
            await message.answer("❌ Narx juda kam! Qaytadan kiriting.")
            return
        await state.update_data(price=price)
        await state.set_state(DriverRegistration.departure_time)
        await message.answer("🕐 Chiqish vaqtini kiriting:\n(Masalan: 09:00, Ertaga 14:00)")
    except ValueError:
        await message.answer("❌ Iltimos, faqat raqam kiriting!")


@router.message(DriverRegistration.departure_time)
async def get_departure_time(message: Message, state: FSMContext):
    """Chiqish vaqtini olish va ro'yxatdan o'tishni yakunlash"""
    await state.update_data(departure_time=message.text)
    data = await state.get_data()

    # Ma'lumotlarni saqlash
    success = add_driver(
        user_id=message.from_user.id,
        car_model=data['car_model'],
        car_number=data['car_number'],
        phone=data['phone'],
        route=data['route'],
        total_seats=data['seats'],
        price=data['price'],
        departure_time=data['departure_time']
    )

    if success:
        await message.answer(
            f"✅ <b>Yo'nalish muvaffaqiyatli qo'shildi!</b>\n\n"
            f"📍 Yo'nalish: {data['route']}\n"
            f"🚗 Mashina: {data['car_model']} - {data['car_number']}\n"
            f"📞 Telefon: {data['phone']}\n"
            f"💺 O'rinlar: {data['seats']}\n"
            f"💰 Narx: {data['price']:,} so'm\n"
            f"🕐 Chiqish: {data['departure_time']}\n\n"
            f"Mijozlar sizni ko'rishadi!",
            reply_markup=get_main_menu(),
            parse_mode="HTML"
        )
    else:
        await message.answer(
            "❌ Xatolik yuz berdi! Siz allaqachon ro'yxatdan o'tgansiz.\n"
            "Yangi yo'nalish qo'shish uchun avval eskisini o'chiring.",
            reply_markup=get_main_menu()
        )

    await state.clear()


@router.callback_query(F.data == "back_to_main")
async def back_to_main(callback: CallbackQuery):
    """Bosh menyuga qaytish"""
    await callback.message.edit_text(
        "🏠 <b>Bosh menyu</b>\n\n"
        "Quyidagi menyudan kerakli yo'nalishni tanlang:",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "my_bookings")
async def show_my_bookings(callback: CallbackQuery):
    """Foydalanuvchi buyurtmalari"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT b.id, d.car_model, d.car_number, b.route, b.price, b.created_at, b.status
        FROM bookings b
        JOIN drivers d ON b.driver_id = d.id
        WHERE b.customer_id = ?
        ORDER BY b.created_at DESC
        LIMIT 10
    """, (callback.from_user.id,))
    bookings = cursor.fetchall()
    conn.close()


    if not bookings:
        await callback.message.edit_text(
            "📋 Sizda hali buyurtmalar yo'q.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_to_main")]
            ])
        )
        return

    text = "📋 <b>Mening buyurtmalarim:</b>\n\n"
    for booking in bookings:
        booking_id, car_model, car_number, route, price, created_at, status = booking
        status_emoji = "✅" if status == "confirmed" else "⏳"
        text += (
            f"{status_emoji} <b>#{booking_id}</b>\n"
            f"🚗 {car_model} - {car_number}\n"
            f"📍 {route}\n"
            f"💰 {price:,} so'm\n"
            f"📅 {created_at[:16]}\n"
            f"{'─' * 30}\n\n"
        )

    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_to_main")]
        ]),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "my_routes")
async def show_my_routes(callback: CallbackQuery):
    """Haydovchi yo'nalishlari"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, car_model, car_number, route, available_seats, total_seats,
               price, departure_time, is_active
        FROM drivers
        WHERE user_id = ?
    """, (callback.from_user.id,))
    routes = cursor.fetchall()
    conn.close()

    if not routes:
        await callback.message.edit_text(
            "📋 Sizda hali yo'nalishlar yo'q.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="➕ Yo'nalish qo'shish", callback_data="add_route")],
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data="driver_menu")]
            ])
        )
        return

    text = "📋 <b>Mening yo'nalishlarim:</b>\n\n"
    for route in routes:
        route_id, car_model, car_number, route_name, avail, total, price, departure, active = route
        status = "🟢 Faol" if active else "🔴 Nofaol"
        text += (
            f"{status} <b>#{route_id}</b>\n"
            f"🚗 {car_model} - {car_number}\n"
            f"📍 {route_name}\n"
            f"💺 {avail}/{total} joy bo'sh\n"
            f"💰 {price:,} so'm\n"
            f"🕐 {departure}\n"
            f"{'─' * 30}\n\n"
        )

    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Yo'nalish qo'shish", callback_data="add_route")],
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="driver_menu")]
        ]),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "my_rating")
async def show_my_rating(callback: CallbackQuery):
    """Haydovchi reytingi"""
    conn = sqlite3.connect("taxi_bot.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM drivers WHERE user_id = ?", (callback.from_user.id,))
    result = cursor.fetchone()

    if not result:
        await callback.message.edit_text(
            "❌ Siz hali haydovchi sifatida ro'yxatdan o'tmagansiz.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data="driver_menu")]
            ])
        )
        conn.close()
        return

    driver_id = result[0]
    avg_rating, rating_count = get_driver_rating(driver_id)

    # So'nggi sharhlar
    cursor.execute("""
        SELECT r.rating, r.comment, r.created_at, u.full_name
        FROM ratings r
        JOIN users u ON r.customer_id = u.user_id
        WHERE r.driver_id = ?
        ORDER BY r.created_at DESC
        LIMIT 5
    """, (driver_id,))
    reviews = cursor.fetchall()
    conn.close()

    text = f"⭐️ <b>Sizning reytingingiz</b>\n\n"


    if rating_count > 0:
        stars = "⭐️" * int(avg_rating)
        text += f"{stars} {avg_rating:.1f}/5.0\n"
        text += f"📊 Jami baholar: {rating_count}\n\n"

        if reviews:
            text += "<b>So'nggi sharhlar:</b>\n\n"
            for review in reviews:
                rating, comment, created_at, customer_name = review
                stars = "⭐️" * rating
                text += f"{stars} {rating}/5\n"
                text += f"👤 {customer_name}\n"
                if comment:
                    text += f"💬 {comment}\n"
                text += f"📅 {created_at[:16]}\n"
                text += f"{'─' * 30}\n\n"
    else:
        text += "Sizga hali baho berilmagan.\n"

    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="driver_menu")]
        ]),
        parse_mode="HTML"
    )
    await callback.answer()


async def main():
    """Botni ishga tushirish"""
    init_db()
    dp.include_router(router)

    # Botni ishga tushirish
    await bot.delete_webhook(drop_pending_updates=True)
    logging.info("Bot ishga tushdi!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
