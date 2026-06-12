"""
مولّد تقرير الاختبار الخلفي — ينتج CSV (جدول الصفقات) وHTML (تقرير كامل
+ رسوم بيانية مضمّنة).

يغطّي (المرحلة الأولى الدقيقة):
  - القسم 1: ملخّص سريع (كل المقاييس المحسوبة بدقّة).
  - القسم 2: جدول الصفقات بالأعمدة المتاحة فعلياً.
  - القسم 4: أداء المدارس والأطر (من بيانات الصفقات).
  - القسم 5: MAE/MFE وأطول سلسلة خسائر.
  - القسم 6: مونت كارلو + تحليل حساسية مبسّط.
  - القسم 8: الرسوم الستّة الإلزامية.

الرسوم تُولَّد بـmatplotlib وتُضمَّن في HTML كصور base64 (لا ملفّات خارجية).
تنبيه: التقرير تقريبي؛ الماضي لا يضمن المستقبل.
"""
import io
import csv
import base64
import random
import statistics
from datetime import datetime

import numpy as np

# matplotlib يُستورد بكسل (lazy). نضبط متغيّراً عاماً عند أول استخدام،
# حتى لا يفشل استيراد الوحدة كلها إن لم تكن المكتبة مثبّتة.
plt = None


def _ensure_plt():
    global plt
    if plt is None:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as _plt
        plt = _plt
    return plt


def _fig_to_base64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=90, bbox_inches="tight", facecolor="#0f172a")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("ascii")


def _style(ax):
    ax.set_facecolor("#1e293b")
    ax.tick_params(colors="#e2e8f0", labelsize=8)
    for spine in ax.spines.values():
        spine.set_color("#334155")
    ax.title.set_color("#e2e8f0")
    ax.yaxis.label.set_color("#94a3b8")
    ax.xaxis.label.set_color("#94a3b8")


# ----------------------------- CSV -----------------------------
TRADE_COLUMNS = [
    ("cutoff", "تاريخ التحليل"),
    ("symbol", "الأصل"),
    ("role", "الدور"),
    ("direction", "الاتجاه"),
    ("timeframe", "الإطار"),
    ("schools", "المدارس المتلاقية"),
    ("confluence", "درجة التلاقي"),
    ("entry", "سعر الدخول"),
    ("fill_entry", "الدخول الفعلي"),
    ("stop", "وقف الخسارة"),
    ("targets_str", "الأهداف"),
    ("exit_price", "سعر الخروج"),
    ("exit_reason", "سبب الخروج"),
    ("outcome", "النتيجة"),
    ("pnl_points", "ربح/خسارة نقاط"),
    ("net", "صافي العملة"),
    ("rr_realized", "R:R محقّق"),
    ("rr_expected", "R:R متوقّع"),
    ("mae", "أقصى انحراف سلبي"),
    ("mfe", "أقصى انحراف إيجابي"),
    ("bars_to_entry", "شموع حتى الدخول"),
    ("bars_to_exit", "شموع حتى الخروج"),
    ("note", "ملاحظة"),
]


