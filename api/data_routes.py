from fastapi import APIRouter, Depends, Query, HTTPException
from datetime import datetime

from core.data_fetcher import DataFetcher
from core.database import Database
from api.auth_routes import get_current_user

router = APIRouter(prefix="/data", tags=["data"], dependencies=[Depends(get_current_user)])
fetcher = DataFetcher()
db = Database()

@router.get("/fetch/yahoo/{atom_id}")
def fetch_yahoo_atom(atom_id: int,
                     start: str = Query(..., description="YYYY-MM-DD"),
                     end: str = Query(..., description="YYYY-MM-DD"),
                     interval: str = '1d'):
    atom = db.fetchone("SELECT * FROM atoms WHERE id=?", (atom_id,))
    if not atom:
        raise HTTPException(404, "الذرة غير موجودة")
    data = fetcher.fetch_yahoo(atom['yahoo_ticker'], start, end, interval)
    return {"atom": atom['name'], "ticker": atom['yahoo_ticker'], "records": data}

@router.get("/fetch/mt5/{atom_id}")
def fetch_mt5_atom(atom_id: int,
                   timeframe: str = 'H1',
                   start: str = Query(...),
                   end: str = Query(...)):
    atom = db.fetchone("SELECT * FROM atoms WHERE id=?", (atom_id,))
    if not atom:
        raise HTTPException(404, "الذرة غير موجودة")
    start_dt = datetime.fromisoformat(start)
    end_dt = datetime.fromisoformat(end)
    data = fetcher.fetch_mt5(atom['mt5_symbol'], timeframe, start_dt, end_dt)
    return {"atom": atom['name'], "symbol": atom['mt5_symbol'], "records": data}

@router.get("/fetch/cot/{atom_id}")
def fetch_cot_atom(atom_id: int,
                   start: str = Query(...),
                   end: str = Query(...)):
    atom = db.fetchone("SELECT * FROM atoms WHERE id=?", (atom_id,))
    if not atom or not atom['cot_code']:
        raise HTTPException(404, "لا يوجد كود COT لهذه الذرة")
    data = fetcher.fetch_cot(atom['cot_code'], start, end)
    return {"atom": atom['name'], "cot_code": atom['cot_code'], "records": data}

@router.get("/fetch/triplet/{triplet_id}")
def fetch_triplet_data(triplet_id: int,
                       start: str = Query(...),
                       end: str = Query(...)):
    triplet = db.fetchone("""
        SELECT t.*, 
               a.name as a_name, a.yahoo_ticker as a_yahoo, a.mt5_symbol as a_mt5,
               b.name as b_name, b.yahoo_ticker as b_yahoo, b.mt5_symbol as b_mt5,
               c.name as c_name, c.yahoo_ticker as c_yahoo, c.mt5_symbol as c_mt5
        FROM triplets_v2 t
        JOIN atoms a ON t.atom_a_id = a.id
        JOIN atoms b ON t.atom_b_id = b.id
        JOIN atoms c ON t.atom_c_id = c.id
        WHERE t.id=?
    """, (triplet_id,))
    if not triplet:
        raise HTTPException(404, "الثلاثي غير موجود")

    result = {"triplet": triplet['id'], "atoms": []}
    for prefix, name in [('a', triplet['a_name']), ('b', triplet['b_name']), ('c', triplet['c_name'])]:
        yahoo_data = fetcher.fetch_yahoo(triplet[f'{prefix}_yahoo'], start, end)
        mt5_data = fetcher.fetch_mt5(triplet[f'{prefix}_mt5'], 'H1',
                                     datetime.fromisoformat(start), datetime.fromisoformat(end))
        result["atoms"].append({
            "name": name,
            "yahoo": yahoo_data,
            "mt5_h1": mt5_data
        })
    return result