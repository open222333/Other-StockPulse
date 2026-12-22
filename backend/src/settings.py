"""集中讀取設定（環境變數 > conf/config.ini > 預設值）。"""
from urllib.parse import quote_plus

from src import get_bool, get_int, get_setting

POSTGRES_HOST = get_setting('DATABASE', 'POSTGRES_HOST', 'db')
POSTGRES_PORT = get_int('DATABASE', 'POSTGRES_PORT', 5432)
POSTGRES_USER = get_setting('DATABASE', 'POSTGRES_USER', 'postgres')
POSTGRES_PASSWORD = get_setting('DATABASE', 'POSTGRES_PASSWORD', '')
POSTGRES_DB = get_setting('DATABASE', 'POSTGRES_DB', 'stockpulse')

# 完整連線字串（優先於上面各欄位），例如測試用
DATABASE_URL = get_setting('DATABASE', 'DATABASE_URL', '') or (
    f'postgresql+asyncpg://{quote_plus(POSTGRES_USER)}:{quote_plus(POSTGRES_PASSWORD)}'
    f'@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}'
)

EMBEDDING_PROVIDER = get_setting('EMBEDDING', 'EMBEDDING_PROVIDER', 'ollama')   # ollama / openai_compat / hash
EMBEDDING_BASE_URL = get_setting('EMBEDDING', 'EMBEDDING_BASE_URL', 'http://ollama:11434')
EMBEDDING_API_KEY = get_setting('EMBEDDING', 'EMBEDDING_API_KEY', '')
EMBEDDING_MODEL = get_setting('EMBEDDING', 'EMBEDDING_MODEL', 'nomic-embed-text')
EMBEDDING_DIM = get_int('EMBEDDING', 'EMBEDDING_DIM', 768)
EMBEDDING_BATCH_SIZE = get_int('EMBEDDING', 'EMBEDDING_BATCH_SIZE', 32)
EMBEDDING_TIMEOUT = get_int('EMBEDDING', 'EMBEDDING_TIMEOUT', 60)

CHUNK_SIZE = get_int('INGEST', 'CHUNK_SIZE', 800)
CHUNK_OVERLAP = get_int('INGEST', 'CHUNK_OVERLAP', 100)

SEARCH_DEFAULT_MODE = get_setting('SEARCH', 'SEARCH_DEFAULT_MODE', 'hybrid')
SEARCH_CANDIDATES = get_int('SEARCH', 'SEARCH_CANDIDATES', 20)       # hybrid 每種搜尋取前 N 名再合併
SEARCH_RRF_K = get_int('SEARCH', 'SEARCH_RRF_K', 60)
HNSW_EF_SEARCH = get_int('SEARCH', 'HNSW_EF_SEARCH', 100)
HNSW_ITERATIVE_SCAN = get_bool('SEARCH', 'HNSW_ITERATIVE_SCAN', True)  # pgvector 0.8+ 才會啟用

# 內部匯入用金鑰（爬蟲 / 腳本呼叫管理端點時帶 X-API-Key）；留空 = 只接受管理員登入
API_KEY = get_setting('API', 'API_KEY', '')

# ── 會員登入（JWT）──
# 正式環境必填（openssl rand -hex 32）；留空時啟動自動產生，重啟後所有登入失效
JWT_SECRET = get_setting('AUTH', 'JWT_SECRET', '')
JWT_EXPIRE_MINUTES = get_int('AUTH', 'JWT_EXPIRE_MINUTES', 60 * 24 * 7)
ALLOW_REGISTRATION = get_bool('AUTH', 'ALLOW_REGISTRATION', True)   # 開放一般會員自行註冊
# 防暴力破解（0 = 不限制）：時間窗內的失敗次數上限
AUTH_THROTTLE_WINDOW_SECONDS = get_int('AUTH', 'AUTH_THROTTLE_WINDOW_SECONDS', 900)
AUTH_LOGIN_MAX_FAILURES = get_int('AUTH', 'AUTH_LOGIN_MAX_FAILURES', 5)                # 同 IP + 同帳號
AUTH_LOGIN_IP_MAX_FAILURES = get_int('AUTH', 'AUTH_LOGIN_IP_MAX_FAILURES', 20)         # 同 IP（任何帳號）
AUTH_LOGIN_ACCOUNT_MAX_FAILURES = get_int('AUTH', 'AUTH_LOGIN_ACCOUNT_MAX_FAILURES', 20)  # 同帳號（任何 IP）
AUTH_REGISTER_PER_IP_PER_HOUR = get_int('AUTH', 'AUTH_REGISTER_PER_IP_PER_HOUR', 5)
LOG_LEVEL = get_setting('LOG', 'LOG_LEVEL', 'INFO')

