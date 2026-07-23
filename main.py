import logging
import sqlite3
import re
import os
import aiohttp
import io
from aiohttp import web
from pypdf import PdfReader
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
import asyncio

# إعداد السجلات
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# ================= الإعدادات الأساسية =================
TOKEN = "8211947003:AAGTH9y4w5nUhkDHynLcrvAWbcioeapiGz4"
ADMIN_ID = 1683289084
WALLET_ID = "107117163cf0a37a101368c97757028e"
SHAMCASH_API_TOKEN = "sk_a897445f9f116c1b7df7b421339149459b289288cf90c6c915762f61bd83d1ba"
SHAMCASH_API_URL = f"https://api-shamcash.com/api/v1/wallets/shamcash/{WALLET_ID}/transactions"

# أسعار الفئات بالليرة السورية
PRICES = {
    "5G": 70,
    "10G": 140,
    "20G": 250,
    "30G": 300,
    "50G": 450,
    "100G": 750
}
# =====================================================

# إعداد قاعدة البيانات
def init_db():
    conn = sqlite3.connect('shop.db')
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS cards
                      (id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT, username TEXT, password TEXT, is_sold INTEGER DEFAULT 0)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS users
                      (user_id INTEGER PRIMARY KEY, balance REAL DEFAULT 0.0)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS transactions
                      (transaction_id TEXT PRIMARY KEY, user_id INTEGER, amount REAL)''')
    conn.commit()
    conn.close()

# دالة التحقق من شام كاش
async def verify_sham_cash_transaction(tx_id: str):
    headers = {
        "Authorization": f"Bearer {SHAMCASH_API_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(SHAMCASH_API_URL, headers=headers, timeout=15) as response:
                if response.status == 200:
                    data = await response.json()
                    transactions = data if isinstance(data, list) else data.get("data", data.get("transactions", []))
                    for tx in transactions:
                        t_id = str(tx.get("id", tx.get("tranId", tx.get("transaction_id", ""))))
                        if t_id == str(tx_id):
                            amount = float(tx.get("amount", 0))
                            return {"status": True, "amount": amount}
    except Exception as e:
        print(f"Connection Exception: {e}")
    
    return {"status": False, "amount": 0}

# أوامر البوت
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    
    conn = sqlite3.connect('shop.db')
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO users (user_id, balance) VALUES (?, 0.0)", (user_id,))
    conn.commit()
    conn.close()

    keyboard = [
        [InlineKeyboardButton("🛒 شراء بطاقة", callback_data="buy_menu")],
        [InlineKeyboardButton("💳 محفظتي ومعلوماتي", callback_data="my_wallet"), InlineKeyboardButton("➕ شحن الرصيد", callback_data="topup_menu")]
    ]
    
    if user_id == ADMIN_ID:
        keyboard.insert(0, [InlineKeyboardButton("👑 لوحة تحكم المشرف (Admin)", callback_data="admin_panel")])
        welcome_text = f"أهلاً بك يا قيصر 👑\nلديك صلاحيات المشرف بالإضافة إلى حسابك كمستخدم في المتجر:"
    else:
        welcome_text = f"أهلاً بك يا {user.first_name} في متجر شبكة الإنترنت 🌐\nاختر من القائمة أدناه:"

    if update.callback_query:
        await update.callback_query.edit_message_text(welcome_text, reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update.message.reply_text(welcome_text, reply_markup=InlineKeyboardMarkup(keyboard))

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    user_id = user.id
    data = query.data

    conn = sqlite3.connect('shop.db')
    cursor = conn.cursor()

    if data == "admin_panel" and user_id == ADMIN_ID:
        stats_text = "📊 *إحصائيات ومخزون البطاقات:*\n\n"
        for cat in PRICES.keys():
            cursor.execute("SELECT COUNT(*) FROM cards WHERE category = ? AND is_sold = 0", (cat,))
            avail = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM cards WHERE category = ? AND is_sold = 1", (cat,))
            sold = cursor.fetchone()[0]
            stats_text += f"📦 فئة {cat}: متوفر ({avail}) | مباع ({sold})\n"
        
        stats_text += "\n💡 *لإضافة بطاقات:* اختر الفئة من الأزرار أدناه ثم أرسل ملف الـ PDF الخاص بها."

        keyboard = [
            [InlineKeyboardButton("📥 رفع PDF لفئة 5G", callback_data="set_pdf_5G"), InlineKeyboardButton("📥 رفع PDF لفئة 10G", callback_data="set_pdf_10G")],
            [InlineKeyboardButton("📥 رفع PDF لفئة 20G", callback_data="set_pdf_20G"), InlineKeyboardButton("📥 رفع PDF لفئة 30G", callback_data="set_pdf_30G")],
            [InlineKeyboardButton("📥 رفع PDF لفئة 50G", callback_data="set_pdf_50G"), InlineKeyboardButton("📥 رفع PDF لفئة 100G", callback_data="set_pdf_100G")],
            [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]
        ]
        await query.edit_message_text(stats_text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

    elif data.startswith("set_pdf_") and user_id == ADMIN_ID:
        cat_target = data.replace("set_pdf_", "")
        context.user_data['target_pdf_category'] = cat_target
        keyboard = [[InlineKeyboardButton("🔙 لوحة التحكم", callback_data="admin_panel")]]
        await query.edit_message_text(
            f"📤 *تم اختيار فئة: {cat_target}*\n\n"
            f"الآن قم بإرسال ملف الـ PDF الخاص بهذه الفئة مباشرة هنا في المحادثة.",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data == "my_wallet":
        cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        balance = row[0] if row else 0.0
        
        user_info = (
            f"👤 *معلومات حسابك:*\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"🏷️ الاسم: {user.full_name}\n"
            f"🆔 معرف المستخدم (ID): {user_id}\n"
            f"💳 الرصيد الحالي: {balance:,.0f} ل.س\n"
            f"━━━━━━━━━━━━━━━━━━━"
        )
        await query.edit_message_text(user_info, parse_mode="Markdown", 
                                      reply_markup=InlineKeyboardMarkup([
                                          [InlineKeyboardButton("➕ شحن الرصيد", callback_data="topup_menu")],
                                          [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]
                                      ]))
    
    elif data == "topup_menu":
        context.user_data['state'] = 'waiting_for_tx'
        await query.edit_message_text(
            f"➕ *شحن الرصيد عبر شام كاش*\n\n"
            f"رقم محفظتنا للاستلام:\n`{WALLET_ID}`\n\n"
            f"الرجاء تحويل المبلغ، ثم إرسال *رقم المعاملة (Transaction ID)* هنا في رسالة نصية لشحن محفظتك تلقائياً:", 
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء العملية", callback_data="main_menu")]])
        )

    elif data == "buy_menu":
        keyboard = []
        for cat, price in PRICES.items():
            cursor.execute("SELECT COUNT(*) FROM cards WHERE category = ? AND is_sold = 0", (cat,))
            count = cursor.fetchone()[0]
            keyboard.append([InlineKeyboardButton(f"فئة {cat} - {price:,.0f} ل.س (متوفر: {count})", callback_data=f"buy_{cat}")])
        keyboard.append([InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")])
        await query.edit_message_text("🛒 *اختر الفئة التي تريد شراءها:*", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

    elif data.startswith("buy_") and data != "buy_menu":
        category = data.split("_")[1]
        price = PRICES.get(category, 0)
        
        cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        balance = row[0] if row else 0.0

        if balance < price:
            await query.edit_message_text(f"❌ عذراً، رصيدك غير كافٍ.\nسعر البطاقة: {price:,.0f}\nرصيدك: {balance:,.0f}\nيرجى شحن محفظتك أولاً.",
                                          reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("➕ شحن الرصيد", callback_data="topup_menu")],
                                                                           [InlineKeyboardButton("🔙 رجوع", callback_data="buy_menu")]]))
            conn.close()
            return

        cursor.execute("SELECT id, username, password FROM cards WHERE category = ? AND is_sold = 0 LIMIT 1", (category,))
        card = cursor.fetchone()

        if card:
            card_id, username, password = card
            new_balance = balance - price
            cursor.execute("UPDATE users SET balance = ? WHERE user_id = ?", (new_balance, user_id))
            cursor.execute("UPDATE cards SET is_sold = 1 WHERE id = ?", (card_id,))
            conn.commit()
            
            await query.edit_message_text(f"✅ *تم الشراء بنجاح!*\n\n📦 الفئة: {category}\n👤 اسم المستخدم: {username}\n🔑 كلمة المرور: {password}\n\n💰 رصيدك المتبقي: {new_balance:,.0f} ل.س", parse_mode="Markdown")
        else:
            await query.edit_message_text("❌ عذراً، هذه الفئة نفدت حالياً.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="buy_menu")]]))

    elif data == "main_menu":
        context.user_data['state'] = None
        context.user_data.pop('target_pdf_category', None)
        await start(update, context)

    conn.close()

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text
    state = context.user_data.get('state')

    if state == 'waiting_for_tx' and text:
        tx_id = text.strip()
        conn = sqlite3.connect('shop.db')
        cursor = conn.cursor()
        
        cursor.execute("SELECT transaction_id FROM transactions WHERE transaction_id = ?", (tx_id,))
        if cursor.fetchone():
            await update.message.reply_text("❌ رقم المعاملة هذا تم استخدامه مسبقاً من قبل!")
            conn.close()
            return

        msg = await update.message.reply_text("⏳ جاري التحقق من صحة المعاملة عبر شبكة شام كاش...")
        
        result = await verify_sham_cash_transaction(tx_id)
        
        if result["status"]:
            amount = result["amount"]
            cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
            cursor.execute("INSERT INTO transactions (transaction_id, user_id, amount) VALUES (?, ?, ?)", (tx_id, user_id, amount))
            conn.commit()
            await msg.edit_text(f"✅ تم تأكيد المعاملة بنجاح!\n💰 تمت إضافة {amount:,.0f} ل.س إلى محفظتك.", 
                                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛒 شراء بطاقة", callback_data="buy_menu")]]))
            context.user_data['state'] = None
        else:
            await msg.edit_text("❌ لم يتم العثور على المعاملة أو أنها غير صحيحة. تأكد من رقم المعاملة وحاول مجدداً.")
        conn.close()

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id != ADMIN_ID:
        return

    target_category = context.user_data.get('target_pdf_category')
    if not target_category:
        await update.message.reply_text("⚠️ يرجى أولاً الدخول إلى لوحة التحكم واختيار الفئة (مثل رفع PDF لفئة 5G) ثم إرسال الملف.")
        return

    document = update.message.document
    file = await context.bot.get_file(document.file_id)
    pdf_bytes = await file.download_as_bytearray()
    
    reader = PdfReader(io.BytesIO(pdf_bytes))
    text = ""
    for page in reader.pages:
        if page.extract_text():
            text += page.extract_text() + "\n"

    numbers = re.findall(r'\b\d{4,10}\b', text)
    
    conn = sqlite3.connect('shop.db')
    cursor = conn.cursor()
    added_count = 0

    for i in range(0, len(numbers) - 1, 2):
        username = numbers[i]
        password = numbers[i+1]
        
        cursor.execute("SELECT id FROM cards WHERE category = ? AND username = ? AND password = ?", (target_category, username, password))
        if not cursor.fetchone():
            cursor.execute("INSERT INTO cards (category, username, password) VALUES (?, ?, ?)", (target_category, username, password))
            added_count += 1

    conn.commit()
    conn.close()
    
    context.user_data['target_pdf_category'] = None
    await update.message.reply_text(
        f"✅ تمت إضافة *{added_count}* بطاقة جديدة بنجاح إلى فئة {target_category}!",
        parse_mode="Markdown"
    )

async def handle_web(request):
    return web.Response(text="Bot is running perfectly!")

async def start_web_server():
    app_web = web.Application()
    app_web.router.add_get("/", handle_web)
    runner = web.AppRunner(app_web)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

if __name__ == '__main__':
    init_db()
    
    app = ApplicationBuilder().token(TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.Document.PDF, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    async def main_runner():
        await start_web_server()
        await app.initialize()
        await app.start()
        await app.updater.start_polling()
        
        stop_event = asyncio.Event()
        await stop_event.wait()

    print("البوت يعمل الآن بالشكل المطلوب مع أزرار الفئات للـ PDF...")
    try:
        asyncio.run(main_runner())
    except KeyboardInterrupt:
        print("تم إيقاف البوت.")