def build_csv(results: list) -> str:
    """يبني CSV لكل الصفقات. يعيد النص مع BOM ليقرأه Excel بالعربية صحيحة."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([ar for _, ar in TRADE_COLUMNS])
    for i, r in enumerate(results, 1):
        row = []
        for key, _ in TRADE_COLUMNS:
            if key == "targets_str":
                tg = r.get("targets", {}) or {}
                row.append(" / ".join(str(tg.get(k, "")) for k in ("TP1", "TP2", "TP3") if tg.get(k)))
            else:
                row.append(r.get(key, ""))
        writer.writerow(row)
    # BOM في المقدّمة ليتعرّف Excel على ترميز UTF-8 ويعرض العربية صحيحة
    return "\ufeff" + out.getvalue()


def build_xlsx_b64(results: list) -> str:
    """
    يبني ملف Excel حقيقي (.xlsx) بجدول الصفقات، بتنسيق RTL وعربية مضمونة.
    يعيد المحتوى مرمّزاً base64 (لينقله الـAPI كنصّ ثم يُحفظ ملفاً).
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "الصفقات"
    ws.sheet_view.rightToLeft = True   # اتجاه من اليمين لليسار

    headers = [ar for _, ar in TRADE_COLUMNS]
    ws.append(headers)

    # تنسيق رأس الجدول
    head_fill = PatternFill("solid", start_color="1E3A5F")
    head_font = Font(bold=True, color="FFFFFF", name="Arial", size=11)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col, _ in enumerate(headers, 1):
        c = ws.cell(row=1, column=col)
        c.fill = head_fill; c.font = head_font; c.alignment = center; c.border = border

    # الصفوف
    win_fill = PatternFill("solid", start_color="E8F5E9")
    loss_fill = PatternFill("solid", start_color="FFEBEE")
    body_font = Font(name="Arial", size=10)
    for r in results:
        row = []
        for key, _ in TRADE_COLUMNS:
            if key == "targets_str":
                tg = r.get("targets", {}) or {}
                row.append(" / ".join(str(tg.get(k, "")) for k in ("TP1", "TP2", "TP3") if tg.get(k)))
            else:
                row.append(r.get(key, ""))
        ws.append(row)
        ridx = ws.max_row
        fill = win_fill if r.get("outcome") == "win" else loss_fill if r.get("outcome") == "loss" else None
        for col in range(1, len(headers) + 1):
            c = ws.cell(row=ridx, column=col)
            c.font = body_font; c.alignment = center; c.border = border
            if fill:
                c.fill = fill

    # عرض الأعمدة
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = 16
    ws.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("ascii")


# ----------------------------- الرسوم الستّة -----------------------------
def _chart_equity_drawdown(equity):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7, 4.2), sharex=True,
                                   gridspec_kw={"height_ratios": [2, 1]})
    fig.patch.set_facecolor("#0f172a")
    x = list(range(len(equity)))
    ax1.plot(x, equity, color="#22c55e", linewidth=2)
    ax1.set_title("منحنى رأس المال")
    _style(ax1)
    # drawdown
    peak = equity[0]; dd = []
    for v in equity:
        peak = max(peak, v)
        dd.append((v - peak) / peak * 100 if peak > 0 else 0)
    ax2.fill_between(x, dd, color="#ef4444", alpha=0.6)
    ax2.set_title("الهبوط (Drawdown %)")
    _style(ax2)
    return _fig_to_base64(fig)


def _chart_underwater(equity):
    fig, ax = plt.subplots(figsize=(7, 2.6))
    fig.patch.set_facecolor("#0f172a")
    peak = equity[0]; dd = []
    for v in equity:
        peak = max(peak, v)
        dd.append((v - peak) / peak * 100 if peak > 0 else 0)
    ax.fill_between(range(len(dd)), dd, color="#3b82f6", alpha=0.5)
    ax.set_title("Underwater Plot (عمق الهبوط عبر الزمن)")
    _style(ax)
    return _fig_to_base64(fig)


def _chart_returns_hist(nets):
    fig, ax = plt.subplots(figsize=(7, 3))
    fig.patch.set_facecolor("#0f172a")
    if nets:
        ax.hist(nets, bins=min(20, max(5, len(nets))), color="#3b82f6",
                alpha=0.7, edgecolor="#0f172a")
        # منحنى طبيعي
        if len(nets) >= 2:
            mu, sd = statistics.mean(nets), statistics.pstdev(nets)
            if sd > 0:
                xs = np.linspace(min(nets), max(nets), 100)
                ys = (1 / (sd * np.sqrt(2 * np.pi))) * np.exp(-((xs - mu) ** 2) / (2 * sd ** 2))
                ys = ys * len(nets) * (max(nets) - min(nets)) / min(20, max(5, len(nets)))
                ax.plot(xs, ys, color="#f59e0b", linewidth=2)
    ax.set_title("توزيع العوائد (صافي كل صفقة)")
    _style(ax)
    return _fig_to_base64(fig)


