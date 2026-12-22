import secrets

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src import settings
from src.api.deps import get_optional_user, get_provider
from src.db import get_session
from src.embedding import EmbeddingProvider
from src.models import Embedding, User

router = APIRouter(tags=['health'])

REQUIRED_INDEXES = ('ix_embeddings_hnsw', 'ix_chunks_content_trgm')


@router.get('/health')
async def health(response: Response, deep: bool = False, session: AsyncSession = Depends(get_session),
                 provider: EmbeddingProvider = Depends(get_provider),
                 user: User | None = Depends(get_optional_user), x_api_key: str | None = Header(default=None)):
    """公開：只回 status（資料庫無法連線時 503），給負載平衡 / 監控用。
    管理員登入或帶管理用 X-API-Key：另外回傳 problems、checks；deep=true 時測試 Embedding 服務連線。"""
    privileged = (user is not None and user.role == 'admin') or bool(
        settings.API_KEY and x_api_key and secrets.compare_digest(x_api_key, settings.API_KEY))
    deep = deep and privileged                  # 訪客不能觸發對 Embedding 服務的請求
    checks: dict = {}
    problems: list[str] = []
    try:
        await session.execute(text('SELECT 1'))
        checks['database'] = 'ok'
        ext = dict((await session.execute(text(
            "SELECT extname, extversion FROM pg_extension WHERE extname IN ('vector', 'pg_trgm')"))).all())
        checks['extensions'] = ext
        for name in ('vector', 'pg_trgm'):
            if name not in ext:
                problems.append(f'extension_missing:{name}')
        idx = set((await session.execute(text(
            'SELECT indexname FROM pg_indexes WHERE indexname = ANY(:names)'),
            {'names': list(REQUIRED_INDEXES)})).scalars())
        checks['indexes'] = sorted(idx)
        problems += [f'index_missing:{i}' for i in REQUIRED_INDEXES if i not in idx]
        models = list((await session.execute(select(Embedding.model_name).distinct())).scalars())
        checks['embedding_models_in_db'] = models
        if any(m != provider.model_name for m in models):
            problems.append('embedding_model_mismatch')
    except Exception as e:  # noqa: BLE001
        checks['database'] = f'error: {type(e).__name__}'
        problems.append('database_unavailable')

    checks['embedding'] = {'provider': provider.name, 'model': provider.model_name, 'dim': provider.dim}
    if deep:
        ok = await provider.ping()
        checks['embedding']['reachable'] = ok
        if not ok:
            problems.append('embedding_unreachable')

    if 'database_unavailable' in problems:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    result = {'status': 'ok' if not problems else 'degraded'}
    if privileged:                              # 版本、索引、模型等內部資訊只給管理員
        result |= {'problems': problems, 'checks': checks}
    return result
