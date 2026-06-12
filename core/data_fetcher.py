"""
جلب البيانات من Yahoo Finance و MetaTrader 5 و CFTC COT.
"""
import yfinance as yf
import pandas as pd
from datetime import datetime
import MetaTrader5 as mt5

def _tf_map(tf_str: str):
    """تحويل نص الإطار الزمني إلى ثابت MT5"""
    mapping = {
        'M1': mt5.TIMEFRAME_M1,
        'M5': mt5.TIMEFRAME_M5,
        'M15': mt5.TIMEFRAME_M15,
        'H1': mt5.TIMEFRAME_H1,
        'H4': mt5.TIMEFRAME_H4,
        'D1': mt5.TIMEFRAME_D1,
        'W1': mt5.TIMEFRAME_W1,
        'MN1': mt5.TIMEFRAME_MN1,
    }
    return mapping.get(tf_str, mt5.TIMEFRAME_H1)

class DataFetcher:
    def fetch_yahoo(self, ticker: str, start: str, end: str, interval='1d'):
        """جلب بيانات الأسعار من Yahoo Finance"""
        df = yf.download(ticker, start=start, end=end, interval=interval, progress=False)
        if df.empty:
            return None
        return df.reset_index().to_dict(orient='records')

    def fetch_mt5(self, symbol: str, timeframe: str, start: datetime, end: datetime):
        """جلب أشرطة الأسعار من MetaTrader 5"""
        if not mt5.initialize():
            return None
        tf = _tf_map(timeframe)
        rates = mt5.copy_rates_range(symbol, tf, start, end)
        if rates is None or len(rates) == 0:
            return None
        df = pd.DataFrame(rates)
        df['time'] = pd.to_datetime(df['time'], unit='s')
        return df.to_dict(orient='records')

    def fetch_cot(self, cot_code: str, start: str, end: str):
        """جلب بيانات COT من تقارير CFTC باستخدام مكتبة cot_reports"""
        try:
            from cot_reports import cot_year
            dfs = []
            start_year = int(start[:4])
            end_year = int(end[:4])
            for year in range(start_year, end_year + 1):
                df = cot_year(year, cot_code)
                if df is not None and not df.empty:
                    dfs.append(df)
            if not dfs:
                return []
            full = pd.concat(dfs)
            full['date'] = pd.to_datetime(full['date'])
            mask = (full['date'] >= start) & (full['date'] <= end)
            return full[mask].to_dict(orient='records')
        except Exception as e:
            print(f"خطأ في جلب COT: {e}")
            return []