# ── Webhook ──
WEBHOOK_WORKER_ENABLED = get_bool('WEBHOOK', 'WEBHOOK_WORKER_ENABLED', True)   # API 行程內執行送出 worker
WEBHOOK_POLL_SECONDS = get_int('WEBHOOK', 'WEBHOOK_POLL_SECONDS', 5)
WEBHOOK_TIMEOUT = get_int('WEBHOOK', 'WEBHOOK_TIMEOUT', 10)                     # 每次送出逾時（秒）
WEBHOOK_MAX_PER_USER = get_int('WEBHOOK', 'WEBHOOK_MAX_PER_USER', 5)
WEBHOOK_DISABLE_AFTER_FAILURES = get_int('WEBHOOK', 'WEBHOOK_DISABLE_AFTER_FAILURES', 20)  # 連續失敗幾次自動停用
# 僅限本機開發：允許送到 localhost / 內網 / http（正式環境務必 false，避免 SSRF）
WEBHOOK_ALLOW_PRIVATE_URLS = get_bool('WEBHOOK', 'WEBHOOK_ALLOW_PRIVATE_URLS', False)
INBOUND_MAX_BODY_BYTES = get_int('WEBHOOK', 'INBOUND_MAX_BODY_BYTES', 1_000_000)
INBOUND_TOLERANCE_SECONDS = get_int('WEBHOOK', 'INBOUND_TOLERANCE_SECONDS', 300)  # 簽章時間戳容許誤差
WEBHOOK_TEST_PER_MINUTE = get_int('WEBHOOK', 'WEBHOOK_TEST_PER_MINUTE', 5)       # 每個 webhook 每分鐘測試推送上限
WEBHOOK_DELIVERY_RETENTION_DAYS = get_int('WEBHOOK', 'WEBHOOK_DELIVERY_RETENTION_DAYS', 30)  # 送出紀錄保留天數；0 = 不刪
INBOUND_EVENT_RETENTION_DAYS = get_int('WEBHOOK', 'INBOUND_EVENT_RETENTION_DAYS', 30)        # 收件紀錄保留天數；0 = 不刪

# ── 爬蟲 / 排程 ──
SCHEDULER_ENABLED = get_bool('CRAWLER', 'SCHEDULER_ENABLED', True)          # API 行程內執行排程
CRAWLER_USER_AGENT = get_setting('CRAWLER', 'CRAWLER_USER_AGENT',
                                 'StockPulse/0.1 (+https://github.com/open222333/Other-StockPulse)')
CRAWLER_MIN_INTERVAL_SECONDS = float(get_setting('CRAWLER', 'CRAWLER_MIN_INTERVAL_SECONDS', '2'))  # 同一主機請求間隔
CRAWLER_MAX_RETRIES = get_int('CRAWLER', 'CRAWLER_MAX_RETRIES', 3)
CRAWLER_BACKOFF_SECONDS = float(get_setting('CRAWLER', 'CRAWLER_BACKOFF_SECONDS', '5'))  # 第 n 次重試等 5×2^(n-1) 秒
CRAWLER_TIMEOUT = get_int('CRAWLER', 'CRAWLER_TIMEOUT', 30)
CRAWLER_RESPECT_ROBOTS = get_bool('CRAWLER', 'CRAWLER_RESPECT_ROBOTS', True)
CRAWLER_RUN_RETENTION_DAYS = get_int('CRAWLER', 'CRAWLER_RUN_RETENTION_DAYS', 90)   # 執行紀錄保留天數；0 = 不刪

# ── 公開端點 ──
PUBLIC_RATE_LIMIT_PER_MINUTE = get_int('PUBLIC', 'PUBLIC_RATE_LIMIT_PER_MINUTE', 120)  # 每個 IP；0 = 不限制
PUBLIC_CACHE_SECONDS = get_int('PUBLIC', 'PUBLIC_CACHE_SECONDS', 60)                   # Cache-Control max-age
# 唯讀 API key（逗號分隔，可多把）：只免除公開端點的速率限制，不能呼叫管理 / 匯入端點。給 PFT 等外部程式用。
# 可寫成「名稱:金鑰」方便辨識，例如 pft:xxxx；比對時用整段字串
PUBLIC_API_KEYS = [k.strip() for k in get_setting('PUBLIC', 'PUBLIC_API_KEYS', '').split(',') if k.strip()]

# ── 會員 ──
WATCHLIST_MAX = get_int('MEMBER', 'WATCHLIST_MAX', 100)   # 每位會員自選股上限
