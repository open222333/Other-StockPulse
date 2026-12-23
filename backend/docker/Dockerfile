FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 先安裝依賴（利用 layer cache）；依鎖定檔安裝，每次建置版本一致
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock

COPY . .

# 以非 root 使用者執行
RUN useradd -m -u 1001 appuser \
    && chmod +x docker/entrypoint.sh \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
ENTRYPOINT ["docker/entrypoint.sh"]
# --proxy-headers：信任 FORWARDED_ALLOW_IPS（docker-compose 設定）送來的 X-Forwarded-For，公開端點的速率限制才能取得真實 IP
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
