import { useState, useEffect } from "react";
import { api } from "../api";

/* ============================================================
   مركز جلب البيانات التاريخية — Athena v7.0
   ============================================================ */

const TF_ALL = [
  { v: "MN1", label: "شهري", depth: "240 شمعة ≈ 20 سنة" },
  { v: "W1",  label: "أسبوعي", depth: "500 ≈ 10 سنوات" },
  { v: "D1",  label: "يومي", depth: "1500 ≈ 6 سنوات" },
  { v: "H4",  label: "4 ساعات", depth: "2600 ≈ سنتان" },
  { v: "H1",  label: "ساعة", depth: "6000 ≈ سنة" },
  { v: "M15", label: "ربع ساعة", depth: "4000 ≈ شهرين" },
  { v: "M5",  label: "5 دقائق", depth: "5000 ≈ 3 أسابيع" },
  { v: "M1",  label: "دقيقة", depth: "6000 ≈ أسبوع" },
];

export default function DataFetch() {
  const [triplets, setTriplets] = useState([]);
  const [symbols, setSymbols] = useState([]);
  const [symInput, setSymInput] = useState("");
  const [tfs, setTfs] = useState(["D1", "H4", "H1"]);
  const [barsOverride, setBarsOverride] = useState({});
  const [fetchCot, setFetchCot] = useState(true);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => { api.listTriplets().then(setTriplets).catch(() => {}); }, []);

  const addSym = () => {
    const v = symInput.trim().toUpperCase();
    if (v && !symbols.includes(v)) setSymbols(s => [...s, v]);
    setSymInput("");
  };

  const run = async () => {
    if (!symbols.length || !tfs.length) return alert("اختر أصولاً وإطاراً واحداً على الأقل.");
    setLoading(true); setError(""); setResult(null);
    try {
      const bpt = {};
      tfs.forEach(tf => { if (barsOverride[tf]) bpt[tf] = parseInt(barsOverride[tf]); });
      const res = await api.fetchData({
        symbols, timeframes: tfs, fetch_cot: fetchCot,
        bars_per_tf: Object.keys(bpt).length ? bpt : null,
      });
      setResult(res);
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  };

  const saved = result?.saved || result?.results || [];

  return (
    <div dir="rtl">
      <h2>📥 مركز جلب البيانات التاريخية</h2>
      <div className="small muted mb">
        عمق الاختبار الخلفي = عمق البيانات هنا. اجلب أولاً، ثم اختبر. (قد تحدّ المنصة/الوسيط
        العمق الفعلي — في MT5: Tools ▸ Options ▸ Charts ▸ Max bars = Unlimited).
      </div>

      <div className="card mb" style={{ padding: 15 }}>
        <div className="label">الأصول — يدوياً أو من ثلاثية محفوظة:</div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <input className="input" style={{ maxWidth: 180 }} placeholder="مثال: GBPJPY"
                 value={symInput} onChange={e => setSymInput(e.target.value)}
                 onKeyDown={e => e.key === "Enter" && addSym()} />
          <select className="select" style={{ maxWidth: 280 }} value=""
                  onChange={e => {
                    const t = triplets.find(x => String(x.id) === e.target.value);
                    if (t) setSymbols([t.symbol_a, t.symbol_b, t.symbol_c]);
                  }}>
            <option value="">⚡ ثلاثية محفوظة...</option>
            {triplets.map(t => (
              <option key={t.id} value={t.id}>{t.symbol_a}/{t.symbol_b}/{t.symbol_c}{t.valid ? " ✓" : ""}</option>
            ))}
          </select>
        </div>
        <div className="row mt" style={{ gap: 6, flexWrap: "wrap" }}>
          {symbols.map(sym => (
            <span key={sym} style={{ background: "var(--card2)", padding: "4px 10px", borderRadius: 14, border: "1px solid var(--border)" }}>
              {sym} <span style={{ cursor: "pointer", color: "var(--down)" }} onClick={() => setSymbols(symbols.filter(x => x !== sym))}>✕</span>
            </span>
          ))}
        </div>

        <div className="label mt">الأطر الزمنية (مع العمق الافتراضي — عدّله اختيارياً):</div>
        <div className="grid2">
          {TF_ALL.map(tf => (
            <div key={tf.v} className="row" style={{ gap: 8, alignItems: "center", padding: 6, background: tfs.includes(tf.v) ? "var(--card2)" : "transparent", borderRadius: 8 }}>
              <label className="row" style={{ gap: 6, alignItems: "center", cursor: "pointer", flex: 1 }}>
                <input type="checkbox" checked={tfs.includes(tf.v)}
                       onChange={e => setTfs(e.target.checked ? [...tfs, tf.v] : tfs.filter(x => x !== tf.v))} />
                <span><strong>{tf.v}</strong> <span className="muted small">({tf.label} — {tf.depth})</span></span>
              </label>
              {tfs.includes(tf.v) && (
                <input className="input ltr" style={{ width: 90 }} type="number" placeholder="شموع"
                       value={barsOverride[tf.v] || ""}
                       onChange={e => setBarsOverride({ ...barsOverride, [tf.v]: e.target.value })} />
              )}
            </div>
          ))}
        </div>

        <label className="row mt" style={{ gap: 8, alignItems: "center", cursor: "pointer" }}>
          <input type="checkbox" checked={fetchCot} onChange={e => setFetchCot(e.target.checked)} />
          <span>جلب بيانات COT الأسبوعية (تقارير المضاربين الكبار)</span>
        </label>

        <button className="btn btn-green mt" style={{ width: "100%", fontWeight: "bold" }} onClick={run} disabled={loading}>
          {loading ? `⏳ جارٍ جلب ${symbols.length} أصول × ${tfs.length} أطر...` : "📥 جلب البيانات وحفظها"}
        </button>
        {error && <div className="down mt small bold">❌ {error}</div>}
      </div>

      {result && (
        <div className="card" style={{ padding: 15 }}>
          <div className="bold mb">✅ نتيجة الجلب</div>
          {Array.isArray(saved) && saved.length > 0 ? (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 480 }}>
                <thead><tr className="muted small"><th>الأصل</th><th>الإطار</th><th>الشموع المحفوظة</th><th>الحالة</th></tr></thead>
                <tbody>
                  {saved.map((r, i) => (
                    <tr key={i} style={{ borderTop: "1px solid var(--border)" }}>
                      <td className="bold center">{r.symbol || r.sym || "—"}</td>
                      <td className="center">{r.timeframe || r.tf || "—"}</td>
                      <td className="ltr center bold">{r.bars ?? r.saved ?? r.n ?? "—"}</td>
                      <td className={`center ${(r.bars ?? r.saved ?? r.n ?? 0) > 0 ? "up" : "down"}`}>
                        {(r.bars ?? r.saved ?? r.n ?? 0) > 0 ? "✓ محفوظ" : (r.error || "لا بيانات")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <pre className="console small" style={{ maxHeight: 300, overflow: "auto" }}>{JSON.stringify(result, null, 2)}</pre>
          )}
        </div>
      )}
    </div>
  );
}
