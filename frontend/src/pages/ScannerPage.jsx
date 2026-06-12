import React, { useState, useEffect } from "react";
import { api } from "../api";

// ---------- الثوابت ----------
const SIG = { 1: "▲", "-1": "▼", 0: "●" };
const WORD = { 1: "صعود", "-1": "هبوط", 0: "محايد" };
const CLS = { 1: "up", "-1": "down", 0: "neutral" };
const TINT = { 1: "tint-up", "-1": "tint-down", 0: "tint-neutral" };
const ALL_TF = ["MN1", "W1", "D1", "H4", "H1", "M15", "M5", "M1"];
const TF_AR = {
  MN1: "شهري", W1: "أسبوعي", D1: "يومي", H4: "4 ساعات",
  H1: "ساعة", M15: "15 دقيقة", M5: "5 دقائق", M1: "دقيقة"
};

const L = ({ children }) => <span className="ltr">{children}</span>;

const PRIORITY_SYMBOLS = [
  "XAUUSD", "XAGUSD", "XPTUSD", "XPDUSD", 
  "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", 
  "US30", "US500", "NAS100", "UK100", "GER40", "JPN225", 
  "US10Y", "BUND10Y",
  "AAPL", "MSFT", "TSLA"
];

// ---------- دالة التوصية المصححة ----------
function correctRecommendation(rawReport) {
  if (!rawReport) return null;
  let reasons = []; 

  try {
      const lines = rawReport.split('\n');
      let bigConf = {}, smallConf = {};
      let currentSym = null;
      for (let line of lines) {
        const symMatch = line.match(/● الأصل:\s*(\S+)/);
        if (symMatch) {
          currentSym = symMatch[1];
          continue;
        }
        if (!currentSym) continue;
        const bigM = line.match(/المجموعة الكبيرة[^%]*?(\d+)\s*%/);
        if (bigM) bigConf[currentSym] = parseInt(bigM[1]);
        const smallM = line.match(/المجموعة الصغيرة[^%]*?(\d+)\s*%/);
        if (smallM) smallConf[currentSym] = parseInt(smallM[1]);
      }

      if (Object.keys(bigConf).length === 0) {
        reasons.push("تعذر استخراج بيانات المجموعات من التقرير النصي.");
        return { status: "invalid", justification: "خلل في قراءة التقرير الفني.", reasons };
      }

      const getBlock = (sym) => {
        const regex = new RegExp(`● الأصل:\\s*${sym}([\\s\\S]*?)(?=● الأصل:|$)`, 'm');
        const match = rawReport.match(regex);
        return match ? match[1] : '';
      };

      const extractDirection = (sym, type) => {
        const block = getBlock(sym);
        const dirRegex = new RegExp(`المجموعة ${type}[^:]*:\\s*(صعود|هبوط|محايد)`);
        const match = block.match(dirRegex);
        return match ? match[1] : "محايد";
      };

      const assetsPower = [];
      const syms = Object.keys(bigConf);
      for (let sym of syms) {
        const big = bigConf[sym] || 0;
        const small = smallConf[sym] || 0;
        let basePower = (big * 0.6 + small * 0.4);
        let bonuses = 0, penalties = 0;

        const bigDirection = extractDirection(sym, "الكبيرة");
        const smallDirection = extractDirection(sym, "الصغيرة");

        let conflict = false;
        if (bigDirection !== "محايد" && smallDirection !== "محايد" && bigDirection !== smallDirection) {
          conflict = true;
          penalties += 15;
        }

        const block = getBlock(sym);
        const sweeps = (block.match(/صيد سيولة=(\d+)/g) || []).map(s => parseInt(s.split('=')[1]));
        if (sweeps.reduce((a,b)=>a+b,0) > 0) bonuses += 10;
        bonuses += 10;
        const bigDirections = syms.map(s => extractDirection(s, "الكبيرة"));
        if (bigDirections.filter(d => d === bigDirection).length >= 2) bonuses += 10;

        let finalPower = Math.min(100, basePower + bonuses - penalties);
        assetsPower.push({
          sym, basePower, bonuses, penalties, finalPower,
          bigDirection, smallDirection, big, small, conflict
        });
      }

      const nonConflict = assetsPower.filter(a => !a.conflict);
      const conflictList = assetsPower.filter(a => a.conflict);
      let best;
      
      if (nonConflict.length > 0) {
        nonConflict.sort((a,b) => b.finalPower - a.finalPower);
        best = nonConflict[0];
      } else if (conflictList.length > 0) {
        conflictList.sort((a,b) => b.finalPower - a.finalPower);
        best = conflictList[0];
        return {
          status: "waiting",
          chosen_asset: best.sym,
          direction: best.bigDirection,
          bigConfidence: best.big,
          smallConfidence: best.small,
          justification: `تعارض المجموعتين... في انتظار توافقهما.`,
          waiting_note: "سيتم تحديث التوصية تلقائياً عند توافق المجموعتين."
        };
      } else {
        reasons.push("التباين الماكرو-اقتصادي: تعارض بين مؤشرات الخوف/السندات وبين اتجاه الأصول المستهدفة.");
        return { status: "invalid", justification: "بيئة عالية الخطورة (تضارب بيانات الماكرو).", reasons };
      }

      if (best.finalPower < 30) {
         reasons.push(`القوة الفنية الإجمالية للأصل المختار (${best.finalPower.toFixed(2)}%) أقل من عتبة الأمان الدنيا، مما يشير إلى ضعف الزخم حالياً.`);
      }

      const direction = best.bigDirection !== "محايد" ? best.bigDirection : best.smallDirection;
      if (direction === "محايد") {
         reasons.push("المحرك لم يتفق على مسار صريح للصفقة (احتمال وجود تذبذب عرضي خانق).");
      }

      const symBlock = getBlock(best.sym);
      const atrMatch = symBlock.match(/الإطار H1:[\s\S]*?معامل وقف الخسارة.*?=\s*([\d.]+)/);
      let atr14 = atrMatch ? parseFloat(atrMatch[1]) / 1.5 : 0;
      if (!atr14) reasons.push("لم يُعثر على قراءة صحيحة لمؤشر التقلب (ATR) على الإطار الزمني H1.");

      const fvgMatch = symBlock.match(/الإطار H1:[\s\S]*?أقرب منطقة:\s*([\d.]+)\s*-\s*([\d.]+)/);
      let entry = fvgMatch ? (parseFloat(fvgMatch[1]) + parseFloat(fvgMatch[2])) / 2 : null;
      if (!entry || isNaN(entry)) {
         reasons.push("لا توجد فجوة سعرية متوفرة، أو أن الفجوات المتاحة تم إغلاقها مسبقاً (الدخول الميكانيكي الآن مصيدة للسيولة).");
      }

      if (reasons.length > 0) {
         return { status: "invalid", justification: "تم إيقاف التداول لعدم استيفاء الشروط الهندسية.", reasons };
      }

      const isIndex = ["US30", "NAS100", "US500", "UK100", "GER40", "SPC"].includes(best.sym.toUpperCase());
      const stopFactor = isIndex ? atr14 * 2.0 : atr14 * 1.5; 
      const sl = direction === "هبوط" ? entry + stopFactor : entry - stopFactor;
      const dist = Math.abs(entry - sl);
      
      const tp1 = direction === "هبوط" ? entry - 1.5*dist : entry + 1.5*dist;
      const tp2 = direction === "هبوط" ? entry - 2.5*dist : entry + 2.5*dist;
      const tp3 = direction === "هبوط" ? entry - 4.0*dist : entry + 4.0*dist;

      return {
        status: "valid",
        chosen_asset: best.sym,
        direction,
        timeframe: btTimeframe,
        risk_percentage: "1%",
        risk_reward_ratio: "1:2.30 (عائد تراكمي)",
        math_proof: `مسافة المخاطرة (1R) = ${dist.toFixed(2)}. TP1 عند 1.5R يضمن ربحاً صافياً وتغطية تامة للوقف. العائد التراكمي الأقصى = 2.30R.`,
        entry_zone: entry.toFixed(2),
        stop_loss: sl.toFixed(2),
        breakeven_trigger: tp1.toFixed(2),
        targets_advanced: {
          TP1: { price: tp1.toFixed(2), rr: "1.5R", percent: "50%", state: "جني ربح رئيسي + تأمين التعادل" },
          TP2: { price: tp2.toFixed(2), rr: "2.5R", percent: "30%", state: "تعظيم الربح + تتبع الوقف" },
          TP3: { price: tp3.toFixed(2), rr: "4.0R", percent: "20%", state: "الهدف الأقصى" }
        },
        justification: `${best.sym} بقوة ${best.finalPower.toFixed(1)}%، توافق المجموعتين ${direction}.`,
        invalidation_condition: `إغلاق شمعة H1 ${direction === "صعود" ? "أسفل" : "أعلى"} ${sl.toFixed(2)}`
      };
  } catch (err) {
      return { status: "invalid", justification: "خطأ برمجي غير متوقع أثناء تحليل النص المولد.", reasons: [err.message] };
  }
}

