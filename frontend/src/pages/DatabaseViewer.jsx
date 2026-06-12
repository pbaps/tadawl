import { useState, useEffect } from "react";
import { api } from "../api";

const TABLES = ["connection_profiles","assets","triplets","price_data","cot_data"];

export default function DatabaseViewer() {
  const [table, setTable] = useState(TABLES[0]);
  const [rows, setRows] = useState([]);
  const [page, setPage] = useState(0);
  const limit = 30;

  const load = async () => {
    const res = await api.getTableData(table, limit, page*limit);
    setRows(res.rows);
  };

  useEffect(()=>{ load(); }, [table, page]);

  return (
    <div dir="rtl">
      <h2>عارض قاعدة البيانات</h2>
      <select className="select" value={table} onChange={e=>{setTable(e.target.value); setPage(0);}}>
        {TABLES.map(t=><option key={t} value={t}>{t}</option>)}
      </select>
      <table className="mt">
        <thead>{rows.length>0 && <tr>{Object.keys(rows[0]).map(k=><th key={k}>{k}</th>)}</tr>}</thead>
        <tbody>{rows.map((r,i)=><tr key={i}>{Object.values(r).map((v,j)=><td key={j}>{v??"—"}</td>)}</tr>)}</tbody>
      </table>
      <button onClick={()=>setPage(p=>p-1)} disabled={page===0}>السابق</button>
      <button onClick={()=>setPage(p=>p+1)}>التالي</button>
    </div>
  );
}