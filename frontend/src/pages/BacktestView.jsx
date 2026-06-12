import { useState, useEffect } from "react";
import { api } from "../api";

/* ============================================================
   مختبر الاختبار الخلفي الاحترافي — Athena v7.0
   ============================================================ */

const TF_OPTS = [
  { v: "H4", label: "H4 — نفَس أطول وضجيج أقل" },
  { v: "H1", label: "H1 — التوازن الافتراضي" },
  { v: "M15", label: "M15 — سريع كثير الضجيج" },
];

function Metric({ label, value, cls }) {
  return (
    <div>
      <div className="small muted">{label}</div>
      <div className={`bold ltr ${cls || ""}`} style={{ fontSize: 16 }}>{value ?? "—"}</div>
    </div>
  );
}

/* منحنى رأس المال SVG — يُبنى من الصفقات المنفّذة تسلسلياً */
function EquityCurve({ results, capital }) {
  const ex = (results || []).filter(r => ["win", "loss", "breakeven"].includes(r.outcome));
  if (ex.length < 2) return null;
  let eq = capital;
  const pts = [eq, ...ex.map(r => (eq += Number(r.pnl_value) || 0))];
  const W = 720, H = 170, P = 8;
  const mn = Math.min(...pts), mx = Math.max(...pts);
  const X = i => P + (i / (pts.length - 1)) * (W - 2 * P);
  const Y = v => H - P - ((v - mn) / ((mx - mn) || 1)) * (H - 2 * P);
  const line = pts.map((v, i) => `${X(i)},${Y(v)}`).join(" ");
  const up = pts[pts.length - 1] >= pts[0];
  return (
    <div className="mb" style={{ background: "var(--card2)", padding: 15, borderRadius: 10, border: "1px solid var(--border)" }}>
      <div className="bold mb">📈 منحنى رأس المال ({ex.length} صفقة منفّذة)</div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: 170, direction: "ltr" }}>
        <polygon points={`${X(0)},${H - P} ${line} ${X(pts.length - 1)},${H - P}`}
                 fill={up ? "rgba(46,204,113,.12)" : "rgba(231,76,60,.12)"} />
        <polyline points={line} fill="none" stroke={up ? "var(--up)" : "var(--down)"} strokeWidth="2" />
        <line x1={P} y1={Y(capital)} x2={W - P} y2={Y(capital)} stroke="var(--border)" strokeDasharray="4 4" />
      </svg>
      <div className="row small muted" style={{ justifyContent: "space-between" }}>
        <span>البداية: ${capital}</span>
        <span>القمة: ${mx.toFixed(2)}</span>
        <span>القاع: ${mn.toFixed(2)}</span>
        <span className={up ? "up bold" : "down bold"}>النهاية: ${pts[pts.length - 1].toFixed(2)}</span>
      </div>
    </div>
  );
}