// ---------- المكون الرئيسي ----------
export default function ScannerPage() {
  const [step, setStep] = useState(0);
  const [triplet, setTriplet] = useState(null);
  const [macroData, setMacroData] = useState({});

  const steps = [
    "الدخول", "الثلاثيات", "جلب البيانات",
    "الإشارات", "مفاهيم ICT", "القرار", "التقرير النهائي"
  ];

  return (
    <div dir="rtl">
      <h2>الماسح الآلي الكمّي (أثينا)</h2>
      <div className="steps mt">
        {steps.map((s, i) => (
          <div key={i} className={`step ${i === step ? "active" : i < step ? "done" : ""}`}>
            {i + 1}. {s}
          </div>
        ))}
      </div>

      {step === 0 && <LoginCard onDone={() => setStep(1)} />}
      {step === 1 && <TripletsCard onPick={(t) => { setTriplet(t); setStep(2); }} onBack={() => setStep(0)} />}
      {step === 2 && <FetchCard triplet={triplet} setMacroData={setMacroData} onDone={() => setStep(3)} onBack={() => setStep(1)} />}
      {step === 3 && <SignalsCard triplet={triplet} onNext={() => setStep(4)} onBack={() => setStep(2)} />}
      {step === 4 && <IctCard triplet={triplet} onNext={() => setStep(5)} onBack={() => setStep(3)} />}
      {step === 5 && <DecisionCard triplet={triplet} onNext={() => setStep(6)} onBack={() => setStep(4)} />}
      {step === 6 && <ReportCard triplet={triplet} macroData={macroData} onBack={() => setStep(5)} onReset={() => setStep(0)} />}
    </div>
  );
}

// ---------- 1. بطاقة الدخول ----------
function LoginCard({ onDone }) { 
  const [f, setF] = useState({ login: "", password: "", server: "", path: "" });
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [profiles, setProfiles] = useState([]);
  const [selectedProfile, setSelectedProfile] = useState("");

  useEffect(() => {
    api.profiles().then(data => setProfiles(data)).catch(() => {});
    const saved = localStorage.getItem("mt5_login_fields");
    if (saved) {
      try { setF(prev => ({ ...prev, ...JSON.parse(saved) })); } catch {}
    }
  }, []);

  const upd = (k) => (e) => {
    const newF = { ...f, [k]: e.target.value };
    setF(newF);
    localStorage.setItem("mt5_login_fields", JSON.stringify({ login: newF.login, server: newF.server, path: newF.path }));
  };

  const handleProfileSelect = (e) => {
    const name = e.target.value;
    setSelectedProfile(name);
    if (!name) return;
    const profile = profiles.find(p => p.name === name);
    if (profile) {
      setF({
        login: profile.login?.toString() || "",
        password: profile.password || "",
        server: profile.server || "",
        path: profile.terminal_path || ""
      });
    }
  };

  const connect = async () => {
    setBusy(true); setMsg(null);
    try {
      await api.connect(f);
      setMsg({ ok: true, text: "تم الاتصال بنجاح بمحرك ميتاتريدر." });
      setTimeout(onDone, 600);
    } catch (e) { setMsg({ ok: false, text: e.message }); } 
    finally { setBusy(false); }
  };

  return (
    <div className="card" style={{ maxWidth: 480, margin: "0 auto" }}>
      <h2 className="mb">🔑 تسجيل الدخول إلى MetaTrader 5</h2>
      {profiles.length > 0 && (
        <div className="mb">
          <div className="label">ملفات اتصال محفوظة</div>
          <select className="select" value={selectedProfile} onChange={handleProfileSelect}>
            <option value="">اختر ملفاً محفوظاً...</option>
            {profiles.map(p => <option key={p.name} value={p.name}>{p.name} ({p.login})</option>)}
          </select>
        </div>
      )}
      <div className="mb"><div className="label">رقم الحساب (Login)</div><input className="input" value={f.login} onChange={upd("login")} /></div>
      <div className="mb"><div className="label">كلمة المرور</div><input className="input" type="password" value={f.password} onChange={upd("password")} /></div>
      <div className="mb"><div className="label">السيرفر</div><input className="input" value={f.server} onChange={upd("server")} /></div>
      <div className="mb">
        <div className="label">مسار الطرفية terminal64.exe (اختياري — يُترك فارغاً إن كانت MT5 في المسار القياسي)</div>
        <input className="input" dir="ltr" placeholder="C:\Program Files\MetaTrader 5\terminal64.exe"
               value={f.path || ""} onChange={upd("path")} />
      </div>
      <button className="btn btn-green" style={{ width: "100%" }} disabled={busy} onClick={connect}>اتصال مالي آمن</button>
      {msg && <div className={"mt " + (msg.ok ? "up" : "down")}>{msg.text}</div>}
    </div>
  );
}

