"""
محرّك الذكاء الاصطناعي متعدّد المزوّدين — يتصل بمزوّد متوافق مع OpenAI
ويعيد قرار "أثينا" المهيكل.

المزوّدون المدعومون (كلّهم متوافقون مع صيغة OpenAI chat/completions):
  - groq       : https://api.groq.com/openai/v1         (مفتاح GROQ_API_KEY)
  - gemini     : https://generativelanguage.googleapis.com/v1beta/openai
                                                          (مفتاح GEMINI_API_KEY)
  - deepseek   : https://api.deepseek.com/v1            (مفتاح DEEPSEEK_API_KEY)
  - openrouter : https://openrouter.ai/api/v1           (مفتاح OPENROUTER_API_KEY)

لكل مزوّد: عنوان، متغيّر بيئة للمفتاح، ونموذج افتراضي. يتعامل المحرّك مع:
  - قراءة المفتاح من الواجهة أو من .env حسب المزوّد.
  - إخراج JSON كامل (max_tokens مرتفع) + محاولة احتياطية عند فشل JSON.
  - رسائل أخطاء عربية واضحة.
"""
import os
import re
import json
import requests
from dotenv import load_dotenv
import time # تأكد من إضافة هذا في أعلى الملف مع باقي الواردات
 

load_dotenv()

MAX_TOKENS = 1500

# تعريف المزوّدين: العنوان، متغيّر المفتاح، النموذج الافتراضي،
# ودعم response_format (وضع JSON الصارم)
PROVIDERS = {
    "groq": {
        "name": "Groq",
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "key_env": "GROQ_API_KEY",
        "default_model": "llama-3.3-70b-versatile",
        "models": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
        "supports_json_mode": True,
    },
    "gemini": {
        "name": "Google Gemini",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "key_env": "GEMINI_API_KEY",
        "default_model": "gemini-2.5-flash-lite",
        "models": ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite"],
        "supports_json_mode": True,
    },
    "deepseek": {
        "name": "DeepSeek",
        "url": "https://api.deepseek.com/v1/chat/completions",
        "key_env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-chat",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "supports_json_mode": True,
    },
    "openrouter": {
        "name": "OpenRouter",
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "key_env": "OPENROUTER_API_KEY",
        "default_model": "meta-llama/llama-3-70b-instruct",
        "models": ["meta-llama/llama-3-70b-instruct", "meta-llama/llama-3.3-70b-instruct",
                   "deepseek/deepseek-chat", "google/gemini-2.5-flash-lite"],
        "supports_json_mode": False,  # يعتمد على النموذج؛ نتركه مرناً
    },
}

DEFAULT_PROVIDER = "groq"


def available_providers():
    """يعيد قائمة المزوّدين وأي منهم مفتاحه متوفّر في البيئة."""
    out = []
    for key, cfg in PROVIDERS.items():
        out.append({
            "id": key,
            "name": cfg["name"],
            "default_model": cfg["default_model"],
            "models": cfg.get("models", [cfg["default_model"]]),
            "key_in_env": bool(os.getenv(cfg["key_env"], "").strip()),
            "key_env": cfg["key_env"],
        })
    return out


def _eval_arithmetic_in_json(s: str) -> str:
    """
    يستبدل المعادلات الحسابية البسيطة (مثل 62 * 0.6 + 16 * 0.4) بنتائجها،
    لأن بعض النماذج تكتبها داخل الـJSON رغم المنع، وهي غير صالحة في JSON.
    آمن: يقيّم فقط الأنماط المكوّنة من أرقام و + - * / ونقاط وأقواس ومسافات،
    والواقعة بعد ':' وقبل ',' أو '}'.
    """
    def repl(m):
        expr = m.group(1)
        # نتأكّد أنها معادلة فعلاً (تحوي عاملاً حسابياً) وآمنة الرموز
        if not re.search(r"[+\-*/]", expr):
            return m.group(0)
        if not re.fullmatch(r"[\d\.\s+\-*/()]+", expr):
            return m.group(0)
        try:
            val = eval(expr, {"__builtins__": {}}, {})  # noqa: S307 آمن: رموز مقيّدة
            if isinstance(val, (int, float)):
                return ": " + repr(round(float(val), 4))
        except Exception:  # noqa: BLE001
            return m.group(0)
        return m.group(0)

    # نلتقط القيمة بعد ':' حتى الفاصلة أو قوس الإغلاق
    return re.sub(r":\s*([\d\.\s+\-*/()]+?)\s*(?=[,}\]])", repl, s)


def _extract_json(text: str):
    """يستخرج كائن JSON من نص قد يحوي مقدّمة أو أسوار Markdown أو معادلات."""
    if not text:
        return None
    cleaned = re.sub(r"```(?:json)?", "", text.strip()).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    snippet = cleaned[start:end + 1]
    # المحاولة 1: كما هو
    try:
        return json.loads(snippet)
    except Exception:  # noqa: BLE001
        pass
    # المحاولة 2: بعد تقييم المعادلات الحسابية المضمّنة
    try:
        return json.loads(_eval_arithmetic_in_json(snippet))
    except Exception:  # noqa: BLE001
        return None


 