export default function BacktestView() {
  /* ---------- الإعدادات ---------- */
  const [symbols, setSymbols] = useState([]);
  const [symInput, setSymInput] = useState("");
  const [triplets, setTriplets] = useState([]);
  const [timeframe, setTimeframe] = useState("H1");
  const [start, setStart] = useState("2025-06-01T00:00");
  const [end, setEnd] = useState("2026-06-01T00:00");
  const [capital, setCapital] = useState(500);
  const [points, setPoints] = useState(300);
  const [direction, setDirection] = useState("both");
  const [riskMode, setRiskMode] = useState("compound");
  const [riskPct, setRiskPct] = useState(1.0);
  const [useGate, setUseGate] = useState(true);
  const [gate, setGate] = useState({ open: 5, daily: 3, conc: 5 });

  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [assetView, setAssetView] = useState("ALL");

  useEffect(() => { api.listTriplets().then(setTriplets).catch(() => {}); }, []);

  const addSym = (s) => {
    const v = (s || symInput).trim().toUpperCase();
    if (v && !symbols.includes(v)) setSymbols([...symbols, v]);
    setSymInput("");
  };
  const pickTriplet = (t) => setSymbols([t.symbol_a, t.symbol_b, t.symbol_c]);

  const run = async () => {
    if (!symbols.length) return alert("أضف رمزاً واحداً على الأقل.");
    setLoading(true); setResult(null); setAssetView("ALL");
    try {
      const r = await api.localBacktest({
        symbols, timeframe,
        start: start.length === 16 ? start + ":00" : start,
        end: end.length === 16 ? end + ":00" : end,
        initial_capital: parseFloat(capital), points: parseInt(points) || 0,
        risk_percent: parseFloat(riskPct) || 1.0,
        direction_filter: direction, risk_mode: riskMode,
        use_risk_gate: useGate,
        max_open_risk_percent: parseFloat(gate.open),
        max_daily_loss_percent: parseFloat(gate.daily),
        max_concurrent_trades: parseInt(gate.conc),
      });
      setResult(r);
    } catch (e) { alert("فشل الاختبار: " + e.message); }
    finally { setLoading(false); }
  };

  const s = result?.stats;
  const a = s?.advanced;
  const rr = s?.rr_summary;
  const rows = (result?.results || []).filter(r => assetView === "ALL" || r.symbol === assetView);
  const executed = rows.filter(r => ["win", "loss", "breakeven"].includes(r.outcome));

  return (
    <div dir="rtl">
      <h2>🔬 مختبر الاختبار الخلفي</h2>

      {/* ---------- لوحة الإعدادات ---------- */}
      <div className="card mb" style={{ padding: 15 }}>
        <div className="label">الأصول (Enter للإضافة) — أو اختر ثلاثية جاهزة:</div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <input className="input" style={{ maxWidth: 180 }} placeholder="مثال: XAUUSD"
                 value={symInput} onChange={e => setSymInput(e.target.value)}
                 onKeyDown={e => e.key === "Enter" && addSym()} />
          <select className="select" style={{ maxWidth: 280 }} value=""
                  onChange={e => { const t = triplets.find(x => String(x.id) === e.target.value); if (t) pickTriplet(t); }}>
            <option value="">⚡ ثلاثية محفوظة...</option>
            {triplets.map(t => (
              <option key={t.id} value={t.id}>
                {t.symbol_a}/{t.symbol_b}/{t.symbol_c} {t.valid ? "✓" : ""} (CI {t.ci})
              </option>
            ))}
          </select>
        </div>
        <div className="row mt" style={{ gap: 6, flexWrap: "wrap" }}>
          {symbols.map(sym => (
            <span key={sym} className="badge" style={{ background: "var(--card2)", padding: "4px 10px", borderRadius: 14, border: "1px solid var(--border)" }}>
              {sym} <span style={{ cursor: "pointer", color: "var(--down)" }} onClick={() => setSymbols(symbols.filter(x => x !== sym))}>✕</span>
            </span>
          ))}
        </div>

        <div className="grid2 mt">
          <div><div className="label">إطار التنفيذ</div>
            <select className="select" value={timeframe} onChange={e => setTimeframe(e.target.value)}>
              {TF_OPTS.map(o => <option key={o.v} value={o.v}>{o.label}</option>)}
            </select></div>
          <div><div className="label">اتجاه التداول</div>
            <select className="select" value={direction} onChange={e => setDirection(e.target.value)}>
              <option value="both">كلاهما ▲▼</option>
              <option value="long_only">صعود فقط ▲</option>
              <option value="short_only">هبوط فقط ▼</option>
            </select></div>
          <div><div className="label">من</div>
            <input className="input" type="datetime-local" value={start} onChange={e => setStart(e.target.value)} /></div>
          <div><div className="label">إلى</div>
            <input className="input" type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} /></div>
          <div><div className="label">رأس المال $</div>
            <input className="input" type="number" value={capital} onChange={e => setCapital(e.target.value)} /></div>
          <div><div className="label">نقاط الفحص (0 = الكل، يُنصح 300-500)</div>
            <input className="input" type="number" value={points} onChange={e => setPoints(e.target.value)} /></div>
          <div><div className="label">مخاطرة الصفقة %</div>
            <input className="input" type="number" step="0.1" min="0.1" max="3" value={riskPct} onChange={e => setRiskPct(e.target.value)} /></div>
          <div><div className="label">نمط المخاطرة</div>
            <select className="select" value={riskMode} onChange={e => setRiskMode(e.target.value)}>
              <option value="compound">تراكمي — % من الرصيد الجاري</option>
              <option value="fixed">ثابت — % من رأس المال الابتدائي</option>
            </select></div>
        </div>

        <div className="mt" style={{ background: "var(--card2)", padding: 10, borderRadius: 8 }}>
          <label className="row" style={{ gap: 8, alignItems: "center", cursor: "pointer" }}>
            <input type="checkbox" checked={useGate} onChange={e => setUseGate(e.target.checked)} />
            <span className="bold">🛡️ بوابة المخاطر التاريخية (تعرّض متزامن + ارتباط + حد يومي)</span>
          </label>
          {useGate && (
            <div className="row mt" style={{ gap: 14, flexWrap: "wrap" }}>
              <span className="small">سقف التعرض % <input className="input" style={{ width: 70, display: "inline-block" }} type="number" value={gate.open} onChange={e => setGate({ ...gate, open: e.target.value })} /></span>
              <span className="small">حد الخسارة اليومي % <input className="input" style={{ width: 70, display: "inline-block" }} type="number" value={gate.daily} onChange={e => setGate({ ...gate, daily: e.target.value })} /></span>
              <span className="small">أقصى صفقات متزامنة <input className="input" style={{ width: 70, display: "inline-block" }} type="number" value={gate.conc} onChange={e => setGate({ ...gate, conc: e.target.value })} /></span>
            </div>
          )}
        </div>

        <button className="btn btn-green mt" style={{ width: "100%", fontWeight: "bold" }} onClick={run} disabled={loading}>
          {loading ? "⏳ جارٍ المسح الشامل (قد يستغرق دقائق)..." : "🔬 تشغيل الاختبار الخلفي"}
        </button>
      </div>

      {/* ---------- النتائج ---------- */}
      {s && (
        <>
          <div className="card mb" style={{ padding: 15 }}>
            <div className="grid2">
              <Metric label="الرصيد النهائي" value={`$${s.final_balance}`} cls={s.net_profit >= 0 ? "up" : "down"} />
              <Metric label="صافي الربح (ROI)" value={`${s.net_profit >= 0 ? "+" : ""}$${s.net_profit} (${s.roi_percent}%)`} cls={s.net_profit >= 0 ? "up" : "down"} />
              <Metric label="الصفقات (رابحة/خاسرة)" value={`${s.total_trades} (${s.wins}/${s.losses})`} />
              <Metric label="نسبة النجاح" value={`${s.win_rate}%`} cls={rr && s.win_rate > (rr.breakeven_win_rate || 0) ? "up" : ""} />
            </div>
          </div>

          <EquityCurve results={result.results} capital={parseFloat(capital)} />

          {a && (
            <div className="card mb" style={{ padding: 15 }}>
              <div className="bold mb">📐 المقاييس المؤسسية</div>
              <div className="grid2">
                <Metric label="Sharpe" value={a.sharpe_trade_level} cls={a.sharpe_trade_level >= 0.3 ? "up" : "down"} />
                <Metric label="Sortino" value={a.sortino_trade_level} cls={a.sortino_trade_level >= 0.5 ? "up" : "down"} />
                <Metric label="Profit Factor" value={a.profit_factor ?? "∞"} cls={(a.profit_factor ?? 99) >= 1.3 ? "up" : "down"} />
                <Metric label="Max Drawdown" value={`${a.max_dd_percent}% ($${a.max_dd_value})`} cls={a.max_dd_percent <= 15 ? "up" : "down"} />
                <Metric label="Expectancy" value={`$${a.expectancy_value}${a.expectancy_r != null ? ` (${a.expectancy_r}R)` : ""}`} cls={a.expectancy_value > 0 ? "up" : "down"} />
                {a.monte_carlo?.runs > 0 && (
                  <>
                    <Metric label="MC: تراجع أسوأ 5%" value={`${a.monte_carlo.dd_p95_percent}%`} cls={a.monte_carlo.dd_p95_percent <= 20 ? "up" : "down"} />
                    <Metric label="MC: رصيد (أسوأ5% | وسيط | أفضل5%)" value={`$${a.monte_carlo.final_balance_p5} | $${a.monte_carlo.final_balance_median} | $${a.monte_carlo.final_balance_p95}`} />
                    <Metric label={`MC: احتمال تجاوز تراجع ${a.monte_carlo.ruin_dd_limit_percent}%`} value={`${a.monte_carlo.prob_dd_exceeds_limit}%`} cls={a.monte_carlo.prob_dd_exceeds_limit <= 5 ? "up" : "down"} />
                  </>
                )}
              </div>
            </div>
          )}

          {rr && (
            <div className="card mb" style={{ padding: 15 }}>
              <div className="bold mb">⚖️ المخاطرة/العائد</div>
              <div className="grid2">
                <Metric label="متوسط الرابحة / الخاسرة" value={`+${rr.avg_win_r}R / -${rr.avg_loss_r}R`} />
                <Metric label="Payoff" value={rr.payoff_ratio != null ? `${rr.payoff_ratio} : 1` : "—"} cls={(rr.payoff_ratio || 0) >= 2 ? "up" : ""} />
                <Metric label="عتبة التعادل ← نجاحك" value={`${rr.breakeven_win_rate}% ← ${rr.actual_win_rate}%`} cls={rr.actual_win_rate > rr.breakeven_win_rate ? "up" : "down"} />
                <Metric label="أفضل / أسوأ" value={`+${rr.best_r}R / ${rr.worst_r}R`} />
              </div>
            </div>
          )}

          {s.risk_gate && (
            <div className="card mb small" style={{ padding: 12 }}>
              🛡️ بوابة المخاطر: رفضت <strong>{s.risk_gate.trades_denied_by_risk_gate}</strong> | قلّصت بالارتباط <strong>{s.risk_gate.trades_shrunk_by_correlation}</strong> | أيام Kill Switch <strong>{s.risk_gate.daily_kill_switch_activations}</strong>
            </div>
          )}

          {/* جدول مدمج مع فلتر الأصل */}
          <div className="card" style={{ padding: 15 }}>
            <div className="row mb" style={{ gap: 8, alignItems: "center" }}>
              <div className="bold">📋 سجل الصفقات ({executed.length} منفّذة)</div>
              <select className="select" style={{ maxWidth: 200 }} value={assetView} onChange={e => setAssetView(e.target.value)}>
                <option value="ALL">📦 كل الأصول</option>
                {symbols.map(sym => <option key={sym} value={sym}>{sym}</option>)}
              </select>
            </div>
            <div style={{ overflowX: "auto", maxHeight: 420, overflowY: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 760 }}>
                <thead><tr className="muted small">
                  <th>الوقت</th><th>الأصل</th><th>الاتجاه</th><th>الدخول</th><th>SL</th><th>الخروج</th><th>$</th><th>R</th><th>النتيجة</th>
                </tr></thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i} style={{ borderTop: "1px solid var(--border)" }} className={r.outcome === "no_trade" ? "tint-neutral" : ""}>
                      <td className="ltr small muted" style={{ whiteSpace: "nowrap" }}>{r.cutoff}</td>
                      <td className="bold center">{r.symbol}</td>
                      {r.outcome === "no_trade" ? (
                        <td colSpan="7" className="muted small">🚫 {r.justification}</td>
                      ) : (
                        <>
                          <td className={`center bold ${r.direction === "صعود" ? "up" : "down"}`}>{r.direction}</td>
                          <td className="ltr center small">{r.entry}</td>
                          <td className="ltr center small down">{r.stop}</td>
                          <td className="ltr center small">{r.exit_price ?? "—"}</td>
                          <td className={`ltr center bold ${r.pnl_value > 0 ? "up" : r.pnl_value < 0 ? "down" : "muted"}`}>
                            {r.pnl_value != null ? `${r.pnl_value >= 0 ? "+" : ""}${Number(r.pnl_value).toFixed(2)}` : "—"}
                          </td>
                          <td className={`ltr center bold ${(r.r_multiple || 0) > 0 ? "up" : (r.r_multiple || 0) < 0 ? "down" : "muted"}`}>
                            {r.r_multiple != null ? `${r.r_multiple >= 0 ? "+" : ""}${r.r_multiple}R` : "—"}
                          </td>
                          <td className="center small bold">{r.outcome === "win" ? "✅" : r.outcome === "loss" ? "❌" : r.outcome === "breakeven" ? "⚖" : "⏳"}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