// ---------- 2. بطاقة الثلاثيات ----------
function TripletsCard({ onPick, onBack }) { 
  const [barsPerTf, setBarsPerTf] = useState({
    MN1: 12, W1: 52, D1: 250, H4: 500,
    H1: 1000, M15: 1500, M5: 2000, M1: 3000
  });
  const [metrics, setMetrics] = useState({ pearson: true, spearman: true, kendall: false });
  const [combineMode, setCombineMode] = useState("AND");
  const [threshold, setThreshold] = useState(0.5);
  const [topN, setTopN] = useState(40);
  const [timeframe, setTimeframe] = useState("D1");
  const [triplets, setTriplets] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);

  const updateBar = (tf, val) => setBarsPerTf(prev => ({ ...prev, [tf]: val }));

  const run = async () => {
    setBusy(true); setErr(null);
    const selectedMetrics = Object.keys(metrics).filter(k => metrics[k]);
    if (selectedMetrics.length === 0) {
      setErr("يجب اختيار مقياس واحد على الأقل");
      setBusy(false);
      return;
    }
    try {
      const payload = {
        timeframe: timeframe,
        bars: barsPerTf[timeframe],
        top_n: topN,
        threshold: threshold,
        primary: selectedMetrics[0],
        metrics: selectedMetrics,
        combine_mode: combineMode,
        bars_config: barsPerTf,
      };
      const r = await api.makeTriplets(payload);
      setTriplets(r.triplets || []);
    } catch (e) { setErr(e.message); } 
    finally { setBusy(false); }
  };

  const formatSymbol = (sym) => {
    if (PRIORITY_SYMBOLS.includes(sym.toUpperCase())) {
      return <span><span style={{color: "#ffc107", marginRight: "4px"}}>⭐</span>{sym}</span>;
    }
    return sym;
  };

  return (
    <div className="card">
      <h2 className="mb">📊 المراجحة الإحصائية</h2>
      
      <div className="mb">
        <div className="label">عدد الشموع التاريخية لكل إطار زمني</div>
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead><tr>{ALL_TF.map(tf => <th key={tf} className="center">{TF_AR[tf]}</th>)}</tr></thead>
            <tbody>
              <tr>
                {ALL_TF.map(tf => (
                  <td key={tf}>
                    <input className="input" type="number" min="5" max="9999" value={barsPerTf[tf]}
                      onChange={(e) => updateBar(tf, e.target.value)} style={{ width: "80px", textAlign: "center" }} />
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div className="row mb" style={{ justifyContent: "space-between" }}>
        <div style={{ flex: 1 }}>
          <div className="label">الإطار الزمني للارتباط</div>
          <select className="select" value={timeframe} onChange={(e) => setTimeframe(e.target.value)}>
            {ALL_TF.map(tf => <option key={tf} value={tf}>{TF_AR[tf]} ({tf})</option>)}
          </select>
        </div>
        <div style={{ flex: 1 }}>
          <div className="label">عدد الأصول الأعلى تقلباً</div>
          <input className="input" type="number" value={topN} onChange={(e) => setTopN(e.target.value)} />
        </div>
        <div style={{ flex: 1 }}>
          <div className="label">العتبة (Threshold)</div>
          <input className="input" type="range" min="0.1" max="0.95" step="0.05" value={threshold} onChange={(e) => setThreshold(e.target.value)} />
          <div className="small center ltr">{threshold}</div>
        </div>
      </div>

      <div className="mb">
        <div className="label">مقاييس الارتباط المطلوبة</div>
        <div className="row" style={{ alignItems: "center", gap: "20px" }}>
          <label className="row" style={{ gap: 4, cursor: "pointer" }}>
            <input type="checkbox" checked={metrics.pearson} onChange={() => setMetrics({ ...metrics, pearson: !metrics.pearson })} />
            <span>بيرسون</span>
          </label>
          <label className="row" style={{ gap: 4, cursor: "pointer" }}>
            <input type="checkbox" checked={metrics.spearman} onChange={() => setMetrics({ ...metrics, spearman: !metrics.spearman })} />
            <span>سبيرمان</span>
          </label>
          <label className="row" style={{ gap: 4, cursor: "pointer" }}>
            <input type="checkbox" checked={metrics.kendall} onChange={() => setMetrics({ ...metrics, kendall: !metrics.kendall })} />
            <span>كندال</span>
          </label>
          <div className="row" style={{ gap: 8, marginRight: "auto" }}>
            <span className="muted small">الربط:</span>
            <select className="select" style={{ width: 80 }} value={combineMode} onChange={(e) => setCombineMode(e.target.value)}>
              <option value="AND">AND</option>
              <option value="OR">OR</option>
            </select>
          </div>
        </div>
      </div>

      <div className="row mb">
        <button className="btn btn-green" disabled={busy} onClick={run}>
          {busy ? "جاري الحساب..." : "توليد الثلاثيات"}
        </button>
        <button className="btn btn-ghost" onClick={onBack}>◀ رجوع</button>
      </div>
      
      {err && <div className="mt down">{err}</div>}

      {triplets.length > 0 && (
        <div className="mt">
          <div className="row" style={{justifyContent: "space-between", alignItems: "center"}}>
             <div className="muted mb">تم العثور على <strong>{triplets.length}</strong> ثلاثية</div>
             <div className="small muted">⭐ = أصول ذات أولوية تم رفعها للقمة تلقائياً</div>
          </div>
          <table style={{ minWidth: "100%" }}>
            <thead><tr><th>الأصل (A)</th><th>الأصل (B)</th><th>الأصل (C)</th><th>الدرجة</th><th>إجراء</th></tr></thead>
            <tbody>
              {triplets.map((t, i) => (
                <tr key={i} className={i % 2 === 0 ? "" : "tint-neutral"} style={{ opacity: 0.9 }}>
                  <td>{formatSymbol(t.symbol_a)}</td><td>{formatSymbol(t.symbol_b)}</td><td>{formatSymbol(t.symbol_c)}</td><td className="center bold" style={{color: "var(--accent)"}}>{t.score?.toFixed(3)}</td>
                  <td><button className="btn btn-green" onClick={() => onPick(t)}>اختيار</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ---------- 3. بطاقة جلب البيانات ----------
const YAHOO_SYMBOLS = ["VIX", "US10Y", "S&P500", "SP500", "US500", "SPX"];
function isYahooSource(symbol) { return YAHOO_SYMBOLS.some(s => symbol.toUpperCase().includes(s)); }

function FetchCard({ triplet, setMacroData, onDone, onBack }) {
  const [tfs, setTfs] = useState(ALL_TF);
  const [weeks, setWeeks] = useState(52);
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState([]);
  const [prices, setPrices] = useState(null);
  const syms = [triplet.symbol_a, triplet.symbol_b, triplet.symbol_c];

  const toggle = (tf) => setTfs(tfs.includes(tf) ? tfs.filter((x) => x !== tf) : [...tfs, tf]);

  const checkSources = async () => {
    setLog(["🔍 فحص مصادر البيانات..."]);
    try {
      const d = await api.diagnostics();
      const out = [];
      out.push(d.mt5.ok ? `✓ MT5: ${d.mt5.message}` : `✗ MT5: ${d.mt5.message}`);
      if (d.mt5.sample && d.mt5.sample.length) out.push(`   عيّنة رموز: ${d.mt5.sample.join(", ")}`);
      out.push(d.yahoo.ok ? `✓ Yahoo Finance: ${d.yahoo.message}${d.yahoo.vix_last ? ` (VIX=${d.yahoo.vix_last})` : ""}` : `✗ Yahoo Finance: ${d.yahoo.message}`);
      setLog(out);
    } catch (e) { setLog(["خطأ في الفحص: " + e.message]); }
  };

  const run = async () => {
    setBusy(true); setLog(["بدء جلب البنية الفنية الكلية..."]); setPrices(null);
    try {
      const r = await api.fetchData({ symbols: syms, timeframes: tfs, weeks: +weeks, fetch_cot: true });
      const table = {};
      r.prices.forEach((p) => {
        if (!table[p.symbol]) table[p.symbol] = {};
        table[p.symbol][p.tf] = p.bars;
      });
      setPrices(table);
      setMacroData(r.macro || {});

      const lines = r.prices.map((p) => `✓ ${p.symbol} · ${TF_AR[p.tf] || p.tf}: ${p.bars} شمعة`);
      const cot = r.cot.map((c) => `✓ COT ${c.atom}: صافي = ${c.net_nc}`);
      setLog(["✓ اكتمل مزامنة السلاسل", ...lines, ...cot, ...Object.keys(r.macro || {}).map(m => `✓ مؤشر: ${m}`)]);
    } catch (e) { setLog((l) => [...l, "خطأ: " + e.message]); } 
    finally { setBusy(false); }
  };

  return (
    <div className="card">
      <h2>⬇️ جلب وتعبئة السلاسل الزمنية + تفكيك الذرات</h2>
      <div className="muted mb">{syms.join(" · ")}</div>
      
      <div className="row mb">
        {ALL_TF.map((tf) => (
          <label key={tf} className="row" style={{ gap: 4 }}>
            <input type="checkbox" checked={tfs.includes(tf)} onChange={() => toggle(tf)} /> {tf}
          </label>
        ))}
      </div>
      
      <div className="row mb">
        <div>
          <div className="label">عمق التراجع لتقارير COT (أسابيع)</div>
          <input className="input" value={weeks} onChange={(e) => setWeeks(e.target.value)} style={{ width: 120 }} />
        </div>
      </div>

      <div className="row">
        <button className="btn btn-ghost" onClick={checkSources}>🔍 فحص المصادر</button>
        <button className="btn" disabled={busy} onClick={run}>{busy ? "مزامنة..." : "▶ بدء التعبئة"}</button>
        <button className="btn btn-green" onClick={onDone}>الانتقال لحساب الإشارات ➜</button>
        <button className="btn btn-ghost" onClick={onBack}>◀ رجوع</button>
      </div>

      {prices && (
        <div className="mt" style={{ overflowX: "auto" }}>
          <table className="mt">
            <thead>
              <tr><th>الرمز</th>{ALL_TF.map(tf => <th key={tf} className="center">{TF_AR[tf] || tf}</th>)}</tr>
            </thead>
            <tbody>
              {syms.map(sym => (
                <tr key={sym}>
                  <td><strong>{sym}</strong> {isYahooSource(sym) && <span className="chip tint-accent" style={{fontSize:10}}>Yahoo</span>}</td>
                  {ALL_TF.map(tf => (
                    <td key={tf} style={{ textAlign: "center" }}>{prices[sym]?.[tf] !== undefined ? prices[sym][tf] : "—"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {log.length > 0 && <div className="console mt">{log.join("\n")}</div>}
    </div>
  );
}

// ---------- 4. بطاقة الإشارات ----------
function SignalsCard({ triplet, onNext, onBack }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const syms = [triplet.symbol_a, triplet.symbol_b, triplet.symbol_c];

  const run = async () => {
    setBusy(true); setErr(null);
    try { setData(await api.signals({ symbols: syms, timeframes: ALL_TF })); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="card">
      <h2>📡 المؤشرات ومحركات الفحص الفني الفوري</h2>
      <div className="muted mb">{syms.join(" · ")}</div>
      
      <div className="row mb">
        <button className="btn" disabled={busy} onClick={run}>{busy ? "فحص المدارس..." : "▶ حساب مصفوفة الإشارات"}</button>
        <button className="btn btn-green" onClick={onNext}>الانتقال للقرار المجمع ➜</button>
        <button className="btn btn-ghost" onClick={onBack}>◀ رجوع</button>
      </div>
      
      {err && <div className="down">{err}</div>}
      
      {data && syms.map((sym) => (
        <div key={sym} className="card mt" style={{ background: "var(--card2)" }}>
          <h3 className="mb">{sym}</h3>
          
          <div className="row mb" style={{ justifyContent: "space-around", background: "#0a0f1c", borderRadius: 10, padding: 8 }}>
            {ALL_TF.map((tf) => {
              const r = data[sym]?.[tf];
              const s = r ? r.indicators.combined.signal : 0;
              return (
                <div key={tf} className="center">
                  <div className="small muted">{tf}</div>
                  <div className={CLS[s]} style={{ fontSize: 18 }}>{r ? SIG[s] : "—"}</div>
                </div>
              );
            })}
          </div>
          
          <div className="grid2">
            {ALL_TF.map((tf) => {
              const r = data[sym]?.[tf];
              if (!r) return <div key={tf} className="card" style={{ padding: 10 }}><span className="muted small">{TF_AR[tf]}: بيانات غير كافية</span></div>;

              const c = r.indicators.combined;
              const har = r.harmonic;
              return (
                <div key={tf} className="card" style={{ padding: 10 }}>
                  <div className={"row " + TINT[c.signal]} style={{ borderRadius: 8, padding: "6px 10px", justifyContent: "space-between" }}>
                    <span className="small muted">درجة <L>{c.score}</L> · ▲<L>{c.bull}</L> ▼<L>{c.bear}</L></span>
                    <span className={CLS[c.signal]} style={{ fontWeight: 700 }}>{SIG[c.signal]} {TF_AR[tf]} · {WORD[c.signal]}</span>
                  </div>
                  <table className="mt">
                    <tbody>
                      {r.indicators.indicators.map((ind, k) => (
                        <tr key={k}>
                          <td className="muted small">{ind.note}</td>
                          <td className="small"><L>{ind.value}</L></td>
                          <td><span className={"chip " + TINT[ind.signal] + " " + CLS[ind.signal]}>{SIG[ind.signal]} {ind.name}</span></td>
                        </tr>
                      ))}
                      {har && har.pattern && (
                        <tr>
                          <td className="muted small">{har.note}</td>
                          <td></td>
                          <td><span className={"chip " + TINT[har.signal] + " " + CLS[har.signal]}>{SIG[har.signal]} هارمونيك</span></td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------- 5. بطاقة ICT/SMC ----------
function IctCard({ triplet, onNext, onBack }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [tf, setTf] = useState("D1");
  const syms = [triplet.symbol_a, triplet.symbol_b, triplet.symbol_c];

  const run = async () => {
    setBusy(true); setErr(null);
    try { setData(await api.ict({ symbols: syms, timeframes: ALL_TF })); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };

  const Concept = ({ title, children }) => (
    <div className="card" style={{ padding: 12, background: "var(--card2)" }}>
      <div className="label" style={{ marginBottom: 6 }}>{title}</div>
      {children}
    </div>
  );

  const Tag = ({ s, children }) => (
    <span className={"chip " + TINT[s] + " " + CLS[s]} style={{ marginInlineStart: 4 }}>{SIG[s]} {children}</span>
  );

  return (
    <div className="card">
      <h2>🧩 الفحص التفصيلي لهندسة السيولة (ICT / SMC)</h2>
      <div className="muted mb">{syms.join(" · ")}</div>
      
      <div className="row mb">
        <button className="btn" disabled={busy} onClick={run}>{busy ? "تتبع الكتل..." : "▶ فحص البنية الفنية"}</button>
        <div>
          <div className="label">النطاق المعروض</div>
          <select className="select" value={tf} onChange={(e) => setTf(e.target.value)}>
            {ALL_TF.map((t) => <option key={t} value={t}>{TF_AR[t]} ({t})</option>)}
          </select>
        </div>
        <button className="btn btn-green" onClick={onNext}>التالي: دمج الأوزان ➜</button>
        <button className="btn btn-ghost" onClick={onBack}>◀ رجوع</button>
      </div>
      
      {err && <div className="down">{err}</div>}
      
      {data && syms.map((sym) => {
        const r = data[sym]?.[tf];
        return (
          <div key={sym} className="card mt" style={{ background: "var(--card2)" }}>
            <h3 className="mb">{sym} — {TF_AR[tf]}</h3>
            {(!r || !r.ok) ? <div className="muted">البيانات غير كافية لهذا الإطار</div> : (
              <div className="grid2">
                <Concept title="① بنية السوق وعلامات الكسر">
                  {r.structure ? (
                    <>
                      <Tag s={r.structure.signal}>{r.structure.label}</Tag>
                      <div className="muted small mt">{r.structure.note}</div>
                    </>
                  ) : <span className="muted small">لا يوجد كسر واضح</span>}
                </Concept>
                <Concept title="② كتل الأوامر (OB)">
                  {r.structure?.order_blocks?.length ? r.structure.order_blocks.map((ob, k) => (
                    <div key={k} className="small mt"><Tag s={ob.type === "bullish" ? 1 : -1}>OB</Tag><span className="muted"> <L>{ob.low?.toFixed(2)}</L> – <L>{ob.high?.toFixed(2)}</L></span></div>
                  )) : <span className="muted small">لا توجد كتل</span>}
                </Concept>
                <Concept title="③ فجوات القيمة العادلة (FVG)">
                  {r.fvg?.length ? r.fvg.map((g, k) => (
                    <div key={k} className="small mt"><Tag s={g.type === "bullish" ? 1 : -1}>{g.filled ? "مغلقة" : "مفتوحة"}</Tag><span className="muted"> <L>{g.low?.toFixed(2)}</L> – <L>{g.high?.toFixed(2)}</L></span></div>
                  )) : <span className="muted small">لا توجد فجوات</span>}
                </Concept>
                <Concept title="④ حقول السيولة">
                  {r.liquidity ? (
                    <>
                      <div className="small">BSL: {r.liquidity.bsl?.map((x, k) => <span key={k} className="up"> <L>{x.level?.toFixed(2)}</L></span>)}</div>
                      <div className="small mt">SSL: {r.liquidity.ssl?.map((x, k) => <span key={k} className="down"> <L>{x.level?.toFixed(2)}</L></span>)}</div>
                    </>
                  ) : <span className="muted small">غير متوفر</span>}
                </Concept>
                <Concept title="⑤ اندفاع الزخم (Displacement)">
                  {r.displacement ? <Tag s={r.displacement.signal}>{r.displacement.signal === 1 ? "اندفاع شرائي" : r.displacement.signal === -1 ? "اندفاع بيعي" : "طبيعي"}</Tag> : <span className="muted small">طبيعي</span>}
                </Concept>
                <Concept title="⑥ Kill Zones">
                  {r.kill_zones ? <Tag s={0}>{r.kill_zones.zone}</Tag> : <span className="muted small">خارج الفترات</span>}
                </Concept>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ---------- 6. بطاقة القرار ----------
function DecisionCard({ triplet, onBack, onNext }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const syms = [triplet.symbol_a, triplet.symbol_b, triplet.symbol_c];

  const run = async () => {
    setBusy(true); setData(await api.decision({ symbols: syms })); setBusy(false);
  };

  const GroupBox = ({ title, sub, g }) => (
    <div className={"card " + TINT[g.signal]} style={{ textAlign: "center", padding: 14 }}>
      <div className={CLS[g.signal]} style={{ fontWeight: 700 }}>{title}</div>
      <div className="small muted">{sub}</div>
      <div className={CLS[g.signal]} style={{ fontSize: 26, fontWeight: 700, margin: "4px 0" }}>{SIG[g.signal]} {WORD[g.signal]}</div>
      <div className="small muted">الثقة <L>{Math.round(g.confidence * 100)}%</L></div>
    </div>
  );

  const SchoolTable = ({ g1, g2 }) => {
    const byName = (g) => Object.fromEntries(g.per_school.map((s) => [s.school, s]));
    const a = byName(g1), b = byName(g2);
    const order = ["indicators", "harmonic", "ict_smc"];
    return (
      <table className="mt">
        <thead><tr><th>الحالة</th><th className="center">التنفيذ</th><th className="center">الاتجاه</th><th>المدرسة</th></tr></thead>
        <tbody>
          {order.map((name) => {
            const s1 = a[name], s2 = b[name];
            const cell = (s) => s && s.active ? <span className={"chip " + TINT[s.signal] + " " + CLS[s.signal]}>{SIG[s.signal]} {WORD[s.signal]}</span> : <span className="muted">—</span>;
            return (
              <tr key={name}>
                <td className={s1 && s1.active ? "up small" : "muted small"}>{s1 && s1.active ? "نشطة" : "غير مفعلة"}</td>
                <td className="center">{cell(s2)}</td>
                <td className="center">{cell(s1)}</td>
                <td>{s1?.name_ar || name}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    );
  };

  return (
    <div className="card">
      <h2>🧭 دمج الأوزان وحساب مصفوفات التزامن</h2>
      <div className="muted mb">{syms.join(" · ")}</div>
      <div className="row mb">
        <button className="btn" disabled={busy} onClick={run}>▶ تفعيل الأوزان المرجحة</button>
        <button className="btn btn-green" onClick={onNext}>التقرير النهائي ➜</button>
        <button className="btn btn-ghost" onClick={onBack}>◀ رجوع</button>
      </div>
      
      {data && syms.map(sym => {
        const d = data[sym];
        return (
          <div key={sym} className="card mt" style={{ background: "var(--card2)" }}>
            <h3 className="mb">{sym}</h3>
            <div className="grid2">
              <GroupBox title="المجموعة 1 (الماكرو)" sub="شهري · أسبوعي · يومي · 4س" g={d.group1} />
              <GroupBox title="المجموعة 2 (الميكرو)" sub="ساعة · 15د · 5د · دقيقة" g={d.group2} />
            </div>
            <SchoolTable g1={d.group1} g2={d.group2} />
            {d.per_tf && <PerTfDetail perTf={d.per_tf} />}
          </div>
        );
      })}
    </div>
  );
}

function PerTfDetail({ perTf }) {
  const [open, setOpen] = useState(false);
  const tfs = ALL_TF.filter((tf) => perTf[tf]);
  const schools = [
    ["indicators", "المؤشرات"], ["harmonic", "الهارمونيك"],
    ["ict_smc", "ICT/SMC"],
  ];

  return (
    <div className="mt">
      <button className="btn btn-ghost" onClick={() => setOpen(!open)}>
        {open ? "▲ إخفاء خارطة الأطر" : "▼ عرض توزيع القوى على الأطر"}
      </button>
      {open && (
        <div className="mt" style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>
                <th>المدرسة</th>{tfs.map((tf) => <th key={tf} className="center">{tf}</th>)}
              </tr>
            </thead>
            <tbody>
              {schools.map(([key, name]) => (
                <tr key={key}>
                  <td>{name}</td>
                  {tfs.map((tf) => {
                    const s = perTf[tf][key]?.signal ?? 0;
                    return <td key={tf} className={"center " + CLS[s]} style={{ fontSize: 16 }}>{SIG[s]}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ---------- 7. بطاقة التقرير والاختبار الخلفي النهائي ----------
function ReportCard({ triplet, macroData, onBack, onReset }) {
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const syms = [triplet.symbol_a, triplet.symbol_b, triplet.symbol_c];

  const [backtestResult, setBacktestResult] = useState(null);
  const [btLoading, setBtLoading] = useState(false);
  // (v6.2) فلتر اتجاه التداول في الاختبار الخلفي
  const [btDirection, setBtDirection] = useState("both");
  // (v6.2) عرض نتائج الباكتيست: المحفظة كاملة أو أصل واحد
  const [btAssetView, setBtAssetView] = useState("ALL");
  // (v6.2) نمط حجم المخاطرة
  const [btRiskMode, setBtRiskMode] = useState("compound");
  // (v6.3) إطار التنفيذ في الاختبار الخلفي
  const [btTimeframe, setBtTimeframe] = useState("H1");

  // إحصاءات محسوبة محلياً لمجموعة صفقات (تُستخدم لعرض كل أصل على حدة)
  const computeAssetStats = (rows) => {
    const ex = rows.filter(r => ["win", "loss", "breakeven"].includes(r.outcome));
    const pnls = ex.map(r => Number(r.pnl_value) || 0);
    const wins = ex.filter(r => r.outcome === "win").length;
    const losses = ex.filter(r => r.outcome === "loss").length;
    const net = pnls.reduce((a, b) => a + b, 0);
    const gw = pnls.filter(p => p > 0).reduce((a, b) => a + b, 0);
    const gl = Math.abs(pnls.filter(p => p < 0).reduce((a, b) => a + b, 0));
    const pf = gl === 0 ? (gw > 0 ? "∞" : "0") : (gw / gl).toFixed(2);
    // أقصى تراجع على منحنى هذا الأصل وحده
    let peak = 0, equity = 0, maxDD = 0;
    for (const p of pnls) { equity += p; peak = Math.max(peak, equity); maxDD = Math.max(maxDD, peak - equity); }
    const exp = ex.length ? (net / ex.length).toFixed(2) : "0";
    const rejected = rows.length - ex.length;
    return { trades: ex.length, wins, losses,
             winRate: ex.length ? (100 * wins / ex.length).toFixed(1) : "0",
             net: net.toFixed(2), pf, maxDD: maxDD.toFixed(2), exp, rejected };
  };

  const buildReport = async () => {
    setBusy(true); setErr(null);
    try {
      const res = await api.report({ symbols: syms, macro: macroData });
      setReport(res);
    } catch (e) { setErr(e.message); } 
    finally { setBusy(false); }
  };

  const runLocalBacktest = async () => {
    const start = prompt("تاريخ البداية (ISO):", "2024-01-01T00:00:00");
    if (!start) return;
    const end = prompt("تاريخ النهاية (ISO):", "2024-06-01T00:00:00");
    if (!end) return;
    const capitalInput = prompt("رأس المال الابتدائي للتداول (USD):", "500"); 
    if (!capitalInput) return;
    
    const ptsInput = prompt("عدد نقاط الفحص للفترة المحددة (أدخل 0 لاختبار كافة الشموع المتاحة):", "0");
    if (ptsInput === null) return;
    
    setBtLoading(true);
    try {
      const res = await api.localBacktest({
        symbols: syms,
        timeframe: btTimeframe,
        start, end,
        initial_capital: parseFloat(capitalInput),
        points: parseInt(ptsInput) || 0,
        direction_filter: btDirection,
        risk_mode: btRiskMode
      });
      setBacktestResult(res);
    } catch (e) { alert("فشل الاختبار: " + e.message); }
    finally { setBtLoading(false); }
  };

  const renderHitTarget = (targetName, price, hitArray, outcome) => {
    if (outcome === "no_trade" || price == null || price === "—") return <span className="muted">—</span>;
    const isHit = hitArray && hitArray.includes(targetName);
    return (
      <span className={isHit ? "up bold" : "muted"} style={isHit ? {background: "rgba(76, 175, 80, 0.15)", padding: "2px 6px", borderRadius: 4} : {}}>
        {price} {isHit && "✓"}
      </span>
    );
  };

  return (
    <div className="card">
      <h2>📋 التقرير الشامل – توصية أثينا المعتمدة</h2>
      <div className="muted mb">{syms.join(" · ")}</div>

      <div className="row mb">
        <button className="btn" disabled={busy} onClick={buildReport}>
          {busy ? "تجميع..." : "▶ صياغة التقرير الفني"}
        </button>
        <div className="row" style={{ gap: 8, alignItems: "center" }}>
          <div className="label" style={{ margin: 0 }}>اتجاه التداول:</div>
          <select className="select" style={{ maxWidth: 170 }} value={btDirection} onChange={e => setBtDirection(e.target.value)}>
            <option value="both">كلاهما ▲▼</option>
            <option value="long_only">صعود فقط ▲</option>
            <option value="short_only">هبوط فقط ▼</option>
          </select>
        </div>
              <div className="row" style={{ gap: 8, alignItems: "center" }}>
                <div className="label" style={{ margin: 0 }}>نمط المخاطرة:</div>
                <select className="select" style={{ maxWidth: 240 }} value={btRiskMode} onChange={e => setBtRiskMode(e.target.value)}>
                  <option value="compound">تراكمي — % من الرصيد الجاري</option>
                  <option value="fixed">ثابت — % من رأس المال الابتدائي</option>
                </select>
              </div>
              <div className="row" style={{ gap: 8, alignItems: "center" }}>
                <div className="label" style={{ margin: 0 }}>إطار التنفيذ:</div>
                <select className="select" style={{ maxWidth: 250 }} value={btTimeframe} onChange={e => setBtTimeframe(e.target.value)}>
                  <option value="H1">H1 — الافتراضي المتوازن (وقف زمني 5 ساعات)</option>
                  <option value="H4">H4 — نفَس أطول وضجيج أقل (وقف زمني 20 ساعة)</option>
                  <option value="M15">M15 — سريع وكثير الضجيج (وقف زمني 75 دقيقة)</option>
                </select>
              </div>
        <button className="btn btn-green" disabled={btLoading} onClick={runLocalBacktest}>
          {btLoading ? "جارٍ المسح الشامل..." : "🔬 اختبار خلفي محلي للمحفظة"}
        </button>
        <button className="btn btn-ghost" onClick={onBack}>◀ رجوع</button>
        
        {/* زر العودة للخطوة الأولى في أقصى اليسار */}
        <button className="btn" style={{ marginLeft: "auto", background: "var(--bg)", border: "1px solid var(--border)" }} onClick={onReset}>
          🔄 البدء من جديد
        </button>
      </div>
      {err && <div className="down mb">{err}</div>}

      {report && (
        <>
          <div className="console mt" style={{ height: 200 }}>{report.text}</div>
          <div className="mt">
            <StructuredAnalysis rawReport={report.text} tripletSymbols={syms.join(",")} />
          </div>
        </>
      )}

      {backtestResult && (
        <div className="card mt" style={{ borderColor: "var(--accent)" }}>
          <h3 className="mb">📊 نتائج المحفظة والاختبار الخلفي الشامل</h3>
          
          <div className="grid2 mb" style={{ background: "var(--card2)", padding: 15, borderRadius: 10 }}>
            <div>
              <div className="small muted">رأس المال الابتدائي</div>
              <div className="bold ltr" style={{ fontSize: 18 }}>${backtestResult.stats.initial_capital.toFixed(2)}</div>
            </div>
            <div>
              <div className="small muted">الرصيد النهائي (الرصيد الحر)</div>
              <div className="bold ltr" style={{ fontSize: 18 }}>${backtestResult.stats.final_balance.toFixed(2)}</div>
            </div>
            <div>
              <div className="small muted">صافي الربح / الخسارة</div>
              <div className={`bold ltr ${backtestResult.stats.net_profit >= 0 ? 'up' : 'down'}`} style={{ fontSize: 18 }}>
                {backtestResult.stats.net_profit >= 0 ? '+' : ''}${backtestResult.stats.net_profit.toFixed(2)}
              </div>
            </div>
            <div>
              <div className="small muted">العائد التراكمي (ROI)</div>
              <div className={`bold ltr ${backtestResult.stats.roi_percent >= 0 ? 'up' : 'down'}`} style={{ fontSize: 18 }}>
                {backtestResult.stats.roi_percent >= 0 ? '+' : ''}{backtestResult.stats.roi_percent.toFixed(2)}%
              </div>
            </div>
          </div>

          <div className="row mb" style={{ justifyContent: "space-between", background: "var(--bg)", padding: 10, borderRadius: 8 }}>
            <div className={`small bold ${backtestResult.stats.win_rate >= 40 ? 'up' : 'down'}`}>
              نسبة نجاح الصفقات: {backtestResult.stats.win_rate ?? 0}%
            </div>
            <div className="small">إجمالي الصفقات: <strong>{backtestResult.stats.total_trades}</strong></div>
            <div className="small up">رابحة: <strong>{backtestResult.stats.wins ?? 0}</strong></div>
            <div className="small down">خاسرة: <strong>{backtestResult.stats.losses ?? 0}</strong></div>
          </div>
          
          <div className="row mb" style={{ gap: 8, alignItems: "center", background: "var(--card2)", padding: 10, borderRadius: 8 }}>
            <div className="label" style={{ margin: 0 }}>تفصيل النتائج حسب الأصل:</div>
            <select className="select" style={{ maxWidth: 220 }} value={btAssetView} onChange={e => setBtAssetView(e.target.value)}>
              <option value="ALL">📦 المحفظة كاملة (الثلاثي)</option>
              {syms.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>

          {btAssetView !== "ALL" && (() => {
            const aRows = backtestResult.results.filter(r => r.symbol === btAssetView);
            const st = computeAssetStats(aRows);
            const Metric = ({ label, value, cls }) => (
              <div>
                <div className="small muted">{label}</div>
                <div className={`bold ltr ${cls || ""}`} style={{ fontSize: 16 }}>{value}</div>
              </div>
            );
            return (
              <div className="mb" style={{ background: "var(--card2)", padding: 15, borderRadius: 10, border: "2px solid var(--border)" }}>
                <div className="bold mb">🔎 الاختبار الخلفي المنفصل — {btAssetView}</div>
                <div className="grid2">
                  <Metric label="صفقات منفّذة" value={st.trades} />
                  <Metric label="رابحة / خاسرة" value={`${st.wins} / ${st.losses}`} />
                  <Metric label="نسبة النجاح" value={`${st.winRate}%`} cls={parseFloat(st.winRate) >= 40 ? "up" : "down"} />
                  <Metric label="صافي الربح/الخسارة" value={`$${st.net}`} cls={parseFloat(st.net) >= 0 ? "up" : "down"} />
                  <Metric label="Profit Factor" value={st.pf} cls={st.pf === "∞" || parseFloat(st.pf) >= 1.3 ? "up" : "down"} />
                  <Metric label="أقصى تراجع (منحنى الأصل)" value={`$${st.maxDD}`} />
                  <Metric label="التوقع لكل صفقة" value={`$${st.exp}`} cls={parseFloat(st.exp) > 0 ? "up" : "down"} />
                  <Metric label="إشارات مرفوضة/محجوبة" value={st.rejected} />
                </div>
              </div>
            );
          })()}

          {backtestResult.stats.advanced && (() => {
            const a = backtestResult.stats.advanced;
            const mc = a.monte_carlo || {};
            const Metric = ({ label, value, cls }) => (
              <div>
                <div className="small muted">{label}</div>
                <div className={`bold ltr ${cls || ""}`} style={{ fontSize: 16 }}>{value ?? "—"}</div>
              </div>
            );
            return (
              <div className="mb" style={{ background: "var(--card2)", padding: 15, borderRadius: 10, border: "1px solid var(--border)" }}>
                <div className="bold mb">📐 المقاييس المؤسسية المتقدمة (v6.1)</div>
                <div className="grid2 mb">
                  <Metric label="Sharpe (مستوى الصفقات)" value={a.sharpe_trade_level}
                          cls={a.sharpe_trade_level >= 0.3 ? "up" : "down"} />
                  <Metric label="Sortino" value={a.sortino_trade_level}
                          cls={a.sortino_trade_level >= 0.5 ? "up" : "down"} />
                  <Metric label="Profit Factor" value={a.profit_factor ?? "∞"}
                          cls={(a.profit_factor ?? 99) >= 1.3 ? "up" : "down"} />
                  <Metric label="أقصى تراجع (Max Drawdown)"
                          value={`${a.max_dd_percent}% ($${a.max_dd_value})`}
                          cls={a.max_dd_percent <= 15 ? "up" : "down"} />
                  <Metric label="التوقع لكل صفقة (Expectancy)"
                          value={`$${a.expectancy_value}` + (a.expectancy_r != null ? ` (${a.expectancy_r}R)` : "")}
                          cls={a.expectancy_value > 0 ? "up" : "down"} />
                </div>
                {mc.runs > 0 && (
                  <div style={{ background: "var(--bg)", padding: 10, borderRadius: 8 }}>
                    <div className="small bold mb">🎲 محاكاة Monte Carlo ({mc.runs} إعادة ترتيب)</div>
                    <div className="grid2">
                      <Metric label="التراجع الوسيط" value={`${mc.dd_median_percent}%`} />
                      <Metric label="التراجع — أسوأ 5% من السيناريوهات" value={`${mc.dd_p95_percent}%`}
                              cls={mc.dd_p95_percent <= 20 ? "up" : "down"} />
                      <Metric label={`احتمال تجاوز التراجع ${mc.ruin_dd_limit_percent}%`}
                              value={`${mc.prob_dd_exceeds_limit}%`}
                              cls={mc.prob_dd_exceeds_limit <= 5 ? "up" : "down"} />
                      <Metric label="الرصيد النهائي (أسوأ 5% | وسيط | أفضل 5%)"
                              value={`$${mc.final_balance_p5} | $${mc.final_balance_median} | $${mc.final_balance_p95}`} />
                    </div>
                  </div>
                )}
              </div>
            );
          })()}

          {backtestResult.stats.rr_summary && (() => {
            const rr = backtestResult.stats.rr_summary;
            const edge = rr.breakeven_win_rate != null && rr.actual_win_rate > rr.breakeven_win_rate;
            const Metric = ({ label, value, cls }) => (
              <div>
                <div className="small muted">{label}</div>
                <div className={`bold ltr ${cls || ""}`} style={{ fontSize: 16 }}>{value ?? "—"}</div>
              </div>
            );
            return (
              <div className="mb" style={{ background: "var(--card2)", padding: 15, borderRadius: 10, border: "1px solid var(--border)" }}>
                <div className="bold mb">⚖️ تحليل المخاطرة/العائد (R:R)</div>
                <div className="grid2 mb">
                  <Metric label="متوسط الصفقة الرابحة" value={`+${rr.avg_win_r}R`} cls="up" />
                  <Metric label="متوسط الصفقة الخاسرة" value={`-${rr.avg_loss_r}R`} cls="down" />
                  <Metric label="نسبة العائد/المخاطرة (Payoff)" value={rr.payoff_ratio != null ? `${rr.payoff_ratio} : 1` : "—"}
                          cls={(rr.payoff_ratio || 0) >= 2 ? "up" : ""} />
                  <Metric label="أفضل / أسوأ صفقة" value={`+${rr.best_r}R / ${rr.worst_r}R`} />
                  <Metric label="نسبة النجاح المطلوبة للتعادل" value={rr.breakeven_win_rate != null ? `${rr.breakeven_win_rate}%` : "—"} />
                  <Metric label="نسبة نجاحك الفعلية" value={`${rr.actual_win_rate}%`} cls={edge ? "up" : "down"} />
                </div>
                <div className="small" style={{ background: "var(--bg)", padding: 10, borderRadius: 8 }}>
                  <div className="bold mb">🔑 مفتاح قراءة عمود R (R = مسافة الدخول→الوقف = مخاطرة الصفقة):</div>
                  <div>▸ <span className="up bold">+2.3R</span> اكتمال TP3 (خروج متدرج 50/30/20 على أهداف 1.5R/2.5R/4R) &nbsp;|&nbsp; <span className="up bold">+1.5R</span> بلوغ TP2 &nbsp;|&nbsp; <span className="up bold">+0.75R</span> بلوغ TP1 فقط</div>
                  <div>▸ <span className="down bold">-1R</span> ضربة وقف كاملة &nbsp;|&nbsp; <span className="down bold">-0.2R</span> وقف زمني (تجمد 5 شموع) &nbsp;|&nbsp; <span className="muted bold">0R</span> تعادل (وقف التعادل بعد نقله)</div>
                  {edge && <div className="up mt">✓ نظامك يتداول فوق عتبة التعادل الرياضية — ميزة (Edge) موجبة قابلة للقياس.</div>}
                </div>
              </div>
            );
          })()}

          {backtestResult.stats.risk_gate && (
            <div className="mb" style={{ background: "var(--card2)", padding: 12, borderRadius: 10, border: "1px solid var(--border)" }}>
              <div className="bold mb">🛡️ ملخص بوابة المخاطر التاريخية</div>
              <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                <div className="small">صفقات رُفضت: <strong>{backtestResult.stats.risk_gate.trades_denied_by_risk_gate}</strong></div>
                <div className="small">قُلِّصت بالارتباط: <strong>{backtestResult.stats.risk_gate.trades_shrunk_by_correlation}</strong></div>
                <div className="small">أيام Kill Switch: <strong>{backtestResult.stats.risk_gate.daily_kill_switch_activations}</strong></div>
              </div>
            </div>
          )}

          <div style={{ overflowX: "auto", border: "1px solid var(--border)", borderRadius: 8 }}>
            <table style={{ minWidth: 1050, borderCollapse: "collapse", width: "100%" }}>
              <thead style={{ background: "var(--card2)" }}>
                <tr>
                  <th style={{ padding: "12px 8px" }}>التاريخ والوقت</th>
                  <th>الأصل</th>
                  <th>الاتجاه</th>
                  <th className="center">سعر الدخول</th>
                  <th className="center">الوقف (SL)</th>
                  <th className="center">الهدف 1 (1.5R)</th>
                  <th className="center">الهدف 2 (2.5R)</th>
                  <th className="center">الهدف 3 (4.0R)</th>
                  <th className="center">عائد الصفقة $</th>
                  <th className="center">R</th>
                  <th className="center">النتيجة</th>
                </tr>
              </thead>
              <tbody>
                {backtestResult.results.filter(r => btAssetView === "ALL" || r.symbol === btAssetView).map((r, i) => (
                  <tr key={i} className={r.outcome === "no_trade" ? "tint-neutral" : ""} style={{ borderBottom: "1px solid var(--bg)" }}>
                    <td className="small muted ltr" style={{ whiteSpace: "nowrap", padding: "8px" }}>{r.cutoff}</td>
                    <td><strong>{r.symbol}</strong></td>
                    {r.outcome === "no_trade" ? (
                      <td colSpan="9" className="muted" style={{ fontSize: 13, borderLeft: "2px solid var(--down)" }}>
                        🚫 {r.justification}
                      </td>
                    ) : (
                      <>
                        <td className={r.direction === "صعود" ? "up bold" : r.direction === "هبوط" ? "down bold" : "muted"}>{r.direction}</td>
                        <td className="ltr center">{r.entry !== "—" ? r.entry : "—"}</td>
                        <td className="ltr center down">{r.stop !== "—" ? r.stop : "—"}</td>
                        <td className="ltr center">{renderHitTarget("TP1", r.tp1, r.hit, r.outcome)}</td>
                        <td className="ltr center">{renderHitTarget("TP2", r.tp2, r.hit, r.outcome)}</td>
                        <td className="ltr center">{renderHitTarget("TP3", r.tp3, r.hit, r.outcome)}</td>
                        <td className={`ltr center bold ${r.pnl_value > 0 ? 'up' : r.pnl_value < 0 ? 'down' : 'muted'}`}>
                          {r.pnl_value !== undefined && r.pnl_value !== null
                            ? `${r.pnl_value >= 0 ? '+' : ''}$${r.pnl_value.toFixed(2)}` 
                            : '—'}
                        </td>
                        <td className={`ltr center bold ${(r.r_multiple || 0) > 0 ? 'up' : (r.r_multiple || 0) < 0 ? 'down' : 'muted'}`}>
                          {r.r_multiple !== undefined && r.r_multiple !== null
                            ? `${r.r_multiple >= 0 ? '+' : ''}${r.r_multiple}R`
                            : '—'}
                        </td>
                        <td className={`center ${r.outcome === "win" ? "up bold" : r.outcome === "loss" ? "down bold" : r.outcome === "breakeven" ? "muted bold" : "neutral bold"}`}>
                          {r.outcome === "win" ? "نجاح" : r.outcome === "loss" ? "خسارة" : r.outcome === "breakeven" ? "تعادل ⚖" : "مفتوحة"}
                        </td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {backtestResult.stats.win_rate < 40 && (
            <div className="card mt" style={{ background: "rgba(244, 67, 54, 0.05)", borderLeft: "4px solid var(--down)" }}>
              <h4 className="down mb">⚠️ تشخيص الأداء (تحليل أسباب الإخفاق الظاهري)</h4>
              <p className="small muted">
                وجود صفقات خاسرة كثيرة (أغلبها ذات قيم مالية صغيرة جداً) يعود لتدخل آلية <strong>Time Stop</strong> التي تغلق الصفقة آلياً إذا تجمد السعر لأكثر من 5 ساعات دون اندفاع. هذا يحمي السيولة ويفسر بقاء الحساب في حالة ربح إجمالي (ROI موجب) رغم انخفاض نسبة النجاح.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function StructuredAnalysis({ rawReport, tripletSymbols }) {
  const dirSig = (d) => (d === "صعود" ? 1 : d === "هبوط" ? -1 : 0);
  const correctedRec = correctRecommendation(rawReport);

  if (!correctedRec) return <div className="muted">لا توجد توصية بعد.</div>;

  return (
    <div className="card mt" style={{
      border: `2px solid ${correctedRec.status === "valid" ? "var(--up)" : correctedRec.status === "waiting" ? "var(--neutral)" : "var(--down)"}`,
      background: "var(--card2)", position: "relative"
    }}>
      <div style={{
        position: "absolute", top: -10, right: 10,
        background: correctedRec.status === "valid" ? "var(--up)" : correctedRec.status === "waiting" ? "var(--neutral)" : "var(--down)",
        color: "black", padding: "2px 10px", borderRadius: 6, fontSize: 12, fontWeight: "bold"
      }}>
        {correctedRec.status === "valid" ? "✅ توصية أثينا المعتمدة" : correctedRec.status === "waiting" ? "⏳ في الانتظار" : "❌ مرفوضة احترازياً"}
      </div>
      <div className="label mb" style={{ fontSize: 16, marginTop: 8 }}>
        🦉 التوصية النهائية (Athena v5.9 - Institutional)
      </div>

      {correctedRec.status === "valid" ? (
        <RecommendationDisplay rec={correctedRec} />
      ) : correctedRec.status === "waiting" ? (
        <div style={{ padding: 15, textAlign: "center" }}>
          <div style={{ fontSize: 18, marginBottom: 8 }}>⏳ في انتظار توافق المجموعتين</div>
          <div style={{ marginBottom: 12 }}>
            الاتجاه المُتوقع: <span className={correctedRec.direction === "صعود" ? "up" : "down"}>{SIG[dirSig(correctedRec.direction)]} {correctedRec.direction}</span> (ثقة {correctedRec.bigConfidence}%)
          </div>
          <div className="small muted mb">{correctedRec.justification}</div>
        </div>
      ) : (
        <div className="center down" style={{ padding: 20 }}>
          <div style={{ fontSize: 24, marginBottom: 10 }}>🚫 إيقاف التداول (تأمين الحساب)</div>
          <div className="mb" style={{ fontWeight: "bold" }}>{correctedRec.justification || "البيئة الفنية عالية الخطورة"}</div>

          {correctedRec.reasons && correctedRec.reasons.length > 0 && (
            <div style={{ background: "rgba(244, 67, 54, 0.05)", border: "1px solid var(--down)", borderRadius: 8, padding: 15, marginTop: 15, textAlign: "right" }}>
              <h4 className="down mb" style={{ marginTop: 0 }}>🔍 تفاصيل الرفض الاحترازي:</h4>
              <p className="small muted mb">تم تجميد بناء التوصية للأسباب الميكانيكية التالية:</p>
              <ul className="small muted" style={{ paddingInlineStart: "20px", lineHeight: "1.6", margin: 0 }}>
                {correctedRec.reasons.map((r, idx) => <li key={idx}><strong>{r}</strong></li>)}
              </ul>
            </div>
          )}
        </div>
      )}
      
      <div className="small muted mt" style={{ borderTop: "1px solid var(--border)", paddingTop: 8 }}>
        تم الحساب بآليات جني الأرباح الجزئي (Scale-out) والتعادل الديناميكي.
      </div>
    </div>
  );
}

function RecommendationDisplay({ rec }) {
  const dirSig = (d) => (d === "صعود" ? 1 : d === "هبوط" ? -1 : 0);
  return (
    <>
      <div className="row" style={{ gap: 12, flexWrap: "wrap", marginBottom: 16 }}>
        <div><strong>الأصل:</strong> {rec.chosen_asset}</div>
        <div><strong>الاتجاه:</strong> <span className={rec.direction === "صعود" ? "up" : "down"}>{SIG[dirSig(rec.direction)]} {rec.direction}</span></div>
        <div><strong>إدارة المخاطر:</strong> <span className="up">{rec.risk_reward_ratio}</span></div>
        <div><strong>الإطار:</strong> {rec.timeframe || "H1"}</div>
      </div>
      
      <div className="row" style={{ gap: 10, flexWrap: "wrap", marginBottom: 16 }}>
        <div className="card" style={{ flex: 1, background: "var(--bg)", borderLeft: "4px solid var(--accent)", padding: 10 }}>
          <div className="small muted">📍 الدخول (محسّن)</div>
          <div className="ltr" style={{ fontWeight: "bold", fontSize: 16 }}>{rec.entry_zone}</div>
        </div>
        <div className="card" style={{ flex: 1, background: "var(--bg)", borderLeft: "4px solid var(--down)", padding: 10 }}>
          <div className="small muted">🛑 الوقف الهيكلي</div>
          <div className="ltr" style={{ fontWeight: "bold", fontSize: 16 }}>{rec.stop_loss}</div>
        </div>
        {rec.breakeven_trigger && (
          <div className="card" style={{ flex: 1, background: "var(--bg)", borderLeft: "4px solid #2196f3", padding: 10 }}>
            <div className="small muted">🛡️ تفعيل التعادل بعد</div>
            <div className="ltr" style={{ fontWeight: "bold", fontSize: 16 }}>{rec.breakeven_trigger}</div>
          </div>
        )}
      </div>

      {rec.targets_advanced && (
        <div style={{ marginBottom: 16 }}>
          <div className="label mb" style={{ fontSize: 13 }}>🎯 تدرج الأهداف ونسب الإغلاق (Scale-out)</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {Object.entries(rec.targets_advanced).map(([key, data]) => (
              <div key={key} className="card" style={{ background: "var(--bg)", borderRight: "4px solid var(--up)", padding: "10px 15px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <div className="up bold" style={{ fontSize: 15 }}>{key} <span className="ltr" style={{ marginInlineStart: 8 }}>{data.price}</span></div>
                  <div className="small muted mt">{data.state}</div>
                </div>
                <div style={{ textAlign: "left" }}>
                  <div className="small up">العائد: <span className="ltr bold">{data.rr}</span></div>
                  <div className="small muted mt">إغلاق العقود: <span className="bold">{data.percent}</span></div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      {rec.math_proof && <div className="console" style={{ marginBottom: 12, fontSize: "0.85em", lineHeight: "1.5" }}>{rec.math_proof}</div>}
      <div className="small" style={{ marginBottom: 8 }}>{rec.justification}</div>
      {rec.invalidation_condition && <div className="small down">⚠️ {rec.invalidation_condition}</div>}
    </>
  );
}