def _chart_heatmap(results):
    # الأصل × الإطار → نسبة النجاح
    syms = sorted({r.get("symbol", "?") for r in results if r.get("activated")})
    tfs = sorted({r.get("timeframe", "?") for r in results if r.get("activated")})
    if not syms or not tfs:
        return None
    mat = np.full((len(syms), len(tfs)), np.nan)
    for si, s in enumerate(syms):
        for ti, t in enumerate(tfs):
            cell = [r for r in results if r.get("symbol") == s and r.get("timeframe") == t
                    and r["outcome"] in ("win", "loss")]
            if cell:
                w = sum(1 for r in cell if r["outcome"] == "win")
                mat[si, ti] = 100 * w / len(cell)
    fig, ax = plt.subplots(figsize=(6, 0.6 * len(syms) + 1.5))
    fig.patch.set_facecolor("#0f172a")
    im = ax.imshow(mat, cmap="RdYlGn", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(range(len(tfs))); ax.set_xticklabels(tfs)
    ax.set_yticks(range(len(syms))); ax.set_yticklabels(syms)
    for si in range(len(syms)):
        for ti in range(len(tfs)):
            if not np.isnan(mat[si, ti]):
                ax.text(ti, si, f"{mat[si, ti]:.0f}%", ha="center", va="center",
                        color="#0f172a", fontsize=9, fontweight="bold")
    ax.set_title("نسبة النجاح: الأصل × الإطار")
    _style(ax)
    fig.colorbar(im, ax=ax, shrink=0.7)
    return _fig_to_base64(fig)


def _chart_best_worst(results):
    trades = [r for r in results if r.get("net") is not None]
    if not trades:
        return None
    trades_sorted = sorted(trades, key=lambda r: r["net"])
    worst = trades_sorted[:10]
    best = trades_sorted[-10:][::-1]
    combined = best + worst
    labels = [f"{r.get('symbol','?')[:6]}@{str(r.get('cutoff',''))[:10]}" for r in combined]
    vals = [r["net"] for r in combined]
    colors = ["#22c55e" if v >= 0 else "#ef4444" for v in vals]
    fig, ax = plt.subplots(figsize=(7, max(3, 0.3 * len(combined))))
    fig.patch.set_facecolor("#0f172a")
    ax.barh(range(len(vals)), vals, color=colors)
    ax.set_yticks(range(len(labels))); ax.set_yticklabels(labels, fontsize=7)
    ax.set_title("أفضل وأسوأ الصفقات (صافي)")
    ax.invert_yaxis()
    _style(ax)
    return _fig_to_base64(fig)


def _chart_mae_mfe(results):
    trades = [r for r in results if r.get("mae") is not None and r.get("mfe") is not None
              and r["outcome"] in ("win", "loss")]
    if not trades:
        return None
    fig, ax = plt.subplots(figsize=(6, 4))
    fig.patch.set_facecolor("#0f172a")
    for r in trades:
        color = "#22c55e" if r["outcome"] == "win" else "#ef4444"
        ax.scatter(r["mae"], r["mfe"], c=color, alpha=0.7, s=40)
    ax.set_xlabel("MAE (انحراف سلبي)")
    ax.set_ylabel("MFE (انحراف إيجابي)")
    ax.set_title("مبعثر MAE مقابل MFE (أخضر=ربح، أحمر=خسارة)")
    _style(ax)
    return _fig_to_base64(fig)


# ----------------------------- مونت كارلو والحساسية -----------------------------
def monte_carlo(results, initial=10000.0, runs=1000):
    """
    إعادة ترتيب عشوائي للصفقات لقياس حساسية النتيجة للتسلسل.
    نستخدم العائد النسبي المركّب على رأس المال المتحرّك (وليس جمع أرقام ثابتة)،
    حتى يظهر تشتّت حقيقي — لأن أثر الصفقة يعتمد على رأس المال وقتها.
    """
    nets = [r["net"] for r in results if r.get("net") is not None]
    if len(nets) < 2:
        return None
    # نحوّل كل صافٍ إلى نسبة من رأس المال الأوّلي (تقدير لحجم المخاطرة الثابت)
    returns, dds = [], []
    for _ in range(runs):
        shuffled = random.sample(nets, len(nets))
        eq = initial
        peak = initial
        mdd = 0.0
        for net in shuffled:
            # العائد النسبي يُطبّق على رأس المال الحالي (تركيب)
            pct = net / initial
            eq = eq * (1 + pct)
            peak = max(peak, eq)
            mdd = max(mdd, (peak - eq) / peak * 100 if peak > 0 else 0)
        returns.append((eq - initial) / initial * 100)
        dds.append(mdd)
    returns.sort()
    return {
        "runs": runs,
        "return_mean": round(statistics.mean(returns), 2),
        "return_p5": round(returns[int(0.05 * runs)], 2),
        "return_p95": round(returns[int(0.95 * runs)], 2),
        "maxdd_mean": round(statistics.mean(dds), 2),
        "maxdd_worst": round(max(dds), 2),
    }


def sensitivity(results, base_stats):
    """تحليل حساسية مبسّط: تأثير ±10% على صافي الأرباح (محاكاة تكلفة)."""
    nets = [r["net"] for r in results if r.get("net") is not None]
    if not nets:
        return None
    base = sum(nets)
    out = []
    for label, factor in [("−10% تكاليف", 1.10), ("الأساس", 1.0), ("+10% تكاليف", 0.90)]:
        # تقريب: زيادة التكاليف تقلّل صافي كل صفقة نسبياً
        adj = sum(n * factor if n > 0 else n / factor for n in nets)
        out.append({"scenario": label, "total_net": round(adj, 2),
                    "delta_pct": round((adj - base) / abs(base) * 100, 1) if base else 0})
    return out


# ----------------------------- بناء HTML -----------------------------
def build_html(results, stats, meta):
    """يبني تقرير HTML كاملاً بالرسوم والأقسام."""
    _ensure_plt()   # يحمّل matplotlib عند الحاجة فقط
    nets = [r["net"] for r in results if r.get("net") is not None]
    equity = stats.get("equity_curve", [stats.get("initial_capital", 10000)])

    # الرسوم
    charts = {}
    try:
        charts["equity"] = _chart_equity_drawdown(equity)
        charts["underwater"] = _chart_underwater(equity)
        charts["returns"] = _chart_returns_hist(nets)
        charts["heatmap"] = _chart_heatmap(results)
        charts["bestworst"] = _chart_best_worst(results)
        charts["maemfe"] = _chart_mae_mfe(results)
    except Exception:  # noqa: BLE001
        pass

    mc = monte_carlo(results, stats.get("initial_capital", 10000))
    sens = sensitivity(results, stats)

    # أداء المدارس والأطر (القسم 4)
    def perf_by(key):
        groups = {}
        for r in results:
            if r["outcome"] not in ("win", "loss"):
                continue
            k = r.get(key, "—") or "—"
            groups.setdefault(k, {"w": 0, "l": 0})
            groups[k]["w" if r["outcome"] == "win" else "l"] += 1
        rows = []
        for k, v in sorted(groups.items()):
            total = v["w"] + v["l"]
            wr = round(100 * v["w"] / total, 1) if total else 0
            rows.append((k, total, v["w"], v["l"], wr))
        return rows

    tf_perf = perf_by("timeframe")
    school_perf = perf_by("schools")

    def stat_card(label, value, color="#e2e8f0"):
        return f'<div class="sc"><div class="scv" style="color:{color}">{value}</div><div class="scl">{label}</div></div>'

    def img(b64, title):
        if not b64:
            return f'<p class="muted">— لا تتوفّر بيانات كافية لرسم: {title}</p>'
        return f'<div class="chart"><img src="data:image/png;base64,{b64}" alt="{title}"/></div>'

    # جدول الصفقات
    trade_rows = ""
    for i, r in enumerate(results, 1):
        if not r.get("activated") and r.get("outcome") not in ("win", "loss", "open"):
            continue
        oc = {"win": ("ربح", "#22c55e"), "loss": ("خسارة", "#ef4444"),
              "open": ("مفتوحة", "#f59e0b")}.get(r.get("outcome"), ("—", "#94a3b8"))
        tg = r.get("targets", {}) or {}
        tps = " / ".join(str(tg.get(k, "")) for k in ("TP1", "TP2", "TP3") if tg.get(k))
        trade_rows += f"""<tr>
          <td>{i}</td><td style="color:{oc[1]}">{oc[0]}</td>
          <td>{r.get('symbol','—')}</td><td>{r.get('direction','—')}</td>
          <td>{r.get('entry','—')}</td><td>{r.get('stop','—')}</td>
          <td>{tps or '—'}</td><td>{r.get('exit_price','—')}</td>
          <td>{r.get('exit_reason','—')}</td>
          <td>{r.get('net','—')}</td><td>{r.get('rr_realized','—')}</td>
          <td>{r.get('mae','—')}</td><td>{r.get('mfe','—')}</td>
          <td style="color:#94a3b8;font-size:11px">{r.get('cutoff','—')}</td>
        </tr>"""

    pf = stats.get("profit_factor")
    pf_disp = (str(pf) if pf is not None else "—")
    if pf is not None and not stats.get("pf_reliable", True):
        pf_disp = f"{pf} ⚠"
    sample_warn = ""
    if stats.get("small_sample"):
        sample_warn = ('<div class="warn">📉 <b>تنبيه العيّنة الصغيرة:</b> عدد الصفقات '
                       f'({stats.get("activated",0)}) أقل من 10 — المقاييس (خصوصاً Profit '
                       'Factor ونسبة شارب ومونت كارلو) غير موثوقة إحصائياً وقد تكون مضلّلة. '
                       'وسّع الفترة أو زِد النقاط للحصول على عيّنة ذات دلالة.</div>')
    html = f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8">
<title>تقرير الاختبار الخلفي</title>
<style>
  body{{font-family:'Segoe UI',Tahoma,sans-serif;background:#0f172a;color:#e2e8f0;padding:24px;line-height:1.7}}
  h1{{font-size:24px}} h2{{font-size:19px;border-bottom:2px solid #334155;padding-bottom:6px;margin-top:32px}}
  .muted{{color:#94a3b8;font-size:13px}}
  .cards{{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}}
  .sc{{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:12px 16px;text-align:center;min-width:120px;flex:1}}
  .scv{{font-size:22px;font-weight:700}} .scl{{font-size:12px;color:#94a3b8;margin-top:4px}}
  table{{width:100%;border-collapse:collapse;font-size:12px;margin-top:10px}}
  th{{color:#94a3b8;text-align:right;padding:6px;border-bottom:1px solid #334155}}
  td{{padding:6px;border-bottom:1px solid #1e293b;text-align:right}}
  .chart{{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:10px;margin:10px 0;text-align:center}}
  .chart img{{max-width:100%}}
  .warn{{background:#3a2e12;border:1px solid #f59e0b;border-radius:8px;padding:10px;font-size:13px;margin:16px 0}}
  .grid2{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}
</style></head><body>
<h1>📊 تقرير الاختبار الخلفي — منظومة أثينا</h1>
<p class="muted">أُنشئ في {datetime.now().strftime('%Y-%m-%d %H:%M')} · الثلاثية: {meta.get('symbols','')} · الإطار: {meta.get('timeframe','')} · الفترة: {meta.get('start','')} ← {meta.get('end','')}</p>
<div class="warn">⚠ تنبيه: هذا التقرير تقريبي — محاكاة بقمم/قيعان الشموع مع نمذجة للسبريد والعمولة والانزلاق، لكنه لا يطابق التنفيذ الحقيقي تماماً. نتائج الماضي لا تضمن المستقبل. أداة لتقييم نسبي لجودة المنطق فقط.</div>

<h2>① الملخّص السريع</h2>
{sample_warn}
<div class="cards">
  {stat_card("العائد الكلي", f"{stats.get('total_return',0)}%", "#22c55e" if stats.get('total_return',0)>=0 else "#ef4444")}
  {stat_card("نسبة النجاح", f"{stats.get('win_rate',0)}%")}
  {stat_card("Profit Factor", pf_disp)}
  {stat_card("أقصى هبوط", f"{stats.get('max_drawdown',0)}%", "#ef4444")}
  {stat_card("نسبة شارب", stats.get('sharpe') if stats.get('sharpe') is not None else "—")}
  {stat_card("عدد الصفقات", stats.get('activated',0))}
</div>
<div class="cards">
  {stat_card("رأس المال الأول", stats.get('initial_capital',0))}
  {stat_card("رأس المال الأخير", stats.get('final_capital',0))}
  {stat_card("رابحة", stats.get('wins',0), "#22c55e")}
  {stat_card("خاسرة", stats.get('losses',0), "#ef4444")}
  {stat_card("أطول سلسلة خسائر", stats.get('max_losing_streak',0))}
  {stat_card("سبب الخروج الأكثر", stats.get('top_exit_reason','—'))}
</div>

<h2>② جدول الصفقات</h2>
<table><thead><tr>
  <th>#</th><th>النتيجة</th><th>الأصل</th><th>الاتجاه</th><th>الدخول</th><th>الوقف</th>
  <th>الأهداف</th><th>الخروج</th><th>سبب الخروج</th><th>صافي</th><th>R:R</th>
  <th>MAE</th><th>MFE</th><th>تاريخ التحليل</th>
</tr></thead><tbody>{trade_rows or '<tr><td colspan="14" class="muted">لا صفقات مفعّلة</td></tr>'}</tbody></table>

<h2>④ أداء المدارس والأطر الزمنية</h2>
<div class="grid2">
  <div><h3 class="muted">حسب الإطار الزمني</h3><table><thead><tr><th>الإطار</th><th>صفقات</th><th>ربح</th><th>خسارة</th><th>نجاح%</th></tr></thead><tbody>
    {''.join(f'<tr><td>{k}</td><td>{t}</td><td>{w}</td><td>{l}</td><td>{wr}%</td></tr>' for k,t,w,l,wr in tf_perf) or '<tr><td colspan=5 class=muted>—</td></tr>'}
  </tbody></table></div>
  <div><h3 class="muted">حسب المدارس المتلاقية</h3><table><thead><tr><th>المدارس</th><th>صفقات</th><th>ربح</th><th>خسارة</th><th>نجاح%</th></tr></thead><tbody>
    {''.join(f'<tr><td>{k}</td><td>{t}</td><td>{w}</td><td>{l}</td><td>{wr}%</td></tr>' for k,t,w,l,wr in school_perf) or '<tr><td colspan=5 class=muted>—</td></tr>'}
  </tbody></table></div>
</div>

<h2>⑤ المخاطر وسلوك الصفقة</h2>
{img(charts.get('maemfe'), 'MAE/MFE')}
<p class="muted">أطول سلسلة خسائر متتالية: {stats.get('max_losing_streak',0)} صفقات.</p>

<h2>⑥ اختبارات المتانة</h2>
{('<p>مونت كارلو ('+str(mc['runs'])+' محاكاة): متوسّط العائد <b>'+str(mc['return_mean'])+'%</b> (المدى 5%–95%: '+str(mc['return_p5'])+'% إلى '+str(mc['return_p95'])+'%) · متوسّط أقصى هبوط <b>'+str(mc['maxdd_mean'])+'%</b> (الأسوأ '+str(mc['maxdd_worst'])+'%).</p>') if mc else '<p class="muted">— لا تكفي الصفقات لمونت كارلو.</p>'}
{('<table><thead><tr><th>السيناريو</th><th>إجمالي الصافي</th><th>التغيّر</th></tr></thead><tbody>'+''.join(f'<tr><td>{s["scenario"]}</td><td>{s["total_net"]}</td><td>{s["delta_pct"]}%</td></tr>' for s in sens)+'</tbody></table>') if sens else ''}

<h2>⑧ الرسوم البيانية</h2>
{img(charts.get('equity'), 'منحنى رأس المال والهبوط')}
{img(charts.get('underwater'), 'Underwater')}
{img(charts.get('returns'), 'توزيع العوائد')}
{img(charts.get('heatmap'), 'Heatmap')}
{img(charts.get('bestworst'), 'أفضل وأسوأ الصفقات')}

<p class="muted" style="margin-top:30px">الافتراض المتحفّظ: عند لمس الوقف والهدف في الشمعة نفسها يُحتسب الوقف أولاً. لا توجد بيانات مستقبلية في التحليل (No Look-ahead).</p>
</body></html>"""
    return html
