"""
User tools: get_user_addresses, get_user_profile.
Cho phép AI Agent tra cứu địa chỉ đã lưu của tài khoản để xác nhận với người dùng.
"""

from typing import Any, Dict
from app.clients.auth_service_client import AuthServiceClient
from app.config import settings
from app.session.models import SessionState

GET_USER_ADDRESSES_SCHEMA = {
    "name": "get_user_addresses",
    "description": "Lấy danh sách các địa chỉ giao hàng đã lưu trong tài khoản của người dùng (nếu đã đăng nhập).",
    "input_schema": {
        "type": "object",
        "properties": {},
    },
}

async def handle_get_user_addresses(tool_input: Dict[str, Any], state: SessionState) -> Dict[str, Any]:
    auth_client = AuthServiceClient(base_url=settings.auth_service_url, jwt=state.user_jwt)
    addresses = await auth_client.get_user_addresses()
    formatted = []
    saved = []
    for a in addresses:
        text = a.get("addressLine") or a.get("fullAddress") or ""
        formatted.append({
            "id": a.get("id"),
            "address": text,
            "is_default": a.get("isDefault", False),
        })
        saved.append({
            "id": a.get("id"),
            "address": text,
            "is_default": bool(a.get("isDefault", False)),
            "latitude": a.get("latitude"),
            "longitude": a.get("longitude"),
        })
    state.saved_addresses = saved
    return {"addresses": formatted, "count": len(formatted)}


def _norm(t: str) -> str:
    return " ".join(str(t or "").lower().replace(",", " ").split())


async def resolve_delivery_address(state: SessionState, raw: Any) -> Dict[str, Any]:
    """
    Chuyển địa chỉ (chuỗi do AI truyền / dict) thành Map có latitude/longitude nếu khớp
    địa chỉ đã lưu của user → backend tính phí ship đúng theo km.
    Không khớp được → giữ nguyên chuỗi (backend tính phí cơ bản).
    """
    if isinstance(raw, dict) and raw.get("latitude") is not None:
        return raw
    text = ""
    if isinstance(raw, dict):
        text = raw.get("raw_text") or raw.get("fullAddress") or raw.get("addressLine") or ""
    elif raw:
        text = str(raw)

    if not state.saved_addresses and state.user_jwt:
        try:
            await handle_get_user_addresses({}, state)
        except Exception:
            pass

    chosen = None
    t = _norm(text)
    if t and t != _norm("Địa chỉ giao hàng"):
        for a in state.saved_addresses:
            at = _norm(a.get("address"))
            if at and (at == t or at in t or t in at):
                chosen = a
                break
    elif state.saved_addresses:
        chosen = next((a for a in state.saved_addresses if a.get("is_default")), state.saved_addresses[0])

    if chosen and chosen.get("latitude") is not None and chosen.get("longitude") is not None:
        addr = chosen.get("address") or text
        return {
            "fullAddress": addr,
            "addressLine": addr,
            "raw_text": addr,
            "latitude": float(chosen["latitude"]),
            "longitude": float(chosen["longitude"]),
        }
    return {"fullAddress": text or "Địa chỉ giao hàng", "addressLine": text or "Địa chỉ giao hàng",
            "raw_text": text or "Địa chỉ giao hàng"}


def default_coords(state: SessionState):
    """Toạ độ địa chỉ mặc định (để ước tính phí ship khi xem giỏ)."""
    for a in sorted(state.saved_addresses, key=lambda x: not x.get("is_default")):
        if a.get("latitude") is not None and a.get("longitude") is not None:
            return float(a["latitude"]), float(a["longitude"]), a.get("address") or ""
    return None
