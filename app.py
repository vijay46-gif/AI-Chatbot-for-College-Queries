from flask import Flask, render_template, request, jsonify, session, redirect, url_for, abort
import google.generativeai as genai
import os
import re
import bcrypt

import mysql.connector
from datetime import datetime, timedelta
import secrets

app = Flask(__name__, static_url_path='', static_folder='static')

# -----------------------------
# Secure configuration (env vars)
# -----------------------------
app.secret_key = os.getenv("FLASK_SECRET_KEY", secrets.token_hex(32))

GEMINI_API_KEY =("AIzaSyDMApGSrimZiBfYExUjepJ0F6yIAj_ldHs")
genai.configure(api_key=GEMINI_API_KEY)

db_config = {
    "host":("localhost"),
    "user":("root"),
    "password":("Vijay@2005"),
    "database":("chatbotdb"),
}

# Configure Gemini API


# Setup MySQL connection
try:
    db_connection = mysql.connector.connect(**db_config)
    db_connection.autocommit = False
    print("MySQL Connected Successfully!")
except mysql.connector.Error as err:
    print("MySQL Error:", err)
    raise

db_cursor = db_connection.cursor(dictionary=True)

# -----------------------------
# Database schema (IF NOT EXISTS)
# -----------------------------
def init_db():
    # users: auth core
    db_cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            full_name VARCHAR(200) NOT NULL,
            usn VARCHAR(10) NULL,
            email VARCHAR(190) NOT NULL UNIQUE,
            phone VARCHAR(20) NOT NULL,
            password_hash VARBINARY(60) NOT NULL,
            is_blocked TINYINT(1) NOT NULL DEFAULT 0,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        )
        """
    )

    # user_profile: extend profile data
    db_cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profile (
            user_id INT PRIMARY KEY,
            avatar_url TEXT NULL,
            bio TEXT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    # login_sessions: per-device session tracking
    db_cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS login_sessions (
            id VARCHAR(64) PRIMARY KEY,
            user_id INT NOT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at DATETIME NOT NULL,
            is_active TINYINT(1) NOT NULL DEFAULT 1,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            INDEX (user_id),
            INDEX (expires_at),
            INDEX (is_active)
        )
        """
    )

    # chat_logs: per-user conversation storage
    db_cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            user_message TEXT NOT NULL,
            bot_response TEXT NOT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX (user_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )

    db_connection.commit()

# Initialize tables once
init_db()

# Backward compatibility: old chat_logs columns might exist; ignore for now.
# Full migration should be done later.


