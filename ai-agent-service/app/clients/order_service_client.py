"""
Order Service HTTP client — REAL implementation (Phase 2).
POST /orders   → placeOrder (nhận cartId, deliveryAddress, paymentMethod, promotionCode)
GET  /orders/{id} → getOrderById
"""

import logging
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(15.0)


def _headers(jwt: Optional[str] = None, idempotency_key: Optional[str] = None) -> Dict[str, str]:
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    if jwt:
        h["Authorization"] = f"Bearer {jwt}"
    if idempotency_key:
        h["Idempotency-Key"] = idempotency_key
    return h


class OrderServiceClient:
    def __init__(self, base_url: str = settings.order_service_url, jwt: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.jwt = jwt

    async def quote_delivery_fee(self, shop_id: int, lat: Optional[float], lng: Optional[float]) -> Optional[Dict[str, Any]]:
        """GET /orders/delivery-fee/quote — phí ship theo km (cùng công thức backend dùng khi tạo đơn)."""
        params: Dict[str, Any] = {"shopId": shop_id}
        if lat is not None and lng is not None:
            params["lat"] = lat
            params["lng"] = lng
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
                resp = await client.get(f"{self.base_url}/orders/delivery-fee/quote", params=params)
                if resp.status_code == 200:
                    return resp.json()
        except Exception as e:
            logger.warning(f"[OrderClient] quote_delivery_fee error: {e}")
        return None

    async def sync_cart_to_order_service(
        self,
        shop_id: int,
        items: List[Dict[str, Any]],
        user_id: Optional[int] = None,
        guest_session_id: Optional[int] = None,
    ) -> Optional[int]:
        """
        Đồng bộ các món trong giỏ của AI Agent vào order-service qua POST /carts/items
        để tạo một Cart ID hợp lệ dùng cho đặt hàng.
        """
        cart_id = None
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            hdrs = _headers(self.jwt)
            if user_id:
                hdrs["X-User-Id"] = str(user_id)
            if guest_session_id:
                hdrs["X-Guest-Session-Id"] = str(guest_session_id)

            for it in items:
                try:
                    name_val = it.get("item_name") or it.get("name") or ""
                    if not name_val:
                        try:
                            from app.clients.core_service_client import CoreServiceClient
                            core = CoreServiceClient(base_url=settings.core_service_url, jwt=self.jwt)
                            detail = await core.get_item(str(it.get("item_id")))
                            if detail and detail.get("name"):
                                name_val = detail["name"]
                        except Exception:
                            pass

                    payload = {
                        "shopId": shop_id,
                        "itemId": int(it.get("item_id")),
                        "itemName": name_val or f"Món ăn #{it.get('item_id')}",
                        "unitPrice": float(it.get("unit_price") or it.get("price") or 0.0),
                        "quantity": int(it.get("quantity") or 1),
                        "selectedOptions": [],
                        "itemNote": it.get("note") or "",
                    }
                    if user_id:
                        payload["userId"] = user_id
                    if guest_session_id:
                        payload["guestSessionId"] = guest_session_id

                    resp = await client.post(
                        f"{self.base_url}/carts/items",
                        json=payload,
                        headers=hdrs,
                    )
                    if resp.status_code == 200:
                        res_data = resp.json()
                        cart_data = res_data.get("data")
                        if isinstance(cart_data, dict) and cart_data.get("id"):
                            cart_id = cart_data.get("id")
                except Exception as ex:
                    logger.warning(f"[OrderClient] Error syncing item {it} to cart: {ex}")
        return cart_id

    async def reconcile_cart_for_order(
        self,
        shop_id: int,
        items: List[Dict[str, Any]],
        user_id: Optional[int] = None,
        guest_session_id: Optional[int] = None,
    ) -> Optional[int]:
        """
        Đưa giỏ thật ở order-service về ĐÚNG số lượng chatbot đã báo cho khách rồi trả cartId.
        POST /carts/items là phép CỘNG DỒN, nên không được gửi lại cả giỏ lúc đặt đơn
        (lỗi cũ: giỏ 1 phần bị cộng thành 2 phần). Ở đây: có dòng thì PATCH đúng số lượng,
        thiếu thì POST, dòng thừa trong giỏ của quán đó thì xoá.
        """
        params = self._owner_params(user_id, guest_session_id)
        if not params:
            return await self.sync_cart_to_order_service(shop_id, items, user_id, guest_session_id)

        # Gộp các dòng trùng món + ghi chú trong giỏ AI
        wanted: Dict[tuple, Dict[str, Any]] = {}
        for it in items:
            key = (str(it.get("item_id")), (it.get("note") or "").strip())
            if key in wanted:
                wanted[key]["quantity"] = int(wanted[key]["quantity"]) + int(it.get("quantity") or 1)
            else:
                wanted[key] = {**it, "quantity": int(it.get("quantity") or 1)}

        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(f"{self.base_url}/carts/all", params=params, headers=_headers(self.jwt))
            carts = (resp.json().get("data") or []) if resp.status_code == 200 else []

        wanted_ids = {k[0] for k in wanted}
        target = next((c for c in carts if str(c.get("shopId")) == str(shop_id)), None)
        if target is None:
            target = next(
                (c for c in carts if any(str(ci.get("itemId")) in wanted_ids for ci in (c.get("items") or []))),
                None,
            )

        if target is None:
            return await self.sync_cart_to_order_service(shop_id, list(wanted.values()), user_id, guest_session_id)

        lines = list(target.get("items") or [])
        used: set = set()
        to_add: List[Dict[str, Any]] = []
        for (item_id, note), it in wanted.items():
            cands = [ci for ci in lines if str(ci.get("itemId")) == item_id and ci.get("id") not in used]
            same = [ci for ci in cands if (ci.get("itemNote") or "").strip() == note]
            line = (same or cands or [None])[0]
            if line is None:
                to_add.append(it)
                continue
            used.add(line.get("id"))
            if int(line.get("quantity") or 0) != int(it["quantity"]):
                await self.update_backend_cart_item(
                    int(line["id"]), int(it["quantity"]), user_id=user_id, guest_session_id=guest_session_id
                )
        for ci in lines:
            if ci.get("id") not in used:
                await self.remove_backend_cart_item(int(ci["id"]), user_id=user_id, guest_session_id=guest_session_id)
        if to_add:
            added_cart = await self.sync_cart_to_order_service(
                int(target.get("shopId") or shop_id), to_add, user_id, guest_session_id
            )
            return added_cart or target.get("id")
        return target.get("id")

    # ── Đồng bộ sửa/xoá dòng giỏ hàng với order-service ─────────────────
    def _owner_params(self, user_id: Optional[int], guest_session_id: Optional[int]) -> Dict[str, Any]:
        params: Dict[str, Any] = {}
        if user_id:
            params["userId"] = user_id
        elif guest_session_id:
            params["guestSessionId"] = guest_session_id
        return params

    async def find_backend_cart_item(
        self,
        item_id: str,
        user_id: Optional[int] = None,
        guest_session_id: Optional[int] = None,
        note: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Tìm dòng CartItem thật (GET /carts/all) theo itemId; ưu tiên dòng trùng ghi chú."""
        params = self._owner_params(user_id, guest_session_id)
        if not params:
            return None
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(f"{self.base_url}/carts/all", params=params, headers=_headers(self.jwt))
            if resp.status_code != 200:
                logger.warning(f"[OrderClient] GET /carts/all -> {resp.status_code}")
                return None
            carts = resp.json().get("data") or []
        matches = [
            ci
            for cart in carts
            for ci in (cart.get("items") or [])
            if str(ci.get("itemId")) == str(item_id)
        ]
        if not matches:
            return None
        same_note = [ci for ci in matches if (ci.get("itemNote") or "") == (note or "")]
        return (same_note or matches)[0]

    async def update_backend_cart_item(
        self,
        cart_item_id: int,
        quantity: int,
        user_id: Optional[int] = None,
        guest_session_id: Optional[int] = None,
        note: Optional[str] = None,
    ) -> bool:
        body: Dict[str, Any] = {"quantity": quantity}
        if note is not None:
            body["itemNote"] = note
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.patch(
                f"{self.base_url}/carts/items/{cart_item_id}",
                params=self._owner_params(user_id, guest_session_id),
                json=body,
                headers=_headers(self.jwt),
            )
        ok = resp.status_code == 200 and (resp.json().get("status") in (None, 200))
        if not ok:
            logger.warning(f"[OrderClient] PATCH cart item {cart_item_id} -> {resp.status_code} {resp.text[:200]}")
        return ok

    async def remove_backend_cart_item(
        self,
        cart_item_id: int,
        user_id: Optional[int] = None,
        guest_session_id: Optional[int] = None,
    ) -> bool:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.delete(
                f"{self.base_url}/carts/items/{cart_item_id}",
                params=self._owner_params(user_id, guest_session_id),
                headers=_headers(self.jwt),
            )
        ok = resp.status_code == 200 and (resp.json().get("status") in (None, 200))
        if not ok:
            logger.warning(f"[OrderClient] DELETE cart item {cart_item_id} -> {resp.status_code} {resp.text[:200]}")
        return ok

    async def create_order(
        self,
        items: List[Dict[str, Any]],
        delivery_address: Any,
        promo_code: Optional[str],
        idempotency_key: str,
        payment_method: str = "COD",
        shop_id: Optional[int] = None,
        cart_id: Optional[int] = None,
        user_id: Optional[int] = None,
        guest_session_id: Optional[int] = None,
        discount_amount: float = 0.0,
    ) -> Dict[str, Any]:
        """
        POST /orders
        OrderRequest: { cartId, deliveryAddress (Map), paymentMethod, orderNote,
                        idempotencyKey, promotionCode, discountAmount }
        Headers: X-User-Id, X-Guest-Session-Id, Idempotency-Key
        """
        # 1. Đảm bảo deliveryAddress là một Map/Dict (order-service yêu cầu Map, không nhận raw String)
        if isinstance(delivery_address, str):
            addr_map = {
                "fullAddress": delivery_address.strip(),
                "addressLine": delivery_address.strip(),
                "raw_text": delivery_address.strip(),
            }
        elif isinstance(delivery_address, dict):
            addr_str = delivery_address.get("raw_text") or delivery_address.get("fullAddress") or delivery_address.get("addressLine") or ""
            if not addr_str:
                parts = [
                    delivery_address.get("room_or_unit"),
                    delivery_address.get("building_or_zone"),
                    delivery_address.get("district"),
                    delivery_address.get("city"),
                ]
                addr_str = ", ".join(p for p in parts if p)
            addr_map = {
                **delivery_address,
                "fullAddress": addr_str or "Địa chỉ giao hàng",
                "addressLine": addr_str or "Địa chỉ giao hàng",
                "raw_text": addr_str or "Địa chỉ giao hàng",
            }
        else:
            addr_map = {"fullAddress": str(delivery_address)}

        # Tự động bổ sung thông tin người nhận (recipientName, recipientPhone) từ Auth Service nếu còn thiếu
        if not addr_map.get("recipientName") or not addr_map.get("recipientPhone"):
            try:
                from app.clients.auth_service_client import AuthServiceClient
                auth_client = AuthServiceClient(base_url=settings.auth_service_url, jwt=self.jwt)
                user_prof = await auth_client.get_user_profile()
                if user_prof:
                    if not addr_map.get("recipientName"):
                        addr_map["recipientName"] = user_prof.get("fullName") or user_prof.get("name") or "Khách hàng"
                    if not addr_map.get("recipientPhone"):
                        addr_map["recipientPhone"] = user_prof.get("phone") or user_prof.get("phoneNumber") or ""
            except Exception as e:
                logger.warning(f"[OrderClient] Could not fetch user profile for recipient info: {e}")

        # 2. Nếu chưa có cart_id từ order-service, tự động sync các món vào order-service để lấy cartId
        if not cart_id and items and shop_id:
            cart_id = await self.reconcile_cart_for_order(
                shop_id=shop_id,
                items=items,
                user_id=user_id,
                guest_session_id=guest_session_id,
            )

        payload: Dict[str, Any] = {
            "deliveryAddress": addr_map,
            "paymentMethod": payment_method.upper(),
            "idempotencyKey": idempotency_key,
        }
        if cart_id is not None:
            payload["cartId"] = cart_id
        if promo_code:
            payload["promotionCode"] = promo_code
        if discount_amount > 0:
            payload["discountAmount"] = discount_amount

        hdrs = _headers(self.jwt, idempotency_key)
        if user_id:
            hdrs["X-User-Id"] = str(user_id)
        if guest_session_id:
            hdrs["X-Guest-Session-Id"] = str(guest_session_id)

        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/orders",
                    json=payload,
                    headers=hdrs,
                )
                resp.raise_for_status()
                data = resp.json()
                order_data = data.get("data") if "data" in data else data
                return {
                    "order_id": str(order_data.get("id") or order_data.get("orderId") or ""),
                    "order_code": order_data.get("orderCode") or "",
                    "status": order_data.get("status") or "PENDING",
                    "total_amount": float(order_data.get("totalAmount") or order_data.get("finalAmount") or 0),
                    "raw": order_data,
                }
            except httpx.HTTPStatusError as e:
                body = {}
                try:
                    body = e.response.json()
                except Exception:
                    pass
                logger.error(f"[OrderClient] POST /orders → {e.response.status_code}: {body}")
                return {
                    "success": False,
                    "error": body.get("message") or f"Lỗi tạo đơn (HTTP {e.response.status_code})",
                }
            except Exception as e:
                logger.error(f"[OrderClient] create_order error: {e}")
                return {"success": False, "error": str(e)}

    async def get_order_status(self, order_id: str) -> Dict[str, Any]:
        """GET /orders/{id}"""
        status_labels = {
            "PENDING": "⏳ Đang chờ xác nhận",
            "CONFIRMED": "✅ Quán đã xác nhận",
            "PREPARING": "👨‍🍳 Đang chuẩn bị",
            "READY": "📦 Sẵn sàng giao",
            "DELIVERING": "🚴 Đang giao hàng",
            "DELIVERED": "🎉 Đã giao thành công",
            "CANCELLED": "❌ Đã huỷ",
            "FAILED": "⚠️ Thất bại",
        }

        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            try:
                resp = await client.get(
                    f"{self.base_url}/orders/{order_id}",
                    headers=_headers(self.jwt),
                )
                resp.raise_for_status()
                data = resp.json()
                status = data.get("status") or "UNKNOWN"
                return {
                    "order_id": order_id,
                    "order_code": data.get("orderCode") or "",
                    "status": status,
                    "status_description": status_labels.get(status, status),
                    "total_amount": float(data.get("totalAmount") or data.get("finalAmount") or 0),
                }
            except httpx.HTTPStatusError as e:
                logger.error(f"[OrderClient] GET /orders/{order_id} → {e.response.status_code}")
                return {"order_id": order_id, "error": f"Không tìm thấy đơn (HTTP {e.response.status_code})"}
            except Exception as e:
                logger.error(f"[OrderClient] get_order_status error: {e}")
                return {"order_id": order_id, "error": str(e)}
