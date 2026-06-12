import requests
res = requests.post("http://127.0.0.1:8000/api/triplets",
    json={"timeframe":"D1", "bars":250, "top_n":40, "threshold":0.5, "primary":"spearman"})
data = res.json()
print("الأصول المستخدمة في الثلاثيات:")
for a in data['assets']:
    print(a['symbol'], a['category'], a.get('volatility'))