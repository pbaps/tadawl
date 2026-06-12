import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

export default function DashboardLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const isActive = (path) => location.pathname.includes(path) ? "active" : "";

  const logout = () => {
    localStorage.removeItem("token");
    navigate("/login");
  };

  return (
    <div className="dashboard-layout">
      <aside className="sidebar">
        <h2>Athena</h2>
        <nav>
          <Link to="/dashboard" className={location.pathname === "/dashboard" ? "active" : ""}>🏠 الرئيسية</Link>
          <Link to="/dashboard/scanner" className={isActive("/scanner")}>🔍 الماسح الآلي</Link>
          <Link to="/dashboard/live" className={isActive("/live")}>📡 الشاشة الحية</Link>
          <Link to="/dashboard/backtest" className={isActive("/backtest")}>🔬 الاختبار الخلفي</Link>
          <Link to="/dashboard/database" className={isActive("/database")}>🗄️ عارض البيانات</Link>
          <Link to="/dashboard/macro" className={isActive("/macro")}>🌐 المؤشرات الكلية</Link>
          <Link to="/dashboard/data-fetch" className={isActive("/data-fetch")}>⬇️ جلب البيانات</Link>
          <Link to="/dashboard/waiting" className={isActive("/waiting")}>⏳ الصفقات المنتظرة</Link>
        </nav>
        <div style={{ position: "absolute", bottom: 20, right: 10, left: 10 }}>
          <button className="btn btn-ghost" style={{ width: "100%" }} onClick={logout}>تسجيل الخروج</button>
        </div>
      </aside>
      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}