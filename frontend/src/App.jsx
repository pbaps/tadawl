import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import Login from "./pages/Login";
import DashboardLayout from "./pages/DashboardLayout";
import DashboardHome from "./pages/DashboardHome";
import ScannerPage from "./pages/ScannerPage";
import LiveScreen from "./pages/LiveScreen";
import BacktestView from "./pages/BacktestView";
import DatabaseViewer from "./pages/DatabaseViewer";
import MacroDashboard from "./pages/MacroDashboard";
import DataFetch from "./pages/DataFetch";
import ProtectedRoute from "./components/ProtectedRoute";
import WaitingTrades from "./pages/WaitingTrades";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        
        {/* جميع مسارات لوحة التحكم محمية */}
        <Route path="/dashboard" element={
          <ProtectedRoute>
            <DashboardLayout />
          </ProtectedRoute>
        }>
          <Route index element={<DashboardHome />} />
          <Route path="scanner" element={<ScannerPage />} />
          <Route path="live" element={<LiveScreen />} />
          <Route path="backtest" element={<BacktestView />} />
          <Route path="database" element={<DatabaseViewer />} />
          <Route path="macro" element={<MacroDashboard />} />
          <Route path="data-fetch" element={<DataFetch />} />
            <Route path="waiting" element={<WaitingTrades />} />

        </Route>

        <Route path="*" element={<Navigate to="/login" />} />
      </Routes>
    </BrowserRouter>
  );
}