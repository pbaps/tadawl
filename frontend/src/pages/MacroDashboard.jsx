import { useEffect, useState } from "react";
import { api } from "../api";

export default function MacroDashboard() {
  const [macro, setMacro] = useState(null);

  useEffect(() => {
    api.fetchData({ symbols:["EURUSD"], timeframes:["D1"], weeks:1, fetch_cot:false })
      .then(r => setMacro(r.macro))
      .catch(()=>{});
  }, []);

  return (
    <div dir="rtl">
      <h2>المؤشرات الكلية</h2>
      {macro ? Object.entries(macro).map(([k,v])=><div key={k} className="card"><strong>{k}:</strong> {v}</div>) : <p>جاري التحميل...</p>}
    </div>
  );
}