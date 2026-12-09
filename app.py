from flask import Flask, request, jsonify, render_template, session as flask_session
import requests
from bs4 import BeautifulSoup
import uuid

app = Flask(__name__)
app.secret_key = "drs_stock_secret_key_2026"
BASE_URL = "http://172.23.27.43:8443"

# بيانات المصادقة الافتراضية لفتح الجلسة مع السيرفر الداخلي
DEFAULT_USER_ID = "9156"
DEFAULT_PASSWORD = "123456"

active_sessions = {}

def get_user_http_session():
    if 'sid' not in flask_session:
        flask_session['sid'] = str(uuid.uuid4())
    sid = flask_session['sid']
    if sid not in active_sessions:
        active_sessions[sid] = requests.Session()
    return active_sessions[sid]

def get_verification_token(http_session, url):
    res = http_session.get(url)
    soup = BeautifulSoup(res.text, 'html.parser')
    token_tag = soup.find('input', {'name': '__RequestVerificationToken'})
    return token_tag['value'] if token_tag else ""

def authenticate_and_select_store(http_session, store_code):
    http_session.cookies.clear()

    # 1. تسجيل الدخول الأساسي
    login_url = f"{BASE_URL}/Account/Login?ReturnUrl=%2FHome%2FSelectStore"
    login_token = get_verification_token(http_session, login_url)

    login_payload = {
        "__RequestVerificationToken": login_token,
        "UserID": DEFAULT_USER_ID,
        "Password": DEFAULT_PASSWORD,
        "RememberMe": "true"
    }
    login_res = http_session.post(login_url, data=login_payload, allow_redirects=False)
    if login_res.status_code != 302:
        return False, "فشل الاتصال أو بيانات النظام الأساسية غير صالحة"

    # 2. اختيار الصيدلية (تحويل الأرقام مثل 66 إلى P066 تلقائياً)
    formatted_store = store_code.upper()
    if formatted_store.isdigit():
        formatted_store = f"P{formatted_store.zfill(3)}"

    select_url = f"{BASE_URL}/Home/SelectStore"
    store_token = get_verification_token(http_session, select_url)

    store_payload = {
        "__RequestVerificationToken": store_token,
        "SelectedStore": formatted_store
    }
    store_res = http_session.post(select_url, data=store_payload)

    if "SelectStore" in store_res.url:
        return False, f"رقم الصيدلية ({formatted_store}) غير صحيح أو غير متاح"

    return True, formatted_store

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    store_code = str(data.get('storeCode', '')).strip()

    if not store_code:
        return jsonify({"success": False, "message": "يرجى إدخال رقم الصيدلية"})

    http_session = get_user_http_session()

    try:
        ok, result = authenticate_and_select_store(http_session, store_code)
        if not ok:
            return jsonify({"success": False, "message": result})

        flask_session['storeCode'] = result
        return jsonify({"success": True, "store": result})
    except Exception as e:
        return jsonify({"success": False, "message": f"خطأ في الاتصال بالسيرفر الداخلي: {str(e)}"})

@app.route('/api/check', methods=['POST'])
def check_stock():
    if 'storeCode' not in flask_session:
        return jsonify({"Success": False, "needLogin": True, "ErrorMessage": "انتهت الجلسة، يرجى إدخال رقم الصيدلية"})

    item_code = str(request.json.get('itemCode', '')).strip()
    http_session = get_user_http_session()
    stock_url = f"{BASE_URL}/Stock/GetItemDetails"

    payload = {
        "Code": item_code,
        "ItemNumber": "",
        "Description": "",
        "StockQuantity": 0,
        "Success": True,
        "ErrorMessage": ""
    }

    response = http_session.post(stock_url, json=payload)

    # تجديد الجلسة تلقائياً إذا انتهت صلاحيتها
    if "application/json" not in response.headers.get("Content-Type", ""):
        ok, _ = authenticate_and_select_store(http_session, flask_session['storeCode'])
        if ok:
            response = http_session.post(stock_url, json=payload)

    try:
        return jsonify(response.json())
    except Exception:
        return jsonify({"Success": False, "needLogin": True, "ErrorMessage": "يرجى إعادة إدخال رقم الصيدلية"})

@app.route('/api/logout', methods=['POST'])
def logout():
    sid = flask_session.pop('sid', None)
    flask_session.pop('storeCode', None)
    if sid and sid in active_sessions:
        active_sessions.pop(sid, None)
    return jsonify({"success": True})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