@app.route('/')
def index():
    if not get_current_user():
        return redirect(url_for('signin'))
    return render_template('index.html')


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    if session.get("is_blocked"):
        return None
    return user_id


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'GET':
        return render_template('signup.html')

    data = request.form
    full_name = (data.get('full_name') or '').strip()
    usn = (data.get('usn') or '').strip() or None
    email = (data.get('email') or '').strip().lower()
    phone = (data.get('phone') or '').strip()
    password = data.get('password') or ''
    confirm_password = data.get('confirm_password') or ''

    # Basic validation
    if not full_name or len(full_name) < 2:
        abort(400, 'Full name is required')
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        abort(400, 'Invalid email')
    # Phone: allow +, digits, spaces. Then require 10-15 digits.
    if not re.fullmatch(r"[+0-9\s-]+", phone):
        abort(400, 'Invalid phone')
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 10 or len(digits) > 15:
        abort(400, 'Phone must be 10-15 digits')
    if password != confirm_password:
        abort(400, 'Passwords do not match')
    # Password strength: >=8, at least 1 letter and 1 number
    if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        abort(400, 'Password must be at least 8 characters and include letters and numbers')

    if db_cursor is None:
        abort(500)

    # Prevent duplicate email
    db_cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    existing = db_cursor.fetchone()
    if existing:
        abort(400, 'Email already registered')

    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

    db_cursor.execute(
        """
        INSERT INTO users (full_name, usn, email, phone, password_hash)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (full_name, usn, email, phone, password_hash)
    )
    db_connection.commit()

    # Auto sign-in after signup (optional, professional UX)
    db_cursor.execute("SELECT id, is_blocked FROM users WHERE email=%s", (email,))
    row = db_cursor.fetchone()
    if not row or row.get('is_blocked'):
        abort(403, 'Account blocked')

    session['user_id'] = row['id']
    session['is_blocked'] = 0
    session['remember'] = False
    return redirect(url_for('index'))


@app.route('/signin', methods=['GET', 'POST'])
def signin():
    if request.method == 'GET':
        return render_template('signin.html')

    data = request.form
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    remember = bool(data.get('remember'))

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        abort(400, 'Invalid email')
    if not password:
        abort(400, 'Password required')

    db_cursor.execute("SELECT id, password_hash, is_blocked FROM users WHERE email=%s", (email,))
    row = db_cursor.fetchone()
    if not row:
        abort(400, 'Invalid credentials')
    if row.get('is_blocked'):
        abort(403, 'Account blocked')

    stored_hash = row['password_hash']
    if not bcrypt.checkpw(password.encode('utf-8'), stored_hash.tobytes() if hasattr(stored_hash, 'tobytes') else stored_hash):
        abort(400, 'Invalid credentials')

    # New device/session token
    session_id = secrets.token_hex(32)
    now = datetime.now()
    expires = now + (timedelta(days=30) if remember else timedelta(hours=6))

    db_cursor.execute(
        """
        INSERT INTO login_sessions (id, user_id, expires_at, last_seen_at, is_active)
        VALUES (%s, %s, %s, %s, 1)
        """,
        (session_id, row['id'], expires, now)
    )
    db_connection.commit()

    session['user_id'] = row['id']
    session['session_id'] = session_id
    session['is_blocked'] = 0
    session.permanent = remember

    return redirect(url_for('index'))


@app.route('/logout', methods=['POST'])
def logout():
    session_id = session.get('session_id')
    if session_id:
        db_cursor.execute("UPDATE login_sessions SET is_active=0 WHERE id=%s", (session_id,))
        db_connection.commit()
    session.clear()
    return redirect(url_for('signin'))


@app.route('/chat', methods=['POST'])
def  chat():
    user_id = get_current_user()
    if not user_id:
        abort(401)

    # Session expiry enforcement
    session_id = session.get('session_id')
    if session_id:
        db_cursor.execute("SELECT expires_at, is_active FROM login_sessions WHERE id=%s", (session_id,))
        srow = db_cursor.fetchone()
        if not srow or int(srow['is_active']) != 1 or srow['expires_at'] < datetime.now():
            abort(401)

    data = request.get_json()
    user_message = (data.get('message') or '').strip()
    if not user_message:
        abort(400, 'Message required')


    # Check if the message is requesting code generation
    if 'code' in user_message.lower() or 'generate' in user_message.lower():
        try:
            model = genai.GenerativeModel('gemini-1.0-pro')
            response = model.generate_content(f"Generate code for: {user_message}")
            bot_response = response.text
        except Exception as e:
            bot_response = f"Error generating code: {str(e)}"
    else:
        # Handle college-related queries
        if 'fee' in user_message.lower():
            bot_response = """For Fee Structure:\n
                   Computer Science= ₹200000\n
                   Information Science= ₹175000\n
                   Electronics Communication= ₹150000\n
                   Electrical= ₹100000\n
                   Civil = ₹100000\n
                   Mechanical= ₹100000\n
                   Data Science= ₹175000\n"""

        elif 'admission' in user_message.lower():
            bot_response = "For admissions information: <a href=https://www.examplecollege.edu/admissions'>Visit</a>\n\nRelated resources:\n- Application Guide:<a href=' https://www.examplecollege.edu/app-guide'> View</a>\n"
        elif 'courses' in user_message.lower():
            bot_response = """Available courses:\n
                               Computer Science & Engineering\n
                               Information Science & Engineering\n 
                               Data Science & Engineering\n
                               Artificial Intellegence & Machine Learning\n
                               Electrical Engineering\n 
                               Mechanical Engineering\n 
                               Civil Engineering\n
            and more info- <a href='https://www.shiksha.com/college/rao-bahadur-y-mahabaleshwarappa-engineering-college-rymec-karnataka-other-43184/courses/be-btech-bc'>Courses</a>\n\nRelated resources:\n- Course Catalog: https://www.examplecollege.edu/catalog\n """
        elif 'resources' in user_message.lower():
            bot_response = "College resources:\n- Library: <a href='https://rymec.edu.in/#' target='_blank'>Visit</a>\n -College Location:  <a href='https://maps.app.goo.gl/thyxedxkKMEnN1NB9?g_st=aw\n-' target='_blank'>view</a>\n -Student Portal:<a href=' https://www.examplecollege.edu/portal'>Visit</a>\n"
        else:
            bot_response = "I'm an  Rymec AI chatbot for college queries. I can provide information on admissions, courses, resources, and generate code using Gemini. What can I help you with?"

    # Store chat in database (per-user)
    try:
        db_cursor.execute(
            "INSERT INTO chat_logs (user_id, user_message, bot_response) VALUES (%s, %s, %s)",
            (user_id, user_message, bot_response)
        )
        db_connection.commit()
    except Exception as e:
        print("Failed to store chat log:", str(e))

    return jsonify({'response': bot_response, 'created_at': datetime.now().isoformat()})


if __name__ == '__main__':
    app.run(debug=True)
