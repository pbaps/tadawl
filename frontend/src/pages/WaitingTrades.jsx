import { useState, useEffect } from "react";
import { api } from "../api";

/* ============================================================
   غرفة الصفقات قيد الانتظار — Athena v7.0
   (إصلاح: كان المكوّن يستخدم SIG غير المعرَّف فينهار عند العرض)
   ============================================================ */

const ARROW = { "صعود": "▲", "هبوط": "▼" };

function playAlertSound() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [800, 1000, 1200].forEach((f, i) => {
      const o = ctx.createOscillator(); const g = ctx.createGain();
      o.connect(g); g.connect(ctx.destination);
      o.frequency.value = f; o.type = "sine";
      g.gain.setValueAtTime(0.25, ctx.currentTime + i * 0.18);
      o.start(ctx.currentTime + i * 0.18);
      o.stop(ctx.currentTime + i * 0.18 + 0.15);
    });
  } catch (e) { /* صامت */ }
}

export default function WaitingTrades() {
  const [trades, setTrades] = useState([]);
  const [checking, setChecking] = useState(false);
  const [lastConfirmed, setLastConfirmed] = useState([]);
  const [lastCheckTime, setLastCheckTime] = useState(null);
  const [filterDir, setFilterDir] = useState("ALL");
  const [search, setSearch] = useState("");

  const load = async () => {
    try { setTrades(await api.getWaitingTrades()); } catch (e) { console.error(e); }
  };

  const handleCheck = async (silent = false) => {
    setChecking(true);
    try {
      const res = await api.checkWaitingTrades();
      setLastCheckTime(new Date().toLocaleTimeString());
      if (res.confirmed?.length > 0) {
        setLastConfirmed(res.confirmed);
        playAlertSound();
        if (!silent) alert(`🎉 تأكدت ${res.confirmed.length} صفقة!`);
        load();
      } else if (!silent) alert("لا توجد صفقات تأكدت بعد.");
    } catch (e) { if (!silent) alert("خطأ في الفحص: " + e.message); }
    finally { setChecking(false); }
  };

  useEffect(() => {
    load();
    const iv = setInterval(() => handleCheck(true), 300000); // فحص صامت كل 5 دقائق
    return () => clearInterval(iv);
  }, []);

  const deleteTrade = async (id) => {
    if (!window.confirm("حذف هذه الصفقة من قائمة الانتظار؟")) return;
    try { await api.deleteWaitingTrade(id); load(); }
    catch (e) { alert("فشل الحذف: " + e.message); }
  };

  const filtered = trades.filter(t =>
    (filterDir === "ALL" || t.expected_dir === filterDir) &&
    (!search || (t.symbol || "").toUpperCase().includes(search.toUpperCase()))
  );
  const nUp = trades.filter(t => t.expected_dir === "صعود").length;
  const nDown = trades.filter(t => t.expected_dir === "هبوط").length;

  return (
    <div dir="rtl">
      <h2>⏳ غرفة الصفقات قيد الانتظار</h2>
      <div className="small muted mb">
        فرص رُصدت بتعارض بين المجموعتين — تنتظر توافق الأطر. يفحصها النظام صامتاً كل 5 دقائق
        وينبهك صوتياً فور تأكد أي منها.
      </div>

      {/* شريط الملخص والأدوات */}
      <div className="card mb row" style={{ padding: 12, gap: 14, alignItems: "center", flexWrap: "wrap" }}>
        <span className="bold">الإجمالي: {trades.length}</span>
        <span className="up bold">▲ صعود: {nUp}</span>
        <span className="down bold">▼ هبوط: {nDown}</span>
        <span className="muted small">آخر فحص: {lastCheckTime || "—"}</span>
        <span style={{ flex: 1 }} />
        <input className="input" style={{ maxWidth: 150 }} placeholder="🔎 بحث برمز..."
               value={search} onChange={e => setSearch(e.target.value)} />
        <select className="select" style={{ maxWidth: 130 }} value={filterDir} onChange={e => setFilterDir(e.target.value)}>
          <option value="ALL">الكل</option>
          <option value="صعود">▲ صعود</option>
          <option value="هبوط">▼ هبوط</option>
        </select>
        <button className="btn" onClick={() => handleCheck(false)} disabled={checking}>
          {checking ? "جارٍ الفحص..." : "🔍 فحص التوافق الآن"}
        </button>
        <button className="btn btn-ghost" onClick={load}>🔄</button>
      </div>

      {lastConfirmed.length > 0 && (
        <div className="card mb" style={{ borderColor: "var(--up)", padding: 12 }}>
          <div className="bold up">✅ صفقات تأكد توافقها للتو:</div>
          {lastConfirmed.map(t => (
            <div key={t.id} className="small up mt">
              <strong>{t.symbol}</strong> — {ARROW[t.expected_dir] || ""} {t.expected_dir}
              (الكبيرة: {t.group1} | الصغيرة: {t.group2})
            </div>
          ))}
        </div>
      )}

      {filtered.length === 0 ? (
        <div className="card muted center" style={{ padding: 30 }}>
          {trades.length === 0 ? "لا توجد صفقات معلّقة حالياً — ستُضاف تلقائياً من شاشة التحليل عند رصد تعارض واعد." : "لا نتائج مطابقة للفلتر."}
        </div>
      ) : (
        filtered.map(trade => {
          const isUp = trade.expected_dir === "صعود";
          const big = parseFloat(trade.big_confidence) || 0;
          const small = parseFloat(trade.small_confidence) || 0;
          return (
            <div key={trade.id} className="card" style={{ marginBottom: 10, padding: 14, borderRight: `4px solid ${isUp ? "var(--up)" : "var(--down)"}` }}>
              <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <div className="row" style={{ gap: 10, alignItems: "center" }}>
                  <strong style={{ fontSize: 17 }}>{trade.symbol}</strong>
                  <span className={`bold ${isUp ? "up" : "down"}`}>{ARROW[trade.expected_dir]} {trade.expected_dir}</span>
                  <span className="small muted">الثلاثي: {trade.triplet_symbols}</span>
                </div>
                <button className="btn btn-ghost small" onClick={() => deleteTrade(trade.id)}>🗑️</button>
              </div>
              {/* أشرطة الثقة */}
              <div className="mt small">
                <div className="row" style={{ gap: 8, alignItems: "center" }}>
                  <span style={{ width: 130 }} className="muted">المجموعة الكبيرة {big}%</span>
                  <div style={{ flex: 1, height: 7, background: "var(--bg)", borderRadius: 4 }}>
                    <div style={{ width: `${Math.min(big, 100)}%`, height: "100%", background: "var(--up)", borderRadius: 4 }} />
                  </div>
                </div>
                <div className="row mt" style={{ gap: 8, alignItems: "center" }}>
                  <span style={{ width: 130 }} className="muted">المجموعة الصغيرة {small}%</span>
                  <div style={{ flex: 1, height: 7, background: "var(--bg)", borderRadius: 4 }}>
                    <div style={{ width: `${Math.min(small, 100)}%`, height: "100%", background: "var(--down)", borderRadius: 4 }} />
                  </div>
                </div>
              </div>
              <div className="small muted mt">محفوظة منذ: {trade.created_at}</div>
            </div>
          );
        })
      )}
    </div>
  );
}
