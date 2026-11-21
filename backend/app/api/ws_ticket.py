"""WS 连接票据换发（§2.4.1）：Bearer JWT 换一次性短时票据。

浏览器 WebSocket 无法携带 Authorization 头，握手凭据改走 ?ticket= 查询参数：
本端点在校验长期 JWT 后签发短时票据（默认 60 秒、用后即焚、Redis 只存哈希），
长期凭据不落 URL、不进访问日志。
"""
from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.schemas.api import WsTicketResponse
from app.services.ws_tickets import issue_ticket

router = APIRouter(tags=["ws"])


@router.post("/ws/ticket", response_model=WsTicketResponse)
async def create_ws_ticket(user: CurrentUser) -> WsTicketResponse:
    ticket = await issue_ticket(user.user_id)
    return WsTicketResponse(ticket=ticket, expires_in=max(1, get_settings().ws_ticket_ttl_s))
