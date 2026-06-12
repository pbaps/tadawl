"""
وحدة الإشعارات اللحظية عبر Telegram (Athena Live Notifier)
"""
import httpx
import logging

async def send_telegram_alert(bot_token: str, chat_id: str, signal_data: dict):
    """
    يرسل رسالة منسقة بـ HTML إلى تيليجرام بناءً على القاموس القادم من محرك القرار.
    """
    if not bot_token or not chat_id:
        return False, "بيانات Telegram غير مكتملة."

    direction_icon = "🟢 صعود (Long)" if signal_data['direction'] == 'صعود' else "🔴 هبوط (Short)"
    
    # تنسيق الرسالة بأسلوب مؤسسي
    message = f"""
<b>🦉 توصية أثينا اللحظية (Institutional)</b>
━━━━━━━━━━━━━━━━━━━━

<b>الأصل:</b> #{signal_data['chosen_asset']}
<b>الاتجاه:</b> {direction_icon}
<b>الإطار الزمني:</b> {signal_data.get('timeframe', 'H1')}

<b>📍 نطاق الدخول:</b> <code>{signal_data['entry_zone']}</code>
<b>🛑 الوقف الهيكلي:</b> <code>{signal_data['stop_loss']}</code>

<b>🎯 الأهداف (Scale-out):</b>
• <b>TP1 (1.5R):</b> <code>{signal_data['targets']['TP1']}</code> (جني 50% + تعادل)
• <b>TP2 (2.5R):</b> <code>{signal_data['targets']['TP2']}</code> (جني 30% + تتبع)
• <b>TP3 (4.0R):</b> <code>{signal_data['targets']['TP3']}</code> (الهدف الأقصى)

<b>⚠️ شرط الإلغاء:</b> إغلاق شمعة عكس الوقف.
<i>الخوارزمية: Athena v5.9 Quant Engine</i>
"""

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML"
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=payload, timeout=10.0)
            if response.status_code == 200:
                return True, "تم الإرسال بنجاح."
            else:
                return False, f"خطأ من API: {response.text}"
    except Exception as e:
        logging.error(f"Telegram error: {e}")
        return False, str(e)