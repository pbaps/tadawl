"""
خادم FastAPI — يكشف منطق المشروع المؤسسي المتقدم (Athena v5.9)
عبر واجهة JSON ليستهلكها الـ frontend (React) + مهام البث الحي لـ Telegram.
"""
import os
import math
import time
import asyncio
from pathlib import Path
from datetime import datetime

import pandas as pd
import yfinance as yf
from fastapi import FastAPI, HTTPException, Request, BackgroundTasks, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.database import Database
from core.mt5_connection import MT5Client
from core import market_data as md
from core.correlation import generate_triplets
from core import signals as sg
from core import harmonic as hm
from core import ict_smc as ic
from core import ict_concepts as icc
from core import report as rp
from core import backtest as bt
from core import decision as dec
from core import market_sessions as msx
from core.cot_codes import atoms_with_codes
from core import cot_fetch
from core.telegram_bot import send_telegram_alert
from core.risk_manager import RiskManager, RiskLimits, HistoricalRiskGate
from core import executor as ex
from core import metrics as mtx

def _load_env_file():
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists(): return
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line: continue
            key, _, val = line.partition("=")
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))
    except Exception: pass

_load_env_file()
app = FastAPI(title="Athena Triplets API", version="5.9.0 (Institutional)")

ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
# ---------- (v7.0) تقديم الواجهة المبنية (frontend/dist) من نفس الخادم ----------
# بعد تنفيذ "npm run build" يكفي تشغيل الخادم وحده — لا حاجة لـ npm على السيرفر.
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import pathlib as _pl
_DIST = _pl.Path(__file__).resolve().parent.parent / "frontend" / "dist"

app.add_middleware(
    CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_credentials=True,
    allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"],
)

from api.auth_routes import router as auth_router, get_current_user
from api.data_routes import router as data_router

app.include_router(auth_router, prefix="/api")
app.include_router(data_router, prefix="/api")

db = Database()
client = MT5Client()
RISK = RiskManager()  # مدير المخاطر المركزي (v6.0)

# ----------------------------- متغيرات حالة البث الحي -----------------------------
LIVE_STATE = {
    "is_running": False,
    "bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
    "chat_id": os.getenv("TELEGRAM_CHAT_ID", ""),
    "scan_interval_minutes": 15,
    "direction_filter": "both",
    "auto_execute": False,
    "exec_risk_percent": 0.5,
    "last_scan_time": None,
    "active_signals": [],
    "sent_history": set(),
    "logs": []
}
live_task_handle = None

# الأصول ذات الأولوية المطلقة
PRIORITY_SYMBOLS = {
    "XAUUSD", "XAGUSD", "XPTUSD", "XPDUSD",
    "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF",
    "US30", "US500", "NAS100", "UK100", "GER40", "JPN225",
    "US10Y", "BUND10Y", "AAPL", "MSFT", "TSLA"
}

# ----------------------------- النماذج -----------------------------
class ConnectReq(BaseModel):
    login: str; password: str; server: str; path: str | None = None

class TripletsReq(BaseModel):
    timeframe: str = "D1"; bars: int = 250; top_n: int = 40; threshold: float = 0.5
    max_pair_corr: float = 0.97; primary: str = "spearman"; categories: list[str] | None = None
    metrics: list[str] | None = None; combine_mode: str = "AND"; bars_config: dict | None = None
    debug: bool = False

class FetchReq(BaseModel):
    symbols: list[str]; timeframes: list[str]; weeks: int = 52; fetch_cot: bool = True
    # (v6.2) تخصيص عمق التاريخ لكل إطار، مثال: {"H1": 8000, "H4": 4000}
    bars_per_tf: dict | None = None

class AnalyzeReq(BaseModel):
    symbols: list[str]; timeframes: list[str] | None = None

class ReportReq(BaseModel):
    symbols: list[str]; cot: dict | None = None; macro: dict | None = None; atr_mult: float = 1.5

class GrokReq(BaseModel):
    report_text: str; prompt: str; api_key: str | None = None; model: str | None = None; provider: str = "groq"

class LocalBacktestReq(BaseModel):
    symbols: list[str]; timeframe: str = "H1"; start: str; end: str; initial_capital: float = 10000.0
    risk_percent: float = 1.0; point_value: float = 1.0; points: int = 0
    # (v6.1) بوابة المخاطر التاريخية داخل الباكتيست
    use_risk_gate: bool = True
    # (v6.2) فلتر الاتجاه: "both" كلا الاتجاهين | "long_only" صعود فقط | "short_only" هبوط فقط
    direction_filter: str = "both"
    # (v6.2) نمط حجم المخاطرة: "compound" = نسبة من الرصيد الجاري (متضاعف)
    #         "fixed" = نسبة من رأس المال الابتدائي (خسارة دولارية ثابتة)
    risk_mode: str = "compound"
    max_open_risk_percent: float = 5.0
    max_daily_loss_percent: float = 3.0
    max_concurrent_trades: int = 5
    correlation_threshold: float = 0.7

class LiveConfigReq(BaseModel):
    bot_token: str; chat_id: str; interval_minutes: int = 15; symbols_to_scan: list[str]
    direction_filter: str = "both"
    # (v7.0) التنفيذ التلقائي — Demo فقط، معطَّل افتراضياً
    auto_execute: bool = False
    exec_risk_percent: float = 0.5   # % من رصيد الحساب لكل صفقة


# ---------- (v6.2) فلتر الاتجاه ----------
def _direction_blocked(direction: str, mode: str) -> str | None:
    """يعيد سبب المنع إن كان الاتجاه موقوفاً بإعداد المستخدم، وإلا None."""
    is_short = str(direction).strip() in ("هبوط", "sell", "Sell", "SELL", "بيع", "Short", "short")
    is_long = str(direction).strip() in ("صعود", "buy", "Buy", "BUY", "شراء", "Long", "long")
    if mode == "long_only" and is_short:
        return "⛔ فلتر الاتجاه: صفقات الهبوط موقوفة بإعدادك (long_only)."
    if mode == "short_only" and is_long:
        return "⛔ فلتر الاتجاه: صفقات الصعود موقوفة بإعدادك (short_only)."
    return None

