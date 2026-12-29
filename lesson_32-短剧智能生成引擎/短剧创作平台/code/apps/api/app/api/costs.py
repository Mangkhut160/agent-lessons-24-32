from fastapi import APIRouter

from app.domain.points import ESTIMATED_POINTS
from app.schemas.common import ApiResponse, ok

router = APIRouter(tags=["cost"])


@router.get("/costs/estimates", response_model=ApiResponse[dict[str, int]])
def get_cost_estimates() -> dict:
    """返回生成前预估点数，作为前端展示的统一口径。"""

    return ok(dict(ESTIMATED_POINTS))
