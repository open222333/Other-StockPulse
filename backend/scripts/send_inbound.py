"""以簽章推送資料到 StockPulse（inbound webhook）。可直接使用，或複製 push() 到自己的爬蟲。

python -m scripts.send_inbound --url http://localhost:8000/api/v1/webhooks/inbound/src_xxx \
    --type document.upsert --data '{"external_id": "n1", "title": "標題", "content": "內容"}'
金鑰用環境變數 STOCKPULSE_INBOUND_SECRET 提供（不要寫在指令裡，會留在 shell 歷史）。
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
import time
import uuid

import httpx


def push(url: str, secret: str, type_: str, data: dict, delivery_id: str | None = None) -> httpx.Response:
    """delivery_id 每筆資料固定一個（例如「來源-文章編號」），失敗重送時用同一個，StockPulse 才能去重。"""
    body = json.dumps({'type': type_, 'data': data}, ensure_ascii=False, separators=(',', ':')).encode()
    ts = str(int(time.time()))
    sig = 'sha256=' + hmac.new(secret.encode(), f'{ts}.'.encode() + body, hashlib.sha256).hexdigest()
    return httpx.post(url, content=body, timeout=30, headers={
        'Content-Type': 'application/json',
        'X-StockPulse-Delivery': delivery_id or str(uuid.uuid4()),
        'X-StockPulse-Timestamp': ts,
        'X-StockPulse-Signature': sig,
    })


def main() -> None:
    p = argparse.ArgumentParser(prog='python -m scripts.send_inbound')
    p.add_argument('--url', required=True)
    p.add_argument('--type', required=True)
    p.add_argument('--data', required=True, help='JSON 物件')
    p.add_argument('--delivery-id')
    a = p.parse_args()
    secret = os.environ.get('STOCKPULSE_INBOUND_SECRET') or sys.exit('請設定 STOCKPULSE_INBOUND_SECRET')
    r = push(a.url, secret, a.type, json.loads(a.data), a.delivery_id)
    print(r.status_code, r.text)
    sys.exit(0 if r.is_success else 1)


if __name__ == '__main__':
    main()