def _call(url, headers, payload, max_retries=4):
    """
    تتصل بالمزود مع دعم خوارزمية التراجع الأسي (Exponential Backoff)
    لتجاوز أخطاء 429 (تجاوز حد الطلبات) تلقائياً.
    """
    for attempt in range(max_retries):
        try:
            resp = requests.post(url, headers=headers, data=json.dumps(payload), timeout=180)
            
            # إذا واجهنا خطأ تجاوز الحد (429)
            if resp.status_code == 429:
                # حساب وقت الانتظار: 5 ثوانٍ، ثم 10، ثم 20، ثم 40
                wait_time = (2 ** attempt) * 5 
                print(f"⏳ [تحذير 429] تم تجاوز حد طلبات {url.split('//')[1].split('/')[0]}."
                      f"\n   -> النظام سينتظر {wait_time} ثانية قبل المحاولة ({attempt + 1}/{max_retries})...")
                time.sleep(wait_time)
                continue  # أعد المحاولة من جديد
                
            return resp # إرجاع الاستجابة إذا كانت ناجحة أو تحمل خطأ آخر

        except requests.exceptions.Timeout:
            if attempt == max_retries - 1:
                raise Exception("انتهت مهلة الاتصال بالمزوّد (180 ثانية). حاول مجدداً.")
        except requests.exceptions.RequestException as exc:
            if attempt == max_retries - 1:
                raise Exception(f"تعذّر الاتصال بالمزوّد: {exc}")
                
    # إذا استنفدنا كل المحاولات وما زال الخطأ موجوداً
    raise Exception(f"فشل الاتصال بشكل نهائي بعد {max_retries} محاولات بسبب تجاوز حد الطلبات (429).")


 

def process_grok_request(report_text: str, prompt: str, api_key: str | None = None,
                         model: str | None = None, provider: str = "groq"):
    """
    إرسال التقرير إلى مزوّد الذكاء الاصطناعي للحصول على تحليل كمّي.
    """
    # إعدادات المزوّدات
    providers_config = {
        "groq": {
            "url": "https://api.groq.com/openai/v1/chat/completions",
            "default_model": "llama-3.3-70b-versatile",
            "env_key": "GROQ_API_KEY",
            "key_name": "Groq"
        },
        "gemini": {
            "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
            "default_model": "gemini-2.0-flash",
            "env_key": "GEMINI_API_KEY",
            "key_name": "Gemini"
        },
        "deepseek": {
            "url": "https://api.deepseek.com/v1/chat/completions",
            "default_model": "deepseek-chat",
            "env_key": "DEEPSEEK_API_KEY",
            "key_name": "DeepSeek"
        },
        "openrouter": {
            "url": "https://openrouter.ai/api/v1/chat/completions",
            "default_model": "openai/gpt-4o",
            "env_key": "OPENROUTER_API_KEY",
            "key_name": "OpenRouter"
        }
    }

    config = providers_config.get(provider)
    if not config:
        raise ValueError("مزوّد غير مدعوم")

    # استخدام المفتاح من الطلب أو من البيئة
    final_api_key = api_key or os.environ.get(config["env_key"], "").strip()
    if not final_api_key:
        raise ValueError(f"يرجى توفير مفتاح API لمزوّد {config['key_name']} أو تعيينه في ملف .env")

    selected_model = model or config["default_model"]

    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": report_text}
    ]

    # المحاولات مع تأخير متزايد
    max_retries = 2
    base_delay = 15  # ثانية
    for attempt in range(1, max_retries + 1):
        try:
            if provider == "groq" or provider == "deepseek" or provider == "openrouter":
                headers = {
                    "Authorization": f"Bearer {final_api_key}",
                    "Content-Type": "application/json"
                }
                payload = {
                    "model": selected_model,
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 2048
                }
                resp = requests.post(config["url"], headers=headers, json=payload, timeout=60)
                if resp.status_code == 429:
                    if attempt < max_retries:
                        wait = base_delay * attempt
                        print(f"⏳ [تحذير 429] تم تجاوز حد الطلبات لمزوّد {config['key_name']}. انتظار {wait} ثانية...")
                        time.sleep(wait)
                        continue
                    else:
                        raise Exception(f"تجاوز الحد اليومي لمزوّد {config['key_name']}. حاول مجددًا بعد ساعة أو استخدم مزوّدًا آخر.")
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]

            elif provider == "gemini":
                url = f"{config['url']}?key={final_api_key}"
                payload = {
                    "contents": [{"parts": [{"text": f"{prompt}\n\n{report_text}"}]}],
                    "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2048}
                }
                resp = requests.post(url, json=payload, timeout=60)
                if resp.status_code == 429:
                    if attempt < max_retries:
                        wait = base_delay * attempt
                        print(f"⏳ [تحذير 429] تم تجاوز حد الطلبات لمزوّد {config['key_name']}. انتظار {wait} ثانية...")
                        time.sleep(wait)
                        continue
                    else:
                        raise Exception(f"تجاوز الحد اليومي لمزوّد {config['key_name']}. حاول مجددًا بعد ساعة أو استخدم مزوّدًا آخر.")
                resp.raise_for_status()
                data = resp.json()
                content = data["candidates"][0]["content"]["parts"][0]["text"]

            # محاولة استخراج JSON من الرد
            structured = None
            try:
                # البحث عن كائن JSON
                start = content.find('{')
                end = content.rfind('}') + 1
                if start != -1 and end > start:
                    json_str = content[start:end]
                    structured = json.loads(json_str)
            except Exception:
                pass

            return {"answer": content, "structured": structured}

        except requests.exceptions.RequestException as e:
            if attempt < max_retries:
                wait = base_delay * attempt
                print(f"⚠️ [خطأ شبكة] {e}. إعادة المحاولة بعد {wait} ثانية...")
                time.sleep(wait)
                continue
            else:
                raise Exception(f"فشل الاتصال بمزوّد {config['key_name']} بعد عدة محاولات: {str(e)}")

    raise Exception("فشلت جميع المحاولات")