# ---------- دوال مساعدة ----------
def _tf_to_yahoo_interval(tf: str) -> str:
    # إصلاح v6.0: ياهو لا يدعم فترة "4h" أصلاً — نجلب H4 كـ "1h" ثم نعيد
    # التجميع (Resample) إلى 4 ساعات في _resample_yahoo_h4.
    mapping = {"MN1": "1mo", "W1": "1wk", "D1": "1d", "H4": "1h", "H1": "1h", "M15": "15m", "M5": "5m", "M1": "1m"}
    return mapping.get(tf, "1d")

def _resample_yahoo_h4(ydf):
    """تجميع شموع الساعة إلى شموع 4 ساعات (OHLC صحيح + مجموع الحجم)."""
    if ydf is None or ydf.empty: return ydf
    df = ydf.copy()
    if "time" in df.columns: df = df.set_index(pd.to_datetime(df["time"]))
    agg = df.resample("4h").agg({"open": "first", "high": "max",
                                 "low": "min", "close": "last",
                                 "tick_volume": "sum"}).dropna(subset=["open"])
    return agg.reset_index().rename(columns={"index": "time", agg.index.name or "time": "time"})

def _yahoo_period(tf: str) -> str:
    interval = _tf_to_yahoo_interval(tf)
    limits = {"1m": "7d", "2m": "60d", "5m": "60d", "15m": "60d", "30m": "60d", "1h": "2y", "4h": "2y", "1d": "10y"}
    return limits.get(interval, "1y")

def compute_atr(df, period=14):
    if df is None or len(df) < period + 1: return 0
    tr1 = df['high'] - df['low']
    tr2 = (df['high'] - df['close'].shift(1)).abs()
    tr3 = (df['low'] - df['close'].shift(1)).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return float(tr.rolling(window=period).mean().iloc[-1])

