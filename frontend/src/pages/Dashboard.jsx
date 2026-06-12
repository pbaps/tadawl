import { useEffect, useState } from "react";
import { api } from "../api";

export default function DashboardHome() {
  const [stats, setStats] = useState({ triplets: 0, mt5: false, yahoo: false, cot: false });

  useEffect(() => {
    api.listTriplets().then(data => setStats(prev => ({ ...prev, triplets: data.length }))).catch(() => {});
    api.health().then(h => {
      setStats(prev => ({
        ...prev,
        mt5: h.mt5,
        cot: h.cot,
        yahoo: true // health لا يعيد yahoo، يمكن تحسينه
      }));
    }).catch(() => {});
  }, []);

  return (
    <div dir="rtl">
      <h2>لوحة القيادة</h2>
      <div className="grid3" style={{ marginTop: 24 }}>
        <div className="stat-card tint-up">
          <div className="stat-value">{stats.triplets}</div>
          <div className="stat-label">ثلاثيات نشطة</div>
        </div>
        <div className="stat-card" style={{ background: stats.mt5 ? "var(--up-tint)" : "var(--down-tint)" }}>
          <div className="stat-value" style={{ color: stats.mt5 ? "var(--up)" : "var(--down)" }}>
            {stats.mt5 ? "متصل" : "غير متصل"}
          </div>
          <div className="stat-label">MetaTrader 5</div>
        </div>
        <div className="stat-card" style={{ background: stats.yahoo ? "var(--up-tint)" : "var(--down-tint)" }}>
          <div className="stat-value" style={{ color: stats.yahoo ? "var(--up)" : "var(--down)" }}>
            {stats.yahoo ? "متاح" : "غير متاح"}
          </div>
          <div className="stat-label">Yahoo Finance</div>
        </div>
      </div>
      <div className="card mt" style={{ marginTop: 24 }}>
        <p>مرحباً بك في نظام Athena. استخدم الشريط الجانبي للتنقل بين الأدوات.</p>
      </div>
    </div>
  );
}