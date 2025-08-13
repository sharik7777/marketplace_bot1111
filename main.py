"""
Full Telegram Marketplace Bot with Buy/Sell, Referral & Priority Points, Dashboard, Promotion, Gaming
"""

import os
import logging
import sqlite3
from datetime import datetime, timedelta
from functools import wraps
from threading import Thread
from http.server import HTTPServer, BaseHTTPRequestHandler

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters, ConversationHandler

# ---------- HTTP Server for Render 24/7 ----------
class SimpleHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type','text/html')
        self.end_headers()
        self.wfile.write(b'Bot is running')

def run_server():
    port = int(os.environ.get('PORT', 8000))
    HTTPServer(('', port), SimpleHandler).serve_forever()

Thread(target=run_server, daemon=True).start()

# ---------- Logging ----------
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(_name_)

# ---------- Config ----------
BOT_TOKEN = os.environ.get('BOT_TOKEN')
ADMIN_ID = int(os.environ.get('ADMIN_ID', '0'))
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin_username')
DATA_DIR = 'data'
DB_PATH = os.path.join(DATA_DIR, 'marketplace.db')
IMAGES_DIR = os.path.join(DATA_DIR, 'images')
os.makedirs(IMAGES_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

# ---------- DB Init ----------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    # Listings table
    cur.execute('''
        CREATE TABLE IF NOT EXISTS listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            seller_id INTEGER,
            seller_username TEXT,
            title TEXT,
            description TEXT,
            link TEXT,
            price REAL,
            category TEXT,
            image TEXT,
            status TEXT DEFAULT 'approved',
            priority INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    # Users points table
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users_points (
            user_id INTEGER PRIMARY KEY,
            referral_points INTEGER DEFAULT 0,
            priority_points INTEGER DEFAULT 0,
            last_referral_update TIMESTAMP
        )
    ''')
    # Promotions table
    cur.execute('''
        CREATE TABLE IF NOT EXISTS promotions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link TEXT,
            location TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()

init_db()

# ---------- Conversation States ----------
(CAT, TITLE, DESC, LINK, PRICE, IMAGE, BUY_CAT) = range(7)

# ---------- Keyboards ----------
def main_keyboard():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add('Buy 🛒', 'Sell 📤')
    kb.add('Buy Points 💎', 'Dashboard 📊')
    kb.add('Gaming 🎮')
    return kb

def points_keyboard():
    kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    kb.add('Buy Referral Points', 'Buy Priority Points')
    kb.add('Back 🔙')
    return kb

def categories_keyboard(one_time=True):
    kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=one_time)
    kb.add('YouTube', 'Telegram')
    kb.add('Instagram', 'Other')
    kb.add('Back 🔙')
    return kb

def listing_inline_kb(listing_id: int, seller_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton('Contact Seller 📩', url=f'tg://user?id={seller_id}'))
    kb.add(InlineKeyboardButton('Buy Priority 🚀', url=f'https://t.me/{ADMIN_USERNAME}'))
    return kb

# ---------- Admin Decorator ----------
def admin_only(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        if not user or user.id != ADMIN_ID:
            if update.callback_query:
                await update.callback_query.answer('Only admin can perform this.', show_alert=True)
            else:
                await update.effective_message.reply_text('Only admin can perform this command.')
            return
        return await func(update, context, *args, **kwargs)
    return wrapped

# ---------- Bot Handlers ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Welcome to Marketplace Bot! Choose an option:', reply_markup=main_keyboard())

# ----- Sell Flow -----
async def sell_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Choose category:', reply_markup=categories_keyboard())
    return CAT

async def sell_category(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == 'Back 🔙':
        await update.message.reply_text('Back to main.', reply_markup=main_keyboard())
        return ConversationHandler.END
    context.user_data['category'] = text
    await update.message.reply_text('Send item title:')
    return TITLE

async def sell_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['title'] = update.message.text
    await update.message.reply_text('Send description:')
    return DESC

async def sell_desc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['description'] = update.message.text
    await update.message.reply_text('Send link (product/channel/profile):')
    return LINK

async def sell_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['link'] = update.message.text
    await update.message.reply_text('Send price (number):')
    return PRICE

async def sell_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        price = float(update.message.text.strip())
    except Exception:
        await update.message.reply_text('Invalid price. Send a number like 5 or 5.50')
        return PRICE
    context.user_data['price'] = price
    await update.message.reply_text('Send an image (optional) or type /skip to continue.')
    return IMAGE

async def sell_skip_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data
    seller = update.effective_user
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO listings (seller_id, seller_username, title, description, link, price, category)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (seller.id, seller.username or '', data['title'], data['description'], data['link'], data['price'], data['category']))
    listing_id = cur.lastrowid
    conn.commit()
    conn.close()
    await update.message.reply_text(f'Listing submitted and is live! Listing ID: {listing_id}', reply_markup=main_keyboard())
    context.user_data.clear()
    return ConversationHandler.END

async def sell_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = update.message.photo[-1]
    file = await photo.get_file()
    filename = f"img_{int(datetime.utcnow().timestamp())}_{photo.file_id}.jpg"
    path = os.path.join(IMAGES_DIR, filename)
    await file.download_to_drive(path)
    data = context.user_data
    seller = update.effective_user
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO listings (seller_id, seller_username, title, description, link, price, category, image)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (seller.id, seller.username or '', data['title'], data['description'], data['link'], data['price'], data['category'], filename))
    listing_id = cur.lastrowid
    conn.commit()
    conn.close()
    await update.message.reply_text(f'Listing with image submitted and is live! Listing ID: {listing_id}', reply_markup=main_keyboard())
    context.user_data.clear()
    return ConversationHandler.END

async def sell_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Sell cancelled.', reply_markup=main_keyboard())
    context.user_data.clear()
    return ConversationHandler.END

# ----- Buy Flow -----
async def buy_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Choose category to browse:', reply_markup=categories_keyboard())
    return BUY_CAT

async def browse_category(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text == 'Back 🔙':
        await update.message.reply_text('Back to main.', reply_markup=main_keyboard())
        return ConversationHandler.END
    category = update.message.text
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('''
        SELECT id, title, price, seller_id, seller_username, image, priority FROM listings
        WHERE status='approved' AND category=? ORDER BY priority DESC, created_at DESC
    ''', (category,))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text('No listings in this category yet.')
        return ConversationHandler.END
    for row in rows:
        lid, title, price, seller_id, seller_username, image, priority = row
        txt = f"{title}\nPrice: {price}\nSeller: @{seller_username if seller_username else 'tg_user'}\nID: {lid}"
        kb = listing_inline_kb(lid, seller_id)
        if image:
            try:
                await update.message.reply_photo(photo=open(os.path.join(IMAGES_DIR, image), 'rb'), caption=txt, parse_mode='Markdown', reply_markup=kb)
            except Exception:
                await update.message.reply_text(txt, parse_mode='Markdown', reply_markup=kb)
        else:
            await update.message.reply_text(txt, parse_mode='Markdown', reply_markup=kb)
    return ConversationHandler.END

# ----- Buy Points Flow -----
async def buy_points_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Choose point type to buy:', reply_markup=points_keyboard())

async def buy_points_referral(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f'To buy Referral Points (1000 pts = 4 Rs, 1 referral = 200 pts), contact admin: https://t.me/{ADMIN_USERNAME}')

async def buy_points_priority(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f'To buy Priority Points (1000 pts = 10 Rs, Master: 3000 pts = 30 Rs), contact admin: https://t.me/{ADMIN_USERNAME}')

# ----- Dashboard -----
async def dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('SELECT referral_points, priority_points FROM users_points WHERE user_id=?', (user.id,))
    row = cur.fetchone()
    conn.close()
    referral = row[0] if row else 0
    priority = row[1] if row else 0
    text = f'📊 Dashboard:\nReferral Points: {referral}\nPriority Points: {priority}'
    kb = points_keyboard()
    await update.message.reply_text(text, reply_markup=kb)

# ----- Gaming Section -----
async def gaming(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('🎮 Gaming section coming soon!')

# ----- Admin Promotion -----
@admin_only
async def cmd_sendpromotion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Send promotion link and location (free sale or start).')

@admin_only
async def cmd_removepromotion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Remove promotion from listings.')

# ---------- Main ----------
def main():
    application = Application.builder().token(BOT_TOKEN).build()

    # Commands
    application.add_handler(CommandHandler('start', start))
    application.add_handler(MessageHandler(filters.Regex('^Sell 📤$'), sell_start))
    application.add_handler(MessageHandler(filters.Regex('^Buy 🛒$'), buy_start))
    application.add_handler(MessageHandler(filters.Regex('^Buy Points 💎$'), buy_points_start))
    application.add_handler(MessageHandler(filters.Regex('^Buy Referral Points$'), buy_points_referral))
    application.add_handler(MessageHandler(filters.Regex('^Buy Priority Points$'), buy_points_priority))
    application.add_handler(MessageHandler(filters.Regex('^Dashboard 📊$'), dashboard))
    application.add_handler(MessageHandler(filters.Regex('^Gaming 🎮$'), gaming))

    # Admin commands
    application.add_handler(CommandHandler('promotion', cmd_sendpromotion))
    application.add_handler(CommandHandler('removepromotion', cmd_removepromotion))

    # Sell Conversation
    sell_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex('^Sell 📤$'), sell_start)],
        states={
            CAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_category)],
            TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_title)],
            DESC: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_desc)],
            LINK: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_link)],
            PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_price)],
            IMAGE: [MessageHandler(filters.PHOTO, sell_image), CommandHandler('skip', sell_skip_image)]
        },
        fallbacks=[CommandHandler('cancel', sell_cancel)]
    )
    application.add_handler(sell_conv)

    # Buy Conversation
    buy_conv = ConversationHandler(
        entry_points