def _load_df(symbol, tf):
    rows = db.load_price_data(symbol, tf)
    if not rows: return None
    df = pd.DataFrame(rows).rename(columns={"bar_time": "time"})
    for c in ("open", "high", "low", "close", "tick_volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df

def _load_df_until(symbol, tf, cutoff_str):
    df = _load_df(symbol, tf)
    if df is None: return None
    df['time'] = pd.to_datetime(df['time'])
    cutoff_dt = pd.to_datetime(cutoff_str)
    df = df[df['time'] <= cutoff_dt]
    return df.set_index('time') if not df.empty else None

def _local_decision_at(df_dict, syms):
    all_decisions = {}
    for sym in syms:
        schools = {"indicators": {}, "harmonic": {}, "ict_smc": {}}
        for tf in dec.GROUP1 + dec.GROUP2:
            if sym in df_dict and df_dict[sym] is not None:
                cutoff = df_dict[sym].index.max()
                df = _load_df(sym, tf)
                if df is None or len(df) < 30: continue
                df['time'] = pd.to_datetime(df['time'])
                df = df[df['time'] <= cutoff].set_index('time')
            else:
                df = _load_df(sym, tf)
                if df is None or len(df) < 30: continue

            c = sg.evaluate(df)["combined"]
            schools["indicators"][tf] = {"signal": c["signal"], "score": c["score"]}
            hr = hm.signal_for(df)
            if hr["signal"] != 0: schools["harmonic"][tf] = {"signal": hr["signal"], "score": hr["score"]}
            ir = ic.signal_for(df)
            if ir["signal"] != 0: schools["ict_smc"][tf] = {"signal": ir["signal"], "score": ir["score"]}
            
        all_decisions[sym] = dec.decide_all(schools)

    def dir_txt(s): return "صعود" if s == 1 else "هبوط" if s == -1 else "محايد"

    assets_power = []
    for sym in syms:
        d = all_decisions.get(sym)
        if not d: continue
        bd, sd = dir_txt(d["group1"]["signal"]), dir_txt(d["group2"]["signal"])
        bc, sc = d["group1"]["confidence"], d["group2"]["confidence"]
        
        conflict = (bd != "محايد" and sd != "محايد" and bd != sd)
        fp = min(100, (bc*0.6 + sc*0.4)*100 + (10 if not conflict else -5))
        assets_power.append({"symbol": sym, "dir": bd, "power": fp, "conflict": conflict})

    valid_assets = [a for a in assets_power if not a["conflict"] and a["power"] >= 30 and a["dir"] != "محايد"]
    if not valid_assets:
        return {"status": "invalid", "justification": "مرفوض: تعارض الاتجاهات أو ضعف الزخم الهيكلي."}

    best = max(valid_assets, key=lambda x: x["power"])
    df_h1 = df_dict.get(best["symbol"])
    if df_h1 is None: return {"status": "invalid", "justification": "بيانات غير كافية"}
    
    ict_res = icc.analyze(df_h1)
    fvg_list = ict_res.get("fvg", []) if ict_res else []
    struct = ict_res.get("structure", {}) if ict_res else {}
    
    atr14 = compute_atr(df_h1, 14)
    atr20 = compute_atr(df_h1, 20)
    
    if atr14 > (atr20 * 1.5):
        return {"status": "invalid", "justification": "مرفوض: تم رصد ذروة تقلب حادة (ATR Spike)."}

    direction = best["dir"]
    if not fvg_list:
        return {"status": "invalid", "justification": "مرفوض: لا يوجد FVG واضح للدخول."}
    
    f = fvg_list[0]
    entry = f["low"] + (f["high"] - f["low"]) * 0.2 if direction == "صعود" else f["high"] - (f["high"] - f["low"]) * 0.2

    swing_low = struct.get("swing_low")
    swing_high = struct.get("swing_high")
    
    is_index = any(idx in best["symbol"].upper() for idx in ["US30", "NAS100", "US500", "UK100", "GER40", "SPC"])
    stop_multiplier = 2.0 if is_index else 1.5

    if direction == "صعود":
        sl = swing_low - (0.5 * atr14) if swing_low else entry - (stop_multiplier * atr14)
    else:
        sl = swing_high + (0.5 * atr14) if swing_high else entry + (stop_multiplier * atr14)

    stop_dist = abs(entry - sl)
    
    if stop_dist < (1.5 * atr14):
        return {"status": "invalid", "justification": "مرفوض: مسافة وقف الخسارة ضيقة جداً ومخاطرة للسيولة."}

    mult = 1 if direction == "صعود" else -1
    tp1 = entry + (stop_dist * 1.5 * mult)
    tp2 = entry + (stop_dist * 2.5 * mult)
    tp3 = entry + (stop_dist * 4.0 * mult)

    if abs(tp1 - entry) / stop_dist < 1.45:
        return {"status": "invalid", "justification": "مرفوض: نسبة المخاطرة للعائد (R:R) أقل من 1.5 عند الهدف الأول."}

    return {
        "status": "valid", "chosen_asset": best["symbol"], "direction": direction,
        "entry_zone": entry, "stop_loss": sl, "atr14": atr14,
        "targets": {"TP1": tp1, "TP2": tp2, "TP3": tp3},
        "power": best["power"]
    }

# ----------------------------- دالة المسح الخلفي (Live Task) -----------------------------
def log_msg(msg):
    t = datetime.now().strftime("%H:%M:%S")
    LIVE_STATE["logs"].insert(0, f"[{t}] {msg}")
    if len(LIVE_STATE["logs"]) > 50: LIVE_STATE["logs"].pop()

async def live_scanner_job(symbols: list[str]):
    log_msg("🚀 تم تشغيل محرك أثينا للبحث اللحظي...")
    
    while LIVE_STATE["is_running"]:
        LIVE_STATE["last_scan_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_msg(f"يبدأ الآن الفحص الدوري لـ {len(symbols)} أصل...")
        
        tf_const = md.timeframe_map().get("H1")
        for sym in symbols:
            try:
                d = md.get_ohlc(sym, tf_const, 30)
                if d is not None and not d.empty:
                    db.save_price_data(sym, "H1", d)
            except Exception:
                pass
                
        df_dict = {sym: _load_df(sym, "H1") for sym in symbols}
        
        if RISK.kill_switch_active:
            log_msg("🛑 Kill Switch مفعّل — تعليق إصدار الإشارات الجديدة.")
        for sym in symbols:
            if RISK.kill_switch_active:
                break
            rec = _local_decision_at(df_dict, [sym])

            if rec["status"] == "valid":
                blocked = _direction_blocked(rec["direction"],
                                             LIVE_STATE.get("direction_filter", "both"))
                if blocked:
                    log_msg(f"{blocked} — تخطّي {sym}.")
                    continue
                today_str = datetime.now().strftime("%Y-%m-%d")
                sig_key = f"{sym}_{today_str}_{rec['direction']}"
                
                if sig_key not in LIVE_STATE["sent_history"]:
                    LIVE_STATE["sent_history"].add(sig_key)
                    
                    signal_data = {
                        "time": datetime.now().strftime("%H:%M"),
                        "chosen_asset": sym,
                        "direction": rec["direction"],
                        "entry_zone": round(rec["entry_zone"], 5),
                        "stop_loss": round(rec["stop_loss"], 5),
                        "targets": {k: round(v, 5) for k, v in rec["targets"].items()},
                        "power": round(rec.get("power", 0), 1),
                        "timeframe": "H1"
                    }
                    LIVE_STATE["active_signals"].insert(0, signal_data)

                    # ---------- (v7.0) التنفيذ التلقائي (Demo فقط) ----------
                    if LIVE_STATE.get("auto_execute"):
                        try:
                            import MetaTrader5 as _m
                            acc = _m.account_info()
                            equity = float(acc.equity) if acc else 0.0
                            exec_risk = equity * LIVE_STATE.get("exec_risk_percent", 0.5) / 100.0
                            chk = RISK.can_open(sym, exec_risk, corr_with_open=0.0)
                            if not chk["allowed"]:
                                log_msg(f"🛡️ التنفيذ مرفوض ({sym}): {chk['reason']}")
                            else:
                                _e = bt._to_float(rec.get("entry_zone"))
                                _s = bt._to_float(rec.get("stop_loss"))
                                res = ex.place_signal(sym, rec["direction"], _e, _s,
                                                      rec.get("targets", {}),
                                                      chk["adjusted_risk"])
                                log_msg(f"🤖 {res.message}")
                                if res.ok:
                                    RISK.register_open(sym, chk["adjusted_risk"])
                        except Exception as e:
                            log_msg(f"🤖❌ خطأ تنفيذ {sym}: {e}")
                    log_msg(f"✅ تم التقاط فرصة ذهبية على {sym}! جاري إرسال Telegram...")
                    
                    success, msg = await send_telegram_alert(
                        LIVE_STATE["bot_token"], 
                        LIVE_STATE["chat_id"], 
                        signal_data
                    )
                    if success:
                        log_msg(f"📱 إشعار Telegram أُرسل بنجاح ({sym}).")
                    else:
                        log_msg(f"⚠️ فشل إرسال Telegram: {msg}")

        interval_secs = LIVE_STATE["scan_interval_minutes"] * 60
        log_msg(f"⏳ اكتمل الفحص. المحرك في وضع السكون لـ {LIVE_STATE['scan_interval_minutes']} دقيقة...")
        
        for _ in range(int(interval_secs)):
            if not LIVE_STATE["is_running"]: break
            await asyncio.sleep(1)

# ----------------------------- نقاط النهاية (التيليجرام والبث) -----------------------------
@app.post("/api/live/config")
def config_live(req: LiveConfigReq, user: dict = Depends(get_current_user)):
    LIVE_STATE["bot_token"] = req.bot_token
    LIVE_STATE["chat_id"] = req.chat_id
    LIVE_STATE["scan_interval_minutes"] = req.interval_minutes
    LIVE_STATE["direction_filter"] = req.direction_filter
    LIVE_STATE["auto_execute"] = bool(req.auto_execute)
    LIVE_STATE["exec_risk_percent"] = max(0.1, min(2.0, req.exec_risk_percent))
    return {"ok": True, "message": "تم حفظ الإعدادات."}

@app.post("/api/live/start")
async def start_live(req: LiveConfigReq, user: dict = Depends(get_current_user)):
    global live_task_handle
    if LIVE_STATE["is_running"]:
        return {"ok": False, "message": "المحرك يعمل بالفعل."}
    
    if not md.MT5_AVAILABLE:
        raise HTTPException(status_code=400, detail="محرك ميتاتريدر غير متصل. الإشارات اللحظية تتطلب اتصالاً مباشراً بالسوق.")

    LIVE_STATE["bot_token"] = req.bot_token
    LIVE_STATE["chat_id"] = req.chat_id
    LIVE_STATE["scan_interval_minutes"] = req.interval_minutes
    LIVE_STATE["direction_filter"] = req.direction_filter
    LIVE_STATE["auto_execute"] = bool(req.auto_execute)
    LIVE_STATE["exec_risk_percent"] = max(0.1, min(2.0, req.exec_risk_percent))
    LIVE_STATE["is_running"] = True
    LIVE_STATE["active_signals"] = []
    LIVE_STATE["logs"] = []
    
    symbols_to_scan = req.symbols_to_scan if req.symbols_to_scan else list(PRIORITY_SYMBOLS)

    loop = asyncio.get_event_loop()
    live_task_handle = loop.create_task(live_scanner_job(symbols_to_scan))
    return {"ok": True, "message": "تم تشغيل المحرك اللحظي بنجاح."}

@app.post("/api/live/stop")
def stop_live(user: dict = Depends(get_current_user)):
    LIVE_STATE["is_running"] = False
    log_msg("🛑 تم إصدار أمر الإيقاف. سيتوقف المحرك فوراً.")
    return {"ok": True, "message": "تم إيقاف المحرك."}

@app.get("/api/live/status")
def live_status(user: dict = Depends(get_current_user)):
    return {
        "is_running": LIVE_STATE["is_running"],
        "last_scan_time": LIVE_STATE["last_scan_time"],
        "interval": LIVE_STATE["scan_interval_minutes"],
        "active_signals": LIVE_STATE["active_signals"],
        "logs": LIVE_STATE["logs"],
        "auto_execute": LIVE_STATE.get("auto_execute", False),
        "exec_risk_percent": LIVE_STATE.get("exec_risk_percent", 0.5),
        "account_is_demo": ex.account_is_demo() if md.MT5_AVAILABLE else None,
        "athena_positions": ex.athena_positions(),
        "risk_status": RISK.status(),
    }

@app.post("/api/live/close_all")
def live_close_all(user: dict = Depends(get_current_user)):
    """🚨 زر الطوارئ: إغلاق صفقات النظام وإلغاء أوامره فوراً + Kill Switch."""
    msg = ex.close_all_athena()
    RISK.force_kill("زر الطوارئ من Live Desk")
    log_msg(f"🚨 طوارئ: {msg} — فُعّل Kill Switch.")
    return {"ok": True, "message": msg}

# ----------------------------- مسارات API الأساسية -----------------------------
@app.get("/api/health")
def health():
    return {"ok": True, "mt5": md.MT5_AVAILABLE, "cot": cot_fetch.available()}

# ----------------------------- مدير المخاطر (v6.0) -----------------------------
class RiskLimitsReq(BaseModel):
    initial_capital: float = 10000.0
    max_daily_loss_percent: float = 3.0
    max_open_risk_percent: float = 5.0
    max_risk_per_trade_percent: float = 1.0
    max_concurrent_trades: int = 5

@app.get("/api/risk/status")
def risk_status(user: dict = Depends(get_current_user)):
    return RISK.status()

@app.post("/api/risk/limits")
def risk_limits(req: RiskLimitsReq, user: dict = Depends(get_current_user)):
    RISK.initial_capital = req.initial_capital
    RISK.limits = RiskLimits(
        max_daily_loss_percent=req.max_daily_loss_percent,
        max_open_risk_percent=req.max_open_risk_percent,
        max_risk_per_trade_percent=req.max_risk_per_trade_percent,
        max_concurrent_trades=req.max_concurrent_trades,
    )
    return {"ok": True, "limits": RISK.status()["limits"]}

@app.post("/api/risk/kill")
def risk_kill(user: dict = Depends(get_current_user)):
    RISK.force_kill("إيقاف يدوي من لوحة التحكم")
    return {"ok": True}

@app.post("/api/risk/reset")
def risk_reset(user: dict = Depends(get_current_user)):
    RISK.reset_kill()
    return {"ok": True}

@app.get("/api/diagnostics")
def diagnostics(user: dict = Depends(get_current_user)):
    result = {"mt5": {}, "yahoo": {}}
    try:
        if md.MT5_AVAILABLE:
            syms = md.discover_symbols(only_visible=True)
            result["mt5"] = {"ok": len(syms) > 0, "available": True, "symbol_count": len(syms), "sample": [s["symbol"] for s in syms[:8]]}
        else:
            result["mt5"] = {"ok": False, "available": False, "message": "مكتبة MT5 غير متاحة."}
    except Exception as exc: result["mt5"] = {"ok": False, "available": md.MT5_AVAILABLE, "message": str(exc)}
    try:
        vix = yf.Ticker("^VIX").history(period="5d")
        if vix is not None and not vix.empty:
            result["yahoo"] = {"ok": True, "vix_last": round(float(vix["Close"].iloc[-1]), 2)}
        else: result["yahoo"] = {"ok": False, "message": "No data"}
    except Exception as exc: result["yahoo"] = {"ok": False, "message": str(exc)}
    return result

@app.post("/api/connect")
def connect(req: ConnectReq, user: dict = Depends(get_current_user)):
    # وضعنا path=None لنجبر المحرك على قراءة المسار الصحيح من السيرفر مباشرة
    res = client.connect(req.login, req.password, req.server, path=None)
    
    if not res["ok"]: 
        raise HTTPException(status_code=400, detail=res["message"])
    return res

@app.get("/api/profiles")
def profiles(user: dict = Depends(get_current_user)): return db.list_profiles()

@app.get("/api/db/table/{table_name}")
def get_table(table_name: str, limit: int = 100, offset: int = 0, user: dict = Depends(get_current_user)):
    ALLOWED = {"connection_profiles", "assets", "triplets", "price_data", "cot_data", "alerts_log"}
    if table_name not in ALLOWED: raise HTTPException(status_code=403, detail="جدول غير مصرح.")
    try:
        rows = db.fetchall(f"SELECT * FROM {table_name} ORDER BY rowid DESC LIMIT ? OFFSET ?", (limit, offset))
        cnt = db.fetchone(f"SELECT COUNT(*) AS cnt FROM {table_name}")
        total = cnt['cnt'] if cnt else 0
        clean = []
        for r in rows:
            d = dict(r)
            for k, v in d.items():
                if isinstance(v, float) and math.isnan(v): d[k] = None
            clean.append(d)
        return {"rows": clean, "total": total}
    except Exception as e: raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/triplets")
def make_triplets(req: TripletsReq, user: dict = Depends(get_current_user)):
    tf_const = md.timeframe_map().get(req.timeframe)
    # (إصلاح v6.0.1) الافتراضي يستبعد الأسهم: في وسطاء يعرضون آلاف الأسهم،
    # كانت الأسهم الصغيرة عالية التقلب تُغرق ترتيب الكون وتزيح العملات
    # والمعادن، فلا يتكوّن أي مثلث ارتباط. الأسهم تدخل فقط بطلب صريح.
    cats = set(req.categories or ["forex", "metals", "energy", "crypto", "indices", "bonds", "commodities"])
    
    yahoo_macro = [
        {"symbol": "VIX",    "yahoo_ticker": "^VIX",  "category": "macro"},
        {"symbol": "US10Y",  "yahoo_ticker": "^TNX",  "category": "macro"},
        {"symbol": "S&P500", "yahoo_ticker": "^GSPC", "category": "macro"},
    ]
    macro_symbols = [ym["symbol"] for ym in yahoo_macro]

    all_mt5_symbols = md.discover_symbols(only_visible=True)
    filtered_mt5_symbols = []
    
    for s in all_mt5_symbols:
        sym_upper = s["symbol"].upper()
        cat_upper = s.get("category", "").upper()

        if "CFD" in sym_upper or "CFD" in cat_upper:
            continue
            
        if any(x in sym_upper for x in ["SPX", "US500", "S&P", "VIX", "US10Y"]):
            continue

        is_metal = "METAL" in cat_upper or any(m in sym_upper for m in ["XAU", "XAG", "XPT", "XPD", "GOLD", "SILVER"])
        if is_metal and not sym_upper.endswith("USD"):
            continue

        if s.get("category") in cats:
            filtered_mt5_symbols.append(s)

    extended_symbols = filtered_mt5_symbols + yahoo_macro
    cache = {}
    
    universe = md.measure_universe(extended_symbols, tf_const, req.bars, cache=cache)
    db.save_assets(universe, req.timeframe)
    
    chosen = [a["symbol"] for a in universe[:req.top_n]]
    univ_syms = [a["symbol"] for a in universe]
    
    # (v7.0.1) مطابقة مرنة للاحقات الوسطاء: EURUSD يطابق EURUSD وEURUSD.r وEURUSDm...
    for prio in PRIORITY_SYMBOLS:
        match = next((s for s in univ_syms
                      if s == prio or (s.startswith(prio) and len(s) <= len(prio) + 3)), None)
        if match and match not in chosen:
            chosen.append(match)
            
    for sym in macro_symbols:
        if sym not in chosen:
            chosen.append(sym)

    mt5_chosen = [s for s in chosen if s not in macro_symbols]
    prices = md.build_price_frame(mt5_chosen, tf_const, req.bars, cache=cache) if mt5_chosen else pd.DataFrame()
    
    yahoo_interval = _tf_to_yahoo_interval(req.timeframe)
    for ym in yahoo_macro:
        sym = ym["symbol"]
        ticker = ym["yahoo_ticker"]
        try:
            if req.timeframe == "MN1": period_str = f"{req.bars}mo"
            elif req.timeframe == "W1": period_str = f"{req.bars}wk"
            elif req.timeframe == "D1": period_str = f"{req.bars}d"
            else: period_str = "60d"
            yf_df = yf.download(ticker, period=period_str, interval=yahoo_interval, progress=False)
            if yf_df is not None and not yf_df.empty:
                if isinstance(yf_df.columns, pd.MultiIndex):
                    yf_df.columns = yf_df.columns.get_level_values(0)
                
                close_series = yf_df['Close'] if 'Close' in yf_df.columns else yf_df.iloc[:, 0]
                close_df = close_series.reset_index()
                date_col = 'Date' if 'Date' in close_df.columns else close_df.columns[0]
                close_df = close_df.rename(columns={date_col: 'time', close_series.name: sym})
                close_df['time'] = pd.to_datetime(close_df['time'])
                close_df = close_df.set_index('time')
                
                if close_df.index.tz is not None:
                    close_df.index = close_df.index.tz_localize(None)

                if prices.empty:
                    prices = close_df
                else:
                    prices = prices.join(close_df, how='outer')
        except Exception:
            pass
            
    if prices.empty or prices.shape[1] < 3:
        return {"assets": universe[:req.top_n], "triplets": [],
                "frame_rows": int(getattr(prices, "shape", (0, 0))[0]),
                "frame_cols": int(getattr(prices, "shape", (0, 0))[1]),
                "frame_debug": (md.LAST_FRAME_DEBUG if req.debug else None)}
        
    prices = prices.ffill().dropna()
    triplets = generate_triplets(prices, primary=req.primary, threshold=req.threshold, max_pair_corr=req.max_pair_corr)

    def get_priority_score(triplet):
        count = 0
        for s in [triplet["symbol_a"], triplet["symbol_b"], triplet["symbol_c"]]:
            if s in PRIORITY_SYMBOLS:
                count += 1
        return count

    triplets.sort(key=lambda t: (get_priority_score(t), t.get("score", 0)), reverse=True)
    db.save_triplets(triplets, req.timeframe)
    return {"assets": universe[:req.top_n], "triplets": triplets,
            "frame_rows": int(prices.shape[0]), "frame_cols": int(prices.shape[1]),
            "frame_debug": (md.LAST_FRAME_DEBUG if req.debug else None)}

@app.get("/api/triplets")
def list_triplets(timeframe: str | None = None, user: dict = Depends(get_current_user)): return db.list_triplets(timeframe=timeframe)

@app.get("/api/atoms/{symbol}")
def atoms(symbol: str, user: dict = Depends(get_current_user)): return atoms_with_codes(symbol)

@app.post("/api/fetch")
def fetch_data(req: FetchReq, user: dict = Depends(get_current_user)):
    tf_map = md.timeframe_map()
    # (v6.2) سقوف أعمق: H1=6000 شمعة ≈ سنة كاملة في الفوركس (120 شمعة/أسبوع)،
    # H4=2600 ≈ سنتان. الفوقية (D1/W1/MN1) كانت كافية أصلاً.
    caps = {"MN1": 240, "W1": 500, "D1": 1500, "H4": 2600, "H1": 6000, "M15": 4000, "M5": 5000, "M1": 6000}
    saved = []
    for sym in req.symbols:
        is_macro = any(m in sym.upper() for m in ["VIX", "US10Y", "SP500"])
        for tf in req.timeframes:
            bars = int((req.bars_per_tf or {}).get(tf) or caps.get(tf, 1000))
            d = md.get_ohlc(sym, tf_map.get(tf), bars)
            if d is not None and not d.empty:
                n = db.save_price_data(sym, tf, d)
                saved.append({"symbol": sym, "tf": tf, "bars": n})
            elif is_macro:
                try:
                    yt = "^VIX" if "VIX" in sym.upper() else "^TNX" if "US10Y" in sym.upper() else "^GSPC"
                    yi = _tf_to_yahoo_interval(tf)
                    if yi in ("1m","2m","5m"): continue
                    ydf = yf.download(yt, period=_yahoo_period(tf), interval=yi)
                    if not ydf.empty:
                        ydf = ydf.reset_index()
                        ydf.columns = [str(c[0]) if isinstance(c, tuple) else str(c) for c in ydf.columns]
                        ydf = ydf.rename(columns={"Date": "time", "Datetime": "time", "Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "tick_volume"})
                        if tf == "H4":
                            ydf = _resample_yahoo_h4(ydf)
                        n = db.save_price_data(sym, tf, ydf[["time", "open", "high", "low", "close", "tick_volume"]])
                        saved.append({"symbol": sym, "tf": tf, "bars": n})
                except Exception: pass
    
    mac = {}
    try:
        vix = yf.Ticker("^VIX").history(period="1mo")
        if not vix.empty: mac["VIX"] = "صاعد" if vix['Close'].iloc[-1] > vix['Close'].iloc[0] else "هابط"
    except Exception: pass
    
    cot = []
    if req.fetch_cot and cot_fetch.available():
        codes = {a["code"]: a["atom"] for sym in req.symbols for a in atoms_with_codes(sym) if a["has_code"]}
        if codes:
            data = cot_fetch.fetch_codes(list(codes.keys()), weeks=req.weeks)
            for c, dfc in data.items():
                if dfc is not None and not dfc.empty:
                    db.save_cot_data(c, codes[c], dfc)
                    cot.append({"atom": codes[c], "code": c, "net_nc": float(dfc.iloc[-1]["net_nc"])})
    return {"prices": saved, "cot": cot, "macro": mac}

@app.post("/api/signals")
def compute_signals(req: AnalyzeReq, user: dict = Depends(get_current_user)):
    tfs = req.timeframes or (dec.GROUP1 + dec.GROUP2)
    out = {}
    for sym in req.symbols:
        out[sym] = {}
        for tf in tfs:
            df = _load_df(sym, tf)
            if df is None or len(df) < 30: 
                out[sym][tf] = None
                continue
            out[sym][tf] = {"indicators": sg.evaluate(df), "harmonic": hm.detect(df), "ict_smc": ic.detect(df)}
    return out

@app.post("/api/decision")
def compute_decision(req: AnalyzeReq, user: dict = Depends(get_current_user)):
    out = {}
    for sym in req.symbols:
        schools = {"indicators": {}, "harmonic": {}, "ict_smc": {}}
        ptf = {}
        for tf in dec.GROUP1 + dec.GROUP2:
            df = _load_df(sym, tf)
            if df is None or len(df) < 30: continue
            c = sg.evaluate(df)["combined"]
            hr = hm.signal_for(df)
            ir = ic.signal_for(df)
            schools["indicators"][tf] = {"signal": c["signal"], "score": c["score"]}
            if hr["signal"] != 0: schools["harmonic"][tf] = {"signal": hr["signal"], "score": hr["score"]}
            if ir["signal"] != 0: schools["ict_smc"][tf] = {"signal": ir["signal"], "score": ir["score"]}
            ptf[tf] = {"indicators": schools["indicators"][tf], "harmonic": hr, "ict_smc": ir}
        d = dec.decide_all(schools)
        d["per_tf"] = ptf
        out[sym] = d
    return out

@app.post("/api/ict")
def compute_ict(req: AnalyzeReq, user: dict = Depends(get_current_user)):
    tfs = req.timeframes or (dec.GROUP1 + dec.GROUP2)
    out = {}
    for sym in req.symbols:
        out[sym] = {}
        for tf in tfs:
            df = _load_df(sym, tf)
            out[sym][tf] = icc.analyze(df) if df is not None else {"ok": False}
    return out

@app.get("/api/report/default_prompt")
def default_prompt():
    return {"prompt": rp.DEFAULT_PROMPT}

@app.post("/api/report")
def make_report(req: ReportReq, user: dict = Depends(get_current_user)):
    report = rp.build_report(req.symbols, db=db, cot=req.cot, macro_data=req.macro, atr_mult=req.atr_mult)
    return {
        "text": report["text"],
        "symbols": report["symbols"],
        "cot": report.get("cot", {}),
        "macro": report.get("macro", {})
    }

@app.post("/api/local-backtest")
def local_backtest(req: LocalBacktestReq, user: dict = Depends(get_current_user)):
    syms = req.symbols
    tf = req.timeframe
    first_sym = syms[0]
    df_any = _load_df(first_sym, tf)
    
    if df_any is None or df_any.empty:
        raise HTTPException(status_code=400, detail="لا توجد بيانات للإطار المحدد. يرجى الجلب أولاً.")

    df_any['time'] = pd.to_datetime(df_any['time'])
    filtered_times = [t for t in df_any['time'] if 9 <= t.hour <= 21]
    
    start_dt = pd.to_datetime(req.start)
    end_dt = pd.to_datetime(req.end)
    filtered_times = [t for t in filtered_times if start_dt <= t <= end_dt]

    if not filtered_times:
        raise HTTPException(status_code=400, detail="لا توجد شموع ضمن أوقات السيولة في الفترة المحددة.")

    if req.points > 0:
        step = max(1, len(filtered_times) // req.points)
        cut_times = filtered_times[::step][:req.points]
    else:
        cut_times = filtered_times

    results = []
    balance = req.initial_capital
    consecutive_losses = 0
    trade_lockout_until = None

    # ---------- (v6.1) بوابة المخاطر التاريخية ----------
    # مصفوفة |الارتباط| (سبيرمان على العوائد اللوغاريتمية) بين أصول الاختبار،
    # لتقدير التعرض المزدوج (مثل NZDUSD/NZDCAD اللذين يتشاركان NZD).
    risk_gate = None
    corr_abs = None
    if req.use_risk_gate:
        closes = {}
        for s in syms:
            dfs = _load_df(s, tf)
            if dfs is not None and not dfs.empty:
                dfs = dfs.copy(); dfs['time'] = pd.to_datetime(dfs['time'])
                dfs = dfs[(dfs['time'] >= start_dt) & (dfs['time'] <= end_dt)]
                closes[s] = dfs.set_index('time')['close'].astype(float)
        if len(closes) >= 2:
            cl = pd.DataFrame(closes).sort_index().ffill().dropna()
            import numpy as _np
            rets = _np.log(cl / cl.shift(1)).dropna()
            if len(rets) >= 30:
                corr_abs = rets.corr(method="spearman").abs()
        risk_gate = HistoricalRiskGate(
            req.initial_capital,
            RiskLimits(max_daily_loss_percent=req.max_daily_loss_percent,
                       max_open_risk_percent=req.max_open_risk_percent,
                       max_risk_per_trade_percent=max(req.risk_percent, 0.01),
                       max_concurrent_trades=req.max_concurrent_trades,
                       correlation_threshold=req.correlation_threshold))

    def _max_corr_with_open(sym):
        if corr_abs is None or risk_gate is None: return 0.0
        best = 0.0
        for o in risk_gate.open_symbols():
            if sym in corr_abs.index and o in corr_abs.columns:
                best = max(best, float(corr_abs.at[sym, o]))
        return best

    for cut in cut_times:
        cut_str = str(cut)
        
        df_dict = {sym: _load_df_until(sym, tf, cut_str) for sym in syms}
        rec = _local_decision_at(df_dict, syms)
        
        sim_data = {
            "cutoff": cut_str,
            "symbol": rec.get("chosen_asset", syms[0]),
            "direction": rec.get("direction", "—"),
            "entry": round(rec.get("entry_zone", 0), 5) if rec.get("entry_zone") else "—",
            "stop": round(rec.get("stop_loss", 0), 5) if rec.get("stop_loss") else "—",
            "tp1": round(rec.get("targets", {}).get("TP1", 0), 5) if rec.get("targets") else "—",
            "tp2": round(rec.get("targets", {}).get("TP2", 0), 5) if rec.get("targets") else "—",
            "tp3": round(rec.get("targets", {}).get("TP3", 0), 5) if rec.get("targets") else "—",
            "pnl_value": None,
            "running_balance": None,
            "hit": []
        }

        if trade_lockout_until and cut < trade_lockout_until:
            sim_data.update({"outcome": "no_trade", "justification": "حظر التداول مؤقتاً (Drawdown Lockout)"})
            results.append(sim_data)
            continue

        if rec["status"] != "valid":
            sim_data.update({"outcome": "no_trade", "justification": rec.get("justification")})
            results.append(sim_data)
            continue
            
        chosen_sym = rec["chosen_asset"]
        future = None
        
        future_raw = _load_df(chosen_sym, tf)
        if future_raw is not None:
            future_raw['time'] = pd.to_datetime(future_raw['time'])
            future_raw = future_raw.set_index('time')
            future = future_raw[future_raw.index > cut]
            
        if future is None or future.empty: continue
        
        if req.risk_mode == "fixed":
            # خسارة الوقف الكاملة ثابتة دولارياً مهما نما الرصيد (مثال: $5 دائماً)
            risk_amount = req.initial_capital * (req.risk_percent / 100)
        else:
            # تراكمي (الافتراضي): 1% من الرصيد الجاري — تكبر وتصغر مع الأداء
            risk_amount = balance * (req.risk_percent / 100)

        # ---------- (v6.2) فلتر الاتجاه ----------
        blocked = _direction_blocked(rec["direction"], req.direction_filter)
        if blocked:
            sim_data.update({"outcome": "no_trade", "justification": blocked})
            results.append(sim_data)
            continue

        # ---------- (v6.3) فحص سلامة بنية الوقف ----------
        # شراء: الوقف يجب أن يكون تحت الدخول؛ بيع: فوقه. أي بنية معكوسة
        # (مثل وقف FVG وقع في الجهة الخاطئة) تُرفض بدل محاكاتها بنتائج وهمية.
        _e = bt._to_float(rec.get("entry_zone"))
        _s = bt._to_float(rec.get("stop_loss"))
        _isbuy = str(rec.get("direction", "")).strip() in ("صعود", "buy", "Buy", "BUY", "شراء", "long", "Long")
        if _e is not None and _s is not None and ((_isbuy and _s >= _e) or ((not _isbuy) and _s <= _e)):
            sim_data.update({"outcome": "no_trade",
                             "justification": "🚫 وقف الخسارة في الجهة الخاطئة من سعر الدخول (بنية غير سليمة) — رُفضت احترازياً."})
            results.append(sim_data)
            continue

        # ---------- (v6.1) فحص بوابة المخاطر قبل فتح الصفقة ----------
        if risk_gate is not None:
            risk_gate.process_exits(cut)   # حرّر الصفقات التي انتهى وقتها
            chk = risk_gate.can_open(chosen_sym, risk_amount,
                                     _max_corr_with_open(chosen_sym), cut)
            if not chk["allowed"]:
                sim_data.update({"outcome": "no_trade",
                                 "justification": chk["reason"]})
                results.append(sim_data)
                continue
            if chk["adjusted_risk"] < risk_amount:
                sim_data["risk_note"] = chk["reason"]
            risk_amount = chk["adjusted_risk"]
        
        sim = bt.simulate_trade(
            future=future, direction=rec["direction"], entry=rec["entry_zone"], 
            stop_loss=rec["stop_loss"], targets=rec["targets"], atr14=rec["atr14"],
            point_value=req.point_value, risk_amount=risk_amount,
            scale_out=(0.50, 0.30, 0.20),
            breakeven_after_tp1=True,
            trail_after_tp=True
        )
        
        sim_data.update(sim)
        
        if sim_data["outcome"] == "loss" and sim_data.get("exit_reason") == "Stop Loss":
            pnl = -risk_amount
        elif sim_data["outcome"] == "loss" and sim_data.get("exit_reason") == "Time Stop":
            pnl = -(risk_amount * 0.2)
        elif sim_data["outcome"] == "win":
            hit_levels = sim_data.get("hit", [])
            if "TP3" in hit_levels: rr_actual = 2.30  
            elif "TP2" in hit_levels: rr_actual = 1.50 
            elif "TP1" in hit_levels: rr_actual = 0.75 
            else: rr_actual = 2.30
            pnl = risk_amount * rr_actual
        elif sim_data["outcome"] == "breakeven" or "Breakeven" in sim_data.get("exit_reason", ""):
            if "TP1" in sim_data.get("hit", []):
                pnl = risk_amount * 0.75
                sim_data["outcome"] = "win" 
            else:
                pnl = 0.0
        else:
            pnl = 0.0

        # (v6.3) صفقة بربح صفري ليست "خسارة" — تُصنّف تعادلاً
        if pnl == 0.0 and sim_data.get("outcome") == "loss":
            sim_data["outcome"] = "breakeven"

        # (v6.3) قيم R:R لكل صفقة — تُعرض في جدول الواجهة
        sim_data["risk_amount"] = round(risk_amount, 2)
        sim_data["r_multiple"] = round(pnl / risk_amount, 2) if risk_amount else 0.0

        sim_data["pnl_value"] = pnl
        balance += pnl

        # ---------- (v6.1) حجز الصفقة في البوابة حتى وقت خروجها الفعلي ----------
        if risk_gate is not None and sim_data.get("activated"):
            try:
                b_exit = int(sim_data.get("bars_to_exit", 0))
                exit_time = future.index[min(b_exit, len(future) - 1)]
            except Exception:
                exit_time = cut
            risk_gate.register_open(chosen_sym, risk_amount, exit_time, pnl)
        
        if pnl < 0:
            consecutive_losses += 1
            if consecutive_losses >= 3:
                trade_lockout_until = cut + pd.Timedelta(hours=24)
                consecutive_losses = 0
        elif pnl > 0:
            consecutive_losses = 0
        
        sim_data["running_balance"] = balance
        results.append(sim_data)

    valid_res = [r for r in results if r["outcome"] in ("win", "loss", "breakeven")]
    wins = sum(1 for r in valid_res if r["outcome"] == "win")
    losses = sum(1 for r in valid_res if r["outcome"] == "loss")
    total = len(valid_res)

    stats = {
        "initial_capital": req.initial_capital,
        "final_balance": round(balance, 2),
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "net_profit": round(balance - req.initial_capital, 2),
        "roi_percent": round(((balance - req.initial_capital) / req.initial_capital) * 100, 2) if req.initial_capital else 0,
        "win_rate": round(wins / total * 100, 2) if total else 0
    }

    # ---------- (v6.1) المقاييس المؤسسية + ملخص بوابة المخاطر ----------
    pnls = [float(r["pnl_value"]) for r in valid_res if r.get("pnl_value") is not None]
    if pnls:
        avg_risk = req.initial_capital * (req.risk_percent / 100)
        stats["advanced"] = mtx.full_report(pnls, req.initial_capital,
                                            risk_per_trade=avg_risk, mc_runs=2000)
    if risk_gate is not None:
        stats["risk_gate"] = risk_gate.summary()

    # ---------- (v6.3) ملخص R:R ----------
    r_vals = [r.get("r_multiple") for r in valid_res if r.get("r_multiple") is not None]
    win_rs = [r for r in r_vals if r > 0]
    loss_rs = [abs(r) for r in r_vals if r < 0]
    if win_rs or loss_rs:
        avg_w = sum(win_rs) / len(win_rs) if win_rs else 0.0
        avg_l = sum(loss_rs) / len(loss_rs) if loss_rs else 0.0
        payoff = (avg_w / avg_l) if avg_l > 0 else None
        be_wr = (100.0 / (1.0 + payoff)) if payoff else None
        stats["rr_summary"] = {
            "avg_win_r": round(avg_w, 2),
            "avg_loss_r": round(avg_l, 2),
            "payoff_ratio": round(payoff, 2) if payoff else None,
            "breakeven_win_rate": round(be_wr, 1) if be_wr else None,
            "actual_win_rate": stats["win_rate"],
            "best_r": round(max(r_vals), 2), "worst_r": round(min(r_vals), 2),
        }

    return {"results": results, "stats": stats}

@app.get("/api/providers")
def get_providers(): return {"providers": []}

@app.get("/api/sessions")
def get_sessions(): return {"current": msx.current_sessions(), "table": msx.session_table()}

@app.post("/api/grok")
def handle_grok_api(req: GrokReq, user: dict = Depends(get_current_user)):
    from api.ai_engine import process_grok_request
    try:
        return process_grok_request(
            report_text=req.report_text, prompt=req.prompt,
            api_key=req.api_key, model=req.model, provider=req.provider,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# ---------- (v7.0) خدمة تطبيق React المبني — يجب أن تبقى آخر المسارات ----------
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(_DIST / "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        """أي مسار غير /api يعود لـ index.html (توجيه React Router)."""
        if full_path.startswith("api"):
            raise HTTPException(404, "غير موجود")
        candidate = _DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_DIST / "index.html"))
