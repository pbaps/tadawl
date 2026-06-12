import React, { useState, useEffect, useRef } from "react";
import { api } from "../api";

// ---------- الثوابت والمعجم الميكانيكي ----------
const SIG = { 1: "▲", "-1": "▼", 0: "●" };
const WORD = { 1: "شراء (Long)", "-1": "بيع (Short)", 0: "محايد" };
const CLS = { 1: "up", "-1": "down", 0: "neutral" };
const TINT = { 1: "tint-up", "-1": "tint-down", 0: "tint-neutral" };

const L = ({ children }) => <span className="ltr font-mono">{children}</span>;

// مصفوفة الأصول الكبرى المعتمدة ذات الأولوية في صندوق التحوط
const PRIORITY_SYMBOLS = [
  "XAUUSD", "XAGUSD", "XPTUSD", "XPDUSD", 
  "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", 
  "US30", "US500", "NAS100", "UK100", "GER40", "JPN225", 
  "US10Y", "BUND10Y",
  "AAPL", "MSFT", "TSLA"
];

export default function LiveScreen({ triplet, onBack, onReset }) {
  // تجميع الأصول الافتراضية من الثلاثية المختارة مسبقاً
  const defaultSymbols = triplet 
    ? [triplet.symbol_a, triplet.symbol_b, triplet.symbol_c] 
    : ["XAUUSD", "GBPUSD", "NAS100"];

  // ---------- 1. حالات إدارة البيانات والتهيئة ----------
  const [config, setConfig] = useState({
    bot_token: localStorage.getItem("athena_tg_bot") || "",
    chat_id: localStorage.getItem("athena_tg_chat") || "",
    interval_minutes: parseInt(localStorage.getItem("athena_scan_interval")) || 15,
    direction_filter: localStorage.getItem("athena_tg_direction_filter") || "both",
    auto_execute: localStorage.getItem("athena_auto_execute") === "1",
    exec_risk_percent: parseFloat(localStorage.getItem("athena_exec_risk")) || 0.5
  });

  const [selectedSymbols, setSelectedSymbols] = useState(defaultSymbols);
  const [status, setStatus] = useState({
    is_running: false,
    last_scan_time: "—",
    interval: 15,
    active_signals: [],
    logs: []
  });

  const [busy, setBusy] = useState(false);
  const [customSymbol, setCustomSymbol] = useState("");
  const terminalEndRef = useRef(null);

  // (v6.0) كل مسارات /api/live/* أصبحت محمية بـ JWT — هذه الدالة ترفق الرمز تلقائياً
  const authFetch = (url, options = {}) => {
    const token = localStorage.getItem("token");
    return fetch(url, {
      ...options,
      headers: {
        ...(options.headers || {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
  };

  const panicCloseAll = async () => {
    if (!window.confirm("🚨 سيتم إغلاق كل صفقات أثينا وإلغاء أوامرها المعلّقة فوراً وتفعيل Kill Switch. متابعة؟")) return;
    try {
      const res = await authFetch("/api/live/close_all", { method: "POST" });
      const d = await res.json();
      alert(d.message || "تم.");
    } catch (e) { alert("تعذر تنفيذ أمر الطوارئ: " + e.message); }
  };

  // ---------- 2. تأثيرات المراقبة والتحديث الدوري ----------
  const fetchLiveStatus = async () => {
    try {
      // استدعاء دالة الحالة من السيرفر الخلفي
      const res = await authFetch("/api/live/status");
      if (res.ok) {
        const data = await res.json();
        setStatus(data);
      }
    } catch (e) {
      // في حالة عدم استجابة السيرفر، يتم الحفاظ على البنية مع عرض سجل خطأ محلي
      console.error("تعذر الاتصال بخادم البث الحي:", e.message);
    }
  };

  useEffect(() => {
    fetchLiveStatus();
    // مسح دوري كل 3 ثوانٍ لتحديث لوحة التحكم (Live Polling)
    const timer = setInterval(fetchLiveStatus, 3000);
    return () => clearInterval(timer);
  }, []);

  // التمرير التلقائي لأسفل شاشة الـ Terminal عند ورود سجلات جديدة
  useEffect(() => {
    if (terminalEndRef.current) {
      terminalEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [status.logs]);

  // ---------- 3. دوال التحكم البرمجية الإجرائية ----------
  const handleConfigChange = (key) => (e) => {
    const val = e.target.value;
    setConfig(prev => ({ ...prev, [key]: val }));
    localStorage.setItem(`athena_tg_${key}`, val);
    if (key === "interval_minutes") localStorage.setItem("athena_scan_interval", val);
  };

  const handleSymbolToggle = (sym) => {
    if (selectedSymbols.includes(sym)) {
      if (selectedSymbols.length > 1) {
        setSelectedSymbols(selectedSymbols.filter(s => s !== sym));
      } else {
        alert("يجب إبقاء أصل واحد على الأقل قيد الرصد الميكانيكي.");
      }
    } else {
      setSelectedSymbols([...selectedSymbols, sym]);
    }
  };

  const handleAddCustomSymbol = (e) => {
    e.preventDefault();
    const sym = customSymbol.trim().toUpperCase();
    if (!sym) return;
    if (selectedSymbols.includes(sym)) {
      alert("هذا الأصل موجود بالفعل في قائمة الرصد.");
      return;
    }
    setSelectedSymbols([...selectedSymbols, sym]);
    setCustomSymbol("");
  };

  const toggleEngine = async () => {
    setBusy(true);
    try {
      if (status.is_running) {
        // إرسال أمر الإيقاف الصارم للمحرك الخلفي
        const res = await authFetch("/api/live/stop", { method: "POST" });
        if (res.ok) fetchLiveStatus();
      } else {
        // التحقق من اكتمال المعايير الفنية للربط
        if (!config.bot_token || !config.chat_id) {
          alert("خطأ: يرجى استكمال مدخلات ربط التيليجرام (Bot Token & Chat ID) قبل تفعيل البث الحي.");
          setBusy(false);
          return;
        }
        // تشغيل المحرك وإرسال قائمة الأصول المخصصة للرصد شمعة‑بشمعة
        const res = await authFetch("/api/live/start", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            bot_token: config.bot_token,
            chat_id: config.chat_id,
            interval_minutes: parseInt(config.interval_minutes) || 15,
            direction_filter: config.direction_filter || "both",
            auto_execute: !!config.auto_execute,
            exec_risk_percent: parseFloat(config.exec_risk_percent) || 0.5,
            symbols_to_scan: selectedSymbols
          })
        });
        if (!res.ok) {
          const errData = await res.json();
          alert(`فشل تشغيل المحرك: ${errData.detail || "خطأ مجهول"}`);
        } else {
          fetchLiveStatus();
        }
      }
    } catch (e) {
      alert("حدث خطأ حرِج أثناء تفعيل معمارية المحرك الحي: " + e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="live-screen-container mt">
      {/* ---------- الهيدر العلوي ولوحة الحالة الحية ---------- */}
      <div className="card mb" style={{ borderRight: `4px solid ${status.is_running ? "var(--up)" : "var(--down)"}` }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 15 }}>
          <div>
            <h3 style={{ margin: 0, display: "flex", alignItems: "center", gap: 10 }}>
              <span className={`pulse-indicator ${status.is_running ? "active" : ""}`}></span>
              📡 محرك البث الفوري وإصدار الأوامر (Athena Live Desk)
            </h3>
            <div className="small muted mt">الحالة الجارية للهندسة العكسية اللحظية للمحفظة عبر الاتصال المباشر.</div>
          </div>
          <div className="row" style={{ gap: 10 }}>
            <button className="btn btn-ghost" onClick={onBack} disabled={status.is_running}>◀ رجوع للتقرير</button>
            <button className="btn" style={{ background: "var(--card2)", border: "1px solid var(--border)" }} onClick={onReset} disabled={status.is_running}>🔄 البدء من جديد</button>
          </div>
        </div>

        {/* كروت الحالة الفنية السريعة */}
        <div className="grid4 mt" style={{ gap: 15 }}>
          <div className="status-mini-card">
            <span className="small muted">حالة محرك الكم الكلي:</span>
            <div className={`bold ${status.is_running ? "up" : "down"}`} style={{ fontSize: 16, marginTop: 4 }}>
              {status.is_running ? "⚡ نَشِط ويراقب" : "🛑 متوقف احترازياً"}
            </div>
          </div>
          <div className="status-mini-card">
            <span className="small muted">توقيت المسح الأخير:</span>
            <div className="bold" style={{ fontSize: 14, marginTop: 4, fontFamily: "monospace" }}>
              {status.last_scan_time}
            </div>
          </div>
          <div className="status-mini-card">
            <span className="small muted">دورة التدقيق الميكانيكي:</span>
            <div className="bold" style={{ fontSize: 16, marginTop: 4 }}>
              كل <span className="up">{status.interval}</span> دقائق (H1)
            </div>
          </div>
          <div className="status-mini-card">
            <span className="small muted">الأصول المراقبة حالياً:</span>
            <div className="bold" style={{ fontSize: 16, marginTop: 4, color: "var(--accent)" }}>
              {selectedSymbols.length} أصول نشطة
            </div>
          </div>
        </div>
      </div>

      {/* ---------- لوحة التوزيع الشبكي الرئيسية ---------- */}
      <div className="grid2" style={{ gridTemplateColumns: "1fr 1.5fr", alignItems: "start", gap: 20 }}>
        
        {/* العمود الأيمن: الإعدادات واختيار الأصول */}
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          
          {/* كرت تفعيل وتعريف الربط الفني لـ Telegram */}
          <div className="card" style={{ background: "var(--card2)" }}>
            <h4 className="mb" style={{ marginTop: 0 }}>⚙️ معايير ربط الاتصال وبث الإشارات</h4>
            
            <div className="mb">
              <label className="label">Telegram Bot Token (المفتاح البرمجي الفني)</label>
              <input 
                className="input font-mono" 
                type="password"
                value={config.bot_token} 
                onChange={handleConfigChange("bot_token")}
                placeholder="أدخل توكن البوت القادم من BotFather..."
                disabled={status.is_running}
                style={{ fontSize: 13 }}
              />
            </div>

            <div className="mb">
              <label className="label">Telegram Chat ID (معرف قناة الاستقبال الآمنة)</label>
              <input 
                className="input font-mono" 
                value={config.chat_id} 
                onChange={handleConfigChange("chat_id")}
                placeholder="مثال: -1002183948204 أو معرفك الشخصي..."
                disabled={status.is_running}
                style={{ fontSize: 13 }}
              />
            </div>

            <div className="mb">
              <label className="label">تعديل فاصل المسح التلقائي (بالدقائق)</label>
              <input 
                className="input" 
                type="number" 
                min="1" 
                max="60"
                value={config.interval_minutes} 
                onChange={handleConfigChange("interval_minutes")}
                disabled={status.is_running}
              />
            </div>

            <div className="mb">
              <label className="label">اتجاه التداول المسموح (v6.2)</label>
              <select
                className="select"
                value={config.direction_filter}
                onChange={handleConfigChange("direction_filter")}
                disabled={status.is_running}
              >
                <option value="both">كلاهما ▲▼ (الافتراضي)</option>
                <option value="long_only">صعود فقط ▲ — إيقاف كل صفقات الهبوط</option>
                <option value="short_only">هبوط فقط ▼ — إيقاف كل صفقات الصعود</option>
              </select>
            </div>

            <div className="mb" style={{ border: "2px solid var(--border)", borderRadius: 10, padding: 12, background: "var(--card2)" }}>
              <label className="row" style={{ gap: 10, alignItems: "center", cursor: "pointer" }}>
                <input type="checkbox" checked={!!config.auto_execute}
                  disabled={status.is_running}
                  onChange={e => {
                    const v = e.target.checked;
                    if (v && !window.confirm("⚠️ التنفيذ التلقائي سيرسل أوامر فعلية لمنصة MT5 (حسابات Demo فقط — يرفض الحقيقي برمجياً).\nكل أمر يمر عبر مدير المخاطر وKill Switch. تفعيل؟")) return;
                    setConfig(c => ({ ...c, auto_execute: v }));
                    localStorage.setItem("athena_auto_execute", v ? "1" : "0");
                  }} />
                <span className="bold">🤖 التنفيذ التلقائي للصفقات المكتشفة <span className="muted small">(Demo فقط)</span></span>
              </label>
              {status.account_is_demo === false && (
                <div className="down small mt bold">⛔ الحساب المتصل حقيقي — التنفيذ التلقائي محظور برمجياً.</div>
              )}
              {config.auto_execute && (
                <div className="mt">
                  <label className="label">مخاطرة كل صفقة (% من رصيد الحساب)</label>
                  <input className="input" type="number" min="0.1" max="2" step="0.1"
                    value={config.exec_risk_percent}
                    disabled={status.is_running}
                    onChange={e => {
                      setConfig(c => ({ ...c, exec_risk_percent: e.target.value }));
                      localStorage.setItem("athena_exec_risk", e.target.value);
                    }} />
                  <div className="small muted mt">يُقسَّم الحجم 50/30/20 على TP1/TP2/TP3 بوقف موحّد — مطابقاً للباكتيست.</div>
                </div>
              )}
            </div>


            <button
              className="btn"
              style={{ 
                width: "100%", 
                background: status.is_running ? "var(--down)" : "var(--up)", 
                color: "#fff",
                fontWeight: "bold",
                fontSize: 15,
                boxShadow: "0 4px 12px rgba(0,0,0,0.2)"
              }}
              disabled={busy}
              onClick={toggleEngine}
            >
              {busy ? "⏳ معالجة الأمر..." : status.is_running ? "⏹ إيقاف المحرك وفك الارتباط" : "▶ بدء الرصد التلقائي وبث الصفقات"}
            </button>
          </div>

          {/* كرت فرز واختيار الأصول المستهدفة بالرصد شمعة بشمعة */}
          <div className="card" style={{ background: "var(--card2)" }}>
            <h4 className="mb" style={{ marginTop: 0 }}>🎯 قائمة الأصول المفعلة للتداول اللحظي</h4>
            <div className="small muted mb">قم باختيار الأصول التي يقرأها حساب ميتاتريدر 5 الخاص بك لتركيز الفحص الفوري عليها واستبعاد غيرها:</div>
            
            {/* الأصول المختارة حالياً كمجموعة رصد */}
            <div className="mb" style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {selectedSymbols.map(s => (
                <span key={s} className="chip up" style={{ padding: "6px 12px", borderRadius: 6, display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                  <strong>{s}</strong>
                  {!status.is_running && (
                    <button style={{ background: "none", border: "none", color: "var(--down)", cursor: "pointer", padding: 0, fontWeight: "bold" }} onClick={() => handleSymbolToggle(s)}>×</button>
                  )}
                </span>
              ))}
            </div>

            {!status.is_running && (
              <>
                <div className="muted small mb">أضف أصل مخصص يدوياً (مثال: EURUSD):</div>
                <form onSubmit={handleAddCustomSymbol} className="row mb" style={{ gap: 8 }}>
                  <input 
                    className="input" 
                    value={customSymbol} 
                    onChange={(e) => setCustomSymbol(e.target.value)} 
                    placeholder="رمز الأصل في المنصة..." 
                    style={{ flex: 1 }}
                  />
                  <button className="btn" type="submit" style={{ padding: "0 15px" }}>+</button>
                </form>

                <div className="muted small mb">اختيار سريع من الأصول الكبرى المعتمدة (الأولوية):</div>
                <div style={{ maxHeight: 150, overflowY: "auto", border: "1px solid var(--border)", borderRadius: 6, padding: 8, display: "flex", flexWrap: "wrap", gap: 6, background: "var(--bg)" }}>
                  {PRIORITY_SYMBOLS.map(sym => {
                    const isChecked = selectedSymbols.includes(sym);
                    return (
                      <button
                        key={sym}
                        className={`btn ${isChecked ? 'btn-green' : 'btn-ghost'}`}
                        style={{ padding: "4px 8px", fontSize: 11, borderRadius: 4 }}
                        onClick={() => handleSymbolToggle(sym)}
                      >
                        {isChecked ? `✓ ${sym}` : sym}
                      </button>
                    );
                  })}
                </div>
              </>
            )}
            {status.is_running && <div className="muted small center card" style={{background: "var(--bg)", padding: 10}}>🚫 تجميد القائمة أثناء عمل المحرك لحماية سلامة السلاسل الزمنية في الذاكرة.</div>}
          </div>
        </div>

        {/* العمود الأيسر: الإشارات الحية المقتنصة + شاشة الـ Terminal */}
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          
          {/* لوحة عرض الإشارات النشطة المكتشفة حياً */}
          <div className="card">
            <h4 className="mb" style={{ marginTop: 0 }}>🎯 الفرص والصفقات المقتنصة الحالية (Live Signals Hub)</h4>
            
            {status.active_signals.length === 0 ? (
              <div className="muted small center card" style={{ padding: 45, background: "var(--card2)" }}>
                <div style={{ fontSize: 28, marginBottom: 10 }}>⏳</div>
                لا توجد إشارات نشطة في هذه الدورة السعرية.<br /> الخوارزمية تبحث الآن وتنتظر توافق الشروط الهندسية الصارمة لحماية حسابك من المصائد...
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 15 }}>
                {status.active_signals.map((sig, i) => (
                  <div key={i} className="card" style={{ background: "var(--card2)", borderRight: `4px solid ${sig.direction === "صعود" ? "var(--up)" : "var(--down)"}`, position: "relative" }}>
                    
                    {/* وسم قوة الزخم الفني التراكمي */}
                    <div style={{ position: "absolute", top: 12, left: 12, background: "var(--bg)", border: "1px solid var(--border)", padding: "2px 8px", borderRadius: 4, fontSize: 11 }}>
                      وزن القوة المرجحة: <span className="up bold">{sig.power}%</span>
                    </div>

                    <div className="row" style={{ gap: 15, alignItems: "center" }}>
                      <div style={{ fontSize: 20 }}>⭐</div>
                      <div>
                        <h4 style={{ margin: 0, fontSize: 16 }}>الأصل المكتشف: <span className="up">{sig.chosen_asset}</span></h4>
                        <div className="small muted mt">توقيت رصد الانفجار السعري: {sig.time} | الإطار الزمني: {sig.timeframe}</div>
                      </div>
                    </div>

                    {/* الاتجاه صعود/هبوط */}
                    <div className={`mt bold ${sig.direction === "صعود" ? "up" : "down"}`} style={{ fontSize: 15, display: "flex", alignItems: "center", gap: 6 }}>
                      {SIG[sig.direction === "صعود" ? 1 : -1]} قرار الأتمتة الميكانيكية: {sig.direction === "صعود" ? "امتصاص سيولة وشراء (Long)" : "مصيدة سيولة وبيع (Short)"}
                    </div>

                    {/* الإحداثيات الهندسية الكاملة */}
                    <div className="grid3 mt" style={{ gap: 10 }}>
                      <div className="card" style={{ background: "var(--bg)", padding: 8, borderLeft: "3px solid var(--accent)" }}>
                        <span className="small muted block">📍 سعر الدخول (Limit Entry)</span>
                        <div className="bold"><L>{sig.entry_zone}</L></div>
                      </div>
                      <div className="card" style={{ background: "var(--bg)", padding: 8, borderLeft: "3px solid var(--down)" }}>
                        <span className="small muted block">🛑 الوقف الهيكلي الميكانيكي</span>
                        <div className="bold"><L>{sig.stop_loss}</L></div>
                      </div>
                      <div className="card" style={{ background: "var(--bg)", padding: 8, borderLeft: "3px solid #2196f3" }}>
                        <span className="small muted block">🛡️ تفعيل التعادل (BE Trigger)</span>
                        <div className="bold"><L>{sig.targets?.TP1}</L></div>
                      </div>
                    </div>

                    {/* الأهداف التفصيلية ونسب الإغلاق الجزئي المؤسسي المحدث 50%-30%-20% */}
                    <div className="mt">
                      <span className="small muted bold">🎯 خارطة تصفية المراكز وجني الأرباح (Scale-out Matrix):</span>
                      <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 6 }}>
                        <div className="row p-mini" style={{ justifyContent: "space-between", background: "var(--bg)", padding: "6px 12px", borderRadius: 4 }}>
                          <span className="small font-bold up">الهدف الأول (TP1 - 1.5R): <L>{sig.targets?.TP1}</L></span>
                          <span className="small muted">تصفية عقود: <strong style={{color:"#fff"}}>50%</strong> (حماية الربح + سحب الوقف لنقطة الدخول آلياً)</span>
                        </div>
                        <div className="row p-mini" style={{ justifyContent: "space-between", background: "var(--bg)", padding: "6px 12px", borderRadius: 4 }}>
                          <span className="small font-bold up">الهدف الثاني (TP2 - 2.5R): <L>{sig.targets?.TP2}</L></span>
                          <span className="small muted">تصفية عقود: <strong style={{color:"#fff"}}>30%</strong> (تعظيم العائد + تتبع الوقف المتحرك 2x ATR)</span>
                        </div>
                        <div className="row p-mini" style={{ justifyContent: "space-between", background: "var(--bg)", padding: "6px 12px", borderRadius: 4 }}>
                          <span className="small font-bold up">الهدف الثالث (TP3 - 4.0R): <L>{sig.targets?.TP3}</L></span>
                          <span className="small muted">تصفية عقود: <strong style={{color:"#fff"}}>20% المتبقية</strong> (هدف الترند الأقصى - Home Run)</span>
                        </div>
                      </div>
                    </div>

                  </div>
                ))}
              </div>
            )}
          </div>

          {/* شاشة الـ Live Terminal الاحترافية لمراقبة الخوارزمية وسلوك السيرفر */}
          <div className="card" style={{ background: "#040812", borderColor: "#0d1b3e" }}>
            <h4 className="mb" style={{ marginTop: 0, color: "#a5b4fc", display: "flex", alignItems: "center", gap: 8 }}>
              <span className="terminal-dot"></span> 📟 شاشة تتبع الأحداث اللحظية والمزامنة (Live Server Log)
            </h4>
            
            <div className="console" style={{ height: 260, overflowY: "auto", background: "#02050c", padding: 12, fontFamily: "monospace", fontSize: 12, borderRadius: 6, border: "1px solid #0d1b3e" }}>
              {status.logs.length === 0 ? (
                <div className="muted">⏳ المحرك الكمي مستعد وفلاتر CFD محقونة بالكامل... بانتظار تشغيل التدقيق اللحظي الميكانيكي.</div>
              ) : (
                status.logs.map((log, idx) => {
                  let logColor = "#8f9cb3"; // افتراضي رمادي مالي
                  if (log.includes("✅") || log.includes("نجاح")) logColor = "#4caf50"; // أخضر تنفيذ
                  if (log.includes("⚠️") || log.includes("مرفوض") || log.includes("🛑")) logColor = "#f44336"; // أحمر حماية
                  if (log.includes("⏳")) logColor = "#ffeb3b"; // أصفر انتظار
                  
                  return (
                    <div key={idx} style={{ color: logColor, marginBottom: 6, borderBottom: "1px solid #050d1a", paddingBottom: 4, lineHeight: "1.4" }}>
                      {log}
                    </div>
                  );
                })
              )}
              <div ref={terminalEndRef} />
            </div>
            <div className="small muted mt" style={{ color: "#546585", fontSize: 11 }}>* يتم تحديث السجلات تلقائياً عند قيام محرك أثينا بإعادة قراءة الشموع أو إغلاق الصفقات بمرشح الوقت (Time Stop).</div>
          </div>

        </div>
      </div>
    
      {(status.athena_positions || []).length > 0 || status.auto_execute ? (
        <div className="card mt" style={{ padding: 15 }}>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <div className="bold">🤖 صفقات أثينا الحية ({(status.athena_positions || []).length})
              {status.risk_status?.kill_switch && <span className="down bold"> — 🛑 Kill Switch مفعّل</span>}
            </div>
            <button className="btn" style={{ background: "var(--down)", color: "#fff", fontWeight: "bold" }}
              onClick={panicCloseAll}>🚨 إغلاق الكل (طوارئ)</button>
          </div>
          {(status.athena_positions || []).length > 0 && (
            <div style={{ overflowX: "auto", marginTop: 10 }}>
              <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 700 }}>
                <thead><tr className="muted small">
                  <th>التذكرة</th><th>الأصل</th><th>النوع</th><th>الحجم</th>
                  <th>سعر الفتح</th><th>SL</th><th>TP</th><th>الربح العائم</th><th>الحالة</th>
                </tr></thead>
                <tbody>
                  {status.athena_positions.map(p => (
                    <tr key={p.ticket} style={{ borderTop: "1px solid var(--border)" }}>
                      <td className="ltr small muted center">{p.ticket}</td>
                      <td className="bold center">{p.symbol}</td>
                      <td className={`center bold ${p.type.includes("شراء") ? "up" : "down"}`}>{p.type}</td>
                      <td className="ltr center">{p.volume}</td>
                      <td className="ltr center">{p.open_price}</td>
                      <td className="ltr center down">{p.sl}</td>
                      <td className="ltr center up">{p.tp}</td>
                      <td className={`ltr center bold ${p.profit > 0 ? "up" : p.profit < 0 ? "down" : "muted"}`}>
                        {p.profit >= 0 ? "+" : ""}{p.profit}$
                      </td>
                      <td className="center small">{p.state}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {status.risk_status && (
            <div className="small muted mt">
              المخاطرة المفتوحة: ${status.risk_status.open_risk} | ربح/خسارة اليوم: ${status.risk_status.daily_pnl}
              {status.risk_status.kill_reason ? ` | ${status.risk_status.kill_reason}` : ""}
            </div>
          )}
        </div>
      ) : null}
</div>
  );
}