import os
import requests
import json
from dotenv import load_dotenv

# 1. تحميل المتغيرات من ملف .env
load_dotenv()

# 2. استدعاء المفتاح بشكل آمن
api_key = os.getenv("GROQ_API_KEY")

# 3. تعريف الرابط (تأكد أنه نص نقي تماماً بدون أي أقواس مربعة أو علامات زائدة)
url = "https://api.groq.com/openai/v1/chat/completions"

# 4. إعداد الترويسة للاتصال بالخادم
headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json"
}

# 5. تجهيز البيانات (مثال مبسط)
payload = {
    "model": "llama-3.3-70b-versatile", # أو استخدم "llama-3.1-8b-instant" للسرعة العالية
    "messages": [
        {"role": "user", "content": "مرحباً Groq"}
    ]
}

# 6. إرسال الطلب
# 6. إرسال الطلب
try:
    response = requests.post(url, headers=headers, data=json.dumps(payload))
    
    # فحص إذا كان هناك خطأ في محتوى الطلب وطباعة التفاصيل
    if response.status_code != 200:
        print(f"رمز الخطأ: {response.status_code}")
        print("تفاصيل الخطأ من الخادم:")
        print(response.text) # هذا السطر سيكشف لنا المشكلة الحقيقية
    else:
        print("تم الاتصال بنجاح!")
        print(response.json())
        
except requests.exceptions.RequestException as e:
    print(f"حدث خطأ في الاتصال: {e}")