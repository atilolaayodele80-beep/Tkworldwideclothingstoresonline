from flask import Flask, render_template_string, request, redirect, url_for, session, flash, jsonify, g, send_file
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import random
import os
import smtplib
import re
import time
import io
import base64
import requests
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from functools import wraps
import threading
from contextlib import contextmanager
import json

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', "tk_worldwide_secret_2026")

# Admin Configuration - Fixed as requested
ADMIN_USERNAME = "atilola"
ADMIN_PASSWORD_PLAIN = "admin123"
ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', "atilolaayodele80@gmail.com")
CUSTOMER_CARE_NUMBER = os.environ.get('CUSTOMER_CARE_NUMBER', "+2348036454804")

# Payment Configuration (Paystack)
PAYSTACK_SECRET_KEY = os.environ.get('PAYSTACK_SECRET_KEY', 'sk_test_xxxxxxxxxxxxxxxxxxxxxxxx')
PAYSTACK_PUBLIC_KEY = os.environ.get('PAYSTACK_PUBLIC_KEY', 'pk_test_xxxxxxxxxxxxxxxxxxxxxxxx')

# Currency and Exchange Rates
EXCHANGE_RATES = {
    'NGN': 1,
    'USD': 0.00065,  # 1 NGN = 0.00065 USD (approx 1 USD = 1538 NGN)
    'GBP': 0.00051,
    'EUR': 0.00060
}

CURRENCY_SYMBOLS = {
    'NGN': '₦',
    'USD': '$',
    'GBP': '£',
    'EUR': '€'
}

# OTP Storage removed - no longer needed
live_chat_sessions = {}
admin_chat_sessions = {}

@contextmanager
def get_db():
    db = sqlite3.connect('tk_worldwide.db')
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()

