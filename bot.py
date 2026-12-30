import asyncio, os, sqlite3, logging, io
from datetime import datetime
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
import qrcode

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
CARD_NUMBER = os.getenv("CARD_NUMBER", "").strip()
CARD_HOLDER = os.getenv("CARD_HOLDER", "").strip()
SUPPORT = os.getenv("SUPPORT_USERNAME", "@Jo_mosavi200").strip()
DB = os.getenv("DATABASE_PATH", "nox.sqlite3")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Copy .env.example to .env and set your token.")

logging.basicConfig(level=logging.INFO)
bot = Bot(TOKEN)
dp = Dispatcher()

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL,
            title TEXT NOT NULL, description TEXT DEFAULT '', price INTEGER NOT NULL,
            active INTEGER DEFAULT 1)""")
        c.execute("""CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            username TEXT, product_id INTEGER, product_title TEXT, price INTEGER,
            status TEXT DEFAULT 'awaiting_receipt', receipt_file_id TEXT,
            created_at TEXT, connection_link TEXT)""")

def money(n):
    return f"{int(n):,} تومان"

def is_admin(uid):
    return uid == ADMIN_ID

def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 خرید اشتراک", callback_data="shop")],
        [InlineKeyboardButton(text="📦 سفارش‌های من", callback_data="myorders")],
        [InlineKeyboardButton(text="🆘 پشتیبانی", url="https://t.me/" + SUPPORT.lstrip("@"))]
    ])

def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ افزودن پلن", callback_data="admin_add")],
        [InlineKeyboardButton(text="📋 مدیریت پلن‌ها", callback_data="admin_products")],
        [InlineKeyboardButton(text="🧾 سفارش‌های در انتظار", callback_data="admin_orders")],
        [InlineKeyboardButton(text="🏠 منوی مشتری", callback_data="home")]
    ])

class AddProduct(StatesGroup):
    category = State()
    title = State()
    description = State()
    price = State()

class Deliver(StatesGroup):
    link = State()

@dp.message(CommandStart())
async def start(m: Message):
    init_db()
    await m.answer(
        "🖤💜 به فروشگاه NOX | VPN خوش اومدی\n\n"
        "اشتراک حجمی یا نامحدودت رو انتخاب کن:",
        reply_markup=main_kb()
    )

@dp.message(Command("id"))
async def show_id(m: Message):
    await m.answer(f"شناسه عددی تلگرام شما: `{m.from_user.id}`", parse_mode="Markdown")

@dp.message(Command("admin"))
async def admin_cmd(m: Message):
    if not is_admin(m.from_user.id):
        return
    await m.answer("پنل مدیریت NOX | VPN", reply_markup=admin_kb())

@dp.callback_query(F.data == "home")
async def home(c: CallbackQuery):
    await c.message.answer("منوی اصلی NOX | VPN", reply_markup=main_kb())
    await c.answer()

@dp.callback_query(F.data == "shop")
async def shop(c: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 اشتراک حجمی", callback_data="cat:حجمی")],
        [InlineKeyboardButton(text="♾ اشتراک نامحدود", callback_data="cat:نامحدود")],
        [InlineKeyboardButton(text="↩️ بازگشت", callback_data="home")]
    ])
    await c.message.edit_text("نوع اشتراک رو انتخاب کن:", reply_markup=kb)
    await c.answer()

@dp.callback_query(F.data.startswith("cat:"))
async def category(c: CallbackQuery):
    cat = c.data.split(":", 1)[1]
    with db() as con:
        rows = con.execute("SELECT * FROM products WHERE active=1 AND category=? ORDER BY id DESC", (cat,)).fetchall()
    if not rows:
        await c.answer("فعلاً پلنی در این دسته ثبت نشده.", show_alert=True)
        return
    b = InlineKeyboardBuilder()
    for p in rows:
        b.button(text=f"{p['title']} — {money(p['price'])}", callback_data=f"buy:{p['id']}")
    b.button(text="↩️ بازگشت", callback_data="shop")
    b.adjust(1)
    await c.message.edit_text(f"پلن‌های {cat}:", reply_markup=b.as_markup())
    await c.answer()

@dp.callback_query(F.data.startswith("buy:"))
async def buy(c: CallbackQuery):
    pid = int(c.data.split(":")[1])
    with db() as con:
        p = con.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone()
        if not p:
            await c.answer("این پلن در دسترس نیست.", show_alert=True); return
        cur = con.execute("""INSERT INTO orders(user_id,username,product_id,product_title,price,status,created_at)
            VALUES(?,?,?,?,?,'awaiting_receipt',?)""",
            (c.from_user.id, c.from_user.username or "", p["id"], p["title"], p["price"], datetime.now().isoformat(timespec="seconds")))
        oid = cur.lastrowid
    card_text = f"\n💳 شماره کارت: {CARD_NUMBER}" if CARD_NUMBER else "\n💳 اطلاعات کارت هنوز توسط مدیر تنظیم نشده است."
    holder = f"\n👤 به نام: {CARD_HOLDER}" if CARD_HOLDER else ""
    await c.message.answer(
        f"✅ سفارش شماره #{oid} ثبت شد.\n\n"
        f"📦 پلن: {p['title']}\n💰 مبلغ: {money(p['price'])}\n"
        f"{card_text}{holder}\n\n"
        "پس از پرداخت، تصویر رسید را همین‌جا ارسال کن. سفارش پس از بررسی مدیر تأیید می‌شود."
    )
    await c.answer("سفارش ثبت شد.")

@dp.message(F.photo)
async def receipt(m: Message):
    with db() as con:
        order = con.execute("SELECT * FROM orders WHERE user_id=? AND status='awaiting_receipt' ORDER BY id DESC LIMIT 1", (m.from_user.id,)).fetchone()
        if not order:
            await m.answer("سفارش بازی برای دریافت رسید پیدا نشد. ابتدا از منوی خرید، سفارش ثبت کن.")
            return
        fid = m.photo[-1].file_id
        con.execute("UPDATE orders SET receipt_file_id=?, status='pending_review' WHERE id=?", (fid, order["id"]))
    uname = "@" + m.from_user.username if m.from_user.username else "بدون یوزرنیم"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ تأیید و دریافت لینک", callback_data=f"approve:{order['id']}"),
         InlineKeyboardButton(text="❌ رد رسید", callback_data=f"reject:{order['id']}")]
    ])
    caption = (f"🧾 رسید جدید — سفارش #{order['id']}\n"
               f"مشتری: {m.from_user.full_name} ({uname})\n"
               f"شناسه: {m.from_user.id}\n"
               f"پلن: {order['product_title']}\nمبلغ: {money(order['price'])}")
    await bot.send_photo(ADMIN_ID, fid, caption=caption, reply_markup=kb)
    await m.answer("رسید دریافت شد و برای بررسی مدیر ارسال شد. لطفاً منتظر تأیید بمان.")

@dp.callback_query(F.data.startswith("approve:"))
async def approve(c: CallbackQuery, state: FSMContext):
    if not is_admin(c.from_user.id):
        await c.answer("دسترسی ندارید.", show_alert=True); return
    oid = int(c.data.split(":")[1])
    with db() as con:
        order = con.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not order or order["status"] != "pending_review":
        await c.answer("این سفارش در انتظار بررسی نیست.", show_alert=True); return
    await state.set_state(Deliver.link)
    await state.update_data(order_id=oid, customer_id=order["user_id"])
    await c.message.answer(f"لینک اتصال VPN برای سفارش #{oid} را ارسال کن. ربات QR Code را از روی لینک می‌سازد.")
    await c.answer("در انتظار لینک اتصال")

@dp.message(Deliver.link)
async def deliver_link(m: Message, state: FSMContext):
    if not is_admin(m.from_user.id):
        return
    link = (m.text or "").strip()
    if not link or "://" not in link:
        await m.answer("لطفاً لینک کامل اتصال را بفرست؛ باید شامل :// باشد.")
        return
    data = await state.get_data()
    oid, customer_id = data["order_id"], data["customer_id"]
    with db() as con:
        con.execute("UPDATE orders SET status='approved', connection_link=? WHERE id=?", (link, oid))
    qr = qrcode.make(link)
    bio = io.BytesIO()
    qr.save(bio, format="PNG")
    bio.seek(0)
    await bot.send_message(customer_id, f"🎉 پرداخت سفارش #{oid} تأیید شد!\n\n🔗 لینک اتصال:\n`{link}`", parse_mode="Markdown")
    await bot.send_photo(customer_id, BufferedInputFile(bio.getvalue(), filename=f"NOX-QR-{oid}.png"),
                         caption="📲 QR Code اختصاصی اتصال شما")
    await m.answer(f"✅ سفارش #{oid} تأیید شد و لینک و QR برای مشتری ارسال شد.")
    await state.clear()

@dp.callback_query(F.data.startswith("reject:"))
async def reject(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer("دسترسی ندارید.", show_alert=True); return
    oid = int(c.data.split(":")[1])
    with db() as con:
        order = con.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if order:
            con.execute("UPDATE orders SET status='rejected' WHERE id=?", (oid,))
    if order:
        await bot.send_message(order["user_id"], f"❌ رسید سفارش #{oid} تأیید نشد. لطفاً با پشتیبانی {SUPPORT} تماس بگیر.")
    await c.message.answer(f"رسید سفارش #{oid} رد شد.")
    await c.answer()

@dp.callback_query(F.data == "myorders")
async def myorders(c: CallbackQuery):
    with db() as con:
        rows = con.execute("SELECT id,product_title,price,status,created_at FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (c.from_user.id,)).fetchall()
    if not rows:
        text = "هنوز سفارشی ثبت نکردی."
    else:
        labels = {"awaiting_receipt":"در انتظار رسید", "pending_review":"در انتظار تأیید", "approved":"تأیید و تحویل شده", "rejected":"رد شده"}
        text = "📦 سفارش‌های اخیر شما:\n\n" + "\n\n".join(
            f"#{r['id']} — {r['product_title']}\n{money(r['price'])} | {labels.get(r['status'],r['status'])}\n{r['created_at']}"
            for r in rows)
    await c.message.answer(text, reply_markup=main_kb())
    await c.answer()

@dp.callback_query(F.data == "admin_add")
async def admin_add(c: CallbackQuery, state: FSMContext):
    if not is_admin(c.from_user.id):
        await c.answer("دسترسی ندارید.", show_alert=True); return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="حجمی", callback_data="newcat:حجمی"),
         InlineKeyboardButton(text="نامحدود", callback_data="newcat:نامحدود")]
    ])
    await state.set_state(AddProduct.category)
    await c.message.answer("دسته پلن جدید را انتخاب کن:", reply_markup=kb)
    await c.answer()

@dp.callback_query(F.data.startswith("newcat:"))
async def newcat(c: CallbackQuery, state: FSMContext):
    if not is_admin(c.from_user.id): return
    await state.update_data(category=c.data.split(":",1)[1])
    await state.set_state(AddProduct.title)
    await c.message.answer("نام پلن را بفرست؛ مثال: نامحدود یک‌ماهه / ۳ کاربر")
    await c.answer()

@dp.message(AddProduct.title)
async def product_title(m: Message, state: FSMContext):
    await state.update_data(title=m.text.strip())
    await state.set_state(AddProduct.description)
    await m.answer("توضیحات پلن را بفرست (یا - برای بدون توضیحات).")

@dp.message(AddProduct.description)
async def product_desc(m: Message, state: FSMContext):
    await state.update_data(description="" if m.text.strip()=="-" else m.text.strip())
    await state.set_state(AddProduct.price)
    await m.answer("قیمت را فقط به تومان و به عدد بفرست.")

@dp.message(AddProduct.price)
async def product_price(m: Message, state: FSMContext):
    try:
        price = int(m.text.replace(",","").replace("٬","").strip())
        if price <= 0: raise ValueError()
    except Exception:
        await m.answer("قیمت معتبر نیست؛ فقط عدد مثبت به تومان بفرست.")
        return
    d = await state.get_data()
    with db() as con:
        con.execute("INSERT INTO products(category,title,description,price) VALUES(?,?,?,?)",
                    (d["category"], d["title"], d["description"], price))
    await state.clear()
    await m.answer("✅ پلن با موفقیت اضافه شد.", reply_markup=admin_kb())

@dp.callback_query(F.data == "admin_products")
async def admin_products(c: CallbackQuery):
    if not is_admin(c.from_user.id): await c.answer("دسترسی ندارید.", show_alert=True); return
    with db() as con:
        rows = con.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    if not rows:
        await c.message.answer("هنوز پلنی ثبت نشده."); await c.answer(); return
    b = InlineKeyboardBuilder()
    for p in rows:
        b.button(text=f"🗑 غیرفعال‌کردن #{p['id']} — {p['title']}", callback_data=f"delprod:{p['id']}")
    b.adjust(1)
    await c.message.answer("پلن‌ها (با انتخاب هر مورد، از فروش خارج می‌شود):", reply_markup=b.as_markup())
    await c.answer()

@dp.callback_query(F.data.startswith("delprod:"))
async def del_product(c: CallbackQuery):
    if not is_admin(c.from_user.id): await c.answer("دسترسی ندارید.", show_alert=True); return
    pid = int(c.data.split(":")[1])
    with db() as con:
        con.execute("UPDATE products SET active=0 WHERE id=?", (pid,))
    await c.message.answer("پلن از فهرست فروش خارج شد.")
    await c.answer()

@dp.callback_query(F.data == "admin_orders")
async def admin_orders(c: CallbackQuery):
    if not is_admin(c.from_user.id): await c.answer("دسترسی ندارید.", show_alert=True); return
    with db() as con:
        rows = con.execute("SELECT id,user_id,product_title,price,status FROM orders WHERE status IN ('pending_review','awaiting_receipt') ORDER BY id DESC LIMIT 20").fetchall()
    if not rows:
        await c.message.answer("سفارش در انتظار وجود ندارد.")
    else:
        await c.message.answer("\n\n".join(
            f"#{r['id']} | کاربر {r['user_id']}\n{r['product_title']} — {money(r['price'])}\nوضعیت: {r['status']}"
            for r in rows))
    await c.answer()

async def main():
    init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