def init_db():
    with get_db() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                phone TEXT UNIQUE,
                password TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                email_verified INTEGER DEFAULT 0,
                phone_verified INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_login TEXT,
                is_active INTEGER DEFAULT 1,
                preferred_currency TEXT DEFAULT 'NGN'
            );
            CREATE TABLE IF NOT EXISTS user_addresses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                label TEXT,
                address TEXT NOT NULL,
                city TEXT,
                state TEXT,
                country TEXT DEFAULT 'Nigeria',
                postal_code TEXT,
                is_default INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                designer TEXT NOT NULL,
                price REAL NOT NULL,
                category TEXT NOT NULL,
                subcategory TEXT,
                sizes TEXT NOT NULL,
                colors TEXT NOT NULL,
                stock INTEGER NOT NULL,
                description TEXT,
                image_url TEXT,
                additional_images TEXT,
                featured INTEGER DEFAULT 0,
                discount_percent INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS wishlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                product_id INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, product_id)
            );
            CREATE TABLE IF NOT EXISTS coupons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                discount_percent INTEGER NOT NULL,
                max_uses INTEGER,
                uses_count INTEGER DEFAULT 0,
                valid_from TEXT,
                valid_until TEXT,
                is_active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS cart (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                product_id INTEGER,
                quantity INTEGER DEFAULT 1,
                coupon_code TEXT,
                UNIQUE(user_id, product_id)
            );
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                total REAL,
                discount_amount REAL DEFAULT 0,
                final_total REAL,
                status TEXT DEFAULT 'Processing',
                tracking_number TEXT,
                estimated_delivery TEXT,
                date TEXT DEFAULT CURRENT_TIMESTAMP,
                address TEXT,
                payment_method TEXT,
                payment_reference TEXT,
                payment_status TEXT DEFAULT 'Pending',
                invoice_number TEXT
            );
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER,
                product_id INTEGER,
                quantity INTEGER,
                price REAL,
                discount_applied REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER,
                user_id INTEGER,
                rating INTEGER CHECK(rating >= 1 AND rating <= 5),
                comment TEXT,
                image_urls TEXT,
                date TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                user_id INTEGER,
                message TEXT,
                sender TEXT,
                is_read INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS admin_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT,
                message TEXT,
                is_read INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS user_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                session_token TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                expires_at TEXT
            );
            CREATE TABLE IF NOT EXISTS shipping_rates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                region TEXT NOT NULL,
                base_cost REAL NOT NULL,
                per_kg_cost REAL DEFAULT 0,
                estimated_days INTEGER DEFAULT 5
            );
            CREATE TABLE IF NOT EXISTS site_settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT UNIQUE NOT NULL,
                value TEXT
            );
        ''')
        db.commit()

        # Create admin account with fixed credentials
        admin_exists = db.execute("SELECT 1 FROM users WHERE username = ?", (ADMIN_USERNAME,)).fetchone()
        if not admin_exists:
            db.execute("""INSERT INTO users 
                       (username, email, password, is_admin, email_verified, phone_verified) 
                       VALUES (?, ?, ?, 1, 1, 1)""",
                      (ADMIN_USERNAME, ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD_PLAIN)))
            db.commit()
            print(f"Admin account created: {ADMIN_USERNAME} / {ADMIN_PASSWORD_PLAIN}")

        # Insert sample products if none exist
        if not db.execute("SELECT COUNT(*) FROM products").fetchone()[0]:
            samples = [
                ("Adire Silk Maxi Gown", "Tosin Fashola", 45000, "Women", "Traditional", "S,M,L,XL", "Indigo,Coral,Gold", 15, "Elegant hand-dyed adire silk with modern tailoring.", "https://images.unsplash.com/photo-1595777457583-95e059d581b8?w=800", 1),
                ("Beaded Lace Boubou", "Lisa Folawiyo", 65000, "Women", "Party", "M,L", "Teal,Magenta", 10, "Luxurious beaded lace boubou perfect for special occasions.", "https://images.unsplash.com/photo-1594633313593-bab3825d0caf?w=800", 1),
                ("Aso-Oke Bridal Set", "Deola Sagoe", 125000, "Women", "Bridal", "S,M,L", "Gold,Cream", 5, "Luxurious traditional bridal aso-oke with beadwork.", "https://images.unsplash.com/photo-1594552072238-b8a33785b261?w=800", 1),
                ("Ankara Office Dress", "Tiffany Amber", 35000, "Women", "Work", "S,M,L,XL", "Navy,White", 20, "Professional Ankara dress for corporate settings.", "https://images.unsplash.com/photo-1515372039744-b8f02a3ae446?w=800", 0),
                ("Luxury Senator Set", "Mai Atafo", 85000, "Men", "Traditional", "M,L,XL", "Navy,Gold", 8, "Modern senator wear with exquisite embroidery.", "https://images.unsplash.com/photo-1507679799987-c73779587ccf?w=800", 1),
                ("Grand Agbada", "Onalaja", 95000, "Men", "Traditional", "L,XL,XXL", "Black,Burgundy", 6, "Premium embroidered agbada for traditional events.", "https://images.unsplash.com/photo-1593032465175-d529cb1e790e?w=800", 1),
                ("Modern Danshiki", "Orange Culture", 35000, "Men", "Casual", "S,M,L,XL", "White,Black,Red", 12, "Contemporary danshiki with African print accents.", "https://images.unsplash.com/photo-1596755094514-f87e34085b2c?w=800", 0),
                ("Men's Kaftan Set", "Kenneth Ize", 55000, "Men", "Casual", "M,L,XL", "Cream,Brown", 10, "Comfortable kaftan perfect for relaxed occasions.", "https://images.unsplash.com/photo-1594938298603-c8148c4dae35?w=800", 0),
                ("Mini Ankara Gown", "Vivelle Kids", 8500, "Kids", "Casual", "2-12 years", "Pink,Yellow", 20, "Cute Ankara gown for young fashionistas.", "https://images.unsplash.com/photo-1519238263530-99bdd11df2ea?w=800", 1),
                ("Kids Senator Wear", "Baby Republic", 12000, "Kids", "Traditional", "1-10 years", "White,Blue", 15, "Adorable senator style for kids.", "https://images.unsplash.com/photo-1503919545889-aef636e10ad4?w=800", 0),
                ("Children's Aso-Oke", "Little Weavers", 15000, "Kids", "Traditional", "2-8 years", "Gold,Purple", 10, "Traditional aso-ke for special occasions.", "https://images.unsplash.com/photo-1540479859555-17af45c78602?w=800", 0),
                ("Premium Adire Fabric (6 yards)", "Traditional Weavers", 12000, "Materials", "Adire", "One Size", "Indigo,White", 50, "Authentic hand-dyed adire fabric from Abeokuta.", "https://images.unsplash.com/photo-1558171813-4c088753af8f?w=800", 1),
                ("Hollandais Wax Print (6 yards)", "Vlisco", 15000, "Materials", "Ankara", "One Size", "Multi-color", 40, "Premium Hollandais wax print fabric.", "https://images.unsplash.com/photo-1620799140408-edc6dcb6d633?w=800", 0),
                ("Aso-Oke Fabric Bundle", "Abeokuta Weavers", 25000, "Materials", "Aso-Oke", "One Size", "Gold,Silver", 25, "Hand-woven aso-oke for special occasions.", "https://images.unsplash.com/photo-1558171813-4c088753af8f?w=800", 1),
                ("Lace Fabric (5 yards)", "Guipure Lace", 35000, "Materials", "Lace", "One Size", "White,Cream", 20, "Premium guipure lace for elegant designs.", "https://images.unsplash.com/photo-1558171813-4c088753af8f?w=800", 0),
            ]
            for p in samples:
                db.execute("""INSERT INTO products 
                              (name, designer, price, category, subcategory, sizes, colors, stock, description, image_url, featured) 
                              VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", p)
            db.commit()

        # Insert sample shipping rates
        if not db.execute("SELECT COUNT(*) FROM shipping_rates").fetchone()[0]:
            shipping = [
                ("Lagos", 0, 0, 2),
                ("South-West Nigeria", 1500, 0, 3),
                ("Abuja/North-Central", 2500, 0, 4),
                ("South-South/South-East", 3000, 0, 5),
                ("North-West/North-East", 3500, 0, 5),
                ("International", 15000, 5000, 14)
            ]
            for s in shipping:
                db.execute("INSERT INTO shipping_rates (region, base_cost, per_kg_cost, estimated_days) VALUES (?, ?, ?, ?)", s)
            db.commit()

        # Insert sample coupons
        if not db.execute("SELECT COUNT(*) FROM coupons").fetchone()[0]:
            coupons = [
                ("WELCOME10", 10, 100, 0, datetime.now().strftime("%Y-%m-%d"), (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d"), 1),
                ("FLASH20", 20, 50, 0, datetime.now().strftime("%Y-%m-%d"), (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"), 1),
                ("VIP30", 30, 20, 0, datetime.now().strftime("%Y-%m-%d"), (datetime.now() + timedelta(days=90)).strftime("%Y-%m-%d"), 1)
            ]
            for c in coupons:
                db.execute("INSERT INTO coupons (code, discount_percent, max_uses, uses_count, valid_from, valid_until, is_active) VALUES (?, ?, ?, ?, ?, ?, ?)", c)
            db.commit()

init_db()

def get_current_user():
    if 'user_id' in session:
        with get_db() as db:
            return db.execute("SELECT * FROM users WHERE id = ?", (session['user_id'],)).fetchone()
    return None

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('is_admin'):
            flash("Admin access only!", "danger")
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function

def send_email(to_email, subject, body):
    try:
        msg = MIMEMultipart()
        msg['From'] = ADMIN_EMAIL
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'html'))
        
        smtp_server = os.environ.get('SMTP_SERVER', 'smtp.gmail.com')
        smtp_port = int(os.environ.get('SMTP_PORT', 587))
        smtp_user = os.environ.get('SMTP_USER', ADMIN_EMAIL)
        smtp_pass = os.environ.get('SMTP_PASSWORD')
        
        if smtp_pass:
            server = smtplib.SMTP(smtp_server, smtp_port)
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
            server.quit()
        
        print(f"Email sent to {to_email}: {subject}")
        return True
    except Exception as e:
        print(f"Email error: {e}")
        return False

def generate_invoice_number():
    return f"INV-TK{datetime.now().strftime('%Y%m%d')}-{random.randint(1000, 9999)}"

def format_price(amount, currency='NGN'):
    symbol = CURRENCY_SYMBOLS.get(currency, '₦')
    if currency == 'NGN':
        return f"{symbol}{amount:,.0f}"
    else:
        converted = amount * EXCHANGE_RATES.get(currency, 1)
        return f"{symbol}{converted:,.2f}"

def get_fashion_advice(query, conversation_history=None):
    query_lower = query.lower()
    
    greetings = ["hello", "hi", "hey", "good morning", "good afternoon", "good evening"]
    if any(g in query_lower for g in greetings):
        return "Hello there! 👋 Welcome to TK Worldwide! I'm your personal AI stylist. How can I help you look fabulous today? 💕"
    
    thanks = ["thank", "thanks", "appreciate"]
    if any(t in query_lower for t in thanks):
        return "You're so welcome! 😊 I'm here whenever you need fashion advice. Enjoy shopping with us! 💖"
    
    bye = ["bye", "goodbye", "see you", "talk later"]
    if any(b in query_lower for b in bye):
        return "Goodbye! 👋 Come back anytime for more style tips. Have a wonderful day! ✨"
    
    help_words = ["help", "assist", "support"]
    if any(h in query_lower for h in help_words):
        return "I'd love to help! 💕 I can suggest outfits for weddings, work, casual outings, or help you find the perfect fabric. What do you need?"
    
    if any(word in query_lower for word in ["wedding", "party", "occasion", "event", "ceremony"]):
        return "Ooh, a special occasion! 💃✨ For weddings and parties, I'd recommend our Beaded Lace Boubou or Grand Agbada! They're absolutely stunning and will make you the center of attention. The bold colors and luxurious fabrics like Adire or Lace are perfect for making a statement. Would you like me to suggest colors based on your skin tone? 😊"
    
    elif any(word in query_lower for word in ["work", "office", "professional", "business", "corporate"]):
        return "Looking professional yet stylish! 👔💼 Our Senator sets and modern Danshiki styles are perfect for the office. They offer sophistication while maintaining that beautiful cultural elegance. Navy, black, and cream colors work best for corporate settings. Want me to show you some options? ✨"
    
    elif any(word in query_lower for word in ["casual", "everyday", "simple", "comfortable", "relaxed"]):
        return "Casual chic is always in! 🌸 For everyday wear, our Adire fabrics made into simple gowns or shirts are perfect. They're super comfortable, breathable, and stylish! You can dress them up or down depending on your mood. What colors do you usually gravitate towards? 💕"
    
    elif any(word in query_lower for word in ["kids", "children", "child", "daughter", "son"]):
        return "Aww, shopping for the little ones! 🧒👧 Our Mini Ankara Gowns for kids are absolutely adorable! They're comfortable, culturally vibrant, and perfect for any occasion. The kids always look so cute in them! What age are we shopping for? 😍"
    
    elif any(word in query_lower for word in ["fabric", "material", "cloth", "textile", "adire", "ankara", "aso-oke"]):
        return "Ah, a fabric lover! 🎨 Our Premium Adire Fabric (6 yards) is hand-dyed by traditional weavers from Abeokuta - authentic and beautiful! Perfect for custom designs that tell a story. Ankara and Aso-Oke are also stunning choices. Are you planning to sew something specific? I'd love to hear about your design ideas! ✨"
    
    elif any(word in query_lower for word in ["price", "cost", "expensive", "cheap", "affordable", "budget"]):
        return "Great question! 💰 We have pieces ranging from ₦8,500 to ₦125,000, so there's something for every budget. Our Mini Ankara Gowns start at ₦8,500, while our premium bridal Aso-Oke is ₦125,000. What's your budget range? I can suggest the perfect pieces within your price range! 😊"
    
    elif any(word in query_lower for word in ["size", "fit", "measurement", "sizing"]):
        return "Fit is everything! 📏 Each product page has a detailed size guide. We offer sizes from S to XXL, and for kids, ages 2-12 years. If you need custom sizing, just give us a call at +2348036454804 and we'll take care of you! What's your usual size? 💕"
    
    elif any(word in query_lower for word in ["color", "colour", "shade", "tone"]):
        return "Colors make all the difference! 🌈 We have beautiful Indigo, Coral, Gold, Teal, Magenta, Navy, Burgundy, and more! For weddings, gold and coral are stunning. For work, navy and black are classic. What's the occasion, and do you have any favorite colors? ✨"
    
    elif any(word in query_lower for word in ["delivery", "shipping", "ship", "receive", "how long"]):
        return "We deliver nationwide within 3-5 business days! 🚚✨ And guess what? Shipping is FREE to Lagos! Other regions have affordable rates. International shipping is also available on request. Once you place your order, you'll get a tracking number to follow your package. Excited to get your new pieces? 😊"
    
    elif any(word in query_lower for word in ["return", "exchange", "refund", "money back"]):
        return "Shop with confidence! 🛍️ We accept returns within 14 days of delivery. If something doesn't fit right or you change your mind, just check your order details to initiate a return. We want you to love everything you buy from us! 💕"
    
    elif any(word in query_lower for word in ["designer", "brand", "who made", "tosin", "lisa", "mai", "deola"]):
        return "We work with amazing Nigerian designers! 🌟 Tosin Fashola creates stunning Adire pieces, Lisa Folawiyo's beaded work is iconic, Mai Atafo's Senator sets are legendary, and Deola Sagoe's bridal pieces are dream-worthy! Each piece is crafted with love and expertise. Do you have a favorite designer? ✨"
    
    return "That's a great question! 💕 I'd love to help you find the perfect outfit. Tell me more about what you're looking for - is it for a special occasion, work, or just treating yourself? Also, what's your style preference - traditional, modern, or a mix of both? 😊"

def get_admin_stats():
    with get_db() as db:
        stats = {
            'total_users': db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            'total_orders': db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
            'total_revenue': db.execute("SELECT COALESCE(SUM(final_total), 0) FROM orders WHERE payment_status = 'Paid'").fetchone()[0],
            'total_products': db.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            'pending_orders': db.execute("SELECT COUNT(*) FROM orders WHERE status = 'Processing'").fetchone()[0],
            'today_orders': db.execute("SELECT COUNT(*) FROM orders WHERE date(date) = date('now')").fetchone()[0],
            'unread_chats': db.execute("SELECT COUNT(*) FROM chat_messages WHERE is_read = 0 AND sender = 'user'").fetchone()[0],
            'low_stock': db.execute("SELECT * FROM products WHERE stock < 5").fetchall(),
            'recent_users': db.execute("SELECT * FROM users ORDER BY created_at DESC LIMIT 5").fetchall(),
            'recent_orders': db.execute('''
                SELECT o.*, u.username FROM orders o 
                JOIN users u ON o.user_id = u.id 
                ORDER BY o.date DESC LIMIT 5
            ''').fetchall(),
            'monthly_revenue': db.execute('''
                SELECT strftime('%Y-%m', date) as month, SUM(final_total) as revenue 
                FROM orders WHERE payment_status = 'Paid' 
                GROUP BY month ORDER BY month DESC LIMIT 6
            ''').fetchall(),
            'top_products': db.execute('''
                SELECT p.name, SUM(oi.quantity) as total_sold 
                FROM order_items oi 
                JOIN products p ON oi.product_id = p.id 
                GROUP BY p.id ORDER BY total_sold DESC LIMIT 5
            ''').fetchall()
        }
        return stats

# ====================== HOME & CATEGORY PAGES ======================
@app.route('/')
def home():
    with get_db() as db:
        featured_products = db.execute("SELECT * FROM products WHERE featured = 1 ORDER BY id DESC LIMIT 8").fetchall()
        new_arrivals = db.execute("SELECT * FROM products ORDER BY created_at DESC LIMIT 4").fetchall()
        return render_template_string(HTML_TEMPLATE, page='home', featured_products=featured_products, 
                                     new_arrivals=new_arrivals, user=get_current_user())

@app.route('/men')
def men_category():
    with get_db() as db:
        products = db.execute("SELECT * FROM products WHERE category = 'Men' ORDER BY id DESC").fetchall()
        return render_template_string(HTML_TEMPLATE, page='category', category='Men', products=products, 
                                     user=get_current_user())

@app.route('/women')
def women_category():
    with get_db() as db:
        products = db.execute("SELECT * FROM products WHERE category = 'Women' ORDER BY id DESC").fetchall()
        return render_template_string(HTML_TEMPLATE, page='category', category='Women', products=products, 
                                     user=get_current_user())

@app.route('/kids')
def kids_category():
    with get_db() as db:
        products = db.execute("SELECT * FROM products WHERE category = 'Kids' ORDER BY id DESC").fetchall()
        return render_template_string(HTML_TEMPLATE, page='category', category='Kids', products=products, 
                                     user=get_current_user())

@app.route('/materials')
def materials_category():
    with get_db() as db:
        products = db.execute("SELECT * FROM products WHERE category = 'Materials' ORDER BY id DESC").fetchall()
        return render_template_string(HTML_TEMPLATE, page='category', category='Materials', products=products, 
                                     user=get_current_user())

@app.route('/search')
def search():
    query = request.args.get('q', '')
    category = request.args.get('category', '')
    min_price = request.args.get('min_price', '')
    max_price = request.args.get('max_price', '')
    
    with get_db() as db:
        sql = "SELECT * FROM products WHERE (name LIKE ? OR designer LIKE ? OR description LIKE ?)"
        params = [f'%{query}%', f'%{query}%', f'%{query}%']
        
        if category:
            sql += " AND category = ?"
            params.append(category)
        if min_price:
            sql += " AND price >= ?"
            params.append(float(min_price))
        if max_price:
            sql += " AND price <= ?"
            params.append(float(max_price))
        
        sql += " ORDER BY id DESC"
        products = db.execute(sql, params).fetchall()
        
        return render_template_string(HTML_TEMPLATE, page='search', query=query, products=products,
                                     category=category, user=get_current_user())

# ====================== AUTH (NO OTP) ======================
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        phone = request.form.get('phone')
        password = request.form.get('password')
        
        if not username or not email or not password:
            flash("All fields are required.", "danger")
            return render_template_string(HTML_TEMPLATE, page='register')
        
        with get_db() as db:
            try:
                db.execute("""INSERT INTO users 
                           (username, email, phone, password, email_verified) 
                           VALUES (?, ?, ?, ?, 1)""",
                          (username, email, phone, generate_password_hash(password)))
                db.commit()
                
                flash("Registration successful! Please login.", "success")
                return redirect(url_for('login'))
            except sqlite3.IntegrityError:
                flash("Username or email already exists.", "danger")
    
    return render_template_string(HTML_TEMPLATE, page='register')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        # Check for admin login with fixed credentials
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD_PLAIN:
            with get_db() as db:
                admin = db.execute("SELECT * FROM users WHERE username = ?", (ADMIN_USERNAME,)).fetchone()
                if admin:
                    session['user_id'] = admin['id']
                    session['is_admin'] = True
                    db.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?", (admin['id'],))
                    db.commit()
                    flash("Welcome back, Admin!", "success")
                    return redirect(url_for('admin_panel'))
        
        # Regular user login
        with get_db() as db:
            user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if user and check_password_hash(user['password'], password):
                if user['is_active'] == 0:
                    flash("Your account has been suspended. Contact support.", "danger")
                    return render_template_string(HTML_TEMPLATE, page='login')
                
                session['user_id'] = user['id']
                session['is_admin'] = bool(user['is_admin'])
                
                db.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?", (user['id'],))
                db.commit()
                
                flash("Login successful!", "success")
                
                if user['is_admin']:
                    return redirect(url_for('admin_panel'))
                return redirect(url_for('home'))
        
        flash("Invalid username or password.", "danger")
    
    return render_template_string(HTML_TEMPLATE, page='login')

@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for('home'))

# ====================== WISHLIST ======================
@app.route('/wishlist')
def wishlist():
    if 'user_id' not in session:
        flash("Please login to view your wishlist.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        items = db.execute('''SELECT w.id as wishlist_id, p.* 
                              FROM wishlist w 
                              JOIN products p ON w.product_id = p.id 
                              WHERE w.user_id = ?''', (session['user_id'],)).fetchall()
        return render_template_string(HTML_TEMPLATE, page='wishlist', wishlist_items=items, user=get_current_user())

@app.route('/add_to_wishlist/<int:product_id>')
def add_to_wishlist(product_id):
    if 'user_id' not in session:
        flash("Please login to add to wishlist.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        try:
            db.execute("INSERT INTO wishlist (user_id, product_id) VALUES (?, ?)",
                      (session['user_id'], product_id))
            db.commit()
            flash("Added to wishlist!", "success")
        except sqlite3.IntegrityError:
            flash("Already in your wishlist.", "info")
    
    return redirect(url_for('wishlist'))

@app.route('/remove_from_wishlist/<int:wishlist_id>')
def remove_from_wishlist(wishlist_id):
    if 'user_id' in session:
        with get_db() as db:
            db.execute("DELETE FROM wishlist WHERE id = ? AND user_id = ?", (wishlist_id, session['user_id']))
            db.commit()
            flash("Removed from wishlist.", "success")
    return redirect(url_for('wishlist'))

# ====================== CART WITH COUPONS ======================
@app.route('/add_to_cart/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    if 'user_id' not in session:
        flash("Please login to add to cart.", "danger")
        return redirect(url_for('login'))
    
    quantity = int(request.form.get('quantity', 1))
    
    with get_db() as db:
        existing = db.execute("SELECT * FROM cart WHERE user_id = ? AND product_id = ?", 
                             (session['user_id'], product_id)).fetchone()
        if existing:
            db.execute("UPDATE cart SET quantity = quantity + ? WHERE id = ?", 
                      (quantity, existing['id']))
        else:
            db.execute("INSERT INTO cart (user_id, product_id, quantity) VALUES (?, ?, ?)",
                      (session['user_id'], product_id, quantity))
        db.commit()
    
    flash("Added to cart!", "success")
    return redirect(url_for('view_cart'))

@app.route('/cart')
def view_cart():
    if 'user_id' not in session:
        flash("Please login to view cart.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        items = db.execute('''SELECT c.id as cart_id, p.*, c.quantity, c.coupon_code 
                              FROM cart c 
                              JOIN products p ON c.product_id = p.id 
                              WHERE c.user_id = ?''', (session['user_id'],)).fetchall()
        
        subtotal = sum(float(item['price']) * item['quantity'] for item in items)
        
        # Calculate discount
        discount_amount = 0
        coupon_code = None
        if items and items[0]['coupon_code']:
            coupon_code = items[0]['coupon_code']
            coupon = db.execute("SELECT * FROM coupons WHERE code = ? AND is_active = 1", (coupon_code,)).fetchone()
            if coupon:
                discount_amount = subtotal * (coupon['discount_percent'] / 100)
        
        shipping = 0  # Will be calculated at checkout
        total = subtotal - discount_amount + shipping
        
        return render_template_string(HTML_TEMPLATE, page='cart', cart_items=items, subtotal=subtotal,
                                     discount=discount_amount, shipping=shipping, total=total,
                                     applied_coupon=coupon_code, user=get_current_user())

@app.route('/apply_coupon', methods=['POST'])
def apply_coupon():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Please login'})
    
    code = request.form.get('code', '').upper()
    
    with get_db() as db:
        coupon = db.execute("SELECT * FROM coupons WHERE code = ? AND is_active = 1", (code,)).fetchone()
        
        if not coupon:
            return jsonify({'success': False, 'message': 'Invalid coupon code'})
        
        # Check validity
        today = datetime.now().strftime("%Y-%m-%d")
        if coupon['valid_from'] and coupon['valid_from'] > today:
            return jsonify({'success': False, 'message': 'Coupon not yet valid'})
        if coupon['valid_until'] and coupon['valid_until'] < today:
            return jsonify({'success': False, 'message': 'Coupon expired'})
        if coupon['max_uses'] and coupon['uses_count'] >= coupon['max_uses']:
            return jsonify({'success': False, 'message': 'Coupon usage limit reached'})
        
        # Apply to all cart items
        db.execute("UPDATE cart SET coupon_code = ? WHERE user_id = ?", (code, session['user_id']))
        db.commit()
        
        return jsonify({'success': True, 'message': f'Coupon applied! {coupon["discount_percent"]}% off'})

@app.route('/remove_coupon')
def remove_coupon():
    if 'user_id' in session:
        with get_db() as db:
            db.execute("UPDATE cart SET coupon_code = NULL WHERE user_id = ?", (session['user_id'],))
            db.commit()
            flash("Coupon removed.", "success")
    return redirect(url_for('view_cart'))

@app.route('/remove_from_cart/<int:cart_id>')
def remove_from_cart(cart_id):
    if 'user_id' in session:
        with get_db() as db:
            db.execute("DELETE FROM cart WHERE id = ? AND user_id = ?", (cart_id, session['user_id']))
            db.commit()
            flash("Item removed from cart.", "success")
    return redirect(url_for('view_cart'))

# ====================== CHECKOUT & PAYMENT ======================
@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    if 'user_id' not in session:
        flash("Please login to checkout.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        items = db.execute('''SELECT p.id, p.name, p.price, c.quantity, p.stock, c.coupon_code
                              FROM cart c 
                              JOIN products p ON c.product_id = p.id 
                              WHERE c.user_id = ?''', (session['user_id'],)).fetchall()
        
        if not items:
            flash("Your cart is empty.", "danger")
            return redirect(url_for('view_cart'))
        
        # Check stock
        for item in items:
            if item['quantity'] > item['stock']:
                flash(f"Sorry, only {item['stock']} units of {item['name']} available.", "danger")
                return redirect(url_for('view_cart'))
        
        # Get user addresses
        addresses = db.execute("SELECT * FROM user_addresses WHERE user_id = ?", (session['user_id'],)).fetchall()
        
        # Get shipping rates
        shipping_rates = db.execute("SELECT * FROM shipping_rates").fetchall()
        
        subtotal = sum(float(item['price']) * item['quantity'] for item in items)
        
        # Calculate discount
        discount_amount = 0
        coupon_code = items[0]['coupon_code'] if items else None
        if coupon_code:
            coupon = db.execute("SELECT * FROM coupons WHERE code = ? AND is_active = 1", (coupon_code,)).fetchone()
            if coupon:
                discount_amount = subtotal * (coupon['discount_percent'] / 100)
        
        if request.method == 'POST':
            address_id = request.form.get('address_id')
            shipping_region = request.form.get('shipping_region')
            payment_method = request.form.get('payment_method')
            
            # Calculate shipping
            shipping_cost = 0
            shipping_info = db.execute("SELECT * FROM shipping_rates WHERE region = ?", (shipping_region,)).fetchone()
            if shipping_info:
                shipping_cost = shipping_info['base_cost']
                estimated_days = shipping_info['estimated_days']
            else:
                estimated_days = 5
            
            final_total = subtotal - discount_amount + shipping_cost
            
            # Create order
            tracking = f"TK{random.randint(100000,999999)}"
            estimated = (datetime.now() + timedelta(days=estimated_days)).strftime("%Y-%m-%d")
            invoice = generate_invoice_number()
            
            # Get address
            if address_id:
                addr = db.execute("SELECT * FROM user_addresses WHERE id = ?", (address_id,)).fetchone()
                address_text = f"{addr['address']}, {addr['city']}, {addr['state']}, {addr['country']}"
            else:
                address_text = request.form.get('new_address', 'Lagos, Nigeria')
            
            db.execute("""INSERT INTO orders 
                       (user_id, total, discount_amount, final_total, status, tracking_number, 
                        estimated_delivery, address, payment_method, invoice_number) 
                       VALUES (?, ?, ?, ?, 'Processing', ?, ?, ?, ?, ?)""",
                      (session['user_id'], subtotal, discount_amount, final_total, 
                       tracking, estimated, address_text, payment_method, invoice))
            order_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
            
            # Add order items
            for item in items:
                item_discount = (float(item['price']) * item['quantity']) * (discount_amount / subtotal) if subtotal > 0 else 0
                db.execute("""INSERT INTO order_items 
                           (order_id, product_id, quantity, price, discount_applied) 
                           VALUES (?, ?, ?, ?, ?)""",
                          (order_id, item['id'], item['quantity'], item['price'], item_discount))
                db.execute("UPDATE products SET stock = stock - ? WHERE id = ?", 
                          (item['quantity'], item['id']))
            
            # Update coupon usage
            if coupon_code:
                db.execute("UPDATE coupons SET uses_count = uses_count + 1 WHERE code = ?", (coupon_code,))
            
            # Clear cart
            db.execute("DELETE FROM cart WHERE user_id = ?", (session['user_id'],))
            
            # Notify admin
            db.execute("INSERT INTO admin_notifications (type, message) VALUES (?, ?)",
                      ('new_order', f'New order #{order_id} placed for ₦{final_total:,.0f}'))
            
            db.commit()
            
            # Send confirmation email
            user = db.execute("SELECT email FROM users WHERE id = ?", (session['user_id'],)).fetchone()
            if user:
                send_email(user['email'], "Order Confirmation - TK Worldwide", 
                          f"<h2>Thank you for your order!</h2><p>Order #{order_id} has been placed successfully.</p><p>Total: ₦{final_total:,.0f}</p>")
            
            # Handle Paystack payment
            if payment_method == 'paystack':
                return redirect(url_for('paystack_payment', order_id=order_id))
            
            flash(f"Order #{order_id} placed successfully! Tracking: {tracking}.", "success")
            return redirect(url_for('orders'))
        
        return render_template_string(HTML_TEMPLATE, page='checkout', cart_items=items, 
                                     subtotal=subtotal, discount=discount_amount, addresses=addresses,
                                     shipping_rates=shipping_rates, user=get_current_user())

@app.route('/paystack/pay/<int:order_id>')
def paystack_payment(order_id):
    with get_db() as db:
        order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        user = db.execute("SELECT * FROM users WHERE id = ?", (order['user_id'],)).fetchone()
        
        if not order:
            flash("Order not found.", "danger")
            return redirect(url_for('home'))
        
        # Initialize Paystack transaction
        headers = {
            'Authorization': f'Bearer {PAYSTACK_SECRET_KEY}',
            'Content-Type': 'application/json'
        }
        data = {
            'email': user['email'],
            'amount': int(order['final_total'] * 100),  # Paystack uses kobo
            'reference': f"TK{order_id}_{int(time.time())}",
            'callback_url': url_for('paystack_callback', order_id=order_id, _external=True)
        }
        
        try:
            response = requests.post('https://api.paystack.co/transaction/initialize', 
                                   headers=headers, json=data)
            result = response.json()
            
            if result.get('status'):
                # Update order with payment reference
                db.execute("UPDATE orders SET payment_reference = ? WHERE id = ?",
                          (result['data']['reference'], order_id))
                db.commit()
                
                return redirect(result['data']['authorization_url'])
            else:
                flash("Payment initialization failed. Please try again.", "danger")
                return redirect(url_for('checkout'))
        except Exception as e:
            flash(f"Payment error: {str(e)}", "danger")
            return redirect(url_for('checkout'))

@app.route('/paystack/callback/<int:order_id>')
def paystack_callback(order_id):
    reference = request.args.get('reference')
    
    # Verify payment
    headers = {'Authorization': f'Bearer {PAYSTACK_SECRET_KEY}'}
    
    try:
        response = requests.get(f'https://api.paystack.co/transaction/verify/{reference}', 
                             headers=headers)
        result = response.json()
        
        with get_db() as db:
            if result.get('status') and result['data']['status'] == 'success':
                db.execute("""UPDATE orders 
                           SET payment_status = 'Paid', status = 'Processing' 
                           WHERE id = ?""", (order_id,))
                db.commit()
                
                flash("Payment successful! Your order is being processed.", "success")
            else:
                db.execute("UPDATE orders SET payment_status = 'Failed' WHERE id = ?", (order_id,))
                db.commit()
                flash("Payment verification failed. Please contact support.", "danger')
        
        return redirect(url_for('orders'))
    except Exception as e:
        flash(f"Verification error: {str(e)}", "danger")
        return redirect(url_for('orders'))

@app.route('/orders')
def orders():
    if 'user_id' not in session:
        flash("Please login to view orders.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        user_orders = db.execute('''
            SELECT o.*, GROUP_CONCAT(p.name, ', ') as items 
            FROM orders o 
            LEFT JOIN order_items oi ON o.id = oi.order_id 
            LEFT JOIN products p ON oi.product_id = p.id 
            WHERE o.user_id = ? GROUP BY o.id ORDER BY o.date DESC
        ''', (session['user_id'],)).fetchall()
        return render_template_string(HTML_TEMPLATE, page='orders', orders=user_orders, user=get_current_user())

@app.route('/order/<int:order_id>')
def order_detail(order_id):
    if 'user_id' not in session:
        flash("Please login.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        order = db.execute('''SELECT o.* FROM orders o WHERE o.id = ? AND o.user_id = ?''', 
                          (order_id, session['user_id'])).fetchone()
        
        if not order:
            flash("Order not found.", "danger")
            return redirect(url_for('orders'))
        
        items = db.execute('''SELECT oi.*, p.name, p.image_url 
                              FROM order_items oi 
                              JOIN products p ON oi.product_id = p.id 
                              WHERE oi.order_id = ?''', (order_id,)).fetchall()
        
        return render_template_string(HTML_TEMPLATE, page='order_detail', order=order, items=items, user=get_current_user())

@app.route('/invoice/<int:order_id>')
def generate_invoice(order_id):
    if 'user_id' not in session:
        flash("Please login.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        order = db.execute('''SELECT o.*, u.username, u.email 
                              FROM orders o 
                              JOIN users u ON o.user_id = u.id 
                              WHERE o.id = ? AND (o.user_id = ? OR ?)''', 
                          (order_id, session.get('user_id', 0), session.get('is_admin', False))).fetchone()
        
        if not order:
            flash("Invoice not found.", "danger")
            return redirect(url_for('orders'))
        
        items = db.execute('''SELECT oi.*, p.name 
                              FROM order_items oi 
                              JOIN products p ON oi.product_id = p.id 
                              WHERE oi.order_id = ?''', (order_id,)).fetchall()
        
        # Generate simple HTML invoice
        invoice_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>Invoice #{order['invoice_number']}</title>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 40px; }}
                .header {{ text-align: center; margin-bottom: 30px; }}
                .logo {{ font-size: 24px; color: #ff1493; font-weight: bold; }}
                .invoice-details {{ margin-bottom: 20px; }}
                table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
                th, td {{ padding: 10px; text-align: left; border-bottom: 1px solid #ddd; }}
                th {{ background: #fff5f8; }}
                .total {{ font-weight: bold; font-size: 18px; margin-top: 20px; text-align: right; }}
            </style>
        </head>
        <body>
            <div class="header">
                <div class="logo">✦ TK WORLDWIDE ✦</div>
                <p>Global Style, Timeless Fashion</p>
            </div>
            <div class="invoice-details">
                <h2>INVOICE</h2>
                <p><strong>Invoice Number:</strong> {order['invoice_number']}</p>
                <p><strong>Order ID:</strong> #{order['id']}</p>
                <p><strong>Date:</strong> {order['date'][:10]}</p>
                <p><strong>Customer:</strong> {order['username']}</p>
                <p><strong>Email:</strong> {order['email']}</p>
            </div>
            <table>
                <tr>
                    <th>Item</th>
                    <th>Qty</th>
                    <th>Price</th>
                    <th>Total</th>
                </tr>
        """
        
        for item in items:
            invoice_html += f"""
                <tr>
                    <td>{item['name']}</td>
                    <td>{item['quantity']}</td>
                    <td>₦{item['price']:,.0f}</td>
                    <td>₦{item['price'] * item['quantity']:,.0f}</td>
                </tr>
            """
        
        invoice_html += f"""
            </table>
            <div class="total">
                <p>Subtotal: ₦{order['total']:,.0f}</p>
                <p>Discount: -₦{order['discount_amount']:,.0f}</p>
                <p>Final Total: ₦{order['final_total']:,.0f}</p>
            </div>
            <p style="margin-top: 40px; text-align: center; color: #666;">
                Thank you for shopping with TK Worldwide!<br>
                Customer Care: +2348036454804 | Email: {ADMIN_EMAIL}
            </p>
        </body>
        </html>
        """
        
        return invoice_html

# ====================== PRODUCT DETAIL ======================
@app.route('/product/<int:product_id>', methods=['GET', 'POST'])
def product_detail(product_id):
    with get_db() as db:
        product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not product:
            flash("Product not found", "danger")
            return redirect(url_for('home'))

        # Get related products
        related = db.execute("""SELECT * FROM products 
                               WHERE category = ? AND id != ? 
                               ORDER BY RANDOM() LIMIT 4""", 
                            (product['category'], product_id)).fetchall()

        if request.method == 'POST' and 'user_id' in session:
            rating = int(request.form.get('rating', 5))
            comment = request.form.get('comment', '')
            existing = db.execute("SELECT * FROM reviews WHERE product_id = ? AND user_id = ?", 
                                 (product_id, session['user_id'])).fetchone()
            if existing:
                flash("You have already reviewed this product.", "warning")
            else:
                db.execute("INSERT INTO reviews (product_id, user_id, rating, comment) VALUES (?,?,?,?)",
                           (product_id, session['user_id'], rating, comment))
                db.commit()
                flash("Thank you for your review!", "success")
            return redirect(url_for('product_detail', product_id=product_id))

        reviews = db.execute('''SELECT r.*, u.username FROM reviews r 
                                JOIN users u ON r.user_id = u.id 
                                WHERE r.product_id = ? ORDER BY r.date DESC''', (product_id,)).fetchall()
        avg_rating = db.execute("SELECT AVG(rating) FROM reviews WHERE product_id = ?", (product_id,)).fetchone()[0] or 0
        avg_rating = round(float(avg_rating), 1)

        # Check if in wishlist
        in_wishlist = False
        if 'user_id' in session:
            wish = db.execute("SELECT 1 FROM wishlist WHERE user_id = ? AND product_id = ?", 
                             (session['user_id'], product_id)).fetchone()
            in_wishlist = bool(wish)

        return render_template_string(HTML_TEMPLATE, page='product_detail', product=product, 
                                       reviews=reviews, avg_rating=avg_rating, related_products=related,
                                       in_wishlist=in_wishlist, user=get_current_user())

# ====================== PROFILE & ADDRESSES ======================
@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        flash("Please login first.", "danger")
        return redirect(url_for('login'))
    
    with get_db() as db:
        user = db.execute("SELECT * FROM users WHERE id = ?", (session['user_id'],)).fetchone()
        addresses = db.execute("SELECT * FROM user_addresses WHERE user_id = ?", (session['user_id'],)).fetchall()
        
        if request.method == 'POST':
            action = request.form.get('action')
            
            if action == 'update_profile':
                new_username = request.form.get('username', user['username'])
                new_email = request.form.get('email', user['email'])
                new_phone = request.form.get('phone', user['phone'])
                new_currency = request.form.get('currency', user['preferred_currency'])
                new_password = request.form.get('new_password')
                try:
                    db.execute("""UPDATE users 
                               SET username = ?, email = ?, phone = ?, preferred_currency = ? 
                               WHERE id = ?""", 
                               (new_username, new_email, new_phone, new_currency, session['user_id']))
                    if new_password:
                        db.execute("UPDATE users SET password = ? WHERE id = ?", 
                                   (generate_password_hash(new_password), session['user_id']))
                    db.commit()
                    flash("Profile updated successfully!", "success")
                except sqlite3.IntegrityError:
                    flash("Username or email already taken.", "danger")
            
            elif action == 'add_address':
                db.execute("""INSERT INTO user_addresses 
                           (user_id, label, address, city, state, country, postal_code, is_default) 
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                          (session['user_id'], request.form.get('label'), request.form.get('address'),
                           request.form.get('city'), request.form.get('state'), request.form.get('country', 'Nigeria'),
                           request.form.get('postal_code'), request.form.get('is_default', 0)))
                if request.form.get('is_default'):
                    db.execute("""UPDATE user_addresses SET is_default = 0 
                               WHERE user_id = ? AND id != last_insert_rowid()""", (session['user_id'],))
                db.commit()
                flash("Address added successfully!", "success")
            
            elif action == 'delete_address':
                addr_id = request.form.get('address_id')
                db.execute("DELETE FROM user_addresses WHERE id = ? AND user_id = ?", (addr_id, session['user_id']))
                db.commit()
                flash("Address removed.", "success")
        
        return render_template_string(HTML_TEMPLATE, page='profile', user=user, addresses=addresses)

# ====================== AI STYLIST ======================
@app.route('/ai-stylist', methods=['GET', 'POST'])
def ai_stylist():
    if 'ai_conversation' not in session:
        session['ai_conversation'] = []
    
    if request.method == 'POST':
        user_query = request.form.get('query', '').strip()
        if user_query:
            response = get_fashion_advice(user_query, session['ai_conversation'])
            session['ai_conversation'].append({'user': user_query, 'bot': response})
            session.modified = True
            return jsonify({'response': response, 'conversation': session['ai_conversation']})
    
    return render_template_string(HTML_TEMPLATE, page='ai_stylist', 
                                   conversation=session['ai_conversation'], user=get_current_user())

@app.route('/ai-stylist/clear', methods=['POST'])
def clear_ai_conversation():
    session['ai_conversation'] = []
    return jsonify({'success': True})

# ====================== CUSTOMER CARE & LIVE CHAT ======================
@app.route('/customer-care')
def customer_care():
    return render_template_string(HTML_TEMPLATE, page='customer_care', user=get_current_user())

@app.route('/chat/send', methods=['POST'])
def chat_send():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Please login'})
    
    message = request.form.get('message')
    session_id = session.get('chat_session_id', f"user_{session['user_id']}_{int(time.time())}")
    session['chat_session_id'] = session_id
    
    with get_db() as db:
        db.execute("INSERT INTO chat_messages (session_id, user_id, message, sender) VALUES (?, ?, ?, ?)",
                   (session_id, session['user_id'], message, 'user'))
        
        db.execute("INSERT INTO admin_notifications (type, message) VALUES (?, ?)",
                   ('new_chat', f'New message from user {session["user_id"]}'))
        db.commit()
    
    return jsonify({'success': True})

@app.route('/chat/history')
def chat_history():
    if 'user_id' not in session:
        return jsonify({'messages': []})
    
    session_id = session.get('chat_session_id')
    if not session_id:
        return jsonify({'messages': []})
    
    with get_db() as db:
        messages = db.execute('''SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at''',
                             (session_id,)).fetchall()
        
        db.execute("UPDATE chat_messages SET is_read = 1 WHERE session_id = ? AND sender = 'admin'", (session_id,))
        db.commit()
        
        return jsonify({'messages': [{'sender': m['sender'], 'text': m['message'], 'time': m['created_at']} for m in messages]})

# ====================== ADMIN PANEL (ENHANCED) ======================
@app.route('/admin')
@admin_required
def admin_panel():
    with get_db() as db:
        stats = get_admin_stats()
        products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
        users_list = db.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
        orders_list = db.execute('''SELECT o.*, u.username, u.email FROM orders o 
                                    JOIN users u ON o.user_id = u.id ORDER BY o.date DESC''').fetchall()
        notifications = db.execute("SELECT * FROM admin_notifications WHERE is_read = 0 ORDER BY created_at DESC").fetchall()
        coupons = db.execute("SELECT * FROM coupons ORDER BY id DESC").fetchall()
        
        chat_sessions = db.execute('''
            SELECT session_id, user_id, COUNT(*) as msg_count, 
                   MAX(CASE WHEN sender = 'user' AND is_read = 0 THEN 1 ELSE 0 END) as has_unread
            FROM chat_messages 
            GROUP BY session_id 
            ORDER BY MAX(created_at) DESC
        ''').fetchall()
        
        return render_template_string(HTML_TEMPLATE, page='admin', stats=stats, products=products, 
                                       users=users_list, orders=orders_list, notifications=notifications,
                                       chat_sessions=chat_sessions, coupons=coupons, user=get_current_user())

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD_PLAIN:
            with get_db() as db:
                admin = db.execute("SELECT * FROM users WHERE username = ?", (ADMIN_USERNAME,)).fetchone()
                if admin:
                    session['user_id'] = admin['id']
                    session['is_admin'] = True
                    db.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?", (admin['id'],))
                    db.commit()
                    flash("Welcome to Admin Panel!", "success")
                    return redirect(url_for('admin_panel'))
        
        flash("Invalid admin credentials.", "danger")
    
    return render_template_string(HTML_TEMPLATE, page='admin_login')

@app.route('/admin/user/<int:user_id>', methods=['GET', 'POST'])
@admin_required
def admin_user_detail(user_id):
    with get_db() as db:
        user_detail = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        user_orders = db.execute('''SELECT o.* FROM orders o WHERE o.user_id = ? ORDER BY o.date DESC''', (user_id,)).fetchall()
        
        if request.method == 'POST':
            action = request.form.get('action')
            if action == 'toggle_admin':
                new_status = 0 if user_detail['is_admin'] else 1
                db.execute("UPDATE users SET is_admin = ? WHERE id = ?", (new_status, user_id))
                db.commit()
                flash(f"User admin status updated.", "success")
            elif action == 'toggle_active':
                new_status = 0 if user_detail['is_active'] else 1
                db.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_status, user_id))
                db.commit()
                flash(f"User account {'activated' if new_status else 'suspended'}.", "success")
            elif action == 'reset_password':
                new_pass = request.form.get('new_password')
                if new_pass:
                    db.execute("UPDATE users SET password = ? WHERE id = ?", (generate_password_hash(new_pass), user_id))
                    db.commit()
                    flash("Password reset successfully.", "success")
            elif action == 'delete':
                db.execute("DELETE FROM users WHERE id = ?", (user_id,))
                db.commit()
                flash("User deleted.", "success")
                return redirect(url_for('admin_panel'))
            
            return redirect(url_for('admin_user_detail', user_id=user_id))
        
        return render_template_string(HTML_TEMPLATE, page='admin_user_detail', user_detail=user_detail, 
                                       user_orders=user_orders, user=get_current_user())

@app.route('/admin/add_product', methods=['POST'])
@admin_required
def admin_add_product():
    with get_db() as db:
        additional_images = json.dumps(request.form.getlist('additional_images[]'))
        db.execute("""INSERT INTO products 
                  (name, designer, price, category, subcategory, sizes, colors, stock, 
                   description, image_url, additional_images, featured, discount_percent) 
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
               (request.form['name'], request.form['designer'], float(request.form['price']),
                request.form['category'], request.form.get('subcategory', ''), request.form['sizes'], 
                request.form['colors'], int(request.form['stock']), request.form['description'], 
                request.form['image_url'], additional_images,
                1 if request.form.get('featured') else 0,
                int(request.form.get('discount_percent', 0))))
        db.commit()
    flash("Product added successfully!", "success")
    return redirect(url_for('admin_panel'))

@app.route('/admin/edit_product/<int:product_id>', methods=['POST'])
@admin_required
def admin_edit_product(product_id):
    with get_db() as db:
        additional_images = json.dumps(request.form.getlist('additional_images[]'))
        db.execute("""UPDATE products 
                  SET name=?, designer=?, price=?, category=?, subcategory=?, sizes=?, colors=?, 
                      stock=?, description=?, image_url=?, additional_images=?, featured=?, discount_percent=?
                  WHERE id=?""",
               (request.form['name'], request.form['designer'], float(request.form['price']),
                request.form['category'], request.form.get('subcategory', ''), request.form['sizes'], 
                request.form['colors'], int(request.form['stock']), request.form['description'], 
                request.form['image_url'], additional_images,
                1 if request.form.get('featured') else 0,
                int(request.form.get('discount_percent', 0)), product_id))
        db.commit()
    flash("Product updated!", "success")
    return redirect(url_for('admin_panel'))

@app.route('/admin/delete_product/<int:product_id>')
@admin_required
def admin_delete_product(product_id):
    with get_db() as db:
        db.execute("DELETE FROM products WHERE id = ?", (product_id,))
        db.commit()
    flash("Product deleted!", "success")
    return redirect(url_for('admin_panel'))

@app.route('/admin/bulk_upload', methods=['POST'])
@admin_required
def bulk_upload_products():
    if 'csv_file' not in request.files:
        flash("No file uploaded.", "danger")
        return redirect(url_for('admin_panel'))
    
    file = request.files['csv_file']
    if not file.filename.endswith('.csv'):
        flash("Please upload a CSV file.", "danger")
        return redirect(url_for('admin_panel'))
    
    import csv
    stream = io.StringIO(file.stream.read().decode("UTF8"), newline=None)
    csv_reader = csv.DictReader(stream)
    
    with get_db() as db:
        count = 0
        for row in csv_reader:
            try:
                db.execute("""INSERT INTO products 
                           (name, designer, price, category, sizes, colors, stock, description, image_url) 
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                          (row['name'], row['designer'], float(row['price']), row['category'],
                           row['sizes'], row['colors'], int(row['stock']), row.get('description', ''),
                           row.get('image_url', '')))
                count += 1
            except Exception as e:
                print(f"Error importing row: {e}")
        
        db.commit()
    
    flash(f"{count} products imported successfully!", "success")
    return redirect(url_for('admin_panel'))

@app.route('/admin/update_order/<int:order_id>', methods=['POST'])
@admin_required
def admin_update_order(order_id):
    status = request.form.get('status')
    
    with get_db() as db:
        db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        
        order = db.execute('''SELECT o.*, u.email FROM orders o JOIN users u ON o.user_id = u.id 
                              WHERE o.id = ?''', (order_id,)).fetchone()
        if order:
            send_email(order['email'], f"Order Update - TK Worldwide",
                      f"<h2>Order #{order_id} Update</h2><p>Your order status has been updated to: <strong>{status}</strong></p>")
        
        db.commit()
    
    flash(f"Order #{order_id} updated to {status}", "success")
    return redirect(url_for('admin_panel'))

@app.route('/admin/add_coupon', methods=['POST'])
@admin_required
def admin_add_coupon():
    with get_db() as db:
        db.execute("""INSERT INTO coupons 
                   (code, discount_percent, max_uses, valid_from, valid_until, is_active) 
                   VALUES (?, ?, ?, ?, ?, ?)""",
                  (request.form['code'].upper(), int(request.form['discount_percent']),
                   int(request.form.get('max_uses', 0)) or None,
                   request.form.get('valid_from'), request.form.get('valid_until'),
                   1 if request.form.get('is_active') else 0))
        db.commit()
    flash("Coupon added successfully!", "success")
    return redirect(url_for('admin_panel'))

@app.route('/admin/mark_notification_read/<int:notif_id>')
@admin_required
def mark_notification_read(notif_id):
    with get_db() as db:
        db.execute("UPDATE admin_notifications SET is_read = 1 WHERE id = ?", (notif_id,))
        db.commit()
    return jsonify({'success': True})

@app.route('/admin/chat/<session_id>')
@admin_required
def admin_chat_detail(session_id):
    with get_db() as db:
        messages = db.execute('''SELECT c.*, u.username FROM chat_messages c 
                                  LEFT JOIN users u ON c.user_id = u.id 
                                  WHERE c.session_id = ? ORDER BY c.created_at''', (session_id,)).fetchall()
        
        db.execute("UPDATE chat_messages SET is_read = 1 WHERE session_id = ? AND sender = 'user'", (session_id,))
        db.commit()
        
        return render_template_string(HTML_TEMPLATE, page='admin_chat', messages=messages, 
                                       session_id=session_id, user=get_current_user())

@app.route('/admin/chat/send', methods=['POST'])
@admin_required
def admin_chat_send():
    session_id = request.form.get('session_id')
    message = request.form.get('message')
    
    with get_db() as db:
        db.execute("INSERT INTO chat_messages (session_id, user_id, message, sender) VALUES (?, ?, ?, ?)",
                   (session_id, 0, message, 'admin'))
        db.commit()
    
    return jsonify({'success': True})

@app.route('/admin/reports')
@admin_required
def admin_reports():
    with get_db() as db:
        # Sales by date
        sales_by_date = db.execute('''
            SELECT date(date) as sale_date, COUNT(*) as orders, SUM(final_total) as revenue
            FROM orders WHERE payment_status = 'Paid'
            GROUP BY sale_date ORDER BY sale_date DESC LIMIT 30
        ''').fetchall()
        
        # Top selling products
        top_products = db.execute('''
            SELECT p.name, SUM(oi.quantity) as total_qty, SUM(oi.price * oi.quantity) as total_revenue
            FROM order_items oi
            JOIN products p ON oi.product_id = p.id
            JOIN orders o ON oi.order_id = o.id
            WHERE o.payment_status = 'Paid'
            GROUP BY p.id ORDER BY total_qty DESC LIMIT 10
        ''').fetchall()
        
        # Low stock alert
        low_stock = db.execute("SELECT * FROM products WHERE stock < 5 ORDER BY stock ASC").fetchall()
        
        return render_template_string(HTML_TEMPLATE, page='admin_reports', 
                                     sales_by_date=sales_by_date, top_products=top_products,
                                     low_stock=low_stock, user=get_current_user())

# ====================== HTML TEMPLATE ======================
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>TK Worldwide Clothing • Global Style, Timeless Fashion</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css" rel="stylesheet">
    <link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@400;700&family=Inter:wght@300;400;600&display=swap" rel="stylesheet">
    <style>
        :root { 
            --bg: #ffffff; 
            --card: #fff5f8; 
            --pink: #ff69b4; 
            --pink-dark: #ff1493;
            --pink-light: #ffb6c1;
            --text: #333333;
            --text-muted: #666666;
            --dark-bg: #1a1a2e;
            --dark-card: #16213e;
        }
        
        body { 
            background: var(--bg); 
            color: var(--text); 
            font-family: 'Inter', sans-serif;
            transition: background 0.3s, color 0.3s;
        }
        
        body.dark-mode {
            background: var(--dark-bg);
            color: #ffffff;
            --card: var(--dark-card);
            --text: #ffffff;
            --text-muted: #b0b0b0;
        }
        
        h1, h2, h3, h4, h5, .navbar-brand {
            font-family: 'Playfair Display', serif;
        }
        
        /* Logo Styles */
        .brand-logo {
            display: flex;
            align-items: center;
            gap: 10px;
        }
        
        .logo-icon {
            width: 40px;
            height: 40px;
            background: linear-gradient(135deg, var(--pink), var(--pink-dark));
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            font-size: 20px;
            position: relative;
        }
        
        .logo-icon::before {
            content: "TK";
            font-weight: bold;
            font-size: 14px;
        }
        
        .logo-text {
            display: flex;
            flex-direction: column;
            line-height: 1.2;
        }
        
        .logo-main {
            font-size: 1.5rem;
            font-weight: 700;
            color: var(--pink-dark);
        }
        
        .logo-sub {
            font-size: 0.7rem;
            color: var(--text-muted);
            letter-spacing: 2px;
        }
        
        .navbar { 
            background: rgba(255,255,255,0.98) !important; 
            backdrop-filter: blur(10px);
            border-bottom: 2px solid var(--pink-light);
            box-shadow: 0 2px 20px rgba(255,105,180,0.1);
        }
        
        body.dark-mode .navbar {
            background: rgba(26,26,46,0.98) !important;
            border-bottom-color: var(--pink-dark);
        }
        
        .navbar-brand {
            color: var(--pink-dark) !important;
        }
        
        .nav-link {
            color: var(--text) !important;
            transition: all 0.3s;
            font-weight: 500;
        }
        .nav-link:hover {
            color: var(--pink-dark) !important;
        }
        
        .mega-menu {
            position: static !important;
        }
        
        .mega-menu .dropdown-menu {
            width: 100%;
            left: 0;
            right: 0;
            padding: 20px;
            border: none;
            box-shadow: 0 10px 40px rgba(0,0,0,0.1);
        }
        
        .product-card { 
            background: white; 
            transition: all 0.3s ease;
            border: 1px solid #ffe4ec;
            border-radius: 15px;
            overflow: hidden;
        }
        body.dark-mode .product-card {
            background: var(--dark-card);
            border-color: var(--pink-dark);
        }
        .product-card:hover { 
            transform: translateY(-10px); 
            box-shadow: 0 20px 40px rgba(255,105,180,0.15);
            border-color: var(--pink);
        }
        
        .btn-pink { 
            background: linear-gradient(135deg, var(--pink), var(--pink-dark)); 
            color: white; 
            font-weight: 600;
            border: none;
            transition: all 0.3s;
            border-radius: 25px;
            padding: 10px 25px;
        }
        .btn-pink:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(255,105,180,0.4);
            color: white;
        }
        
        .btn-floating-ai {
            position: fixed;
            bottom: 30px;
            right: 30px;
            width: 60px;
            height: 60px;
            border-radius: 50%;
            background: linear-gradient(135deg, var(--pink), var(--pink-dark));
            color: white;
            border: none;
            box-shadow: 0 5px 20px rgba(255,105,180,0.4);
            z-index: 1000;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 24px;
            cursor: pointer;
            transition: all 0.3s;
        }
        
        .btn-floating-ai:hover {
            transform: scale(1.1) rotate(10deg);
            box-shadow: 0 8px 30px rgba(255,105,180,0.6);
        }
        
        .btn-floating-ai::after {
            content: "AI Stylist";
            position: absolute;
            right: 70px;
            background: var(--pink-dark);
            color: white;
            padding: 5px 10px;
            border-radius: 5px;
            font-size: 12px;
            white-space: nowrap;
            opacity: 0;
            transition: opacity 0.3s;
            pointer-events: none;
        }
        
        .btn-floating-ai:hover::after {
            opacity: 1;
        }
        
        .chat-box { 
            height: 400px; 
            overflow-y: auto; 
            background: white; 
            padding: 20px; 
            border-radius: 15px;
            border: 2px solid #ffe4ec;
        }
        body.dark-mode .chat-box {
            background: var(--dark-card);
            border-color: var(--pink-dark);
        }
        
        .chat-message {
            margin-bottom: 15px;
            padding: 12px 18px;
            border-radius: 20px;
            max-width: 80%;
            animation: fadeIn 0.3s ease;
        }
        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }
        .chat-message.user {
            background: linear-gradient(135deg, var(--pink), var(--pink-dark));
            color: white;
            margin-left: auto;
            text-align: right;
        }
        .chat-message.bot {
            background: #fff5f8;
            color: var(--text);
            border: 1px solid #ffe4ec;
        }
        body.dark-mode .chat-message.bot {
            background: var(--dark-card);
            border-color: var(--pink);
            color: white;
        }
        .chat-message.admin {
            background: #e8f5e9;
            color: #2e7d32;
            border: 1px solid #c8e6c9;
        }
        
        .hero-section {
            background: linear-gradient(135deg, rgba(255,240,245,0.95), rgba(255,255,255,0.95)), url('https://images.unsplash.com/photo-1558171813-4c088753af8f?w=1600');
            background-size: cover;
            background-position: center;
            padding: 120px 0 80px;
            margin-top: -20px;
        }
        body.dark-mode .hero-section {
            background: linear-gradient(135deg, rgba(26,26,46,0.95), rgba(22,33,62,0.95)), url('https://images.unsplash.com/photo-1558171813-4c088753af8f?w=1600');
        }
        
        .form-control, .form-select {
            background: white !important;
            border: 2px solid #ffe4ec;
            color: var(--text) !important;
            border-radius: 10px;
        }
        body.dark-mode .form-control, body.dark-mode .form-select {
            background: var(--dark-card) !important;
            border-color: var(--pink-dark);
            color: white !important;
        }
        .form-control:focus, .form-select:focus {
            border-color: var(--pink);
            box-shadow: 0 0 0 0.2rem rgba(255,105,180,0.25);
        }
        
        .badge-pink {
            background: var(--pink);
            color: white;
        }
        .text-pink {
            color: var(--pink-dark);
        }
        .border-pink {
            border-color: var(--pink) !important;
        }
        
        .table-light {
            background: white;
        }
        body.dark-mode .table-light {
            background: var(--dark-card);
            color: white;
        }
        .table-light th {
            border-color: #ffe4ec;
            color: var(--pink-dark);
            background: #fff5f8;
        }
        body.dark-mode .table-light th {
            background: var(--dark-card);
            color: var(--pink);
        }
        
        .alert {
            border: none;
            border-radius: 10px;
        }
        
        .rating-stars {
            color: #ffc107;
        }
        
        .review-card {
            background: white;
            border-left: 4px solid var(--pink);
            padding: 20px;
            margin-bottom: 15px;
            border-radius: 0 10px 10px 0;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
        }
        body.dark-mode .review-card {
            background: var(--dark-card);
        }
        
        .stat-card {
            background: white;
            border-radius: 15px;
            padding: 25px;
            box-shadow: 0 5px 20px rgba(255,105,180,0.1);
            border: 1px solid #ffe4ec;
            transition: transform 0.3s;
        }
        body.dark-mode .stat-card {
            background: var(--dark-card);
            border-color: var(--pink-dark);
        }
        .stat-card:hover {
            transform: translateY(-5px);
        }
        
        .stat-icon {
            width: 60px;
            height: 60px;
            background: linear-gradient(135deg, var(--pink), var(--pink-dark));
            border-radius: 15px;
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            font-size: 24px;
            margin-bottom: 15px;
        }
        
        .notification-badge {
            position: absolute;
            top: -5px;
            right: -5px;
            background: #dc3545;
            color: white;
            border-radius: 50%;
            width: 20px;
            height: 20px;
            font-size: 12px;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        
        .typing-indicator {
            display: none;
            padding: 10px;
            color: var(--pink);
        }
        .typing-indicator.active {
            display: block;
        }
        
        .fade-in {
            animation: fadeIn 0.5s ease;
        }
        
        .smooth-scroll {
            scroll-behavior: smooth;
        }
        
        ::-webkit-scrollbar {
            width: 8px;
        }
        ::-webkit-scrollbar-track {
            background: #f1f1f1;
        }
        ::-webkit-scrollbar-thumb {
            background: var(--pink);
            border-radius: 4px;
        }
        ::-webkit-scrollbar-thumb:hover {
            background: var(--pink-dark);
        }
        
        .category-hero {
            height: 300px;
            background-size: cover;
            background-position: center;
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            text-shadow: 2px 2px 4px rgba(0,0,0,0.5);
            margin-bottom: 40px;
        }
        
        .wishlist-btn {
            position: absolute;
            top: 10px;
            right: 10px;
            background: white;
            border: none;
            width: 40px;
            height: 40px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            transition: all 0.3s;
            z-index: 10;
        }
        
        .wishlist-btn:hover, .wishlist-btn.active {
            background: var(--pink);
            color: white;
        }
        
        .discount-badge {
            position: absolute;
            top: 10px;
            left: 10px;
            background: #dc3545;
            color: white;
            padding: 5px 10px;
            border-radius: 5px;
            font-weight: bold;
            z-index: 10;
        }
        
        .price-original {
            text-decoration: line-through;
            color: #999;
            margin-right: 10px;
        }
        
        .admin-sidebar {
            background: linear-gradient(180deg, var(--pink-dark), var(--pink));
            min-height: 100vh;
            color: white;
            padding: 20px;
        }
        
        .admin-sidebar a {
            color: white;
            text-decoration: none;
            display: block;
            padding: 10px 15px;
            border-radius: 10px;
            margin-bottom: 5px;
            transition: all 0.3s;
        }
        
        .admin-sidebar a:hover, .admin-sidebar a.active {
            background: rgba(255,255,255,0.2);
        }
        
        .chart-container {
            background: white;
            border-radius: 15px;
            padding: 20px;
            margin-bottom: 20px;
        }
        body.dark-mode .chart-container {
            background: var(--dark-card);
        }
    </style>
</head>
<body class="smooth-scroll">

<nav class="navbar navbar-expand-lg fixed-top">
    <div class="container">
        <a class="navbar-brand brand-logo" href="/">
            <div class="logo-icon"></div>
            <div class="logo-text">
                <span class="logo-main">TK Worldwide</span>
                <span class="logo-sub">GLOBAL STYLE</span>
            </div>
        </a>
        <button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#navbarNav">
            <span class="navbar-toggler-icon"></span>
        </button>
        <div class="collapse navbar-collapse" id="navbarNav">
            <ul class="navbar-nav me-auto">
                <li class="nav-item dropdown mega-menu">
                    <a class="nav-link dropdown-toggle" href="#" role="button" data-bs-toggle="dropdown">
                        <i class="fas fa-th-large me-1"></i> Categories
                    </a>
                    <div class="dropdown-menu">
                        <div class="row">
                            <div class="col-md-3">
                                <h6 class="dropdown-header text-pink"><i class="fas fa-male me-2"></i>Men</h6>
                                <a class="dropdown-item" href="/men">All Men's Wear</a>
                                <a class="dropdown-item" href="/men?subcategory=Traditional">Traditional</a>
                                <a class="dropdown-item" href="/men?subcategory=Casual">Casual</a>
                            </div>
                            <div class="col-md-3">
                                <h6 class="dropdown-header text-pink"><i class="fas fa-female me-2"></i>Women</h6>
                                <a class="dropdown-item" href="/women">All Women's Wear</a>
                                <a class="dropdown-item" href="/women?subcategory=Traditional">Traditional</a>
                                <a class="dropdown-item" href="/women?subcategory=Party">Party Wear</a>
                                <a class="dropdown-item" href="/women?subcategory=Bridal">Bridal</a>
                            </div>
                            <div class="col-md-3">
                                <h6 class="dropdown-header text-pink"><i class="fas fa-child me-2"></i>Kids</h6>
                                <a class="dropdown-item" href="/kids">All Kids' Wear</a>
                                <a class="dropdown-item" href="/kids?subcategory=Traditional">Traditional</a>
                                <a class="dropdown-item" href="/kids?subcategory=Casual">Casual</a>
                            </div>
                            <div class="col-md-3">
                                <h6 class="dropdown-header text-pink"><i class="fas fa-cut me-2"></i>Materials</h6>
                                <a class="dropdown-item" href="/materials">All Fabrics</a>
                                <a class="dropdown-item" href="/materials?subcategory=Adire">Adire</a>
                                <a class="dropdown-item" href="/materials?subcategory=Ankara">Ankara</a>
                                <a class="dropdown-item" href="/materials?subcategory=Aso-Oke">Aso-Oke</a>
                            </div>
                        </div>
                    </div>
                </li>
                <li class="nav-item"><a class="nav-link" href="/men">Men</a></li>
                <li class="nav-item"><a class="nav-link" href="/women">Women</a></li>
                <li class="nav-item"><a class="nav-link" href="/kids">Kids</a></li>
                <li class="nav-item"><a class="nav-link" href="/materials">Materials</a></li>
                <li class="nav-item"><a class="nav-link" href="/ai-stylist"><i class="fas fa-magic me-1"></i> AI Stylist</a></li>
            </ul>
            
            <form class="d-flex me-3" action="/search" method="get">
                <div class="input-group">
                    <input type="search" name="q" class="form-control" placeholder="Search..." aria-label="Search">
                    <button class="btn btn-outline-pink" type="submit"><i class="fas fa-search"></i></button>
                </div>
            </form>
            
            <div class="d-flex align-items-center">
                <button onclick="toggleDarkMode()" class="btn btn-link text-dark me-2" style="text-decoration: none;">
                    <i class="fas fa-moon" id="darkModeIcon"></i>
                </button>
                
                {% if user %}
                <a href="/wishlist" class="btn btn-link text-dark position-relative me-2" style="text-decoration: none;">
                    <i class="fas fa-heart"></i>
                </a>
                <a href="/cart" class="btn btn-link text-dark position-relative me-2" style="text-decoration: none;">
                    <i class="fas fa-shopping-cart"></i>
                    <span class="position-absolute top-0 start-100 translate-middle badge rounded-pill bg-danger" style="font-size: 0.5em;">
                        {{ cart_count if cart_count else 0 }}
                    </span>
                </a>
                {% endif %}
                
                {% if user and user['is_admin'] %}
                <a href="/admin" class="btn btn-warning me-2">
                    <i class="fas fa-cog"></i> Admin
                </a>
                {% endif %}
                
                {% if user %}
                <div class="dropdown">
                    <button class="btn btn-outline-dark dropdown-toggle" type="button" data-bs-toggle="dropdown">
                        <i class="fas fa-user"></i> {{ user['username'] }}
                    </button>
                    <ul class="dropdown-menu dropdown-menu-end">
                        <li><a class="dropdown-item" href="/profile"><i class="fas fa-user-circle me-2"></i>Profile</a></li>
                        <li><a class="dropdown-item" href="/orders"><i class="fas fa-box me-2"></i>My Orders</a></li>
                        <li><a class="dropdown-item" href="/wishlist"><i class="fas fa-heart me-2"></i>Wishlist</a></li>
                        <li><hr class="dropdown-divider"></li>
                        <li><a class="dropdown-item text-danger" href="/logout"><i class="fas fa-sign-out-alt me-2"></i>Logout</a></li>
                    </ul>
                </div>
                {% else %}
                <a href="/login" class="btn btn-outline-dark me-2">Login</a>
                <a href="/register" class="btn btn-pink">Register</a>
                {% endif %}
            </div>
        </div>
    </div>
</nav>

<div class="container mt-5 pt-4">
    {% with messages = get_flashed_messages(with_categories=true) %}
        {% if messages %}
            {% for cat, msg in messages %}
            <div class="alert alert-{{ 'success' if cat=='success' else 'danger' if cat=='danger' else 'warning' if cat=='warning' else 'info' }} alert-dismissible fade show mt-3">
                {{ msg }}
                <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
            </div>
            {% endfor %}
        {% endif %}
    {% endwith %}

    {% if page == 'home' %}
    <div class="hero-section text-center mb-5 rounded">
        <h1 class="display-4 mb-3 text-pink">Global Style, Timeless Fashion</h1>
        <p class="lead mb-4 text-muted">Discover authentic Nigerian fashion crafted by world-renowned designers</p>
        <div class="d-flex justify-content-center gap-3">
            <a href="#collection" class="btn btn-pink btn-lg px-5">Shop Now</a>
            <a href="/ai-stylist" class="btn btn-outline-pink btn-lg"><i class="fas fa-magic me-2"></i>Ask AI Stylist</a>
        </div>
    </div>
    
    <h2 id="collection" class="text-center mb-5 text-pink">
        <i class="fas fa-heart me-2"></i>Featured Collection
    </h2>
    <div class="row g-4 mb-5">
        {% for p in featured_products %}
        <div class="col-md-6 col-lg-3 fade-in">
            <div class="product-card card h-100 position-relative">
                {% if p['discount_percent'] > 0 %}
                <span class="discount-badge">-{{ p['discount_percent'] }}%</span>
                {% endif %}
                <div style="height:300px; overflow:hidden; position: relative;">
                    <img src="{{ p['image_url'] }}" class="card-img-top" style="height:100%; width:100%; object-fit:cover; transition:transform 0.3s;" onmouseover="this.style.transform='scale(1.05)'" onmouseout="this.style.transform='scale(1)'">
                    {% if user %}
                    <button class="wishlist-btn" onclick="toggleWishlist({{ p['id'] }})">
                        <i class="far fa-heart"></i>
                    </button>
                    {% endif %}
                </div>
                <div class="card-body d-flex flex-column">
                    <span class="badge bg-secondary mb-2" style="width:fit-content;">{{ p['category'] }}</span>
                    <h5 class="card-title">{{ p['name'] }}</h5>
                    <p class="text-muted mb-1"><i class="fas fa-user-tie me-1"></i> {{ p['designer'] }}</p>
                    <div class="mt-auto">
                        {% if p['discount_percent'] > 0 %}
                        <p class="mb-0">
                            <span class="price-original">₦{{ "{:,.0f}".format(p['price']) }}</span>
                            <span class="fw-bold fs-5 text-pink">₦{{ "{:,.0f}".format(p['price'] * (1 - p['discount_percent']/100)) }}</span>
                        </p>
                        {% else %}
                        <p class="fw-bold fs-5 text-pink">₦{{ "{:,.0f}".format(p['price']) }}</p>
                        {% endif %}
                    </div>
                    <a href="/product/{{ p['id'] }}" class="btn btn-outline-pink w-100 mt-2">View Details</a>
                </div>
            </div>
        </div>
        {% endfor %}
    </div>
    
    <h2 class="text-center mb-5 text-pink">
        <i class="fas fa-star me-2"></i>New Arrivals
    </h2>
    <div class="row g-4 mb-5">
        {% for p in new_arrivals %}
        <div class="col-md-3 fade-in">
            <div class="product-card card h-100">
                <div style="height:250px; overflow:hidden;">
                    <img src="{{ p['image_url'] }}" class="card-img-top" style="height:100%; width:100%; object-fit:cover;">
                </div>
                <div class="card-body">
                    <h6 class="card-title">{{ p['name'] }}</h6>
                    <p class="fw-bold text-pink mb-0">₦{{ "{:,.0f}".format(p['price']) }}</p>
                </div>
            </div>
        </div>
        {% endfor %}
    </div>
    
    <div class="row text-center py-5 my-5 border-top border-bottom border-pink">
        <div class="col-md-4 mb-4">
            <i class="fas fa-shipping-fast fa-3x mb-3 text-pink"></i>
            <h4>Fast Delivery</h4>
            <p class="text-muted">3-5 business days nationwide</p>
        </div>
        <div class="col-md-4 mb-4">
            <i class="fas fa-shield-alt fa-3x mb-3 text-pink"></i>
            <h4>Secure Payment</h4>
            <p class="text-muted">100% secure checkout with Paystack</p>
        </div>
        <div class="col-md-4 mb-4">
            <i class="fas fa-undo fa-3x mb-3 text-pink"></i>
            <h4>Easy Returns</h4>
            <p class="text-muted">14-day return policy</p>
        </div>
    </div>
    {% endif %}

    {% if page == 'category' %}
    <div class="category-hero rounded" style="background-image: linear-gradient(rgba(0,0,0,0.5), rgba(0,0,0,0.5)), url('https://images.unsplash.com/photo-1558171813-4c088753af8f?w=1200');">
        <div class="text-center">
            <h1 class="display-4">{{ category }}'s Collection</h1>
            <p class="lead">Discover our exquisite {{ category.lower() }}'s fashion</p>
        </div>
    </div>
    
    <div class="row g-4">
        {% for p in products %}
        <div class="col-md-6 col-lg-3 fade-in">
            <div class="product-card card h-100 position-relative">
                {% if p['discount_percent'] > 0 %}
                <span class="discount-badge">-{{ p['discount_percent'] }}%</span>
                {% endif %}
                <div style="height:300px; overflow:hidden;">
                    <img src="{{ p['image_url'] }}" class="card-img-top" style="height:100%; width:100%; object-fit:cover;">
                </div>
                <div class="card-body d-flex flex-column">
                    <span class="badge bg-secondary mb-2" style="width:fit-content;">{{ p['subcategory'] or p['category'] }}</span>
                    <h5 class="card-title">{{ p['name'] }}</h5>
                    <p class="text-muted mb-1"><i class="fas fa-user-tie me-1"></i> {{ p['designer'] }}</p>
                    <div class="mt-auto">
                        {% if p['discount_percent'] > 0 %}
                        <p class="mb-0">
                            <span class="price-original">₦{{ "{:,.0f}".format(p['price']) }}</span>
                            <span class="fw-bold fs-5 text-pink">₦{{ "{:,.0f}".format(p['price'] * (1 - p['discount_percent']/100)) }}</span>
                        </p>
                        {% else %}
                        <p class="fw-bold fs-5 text-pink">₦{{ "{:,.0f}".format(p['price']) }}</p>
                        {% endif %}
                    </div>
                    <a href="/product/{{ p['id'] }}" class="btn btn-outline-pink w-100 mt-2">View Details</a>
                </div>
            </div>
        </div>
        {% else %}
        <div class="col-12 text-center py-5">
            <i class="fas fa-box-open fa-4x mb-3 text-muted"></i>
            <h3>No products found</h3>
            <p class="text-muted">Check back soon for new arrivals!</p>
        </div>
        {% endfor %}
    </div>
    {% endif %}

    {% if page == 'search' %}
    <h2 class="mb-4 text-pink">Search Results for "{{ query }}"</h2>
    <div class="row g-4">
        {% for p in products %}
        <div class="col-md-6 col-lg-3 fade-in">
            <div class="product-card card h-100">
                <div style="height:300px; overflow:hidden;">
                    <img src="{{ p['image_url'] }}" class="card-img-top" style="height:100%; width:100%; object-fit:cover;">
                </div>
                <div class="card-body">
                    <h5 class="card-title">{{ p['name'] }}</h5>
                    <p class="fw-bold text-pink">₦{{ "{:,.0f}".format(p['price']) }}</p>
                    <a href="/product/{{ p['id'] }}" class="btn btn-outline-pink w-100">View Details</a>
                </div>
            </div>
        </div>
        {% else %}
        <div class="col-12 text-center py-5">
            <i class="fas fa-search fa-4x mb-3 text-muted"></i>
            <h3>No products found</h3>
            <p class="text-muted">Try different search terms</p>
        </div>
        {% endfor %}
    </div>
    {% endif %}

    {% if page == 'product_detail' %}
    <div class="row mt-4 fade-in">
        <div class="col-md-6 mb-4">
            <div class="position-sticky" style="top:100px;">
                <img src="{{ product['image_url'] }}" class="img-fluid rounded shadow mb-3" style="width:100%; max-height:600px; object-fit:cover; border-radius:15px;">
                {% if product['additional_images'] %}
                <div class="row g-2">
                    {% for img in json.loads(product['additional_images']) %}
                    <div class="col-3">
                        <img src="{{ img }}" class="img-fluid rounded cursor-pointer" style="height:80px; object-fit:cover; cursor:pointer;" onclick="this.previousElementSibling.src=this.src">
                    </div>
                    {% endfor %}
                </div>
                {% endif %}
            </div>
        </div>
        <div class="col-md-6">
            <span class="badge bg-secondary mb-2">{{ product['category'] }}</span>
            <h2>{{ product['name'] }}</h2>
            <p class="text-muted"><i class="fas fa-user-tie me-1"></i> Designed by {{ product['designer'] }}</p>
            
            {% if product['discount_percent'] > 0 %}
            <h3 class="mb-3">
                <span class="price-original">₦{{ "{:,.0f}".format(product['price']) }}</span>
                <span class="text-pink">₦{{ "{:,.0f}".format(product['price'] * (1 - product['discount_percent']/100)) }}</span>
                <span class="badge bg-danger ms-2">-{{ product['discount_percent'] }}%</span>
            </h3>
            {% else %}
            <h3 class="mb-3 text-pink">₦{{ "{:,.0f}".format(product['price']) }}</h3>
            {% endif %}
            
            <div class="card p-4 mb-4" style="background:#fff5f8; border:none; border-radius:15px;">
                <h5>Description</h5>
                <p class="mb-0">{{ product['description'] or 'Beautiful fashion piece crafted with premium materials.' }}</p>
                <hr style="border-color:#ffe4ec;">
                <p class="mb-1"><strong>Available Sizes:</strong> {{ product['sizes'] }}</p>
                <p class="mb-1"><strong>Colors:</strong> {{ product['colors'] }}</p>
                <p class="mb-0"><strong>Stock:</strong> {{ product['stock'] }} units available</p>
            </div>
            
            {% if product['stock'] > 0 %}
            <form action="/add_to_cart/{{ product['id'] }}" method="post" class="mb-4">
                <div class="row g-2 align-items-center mb-3">
                    <div class="col-auto">
                        <label class="form-label mb-0">Quantity:</label>
                    </div>
                    <div class="col-auto">
                        <input type="number" name="quantity" value="1" min="1" max="{{ product['stock'] }}" class="form-control" style="width:80px;">
                    </div>
                </div>
                <div class="d-flex gap-2">
                    <button type="submit" class="btn btn-pink btn-lg flex-grow-1"><i class="fas fa-cart-plus me-2"></i>Add to Cart</button>
                    {% if user %}
                    <a href="/add_to_wishlist/{{ product['id'] }}" class="btn btn-outline-danger btn-lg">
                        <i class="fas fa-heart{% if not in_wishlist %}-o{% endif %}"></i>
                    </a>
                    {% endif %}
                </div>
            </form>
            {% else %}
            <div class="alert alert-warning mb-4">Out of Stock</div>
            {% endif %}
            
            <div class="mb-4">
                <h4 class="mb-3">Customer Reviews <span class="fs-5 text-muted">({{ reviews|length }})</span></h4>
                <div class="d-flex align-items-center mb-3">
                    <h2 class="mb-0 me-2">{{ avg_rating }}</h2>
                    <div class="rating-stars fs-4">
                        {% for i in range(5) %}
                            {% if i < avg_rating|int %}
                                <i class="fas fa-star"></i>
                            {% else %}
                                <i class="far fa-star"></i>
                            {% endif %}
                        {% endfor %}
                    </div>
                </div>
                
                {% for r in reviews %}
                <div class="review-card">
                    <div class="d-flex justify-content-between align-items-start">
                        <strong><i class="fas fa-user-circle me-1 text-pink"></i> {{ r['username'] }}</strong>
                        <small class="text-muted">{{ r['date'][:10] }}</small>
                    </div>
                    <div class="rating-stars mb-2">
                        {% for i in range(5) %}
                            {% if i < r['rating'] %}
                                <i class="fas fa-star"></i>
                            {% else %}
                                <i class="far fa-star"></i>
                            {% endif %}
                        {% endfor %}
                    </div>
                    <p class="mb-0">{{ r['comment'] }}</p>
                </div>
                {% else %}
                <p class="text-muted">No reviews yet. Be the first to review!</p>
                {% endfor %}
            </div>
            
            {% if user %}
            <div class="card p-4" style="background:#fff5f8; border:none; border-radius:15px;">
                <h5>Write a Review</h5>
                <form method="POST">
                    <div class="mb-3">
                        <label class="form-label">Rating</label>
                        <select name="rating" class="form-select">
                            <option value="5">5 Stars - Excellent</option>
                            <option value="4">4 Stars - Very Good</option>
                            <option value="3">3 Stars - Good</option>
                            <option value="2">2 Stars - Fair</option>
                            <option value="1">1 Star - Poor</option>
                        </select>
                    </div>
                    <div class="mb-3">
                        <label class="form-label">Your Review</label>
                        <textarea name="comment" class="form-control" rows="3" placeholder="Share your experience..." required></textarea>
                    </div>
                    <button type="submit" class="btn btn-pink">Submit Review</button>
                </form>
            </div>
            {% endif %}
            
            {% if related_products %}
            <hr class="my-5">
            <h4 class="mb-3">You May Also Like</h4>
            <div class="row g-3">
                {% for rp in related_products %}
                <div class="col-6 col-md-3">
                    <a href="/product/{{ rp['id'] }}" class="text-decoration-none">
                        <div class="card">
                            <img src="{{ rp['image_url'] }}" class="card-img-top" style="height:150px; object-fit:cover;">
                            <div class="card-body">
                                <h6 class="card-title text-dark">{{ rp['name'] }}</h6>
                                <p class="text-pink mb-0">₦{{ "{:,.0f}".format(rp['price']) }}</p>
                            </div>
                        </div>
                    </a>
                </div>
                {% endfor %}
            </div>
            {% endif %}
        </div>
    </div>
    {% endif %}

    {% if page == 'cart' %}
    <h2 class="mb-4 text-pink"><i class="fas fa-shopping-cart me-2"></i>Your Shopping Cart</h2>
    {% if cart_items %}
    <div class="row fade-in">
        <div class="col-lg-8">
            {% for item in cart_items %}
            <div class="d-flex align-items-center p-3 rounded mb-3" style="background:white; border:1px solid #ffe4ec;">
                <img src="{{ item['image_url'] }}" style="width:100px;height:100px;object-fit:cover; border-radius:10px;" class="me-3">
                <div class="flex-grow-1">
                    <h5 class="mb-1">{{ item['name'] }}</h5>
                    <p class="text-muted mb-1">{{ item['designer'] }}</p>
                    <p class="mb-0">
                        {% if item['discount_percent'] > 0 %}
                        <span class="price-original">₦{{ "{:,.0f}".format(item['price']) }}</span>
                        <strong class="text-pink">₦{{ "{:,.0f}".format(item['price'] * (1 - item['discount_percent']/100)) }}</strong>
                        {% else %}
                        <strong class="text-pink">₦{{ "{:,.0f}".format(item['price']) }}</strong>
                        {% endif %}
                         × {{ item['quantity'] }} = 
                        <strong class="text-pink">₦{{ "{:,.0f}".format(item['price'] * item['quantity'] * (1 - item['discount_percent']/100 if item['discount_percent'] else 1)) }}</strong>
                    </p>
                </div>
                <a href="/remove_from_cart/{{ item['cart_id'] }}" class="btn btn-outline-danger btn-sm"><i class="fas fa-trash"></i></a>
            </div>
            {% endfor %}
            
            <div class="card p-3 mb-3" style="border:1px solid #ffe4ec;">
                <h6>Apply Coupon</h6>
                <form action="/apply_coupon" method="post" class="d-flex gap-2">
                    <input type="text" name="code" class="form-control" placeholder="Enter coupon code" value="{{ applied_coupon or '' }}">
                    <button type="submit" class="btn btn-pink">Apply</button>
                    {% if applied_coupon %}
                    <a href="/remove_coupon" class="btn btn-outline-secondary">Remove</a>
                    {% endif %}
                </form>
            </div>
        </div>
        <div class="col-lg-4">
            <div class="card p-4 sticky-top" style="top:100px; background:#fff5f8; border:none; border-radius:15px;">
                <h4 class="mb-3">Order Summary</h4>
                <div class="d-flex justify-content-between mb-2">
                    <span>Subtotal</span>
                    <span>₦{{ "{:,.0f}".format(subtotal) }}</span>
                </div>
                {% if discount > 0 %}
                <div class="d-flex justify-content-between mb-2 text-success">
                    <span>Discount</span>
                    <span>-₦{{ "{:,.0f}".format(discount) }}</span>
                </div>
                {% endif %}
                <div class="d-flex justify-content-between mb-2">
                    <span>Shipping</span>
                    <span class="text-muted">Calculated at checkout</span>
                </div>
                <hr style="border-color:#ffe4ec;">
                <div class="d-flex justify-content-between mb-4">
                    <strong>Estimated Total</strong>
                    <strong class="fs-4 text-pink">₦{{ "{:,.0f}".format(total) }}</strong>
                </div>
                <a href="/checkout" class="btn btn-pink w-100 btn-lg"><i class="fas fa-credit-card me-2"></i>Proceed to Checkout</a>
                <a href="/" class="btn btn-outline-dark w-100 mt-2">Continue Shopping</a>
            </div>
        </div>
    </div>
    {% else %}
    <div class="text-center py-5 fade-in">
        <i class="fas fa-shopping-basket fa-4x mb-3 text-muted"></i>
        <h3>Your cart is empty</h3>
        <p class="text-muted">Looks like you haven't added anything yet.</p>
        <a href="/" class="btn btn-pink btn-lg mt-3">Start Shopping</a>
    </div>
    {% endif %}
    {% endif %}

    {% if page == 'checkout' %}
    <h2 class="mb-4 text-pink"><i class="fas fa-credit-card me-2"></i>Checkout</h2>
    <div class="row fade-in">
        <div class="col-lg-8">
            <div class="card p-4 mb-4" style="border:1px solid #ffe4ec;">
                <h5 class="mb-3">Delivery Address</h5>
                {% if addresses %}
                <div class="row g-3 mb-3">
                    {% for addr in addresses %}
                    <div class="col-md-6">
                        <div class="card h-100 {% if addr['is_default'] %}border-pink{% endif %}" style="cursor: pointer;" onclick="selectAddress({{ addr['id'] }})">
                            <div class="card-body">
                                <div class="form-check">
                                    <input class="form-check-input" type="radio" name="address_id" value="{{ addr['id'] }}" {% if addr['is_default'] %}checked{% endif %}>
                                    <label class="form-check-label">
                                        <strong>{{ addr['label'] or 'Address' }}</strong>
                                        <p class="mb-0 text-muted">{{ addr['address'] }}, {{ addr['city'] }}, {{ addr['state'] }}</p>
                                    </label>
                                </div>
                            </div>
                        </div>
                    </div>
                    {% endfor %}
                </div>
                {% endif %}
                <button class="btn btn-outline-pink" type="button" data-bs-toggle="collapse" data-bs-target="#newAddressForm">
                    <i class="fas fa-plus me-2"></i>Add New Address
                </button>
                <div class="collapse mt-3" id="newAddressForm">
                    <form action="/profile" method="post">
                        <input type="hidden" name="action" value="add_address">
                        <div class="row g-3">
                            <div class="col-md-6">
                                <input type="text" name="label" class="form-control" placeholder="Label (e.g., Home, Office)">
                            </div>
                            <div class="col-md-6">
                                <input type="text" name="address" class="form-control" placeholder="Street Address" required>
                            </div>
                            <div class="col-md-4">
                                <input type="text" name="city" class="form-control" placeholder="City" required>
                            </div>
                            <div class="col-md-4">
                                <input type="text" name="state" class="form-control" placeholder="State" required>
                            </div>
                            <div class="col-md-4">
                                <input type="text" name="postal_code" class="form-control" placeholder="Postal Code">
                            </div>
                            <div class="col-12">
                                <button type="submit" class="btn btn-pink">Save Address</button>
                            </div>
                        </div>
                    </form>
                </div>
            </div>
            
            <div class="card p-4" style="border:1px solid #ffe4ec;">
                <h5 class="mb-3">Shipping Method</h5>
                {% for rate in shipping_rates %}
                <div class="form-check mb-2">
                    <input class="form-check-input" type="radio" name="shipping_region" value="{{ rate['region'] }}" id="ship{{ loop.index }}" {% if loop.first %}checked{% endif %}>
                    <label class="form-check-label" for="ship{{ loop.index }}">
                        <strong>{{ rate['region'] }}</strong> - ₦{{ "{:,.0f}".format(rate['base_cost']) }}
                        <small class="text-muted d-block">{{ rate['estimated_days'] }} business days</small>
                    </label>
                </div>
                {% endfor %}
            </div>
        </div>
        
        <div class="col-lg-4">
            <div class="card p-4 sticky-top" style="top:100px; background:#fff5f8; border:none; border-radius:15px;">
                <h4 class="mb-3">Order Summary</h4>
                {% for item in cart_items %}
                <div class="d-flex justify-content-between mb-2">
                    <span>{{ item['name'][:20] }}... x{{ item['quantity'] }}</span>
                    <span>₦{{ "{:,.0f}".format(item['price'] * item['quantity']) }}</span>
                </div>
                {% endfor %}
                <hr>
                <div class="d-flex justify-content-between mb-2">
                    <span>Subtotal</span>
                    <span>₦{{ "{:,.0f}".format(subtotal) }}</span>
                </div>
                {% if discount > 0 %}
                <div class="d-flex justify-content-between mb-2 text-success">
                    <span>Discount</span>
                    <span>-₦{{ "{:,.0f}".format(discount) }}</span>
                </div>
                {% endif %}
                <div class="d-flex justify-content-between mb-2">
                    <span>Shipping</span>
                    <span id="shippingCost">Calculated</span>
                </div>
                <hr>
                <div class="d-flex justify-content-between mb-4">
                    <strong>Total</strong>
                    <strong class="fs-4 text-pink" id="finalTotal">₦{{ "{:,.0f}".format(total) }}</strong>
                </div>
                
                <h6 class="mb-2">Payment Method</h6>
                <div class="form-check mb-2">
                    <input class="form-check-input" type="radio" name="payment_method" value="paystack" id="paystack" checked>
                    <label class="form-check-label" for="paystack">
                        <i class="fas fa-credit-card me-2"></i>Pay with Card (Paystack)
                    </label>
                </div>
                <div class="form-check mb-3">
                    <input class="form-check-input" type="radio" name="payment_method" value="cod" id="cod">
                    <label class="form-check-label" for="cod">
                        <i class="fas fa-money-bill-wave me-2"></i>Cash on Delivery
                    </label>
                </div>
                
                <button type="submit" class="btn btn-pink w-100 btn-lg">Place Order</button>
            </div>
        </div>
    </div>
    {% endif %}

    {% if page == 'orders' %}
    <h2 class="mb-4 text-pink"><i class="fas fa-box me-2"></i>My Orders & Tracking</h2>
    {% if orders %}
        {% for o in orders %}
        <div class="card mb-4 fade-in" style="border:1px solid #ffe4ec; border-radius:15px;">
            <div class="card-header d-flex justify-content-between align-items-center" style="background:#fff5f8; border-bottom:1px solid #ffe4ec;">
                <div>
                    <strong>Order #{{ o['id'] }}</strong>
                    <span class="text-muted ms-2">{{ o['date'][:10] }}</span>
                </div>
                <span class="badge bg-{{ 'success' if o['status']=='Delivered' else 'info' if o['status']=='Shipped' else 'warning' }}">
                    {{ o['status'] }}
                </span>
            </div>
            <div class="card-body">
                <div class="row">
                    <div class="col-md-6">
                        <p class="mb-1"><strong>Items:</strong> {{ o['items'] or 'N/A' }}</p>
                        <p class="mb-1"><strong>Total:</strong> <span class="text-pink">₦{{ "{:,.0f}".format(o['final_total'] or o['total']) }}</span></p>
                        <p class="mb-0"><strong>Payment:</strong> {{ o['payment_status'] }}</p>
                    </div>
                    <div class="col-md-6">
                        <p class="mb-1"><strong>Tracking #:</strong> <code>{{ o['tracking_number'] or 'Pending' }}</code></p>
                        <p class="mb-1"><strong>Est. Delivery:</strong> {{ o['estimated_delivery'] or 'TBD' }}</p>
                        <a href="/invoice/{{ o['id'] }}" target="_blank" class="btn btn-sm btn-outline-pink">
                            <i class="fas fa-file-invoice me-1"></i>View Invoice
                        </a>
                    </div>
                </div>
            </div>
        </div>
        {% endfor %}
    {% else %}
    <div class="text-center py-5 fade-in">
        <i class="fas fa-box-open fa-4x mb-3 text-muted"></i>
        <h3>No orders yet</h3>
        <p class="text-muted">Your order history will appear here.</p>
        <a href="/" class="btn btn-pink btn-lg mt-3">Shop Now</a>
    </div>
    {% endif %}
    {% endif %}

    {% if page == 'wishlist' %}
    <h2 class="mb-4 text-pink"><i class="fas fa-heart me-2"></i>My Wishlist</h2>
    {% if wishlist_items %}
    <div class="row g-4">
        {% for item in wishlist_items %}
        <div class="col-md-6 col-lg-3 fade-in">
            <div class="product-card card h-100">
                <div style="height:300px; overflow:hidden;">
                    <img src="{{ item['image_url'] }}" class="card-img-top" style="height:100%; width:100%; object-fit:cover;">
                </div>
                <div class="card-body d-flex flex-column">
                    <h5 class="card-title">{{ item['name'] }}</h5>
                    <p class="fw-bold text-pink mt-auto">₦{{ "{:,.0f}".format(item['price']) }}</p>
                    <div class="d-flex gap-2">
                        <a href="/product/{{ item['id'] }}" class="btn btn-outline-pink flex-grow-1">View</a>
                        <a href="/remove_from_wishlist/{{ item['wishlist_id'] }}" class="btn btn-outline-danger"><i class="fas fa-trash"></i></a>
                    </div>
                </div>
            </div>
        </div>
        {% endfor %}
    </div>
    {% else %}
    <div class="text-center py-5">
        <i class="fas fa-heart-broken fa-4x mb-3 text-muted"></i>
        <h3>Your wishlist is empty</h3>
        <p class="text-muted">Save items you love for later!</p>
        <a href="/" class="btn btn-pink btn-lg mt-3">Start Shopping</a>
    </div>
    {% endif %}
    {% endif %}

    {% if page == 'customer_care' %}
    <h2 class="text-center mb-5 text-pink"><i class="fas fa-headset me-2"></i>Customer Care</h2>
    <div class="row fade-in">
        <div class="col-md-4 mb-4">
            <div class="card p-4 text-center h-100" style="border:1px solid #ffe4ec; border-radius:15px;">
                <i class="fas fa-phone-alt fa-3x mb-3 text-pink"></i>
                <h4>Call Us</h4>
                <p class="text-muted">Mon-Fri, 9am-6pm WAT</p>
                <a href="tel:+2348036454804" class="btn btn-success btn-lg">
                    <i class="fas fa-phone me-2"></i>+2348036454804
                </a>
            </div>
        </div>
        <div class="col-md-4 mb-4">
            <div class="card p-4 text-center h-100" style="border:1px solid #ffe4ec; border-radius:15px;">
                <i class="fas fa-envelope fa-3x mb-3 text-pink"></i>
                <h4>Email Us</h4>
                <p class="text-muted">24/7 Support</p>
                <a href="mailto:{{ ADMIN_EMAIL }}" class="btn btn-pink btn-lg">
                    <i class="fas fa-envelope me-2"></i>Send Email
                </a>
            </div>
        </div>
        <div class="col-md-4 mb-4">
            <div class="card p-4 text-center h-100" style="border:1px solid #ffe4ec; border-radius:15px;">
                <i class="fas fa-robot fa-3x mb-3 text-pink"></i>
                <h4>AI Stylist</h4>
                <p class="text-muted">Instant fashion advice</p>
                <a href="/ai-stylist" class="btn btn-outline-pink btn-lg">
                    <i class="fas fa-magic me-2"></i>Ask AI
                </a>
            </div>
        </div>
    </div>
    
    <div class="row mt-4">
        <div class="col-md-8 mx-auto">
            <div class="card p-4" style="border:1px solid #ffe4ec; border-radius:15px;">
                <h4 class="text-center mb-3"><i class="fas fa-comments me-2 text-pink"></i>Live Chat Support</h4>
                <div id="chat-box" class="chat-box mb-3">
                    <div class="text-center text-muted mt-5" id="empty-chat">
                        <i class="fas fa-comments fa-2x mb-2 text-pink"></i>
                        <p>Start a conversation with our support team...</p>
                    </div>
                </div>
                <div class="typing-indicator" id="typing-indicator">
                    <i class="fas fa-spinner fa-spin me-2"></i>Support is typing...
                </div>
                <form id="chat-form" class="d-flex gap-2">
                    <input type="text" id="chat-input" class="form-control" placeholder="Type your message..." required>
                    <button type="submit" class="btn btn-pink"><i class="fas fa-paper-plane"></i></button>
                </form>
            </div>
        </div>
    </div>
    
    <script>
    let chatInterval;
    const chatBox = document.getElementById('chat-box');
    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    
    function loadMessages() {
        fetch('/chat/history')
            .then(r => r.json())
            .then(data => {
                if (data.messages.length > 0) {
                    document.getElementById('empty-chat').style.display = 'none';
                    chatBox.innerHTML = '';
                    data.messages.forEach(msg => {
                        const div = document.createElement('div');
                        div.className = `chat-message ${msg.sender}`;
                        div.innerHTML = `<div>${msg.text}</div><small class="opacity-50">${msg.time}</small>`;
                        chatBox.appendChild(div);
                    });
                    chatBox.scrollTop = chatBox.scrollHeight;
                }
            });
    }
    
    chatForm.addEventListener('submit', function(e) {
        e.preventDefault();
        const msg = chatInput.value.trim();
        if (!msg) return;
        
        fetch('/chat/send', {
            method: 'POST',
            headers: {'Content-Type': 'application/x-www-form-urlencoded'},
            body: 'message=' + encodeURIComponent(msg)
        }).then(() => {
            chatInput.value = '';
            loadMessages();
        });
    });
    
    chatInterval = setInterval(loadMessages, 3000);
    loadMessages();
    </script>
    {% endif %}

    {% if page == 'ai_stylist' %}
    <div class="text-center mb-5 fade-in">
        <h2 class="text-pink"><i class="fas fa-magic me-2"></i>AI Fashion Stylist</h2>
        <p class="lead text-muted">Your personal fashion companion 💕</p>
    </div>
    <div class="row justify-content-center fade-in">
        <div class="col-md-8 col-lg-6">
            <div class="card p-4" style="border:1px solid #ffe4ec; border-radius:15px;">
                <div id="ai-chat-box" class="chat-box mb-3" style="height: 400px;">
                    {% if not conversation %}
                    <div class="text-center text-muted mt-5">
                        <i class="fas fa-robot fa-3x mb-3 text-pink"></i>
                        <p>Hi there! 👋 I'm your AI stylist. Ask me anything about fashion!</p>
                        <div class="mt-3">
                            <button onclick="quickAsk('What should I wear to a wedding?')" class="btn btn-outline-pink btn-sm m-1">Wedding outfit? 💒</button>
                            <button onclick="quickAsk('Office wear suggestions')" class="btn btn-outline-pink btn-sm m-1">Office wear? 👔</button>
                            <button onclick="quickAsk('Casual weekend look')" class="btn btn-outline-pink btn-sm m-1">Casual look? 👗</button>
                            <button onclick="quickAsk('Kids fashion ideas')" class="btn btn-outline-pink btn-sm m-1">Kids fashion? 🧒</button>
                        </div>
                    </div>
                    {% else %}
                        {% for conv in conversation %}
                        <div class="chat-message user">
                            <div>{{ conv.user }}</div>
                        </div>
                        <div class="chat-message bot">
                            <div>{{ conv.bot }}</div>
                        </div>
                        {% endfor %}
                    {% endif %}
                </div>
                <div class="typing-indicator" id="ai-typing">
                    <i class="fas fa-spinner fa-spin me-2"></i>AI Stylist is thinking...
                </div>
                <form id="ai-form" class="d-flex gap-2">
                    <input type="text" id="ai-input" class="form-control" placeholder="Ask me anything about fashion..." required>
                    <button type="submit" class="btn btn-pink"><i class="fas fa-paper-plane"></i></button>
                </form>
                <button onclick="clearConversation()" class="btn btn-outline-secondary btn-sm mt-2 w-100">
                    <i class="fas fa-trash me-1"></i>Clear Conversation
                </button>
            </div>
        </div>
    </div>
    
    <script>
    const aiChatBox = document.getElementById('ai-chat-box');
    const aiForm = document.getElementById('ai-form');
    const aiInput = document.getElementById('ai-input');
    const aiTyping = document.getElementById('ai-typing');
    
    function quickAsk(question) {
        aiInput.value = question;
        aiForm.dispatchEvent(new Event('submit'));
    }
    
    function clearConversation() {
        fetch('/ai-stylist/clear', {method: 'POST'})
            .then(() => location.reload());
    }
    
    function scrollToBottom() {
        aiChatBox.scrollTop = aiChatBox.scrollHeight;
    }
    
    aiForm.addEventListener('submit', function(e) {
        e.preventDefault();
        const msg = aiInput.value.trim();
        if (!msg) return;
        
        const userDiv = document.createElement('div');
        userDiv.className = 'chat-message user';
        userDiv.innerHTML = '<div>' + msg + '</div>';
        aiChatBox.appendChild(userDiv);
        aiInput.value = '';
        scrollToBottom();
        
        aiTyping.classList.add('active');
        
        fetch('/ai-stylist', {
            method: 'POST',
            headers: {'Content-Type': 'application/x-www-form-urlencoded'},
            body: 'query=' + encodeURIComponent(msg)
        })
        .then(r => r.json())
        .then(data => {
            aiTyping.classList.remove('active');
            const botDiv = document.createElement('div');
            botDiv.className = 'chat-message bot';
            botDiv.innerHTML = '<div>' + data.response + '</div>';
            aiChatBox.appendChild(botDiv);
            scrollToBottom();
        });
    });
    
    window.onload = scrollToBottom;
    </script>
    {% endif %}

    {% if page == 'profile' %}
    <div class="row fade-in">
        <div class="col-md-4">
            <div class="card p-4 mb-4" style="border:1px solid #ffe4ec; border-radius:15px;">
                <div class="text-center mb-3">
                    <i class="fas fa-user-circle fa-5x text-pink"></i>
                    <h4 class="mt-2">{{ user['username'] }}</h4>
                    <p class="text-muted">{{ user['email'] }}</p>
                    <span class="badge bg-{{ 'success' if user['is_active'] else 'danger' }}">
                        {{ 'Active' if user['is_active'] else 'Suspended' }}
                    </span>
                    {% if user['is_admin'] %}
                    <span class="badge bg-primary ms-1">Admin</span>
                    {% endif %}
                </div>
                <hr>
                <div class="list-group list-group-flush">
                    <a href="#profile-settings" class="list-group-item list-group-item-action" data-bs-toggle="tab">
                        <i class="fas fa-user-edit me-2"></i>Edit Profile
                    </a>
                    <a href="#addresses" class="list-group-item list-group-item-action" data-bs-toggle="tab">
                        <i class="fas fa-map-marker-alt me-2"></i>My Addresses
                    </a>
                    <a href="/orders" class="list-group-item list-group-item-action">
                        <i class="fas fa-box me-2"></i>My Orders
                    </a>
                    <a href="/wishlist" class="list-group-item list-group-item-action">
                        <i class="fas fa-heart me-2"></i>Wishlist
                    </a>
                </div>
            </div>
        </div>
        
        <div class="col-md-8">
            <div class="tab-content">
                <div class="tab-pane fade show active" id="profile-settings">
                    <div class="card p-4" style="border:1px solid #ffe4ec; border-radius:15px;">
                        <h4 class="mb-4">Edit Profile</h4>
                        <form method="POST">
                            <input type="hidden" name="action" value="update_profile">
                            <div class="row">
                                <div class="col-md-6 mb-3">
                                    <label class="form-label">Username</label>
                                    <input type="text" name="username" value="{{ user['username'] }}" class="form-control" required>
                                </div>
                                <div class="col-md-6 mb-3">
                                    <label class="form-label">Email</label>
                                    <input type="email" name="email" value="{{ user['email'] }}" class="form-control" required>
                                </div>
                            </div>
                            <div class="row">
                                <div class="col-md-6 mb-3">
                                    <label class="form-label">Phone Number</label>
                                    <input type="tel" name="phone" value="{{ user['phone'] or '' }}" class="form-control" placeholder="+234...">
                                </div>
                                <div class="col-md-6 mb-3">
                                    <label class="form-label">Preferred Currency</label>
                                    <select name="currency" class="form-select">
                                        <option value="NGN" {% if user['preferred_currency'] == 'NGN' %}selected{% endif %}>₦ NGN (Naira)</option>
                                        <option value="USD" {% if user['preferred_currency'] == 'USD' %}selected{% endif %}>$ USD (Dollar)</option>
                                        <option value="GBP" {% if user['preferred_currency'] == 'GBP' %}selected{% endif %}>£ GBP (Pound)</option>
                                        <option value="EUR" {% if user['preferred_currency'] == 'EUR' %}selected{% endif %}>€ EUR (Euro)</option>
                                    </select>
                                </div>
                            </div>
                            <div class="mb-3">
                                <label class="form-label">New Password <small class="text-muted">(leave blank to keep current)</small></label>
                                <input type="password" name="new_password" class="form-control" placeholder="••••••••">
                            </div>
                            <button type="submit" class="btn btn-pink"><i class="fas fa-save me-2"></i>Update Profile</button>
                        </form>
                    </div>
                </div>
                
                <div class="tab-pane fade" id="addresses">
                    <div class="card p-4" style="border:1px solid #ffe4ec; border-radius:15px;">
                        <div class="d-flex justify-content-between align-items-center mb-4">
                            <h4 class="mb-0">My Addresses</h4>
                            <button class="btn btn-pink btn-sm" data-bs-toggle="collapse" data-bs-target="#addAddressForm">
                                <i class="fas fa-plus me-1"></i>Add New
                            </button>
                        </div>
                        
                        <div class="collapse mb-3" id="addAddressForm">
                            <form method="POST" class="bg-light p-3 rounded">
                                <input type="hidden" name="action" value="add_address">
                                <div class="row g-3">
                                    <div class="col-md-6">
                                        <input type="text" name="label" class="form-control" placeholder="Label (e.g., Home)" required>
                                    </div>
                                    <div class="col-md-6">
                                        <input type="text" name="address" class="form-control" placeholder="Street Address" required>
                                    </div>
                                    <div class="col-md-4">
                                        <input type="text" name="city" class="form-control" placeholder="City" required>
                                    </div>
                                    <div class="col-md-4">
                                        <input type="text" name="state" class="form-control" placeholder="State" required>
                                    </div>
                                    <div class="col-md-4">
                                        <input type="text" name="postal_code" class="form-control" placeholder="Postal Code">
                                    </div>
                                    <div class="col-12">
                                        <div class="form-check">
                                            <input class="form-check-input" type="checkbox" name="is_default" value="1">
                                            <label class="form-check-label">Set as default address</label>
                                        </div>
                                    </div>
                                    <div class="col-12">
                                        <button type="submit" class="btn btn-pink">Save Address</button>
                                    </div>
                                </div>
                            </form>
                        </div>
                        
                        {% if addresses %}
                        <div class="row g-3">
                            {% for addr in addresses %}
                            <div class="col-md-6">
                                <div class="card h-100 {% if addr['is_default'] %}border-pink{% endif %}">
                                    <div class="card-body">
                                        <div class="d-flex justify-content-between align-items-start">
                                            <h6 class="card-title">
                                                {{ addr['label'] or 'Address' }}
                                                {% if addr['is_default'] %}
                                                <span class="badge bg-pink ms-1">Default</span>
                                                {% endif %}
                                            </h6>
                                            <form method="POST" class="d-inline">
                                                <input type="hidden" name="action" value="delete_address">
                                                <input type="hidden" name="address_id" value="{{ addr['id'] }}">
                                                <button type="submit" class="btn btn-link text-danger p-0" onclick="return confirm('Delete this address?')">
                                                    <i class="fas fa-trash"></i>
                                                </button>
                                            </form>
                                        </div>
                                        <p class="card-text text-muted mb-0">
                                            {{ addr['address'] }}<br>
                                            {{ addr['city'] }}, {{ addr['state'] }}<br>
                                            {{ addr['country'] }}
                                        </p>
                                    </div>
                                </div>
                            </div>
                            {% endfor %}
                        </div>
                        {% else %}
                        <p class="text-muted text-center py-4">No addresses saved yet.</p>
                        {% endif %}
                    </div>
                </div>
            </div>
        </div>
    </div>
    {% endif %}

    {% if page == 'register' %}
    <div class="row justify-content-center mt-5 fade-in">
        <div class="col-md-6 col-lg-5">
            <div class="card p-4" style="border:1px solid #ffe4ec; border-radius:15px;">
                <h2 class="text-center mb-4 text-pink"><i class="fas fa-user-plus me-2"></i>Create Account</h2>
                <form method="POST">
                    <div class="mb-3">
                        <label class="form-label">Username</label>
                        <input type="text" name="username" class="form-control" required>
                    </div>
                    <div class="mb-3">
                        <label class="form-label">Email</label>
                        <input type="email" name="email" class="form-control" required>
                    </div>
                    <div class="mb-3">
                        <label class="form-label">Phone Number <small class="text-muted">(optional)</small></label>
                        <input type="tel" name="phone" class="form-control" placeholder="+234...">
                    </div>
                    <div class="mb-4">
                        <label class="form-label">Password</label>
                        <input type="password" name="password" class="form-control" required minlength="6">
                    </div>
                    <button type="submit" class="btn btn-pink w-100 mb-3">Create Account</button>
                    <p class="text-center mb-0">Already have an account? <a href="/login" class="text-pink">Login</a></p>
                </form>
            </div>
        </div>
    </div>
    {% endif %}

    {% if page == 'login' %}
    <div class="row justify-content-center mt-5 fade-in">
        <div class="col-md-6 col-lg-4">
            <div class="card p-4" style="border:1px solid #ffe4ec; border-radius:15px;">
                <h2 class="text-center mb-4 text-pink"><i class="fas fa-sign-in-alt me-2"></i>Welcome Back</h2>
                <form method="POST">
                    <div class="mb-3">
                        <label class="form-label">Username</label>
                        <input type="text" name="username" class="form-control" required>
                    </div>
                    <div class="mb-4">
                        <label class="form-label">Password</label>
                        <input type="password" name="password" class="form-control" required>
                    </div>
                    <button type="submit" class="btn btn-pink w-100 mb-3">Login</button>
                    <p class="text-center mb-0">Don't have an account? <a href="/register" class="text-pink">Register</a></p>
                </form>
            </div>
        </div>
    </div>
    {% endif %}

    {% if page == 'admin_login' %}
    <div class="row justify-content-center mt-5 fade-in" style="min-height: 70vh; align-items: center; display: flex;">
        <div class="col-md-5">
            <div class="card p-5 shadow-lg" style="border:2px solid #ff1493; border-radius:20px;">
                <div class="text-center mb-4">
                    <div class="logo-icon mx-auto mb-3" style="width: 80px; height: 80px; font-size: 32px;"></div>
                    <h2 class="text-pink">Admin Portal</h2>
                    <p class="text-muted">TK Worldwide Management System</p>
                </div>
                <form method="POST">
                    <div class="mb-3">
                        <label class="form-label">Admin Username</label>
                        <div class="input-group">
                            <span class="input-group-text bg-white border-pink"><i class="fas fa-user-shield text-pink"></i></span>
                            <input type="text" name="username" class="form-control" placeholder="atilola" required>
                        </div>
                    </div>
                    <div class="mb-4">
                        <label class="form-label">Password</label>
                        <div class="input-group">
                            <span class="input-group-text bg-white border-pink"><i class="fas fa-lock text-pink"></i></span>
                            <input type="password" name="password" class="form-control" placeholder="admin123" required>
                        </div>
                    </div>
                    <button type="submit" class="btn btn-pink w-100 btn-lg">
                        <i class="fas fa-sign-in-alt me-2"></i>Access Admin Panel
                    </button>
                </form>
                <div class="mt-3 text-center">
                    <a href="/" class="text-muted text-decoration-none"><i class="fas fa-arrow-left me-1"></i>Back to Website</a>
                </div>
            </div>
        </div>
    </div>
    {% endif %}

    {% if page == 'admin' %}
    <div class="row">
        <div class="col-md-2 admin-sidebar d-none d-md-block">
            <h4 class="mb-4"><i class="fas fa-cog me-2"></i>Admin</h4>
            <nav>
                <a href="#dashboard" class="active" data-bs-toggle="tab"><i class="fas fa-tachometer-alt me-2"></i>Dashboard</a>
                <a href="#products-tab-pane" data-bs-toggle="tab"><i class="fas fa-box me-2"></i>Products</a>
                <a href="#orders-tab-pane" data-bs-toggle="tab"><i class="fas fa-shopping-bag me-2"></i>Orders</a>
                <a href="#users-tab-pane" data-bs-toggle="tab"><i class="fas fa-users me-2"></i>Users</a>
                <a href="#chats-tab-pane" data-bs-toggle="tab"><i class="fas fa-comments me-2"></i>Live Chats</a>
                <a href="#coupons-tab-pane" data-bs-toggle="tab"><i class="fas fa-ticket-alt me-2"></i>Coupons</a>
                <a href="/admin/reports"><i class="fas fa-chart-bar me-2"></i>Reports</a>
                <a href="/"><i class="fas fa-external-link-alt me-2"></i>View Site</a>
                <a href="/logout"><i class="fas fa-sign-out-alt me-2"></i>Logout</a>
            </nav>
        </div>
        
        <div class="col-md-10 p-4">
            <h2 class="mb-4 text-pink">Admin Dashboard</h2>
            
            <div class="row mb-4">
                <div class="col-md-3 mb-3">
                    <div class="stat-card">
                        <div class="stat-icon"><i class="fas fa-users"></i></div>
                        <h3 class="mb-1">{{ stats.total_users }}</h3>
                        <p class="text-muted mb-0">Total Users</p>
                    </div>
                </div>
                <div class="col-md-3 mb-3">
                    <div class="stat-card">
                        <div class="stat-icon"><i class="fas fa-shopping-bag"></i></div>
                        <h3 class="mb-1">{{ stats.total_orders }}</h3>
                        <p class="text-muted mb-0">Total Orders</p>
                    </div>
                </div>
                <div class="col-md-3 mb-3">
                    <div class="stat-card">
                        <div class="stat-icon"><i class="fas fa-naira-sign"></i></div>
                        <h3 class="mb-1">₦{{ "{:,.0f}".format(stats.total_revenue) }}</h3>
                        <p class="text-muted mb-0">Revenue</p>
                    </div>
                </div>
                <div class="col-md-3 mb-3">
                    <div class="stat-card">
                        <div class="stat-icon"><i class="fas fa-box"></i></div>
                        <h3 class="mb-1">{{ stats.total_products }}</h3>
                        <p class="text-muted mb-0">Products</p>
                    </div>
                </div>
            </div>
            
            {% if stats.low_stock %}
            <div class="alert alert-warning mb-4">
                <h5><i class="fas fa-exclamation-triangle me-2"></i>Low Stock Alert</h5>
                <ul class="mb-0">
                    {% for item in stats.low_stock %}
                    <li>{{ item['name'] }} - Only {{ item['stock'] }} left!</li>
                    {% endfor %}
                </ul>
            </div>
            {% endif %}
            
            <ul class="nav nav-tabs mb-4 d-md-none" id="adminTab" role="tablist">
                <li class="nav-item"><button class="nav-link active" data-bs-toggle="tab" data-bs-target="#dashboard">Dashboard</button></li>
                <li class="nav-item"><button class="nav-link" data-bs-toggle="tab" data-bs-target="#products-tab-pane">Products</button></li>
                <li class="nav-item"><button class="nav-link" data-bs-toggle="tab" data-bs-target="#orders-tab-pane">Orders</button></li>
                <li class="nav-item"><button class="nav-link" data-bs-toggle="tab" data-bs-target="#users-tab-pane">Users</button></li>
            </ul>
            
            <div class="tab-content">
                <div class="tab-pane fade show active" id="dashboard">
                    <div class="row">
                        <div class="col-md-8">
                            <div class="chart-container">
                                <h5>Monthly Revenue</h5>
                                <canvas id="revenueChart"></canvas>
                            </div>
                        </div>
                        <div class="col-md-4">
                            <div class="chart-container">
                                <h5>Top Products</h5>
                                <ul class="list-group list-group-flush">
                                    {% for prod in stats.top_products %}
                                    <li class="list-group-item d-flex justify-content-between">
                                        <span>{{ prod['name'][:20] }}...</span>
                                        <span class="badge bg-pink">{{ prod['total_sold'] }}</span>
                                    </li>
                                    {% endfor %}
                                </ul>
                            </div>
                        </div>
                    </div>
                    
                    <div class="card mt-4">
                        <div class="card-header">
                            <h5 class="mb-0">Recent Orders</h5>
                        </div>
                        <div class="table-responsive">
                            <table class="table table-hover mb-0">
                                <thead>
                                    <tr>
                                        <th>Order #</th>
                                        <th>Customer</th>
                                        <th>Amount</th>
                                        <th>Status</th>
                                        <th>Date</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {% for o in stats.recent_orders %}
                                    <tr>
                                        <td>#{{ o['id'] }}</td>
                                        <td>{{ o['username'] }}</td>
                                        <td>₦{{ "{:,.0f}".format(o['final_total'] or o['total']) }}</td>
                                        <td><span class="badge bg-{{ 'success' if o['status']=='Delivered' else 'warning' }}">{{ o['status'] }}</span></td>
                                        <td>{{ o['date'][:10] }}</td>
                                    </tr>
                                    {% endfor %}
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
                
                <div class="tab-pane fade" id="products-tab-pane">
                    <div class="card p-4 mb-4">
                        <h5 class="mb-3">Add New Product</h5>
                        <form action="/admin/add_product" method="post" class="row g-3">
                            <div class="col-md-6">
                                <input type="text" name="name" class="form-control" placeholder="Product Name" required>
                            </div>
                            <div class="col-md-6">
                                <input type="text" name="designer" class="form-control" placeholder="Designer Name" required>
                            </div>
                            <div class="col-md-3">
                                <input type="number" name="price" class="form-control" placeholder="Price (₦)" required>
                            </div>
                            <div class="col-md-3">
                                <select name="category" class="form-select" required>
                                    <option value="Women">Women</option>
                                    <option value="Men">Men</option>
                                    <option value="Kids">Kids</option>
                                    <option value="Materials">Materials</option>
                                </select>
                            </div>
                            <div class="col-md-3">
                                <input type="text" name="subcategory" class="form-control" placeholder="Subcategory">
                            </div>
                            <div class="col-md-3">
                                <input type="number" name="stock" class="form-control" placeholder="Stock Qty" required>
                            </div>
                            <div class="col-md-4">
                                <input type="text" name="sizes" class="form-control" placeholder="Sizes (e.g., S,M,L)" required>
                            </div>
                            <div class="col-md-4">
                                <input type="text" name="colors" class="form-control" placeholder="Colors" required>
                            </div>
                            <div class="col-md-4">
                                <input type="number" name="discount_percent" class="form-control" placeholder="Discount %" min="0" max="100" value="0">
                            </div>
                            <div class="col-md-8">
                                <input type="url" name="image_url" class="form-control" placeholder="Main Image URL" required>
                            </div>
                            <div class="col-md-4">
                                <div class="form-check mt-2">
                                    <input class="form-check-input" type="checkbox" name="featured" value="1">
                                    <label class="form-check-label">Featured Product</label>
                                </div>
                            </div>
                            <div class="col-12">
                                <textarea name="description" class="form-control" rows="2" placeholder="Description"></textarea>
                            </div>
                            <div class="col-12">
                                <button type="submit" class="btn btn-pink"><i class="fas fa-plus me-2"></i>Add Product</button>
                                <button type="button" class="btn btn-outline-pink" data-bs-toggle="modal" data-bs-target="#bulkUploadModal">
                                    <i class="fas fa-upload me-2"></i>Bulk Upload
                                </button>
                            </div>
                        </form>
                    </div>
                    
                    <div class="table-responsive">
                        <table class="table table-hover">
                            <thead>
                                <tr>
                                    <th>ID</th>
                                    <th>Image</th>
                                    <th>Name</th>
                                    <th>Category</th>
                                    <th>Price</th>
                                    <th>Stock</th>
                                    <th>Actions</th>
                                </tr>
                            </thead>
                            <tbody>
                                {% for p in products %}
                                <tr>
                                    <td>{{ p['id'] }}</td>
                                    <td><img src="{{ p['image_url'] }}" style="width:50px;height:50px;object-fit:cover;border-radius:8px;"></td>
                                    <td>{{ p['name'] }}</td>
                                    <td>{{ p['category'] }}</td>
                                    <td>
                                        {% if p['discount_percent'] > 0 %}
                                        <span class="text-decoration-line-through text-muted">₦{{ "{:,.0f}".format(p['price']) }}</span><br>
                                        <span class="text-pink">₦{{ "{:,.0f}".format(p['price'] * (1 - p['discount_percent']/100)) }}</span>
                                        {% else %}
                                        ₦{{ "{:,.0f}".format(p['price']) }}
                                        {% endif %}
                                    </td>
                                    <td>
                                        <span class="badge bg-{{ 'danger' if p['stock'] < 5 else 'success' if p['stock'] > 10 else 'warning' }}">
                                            {{ p['stock'] }}
                                        </span>
                                    </td>
                                    <td>
                                        <button class="btn btn-sm btn-outline-primary" onclick="editProduct({{ p['id'] }})">Edit</button>
                                        <a href="/admin/delete_product/{{ p['id'] }}" class="btn btn-sm btn-outline-danger" onclick="return confirm('Delete?')">Delete</a>
                                    </td>
                                </tr>
                                {% endfor %}
                            </tbody>
                        </table>
                    </div>
                </div>
                
                <div class="tab-pane fade" id="orders-tab-pane">
                    <div class="table-responsive">
                        <table class="table table-hover">
                            <thead>
                                <tr>
                                    <th>Order ID</th>
                                    <th>Customer</th>
                                    <th>Total</th>
                                    <th>Payment</th>
                                    <th>Status</th>
                                    <th>Actions</th>
                                </tr>
                            </thead>
                            <tbody>
                                {% for o in orders %}
                                <tr>
                                    <td>#{{ o['id'] }}</td>
                                    <td>{{ o['username'] }}</td>
                                    <td>₦{{ "{:,.0f}".format(o['final_total'] or o['total']) }}</td>
                                    <td><span class="badge bg-{{ 'success' if o['payment_status']=='Paid' else 'warning' }}">{{ o['payment_status'] }}</span></td>
                                    <td>
                                        <span class="badge bg-{{ 'success' if o['status']=='Delivered' else 'info' if o['status']=='Shipped' else 'warning' }}">
                                            {{ o['status'] }}
                                        </span>
                                    </td>
                                    <td>
                                        <form action="/admin/update_order/{{ o['id'] }}" method="post" class="d-flex gap-2">
                                            <select name="status" class="form-select form-select-sm" style="width:auto;">
                                                <option value="Processing" {% if o['status']=='Processing' %}selected{% endif %}>Processing</option>
                                                <option value="Shipped" {% if o['status']=='Shipped' %}selected{% endif %}>Shipped</option>
                                                <option value="Delivered" {% if o['status']=='Delivered' %}selected{% endif %}>Delivered</option>
                                                <option value="Cancelled" {% if o['status']=='Cancelled' %}selected{% endif %}>Cancelled</option>
                                            </select>
                                            <button type="submit" class="btn btn-sm btn-pink">Update</button>
                                        </form>
                                    </td>
                                </tr>
                                {% endfor %}
                            </tbody>
                        </table>
                    </div>
                </div>
                
                <div class="tab-pane fade" id="users-tab-pane">
                    <div class="table-responsive">
                        <table class="table table-hover">
                            <thead>
                                <tr>
                                    <th>ID</th>
                                    <th>Username</th>
                                    <th>Email</th>
                                    <th>Admin</th>
                                    <th>Status</th>
                                    <th>Actions</th>
                                </tr>
                            </thead>
                            <tbody>
                                {% for u in users %}
                                <tr>
                                    <td>{{ u['id'] }}</td>
                                    <td>{{ u['username'] }}</td>
                                    <td>{{ u['email'] }}</td>
                                    <td>{% if u['is_admin'] %}<span class="badge bg-primary">Yes</span>{% else %}<span class="badge bg-secondary">No</span>{% endif %}</td>
                                    <td>{% if u['is_active'] %}<span class="badge bg-success">Active</span>{% else %}<span class="badge bg-danger">Suspended</span>{% endif %}</td>
                                    <td>
                                        <a href="/admin/user/{{ u['id'] }}" class="btn btn-sm btn-outline-primary">Manage</a>
                                    </td>
                                </tr>
                                {% endfor %}
                            </tbody>
                        </table>
                    </div>
                </div>
                
                <div class="tab-pane fade" id="chats-tab-pane">
                    <div class="list-group">
                        {% for chat in chat_sessions %}
                        <a href="/admin/chat/{{ chat['session_id'] }}" class="list-group-item list-group-item-action d-flex justify-content-between align-items-center">
                            <div>
                                <h6 class="mb-1">Chat Session {{ chat['session_id'][:20] }}...</h6>
                                <small class="text-muted">{{ chat['msg_count'] }} messages</small>
                            </div>
                            {% if chat['has_unread'] %}
                            <span class="badge bg-danger rounded-pill">New</span>
                            {% endif %}
                        </a>
                        {% else %}
                        <div class="text-center py-5 text-muted">
                            <i class="fas fa-comments fa-3x mb-3"></i>
                            <p>No chat sessions yet</p>
                        </div>
                        {% endfor %}
                    </div>
                </div>
                
                <div class="tab-pane fade" id="coupons-tab-pane">
                    <div class="card p-4 mb-4">
                        <h5>Add New Coupon</h5>
                        <form action="/admin/add_coupon" method="post" class="row g-3">
                            <div class="col-md-3">
                                <input type="text" name="code" class="form-control" placeholder="CODE" required>
                            </div>
                            <div class="col-md-2">
                                <input type="number" name="discount_percent" class="form-control" placeholder="%" required>
                            </div>
                            <div class="col-md-2">
                                <input type="number" name="max_uses" class="form-control" placeholder="Max Uses">
                            </div>
                            <div class="col-md-2">
                                <input type="date" name="valid_from" class="form-control">
                            </div>
                            <div class="col-md-2">
                                <input type="date" name="valid_until" class="form-control">
                            </div>
                            <div class="col-md-1">
                                <button type="submit" class="btn btn-pink">Add</button>
                            </div>
                        </form>
                    </div>
                    
                    <table class="table">
                        <thead>
                            <tr>
                                <th>Code</th>
                                <th>Discount</th>
                                <th>Uses</th>
                                <th>Valid Until</th>
                                <th>Status</th>
                            </tr>
                        </thead>
                        <tbody>
                            {% for c in coupons %}
                            <tr>
                                <td><code>{{ c['code'] }}</code></td>
                                <td>{{ c['discount_percent'] }}%</td>
                                <td>{{ c['uses_count'] }}/{{ c['max_uses'] or '∞' }}</td>
                                <td>{{ c['valid_until'] or 'No expiry' }}</td>
                                <td><span class="badge bg-{{ 'success' if c['is_active'] else 'secondary' }}">{{ 'Active' if c['is_active'] else 'Inactive' }}</span></td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>
    
    <!-- Bulk Upload Modal -->
    <div class="modal fade" id="bulkUploadModal" tabindex="-1">
        <div class="modal-dialog">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">Bulk Product Upload</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <p>Upload a CSV file with columns: name, designer, price, category, sizes, colors, stock, description, image_url</p>
                    <form action="/admin/bulk_upload" method="post" enctype="multipart/form-data">
                        <input type="file" name="csv_file" class="form-control" accept=".csv" required>
                        <button type="submit" class="btn btn-pink mt-3 w-100">Upload</button>
                    </form>
                </div>
            </div>
        </div>
    </div>
    
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script>
    const ctx = document.getElementById('revenueChart').getContext('2d');
    new Chart(ctx, {
        type: 'line',
        data: {
            labels: {{ stats.monthly_revenue|map(attribute='month')|list|tojson }},
            datasets: [{
                label: 'Revenue (₦)',
                data: {{ stats.monthly_revenue|map(attribute='revenue')|list|tojson }},
                borderColor: '#ff1493',
                backgroundColor: 'rgba(255, 20, 147, 0.1)',
                fill: true,
                tension: 0.4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } }
        }
    });
    </script>
    {% endif %}

    {% if page == 'admin_reports' %}
    <h2 class="mb-4 text-pink"><i class="fas fa-chart-bar me-2"></i>Reports & Analytics</h2>
    
    <div class="row mb-4">
        <div class="col-md-6">
            <div class="card p-4">
                <h5>Sales Last 30 Days</h5>
                <div class="table-responsive">
                    <table class="table table-sm">
                        <thead>
                            <tr>
                                <th>Date</th>
                                <th>Orders</th>
                                <th>Revenue</th>
                            </tr>
                        </thead>
                        <tbody>
                            {% for sale in sales_by_date %}
                            <tr>
                                <td>{{ sale['sale_date'] }}</td>
                                <td>{{ sale['orders'] }}</td>
                                <td>₦{{ "{:,.0f}".format(sale['revenue'] or 0) }}</td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        <div class="col-md-6">
            <div class="card p-4">
                <h5>Top Selling Products</h5>
                <div class="table-responsive">
                    <table class="table table-sm">
                        <thead>
                            <tr>
                                <th>Product</th>
                                <th>Qty Sold</th>
                                <th>Revenue</th>
                            </tr>
                        </thead>
                        <tbody>
                            {% for prod in top_products %}
                            <tr>
                                <td>{{ prod['name'][:30] }}...</td>
                                <td>{{ prod['total_qty'] }}</td>
                                <td>₦{{ "{:,.0f}".format(prod['total_revenue'] or 0) }}</td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>
    
    <div class="card p-4">
        <h5>Low Stock Alert</h5>
        <div class="table-responsive">
            <table class="table table-sm">
                <thead>
                    <tr>
                        <th>Product</th>
                        <th>Current Stock</th>
                        <th>Status</th>
                    </tr>
                </thead>
                <tbody>
                    {% for item in low_stock %}
                    <tr>
                        <td>{{ item['name'] }}</td>
                        <td>{{ item['stock'] }}</td>
                        <td><span class="badge bg-danger">Restock Needed</span></td>
                    </tr>
                    {% endfor %}
                </tbody>
            </table>
        </div>
    </div>
    {% endif %}
</div>

<!-- Floating AI Stylist Button -->
<a href="/ai-stylist" class="btn-floating-ai" title="Ask AI Stylist">
    <i class="fas fa-magic"></i>
</a>

<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"></script>
<script>
// Dark Mode Toggle
function toggleDarkMode() {
    document.body.classList.toggle('dark-mode');
    const icon = document.getElementById('darkModeIcon');
    if (document.body.classList.contains('dark-mode')) {
        icon.classList.remove('fa-moon');
        icon.classList.add('fa-sun');
        localStorage.setItem('darkMode', 'true');
    } else {
        icon.classList.remove('fa-sun');
        icon.classList.add('fa-moon');
        localStorage.setItem('darkMode', 'false');
    }
}

// Check for saved dark mode preference
if (localStorage.getItem('darkMode') === 'true') {
    document.body.classList.add('dark-mode');
    const icon = document.getElementById('darkModeIcon');
    if (icon) {
        icon.classList.remove('fa-moon');
        icon.classList.add('fa-sun');
    }
}

// Wishlist toggle animation
function toggleWishlist(productId) {
    fetch('/add_to_wishlist/' + productId)
        .then(() => {
            event.target.closest('.wishlist-btn').classList.toggle('active');
        });
}

// Address selection
function selectAddress(addrId) {
    document.querySelectorAll('input[name="address_id"]').forEach(radio => {
        radio.checked = (radio.value == addrId);
    });
}
</script>
</body>
</html>
"""
