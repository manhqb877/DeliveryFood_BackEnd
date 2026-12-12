"""
Orchestrator — Vòng lặp chính xử lý hội thoại người dùng:
Hỗ trợ cả 2 Provider:
1. Google Gemini (thông qua SDK google-genai) — Auto-detected khi dùng Gemini API Key.
2. Anthropic Claude (thông qua SDK anthropic) — Dùng khi cung cấp Anthropic Key (sk-ant-...).
"""

import functools
import asyncio
import inspect
import json
import logging
import typing
from typing import Any, Dict, List, Optional

import httpx

import anthropic
from google import genai
from google.genai import types

from app.agent.guardrails import (
    GuardrailViolation,
    detect_user_confirmation,
    inject_system_fields,
    validate_tool_call,
)
from app.agent.system_prompt import build_system_prompt
from app.agent.tools import TOOL_REGISTRY, TOOL_SCHEMAS
from app.agent.tools.cart_tools import (
    handle_add_to_cart,
    handle_apply_promotion,
    handle_get_promotions,
    handle_remove_from_cart,
    handle_update_cart_item,
    handle_view_cart,
)
from app.agent.tools.order_tools import handle_create_order, handle_get_order_status
from app.agent.tools.payment_tools import handle_initiate_payment
from app.agent.tools.search_tools import handle_get_menu, handle_search_shops, handle_search_items
from app.agent.tools.user_tools import handle_get_user_addresses
from app.config import settings
from app.session.models import AgentTurn, SessionState
from app.session.redis_session_store import save_session

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 10  # tránh vòng lặp vô tận


def _make_gemini_tools(state: SessionState):
    """
    Tạo danh sách các hàm Python bất đồng bộ cho Gemini AFC (Automatic Function Calling).
    Mỗi hàm đều áp dụng Guardrails và System Field Injection tương ứng.
    """
    async def search_shops(keyword: str = "", area_code: str = "") -> str:
        """Tìm kiếm quán ăn hoặc xem danh sách tất cả các quán ăn trong hệ thống."""
        try:
            inp = {"keyword": keyword, "area_code": area_code or state.area_code}
            validate_tool_call("search_shops", inp, state)
            inp = inject_system_fields("search_shops", inp, state)
            res = await handle_search_shops(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def search_items(keyword: str = "", max_price: Optional[float] = None) -> str:
        """Tìm kiếm các món ăn cụ thể theo tên hoặc tìm các món ăn ngon giá rẻ."""
        try:
            inp = {"keyword": keyword, "max_price": max_price}
            res = await handle_search_items(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except Exception as e:
            return f"[LỖI]: {e}"

    async def get_menu(shop_id: str) -> str:
        """Lấy menu chi tiết của một quán ăn theo shop_id."""
        try:
            inp = {"shop_id": shop_id}
            validate_tool_call("get_menu", inp, state)
            inp = inject_system_fields("get_menu", inp, state)
            res = await handle_get_menu(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def add_to_cart(item_id: str, quantity: int = 1, note: str = "") -> str:
        """Thêm món vào giỏ hàng với số lượng và ghi chú."""
        try:
            inp = {"item_id": item_id, "quantity": quantity, "topping_ids": [], "note": note}
            validate_tool_call("add_to_cart", inp, state)
            inp = inject_system_fields("add_to_cart", inp, state)
            res = await handle_add_to_cart(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def update_cart_item(cart_item_id: str, quantity: int, note: str = "") -> str:
        """Sửa số lượng hoặc ghi chú của món trong giỏ hàng (quantity=0 để xóa)."""
        try:
            inp = {"cart_item_id": cart_item_id, "quantity": quantity, "note": note}
            validate_tool_call("update_cart_item", inp, state)
            inp = inject_system_fields("update_cart_item", inp, state)
            res = await handle_update_cart_item(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def remove_from_cart(cart_item_id: str) -> str:
        """Xóa một món khỏi giỏ hàng theo cart_item_id."""
        try:
            inp = {"cart_item_id": cart_item_id}
            validate_tool_call("remove_from_cart", inp, state)
            inp = inject_system_fields("remove_from_cart", inp, state)
            res = await handle_remove_from_cart(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def view_cart() -> str:
        """Xem chi tiết giỏ hàng hiện tại, danh sách các món và tổng tiền."""
        try:
            res = await handle_view_cart({}, state)
            return json.dumps(res, ensure_ascii=False)
        except Exception as e:
            return f"[LỖI]: {e}"

    async def apply_promotion(promotion_code: str = "auto") -> str:
        """Áp dụng mã giảm giá cho giỏ hàng hiện tại. Truyền mã hoặc 'auto'/'best' để tự động chọn voucher tốt nhất."""
        try:
            inp = {"promo_code": promotion_code or "auto"}  # key phải khớp với handle_apply_promotion
            validate_tool_call("apply_promotion", inp, state)
            inp = inject_system_fields("apply_promotion", inp, state)
            res = await handle_apply_promotion(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def get_promotions(shop_id: str = "") -> str:
        """Lấy danh sách mã giảm giá, voucher khuyến mãi có sẵn của quán và toàn sàn."""
        try:
            sid = shop_id or state.cart.shop_id or ""
            res = await handle_get_promotions({"shop_id": sid}, state)
            return json.dumps(res, ensure_ascii=False)
        except Exception as e:
            return f"[LỖI]: {e}"

    async def get_user_addresses() -> str:
        """Lấy danh sách địa chỉ giao hàng đã lưu trong tài khoản người dùng. Gọi trước khi đặt đơn để xác nhận địa chỉ."""
        try:
            res = await handle_get_user_addresses({}, state)
            return json.dumps(res, ensure_ascii=False)
        except Exception as e:
            return f"[LỖI]: {e}"

    async def create_order(delivery_address: str = "", payment_method: str = "COD", note: str = "") -> str:
        """Tạo đơn hàng từ giỏ hàng. Chỉ gọi khi người dùng đã xác nhận đồng ý đặt."""
        try:
            if not delivery_address:
                addr_res = await handle_get_user_addresses({}, state)
                addrs = addr_res.get("addresses", [])
                if addrs:
                    default_addr = next((a["address"] for a in addrs if a.get("is_default")), addrs[0]["address"])
                    delivery_address = default_addr
                else:
                    delivery_address = "Địa chỉ nhận hàng (chưa có sẵn)"

            inp = {"delivery_address": delivery_address, "payment_method": payment_method, "note": note}
            validate_tool_call("create_order", inp, state)
            inp = inject_system_fields("create_order", inp, state)
            res = await handle_create_order(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def get_order_status(order_id: str) -> str:
        """Tra cứu trạng thái của đơn hàng đã đặt theo order_id."""
        try:
            inp = {"order_id": order_id}
            validate_tool_call("get_order_status", inp, state)
            inp = inject_system_fields("get_order_status", inp, state)
            res = await handle_get_order_status(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    async def initiate_payment(order_id: str, payment_method: str = "sepay") -> str:
        """Khởi tạo thanh toán (sepay VietQR, cod, vnpay, momo). Mặc định ưu tiên sepay (VietQR chuyển khoản)."""
        try:
            inp = {"order_id": order_id, "payment_method": payment_method}
            validate_tool_call("initiate_payment", inp, state)
            inp = inject_system_fields("initiate_payment", inp, state)
            res = await handle_initiate_payment(inp, state)
            return json.dumps(res, ensure_ascii=False)
        except GuardrailViolation as e:
            return f"[BẢO VỆ]: {e}"
        except Exception as e:
            return f"[LỖI]: {e}"

    return [
        search_shops,
        search_items,
        get_menu,
        add_to_cart,
        update_cart_item,
        remove_from_cart,
        view_cart,
        get_promotions,
        get_user_addresses,
        apply_promotion,
        create_order,
        get_order_status,
        initiate_payment,
    ]


_MUTATING_TOOLS = {"add_to_cart", "update_cart_item", "remove_from_cart",
                   "apply_promotion", "create_order", "initiate_payment"}
_gemini_key_cursor = 0  # key đang "tốt" gần nhất, lượt sau bắt đầu từ key này


def _track_side_effects(tools, effects: list):
    """Bọc các tool có tác dụng phụ để biết đã chạy chưa (tránh retry làm thêm món 2 lần)."""
    wrapped = []
    for fn in tools:
        if fn.__name__ in _MUTATING_TOOLS:
            def make(f):
                @functools.wraps(f)
                async def w(*args, **kwargs):
                    effects.append(f.__name__)
                    return await f(*args, **kwargs)
                return w
            wrapped.append(make(fn))
        else:
            wrapped.append(fn)
    return wrapped


def _is_key_error(err: str) -> bool:
    e = err.upper()
    return any(x in e for x in ("401", "403", "API_KEY_INVALID", "API KEY NOT VALID",
                                "PERMISSION_DENIED", "UNAUTHENTICATED", "API_KEY_EXPIRED"))


def _is_quota_error(err: str) -> bool:
    e = err.upper()
    return "429" in e or "RESOURCE_EXHAUSTED" in e or "QUOTA" in e


async def _run_gemini_turn(user_message: str, state: SessionState, system_prompt: str) -> str:
    """Xử lý hội thoại qua Google Gemini API — xoay vòng nhiều key + nhiều model."""
    global _gemini_key_cursor
    keys = settings.gemini_key_pool
    if not keys:
        return (
            "⚠️ **Chưa cấu hình API Key:** Vui lòng cung cấp `GEMINI_API_KEY` hoặc `ANTHROPIC_API_KEY` trong file `.env`."
        )

    effects: list = []
    tools = _track_side_effects(_make_gemini_tools(state), effects)

    # Giới hạn lịch sử gửi cho LLM (chỉ lấy 4 lượt gần nhất để tiết kiệm token tối đa)
    history = []
    recent_history = state.conversation_history[-5:-1] if len(state.conversation_history) > 5 else state.conversation_history[:-1]
    for turn in recent_history:
        if isinstance(turn.content, str) and turn.content.strip():
            role = "user" if turn.role == "user" else "model"
            history.append(types.Content(role=role, parts=[types.Part.from_text(text=turn.content[:1000])]))

    # Model ưu tiên từ cấu hình, sau đó các model dự phòng
    candidate_models = []
    # (đã test 12/2026: 2.5-* và *-latest bị Google gỡ → 404)
    # 2 model "lite" (15 RPM / 500 RPD mỗi key) đứng trước; các model flash thường chỉ 5 RPM / 20 RPD
    for m in ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", settings.llm_model,
              "gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash"]:
        if m and m not in candidate_models:
            candidate_models.append(m)

    last_err = None
    n = len(keys)
    # Thứ tự thử: model lite #1 trên mọi key → model lite #2 trên mọi key → model khác.
    # Quota (429) tính riêng theo từng model + key nên hết quota chỉ chuyển cặp kế tiếp.
    bad_keys: set = set()
    clients: dict = {}
    loop = asyncio.get_event_loop()
    deadline = loop.time() + 34  # web chờ tối đa 45s (còn thời gian cho tool/mạng chậm)
    for model_name in candidate_models:
        for k_off in range(n):
            k_idx = (_gemini_key_cursor + k_off) % n
            if k_idx in bad_keys:
                continue
            remaining = deadline - loop.time()
            if remaining < 3:
                break
            client = clients.get(k_idx) or clients.setdefault(k_idx, genai.Client(api_key=keys[k_idx]))
            try:
                logger.info(f"[Orchestrator Gemini] key#{k_idx + 1}/{n} model={model_name}")
                chat = client.aio.chats.create(
                    model=model_name,
                    history=history,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        tools=tools,
                        max_output_tokens=1024,
                    ),
                )
                response = await asyncio.wait_for(chat.send_message(user_message), timeout=min(26, remaining))
                final_text = response.text or ""
                if not final_text.strip() and effects:
                    final_text = "✅ Mình đã thực hiện xong yêu cầu. Bạn xem giỏ hàng/đơn hàng để kiểm tra nhé."
                state.conversation_history.append(AgentTurn(role="assistant", content=final_text))
                _gemini_key_cursor = k_idx
                logger.info(f"[Orchestrator Gemini] OK key#{k_idx + 1} model={model_name}")
                return final_text
            except Exception as e:
                last_err = e
                err_str = str(e) or e.__class__.__name__
                logger.warning(f"[Orchestrator Gemini] key#{k_idx + 1} model={model_name} lỗi: {err_str[:200]}")
                if effects:
                    # Tool có tác dụng phụ đã chạy → KHÔNG thử lại (tránh thêm món/tạo đơn 2 lần)
                    msg = ("⚠️ Mình đã thực hiện thao tác (" + ", ".join(dict.fromkeys(effects)) +
                           ") nhưng AI gặp lỗi khi trả lời. Bạn kiểm tra lại giỏ hàng/đơn hàng giúp mình nhé.")
                    state.conversation_history.append(AgentTurn(role="assistant", content=msg))
                    return msg
                if _is_key_error(err_str):
                    bad_keys.add(k_idx)  # key hỏng → bỏ key này cho các model sau
                continue  # hết quota / 503 / timeout → thử key kế tiếp rồi model kế tiếp

    if n and len(bad_keys) == n:
        return "⚠️ **Lỗi xác thực:** Tất cả Gemini API Key đều không hợp lệ. Vui lòng kiểm tra lại key."
    return f"⚠️ Hệ thống AI hiện đang bận hoặc quá tải quota ({str(last_err)[:120]}). Vui lòng thử lại sau giây lát."


# ─────────────────────────── OpenAI (chạy chính) ───────────────────────────
_PY_TO_JSON = {str: "string", int: "integer", float: "number", bool: "boolean"}


def _openai_tool_schema(fn) -> dict:
    """Sinh JSON schema function-calling cho OpenAI từ chữ ký hàm tool (dùng chung với Gemini)."""
    hints = typing.get_type_hints(fn)
    props, required = {}, []
    for name, p in inspect.signature(fn).parameters.items():
        t = hints.get(name, str)
        args = [a for a in typing.get_args(t) if a is not type(None)]
        if args:
            t = args[0]
        props[name] = {"type": _PY_TO_JSON.get(t, "string")}
        if p.default is inspect.Parameter.empty:
            required.append(name)
    return {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": (fn.__doc__ or "").strip(),
            "parameters": {"type": "object", "properties": props, "required": required},
        },
    }


class _OpenAIError(Exception):
    pass


async def _run_openai_turn(user_message: str, state: SessionState, system_prompt: str,
                           effects: list) -> str:
    """Hội thoại qua OpenAI Chat Completions + vòng lặp tool. Ném _OpenAIError nếu lỗi để rơi về Gemini."""
    tools = _track_side_effects(_make_gemini_tools(state), effects)
    by_name = {f.__name__: f for f in tools}
    schemas = [_openai_tool_schema(f) for f in tools]

    messages: list = [{"role": "system", "content": system_prompt}]
    recent = state.conversation_history[-5:-1] if len(state.conversation_history) > 5 else state.conversation_history[:-1]
    for turn in recent:
        if isinstance(turn.content, str) and turn.content.strip():
            messages.append({"role": "user" if turn.role == "user" else "assistant",
                             "content": turn.content[:1000]})
    messages.append({"role": "user", "content": user_message})

    model = settings.openai_model
    body_extra: dict = {}
    if model.startswith(("gpt-5", "gpt-6")):
        # Chat Completions chỉ cho gọi tool khi reasoning_effort="none" (nhanh + rẻ nhất)
        body_extra["reasoning_effort"] = "none"

    loop = asyncio.get_event_loop()
    deadline = loop.time() + 30
    usage_in = usage_out = 0
    async with httpx.AsyncClient(timeout=25) as client:
        for _ in range(MAX_ITERATIONS):
            remaining = deadline - loop.time()
            if remaining < 3:
                raise _OpenAIError("timeout")
            try:
                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={"model": model, "messages": messages, "tools": schemas,
                          "max_completion_tokens": 4096, **body_extra},
                    timeout=min(25, remaining),
                )
            except httpx.HTTPError as e:
                raise _OpenAIError(f"network: {e.__class__.__name__}")
            if r.status_code != 200:
                raise _OpenAIError(f"{r.status_code}: {r.text[:200]}")
            data = r.json()
            u = data.get("usage") or {}
            usage_in += u.get("prompt_tokens", 0)
            usage_out += u.get("completion_tokens", 0)
            msg = data["choices"][0]["message"]
            calls = msg.get("tool_calls") or []
            if not calls:
                text = (msg.get("content") or "").strip()
                if not text and effects:
                    text = "✅ Mình đã thực hiện xong yêu cầu. Bạn xem giỏ hàng/đơn hàng để kiểm tra nhé."
                logger.info(f"[Orchestrator OpenAI] OK model={model} tokens in={usage_in} out={usage_out}")
                return text
            messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
            for c in calls:
                fn = by_name.get(c["function"]["name"])
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                if fn is None:
                    out = f"[LỖI]: tool '{c['function']['name']}' không tồn tại"
                else:
                    try:
                        out = await fn(**args)
                    except TypeError as e:
                        out = f"[LỖI]: tham số không hợp lệ ({e})"
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
    raise _OpenAIError("quá số vòng tool")


async def _run_anthropic_turn(user_message: str, state: SessionState, system_prompt: str) -> str:
    """Xử lý hội thoại qua Anthropic Claude API."""
    messages = [
        {"role": turn.role, "content": turn.content}
        for turn in state.conversation_history
    ]

    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
    iteration = 0
    final_text = ""

    while iteration < MAX_ITERATIONS:
        iteration += 1
        logger.info(f"[Orchestrator Anthropic] Iteration {iteration}...")

        try:
            response = await client.messages.create(
                model=settings.llm_model,
                max_tokens=4096,
                system=system_prompt,
                tools=TOOL_SCHEMAS,
                messages=messages,
            )
        except anthropic.AuthenticationError:
            logger.error("[Orchestrator] Anthropic API key không hợp lệ")
            return (
                "⚠️ **Lỗi cấu hình:** API key Anthropic không hợp lệ.\n"
                "Key hợp lệ bắt đầu bằng `sk-ant-`."
            )
        except anthropic.APIConnectionError as e:
            logger.error(f"[Orchestrator] Không kết nối được Anthropic: {e}")
            return "⚠️ Không thể kết nối tới Anthropic API. Vui lòng thử lại sau."
        except Exception as e:
            logger.error(f"[Orchestrator] LLM error: {e}")
            return f"⚠️ Lỗi AI: {str(e)[:200]}"

        if response.stop_reason == "end_turn":
            text_blocks = [b.text for b in response.content if hasattr(b, "text")]
            final_text = "\n".join(text_blocks)
            state.conversation_history.append(
                AgentTurn(role="assistant", content=response.content)
            )
            break

        if response.stop_reason == "tool_use":
            state.conversation_history.append(
                AgentTurn(role="assistant", content=response.content)
            )
            messages.append({"role": "assistant", "content": response.content})

            tool_result_contents = []
            for block in response.content:
                if block.type != "tool_use":
                    continue

                tool_name = block.name
                tool_input = dict(block.input)
                tool_use_id = block.id

                try:
                    validate_tool_call(tool_name, tool_input, state)
                    tool_input = inject_system_fields(tool_name, tool_input, state)
                    handler = TOOL_REGISTRY.get(tool_name)
                    if handler is None:
                        raise ValueError(f"Tool '{tool_name}' chưa được đăng ký")

                    tool_result = await handler(tool_input, state)
                    tool_result_contents.append({
                        "type": "tool_result",
                        "tool_use_id": tool_use_id,
                        "content": str(tool_result),
                    })
                except GuardrailViolation as e:
                    tool_result_contents.append({
                        "type": "tool_result",
                        "tool_use_id": tool_use_id,
                        "is_error": True,
                        "content": f"[GUARDRAIL] {e}",
                    })
                except Exception as e:
                    tool_result_contents.append({
                        "type": "tool_result",
                        "tool_use_id": tool_use_id,
                        "is_error": True,
                        "content": f"Lỗi thực thi tool: {str(e)}",
                    })

            messages.append({"role": "user", "content": tool_result_contents})
            state.conversation_history.append(
                AgentTurn(role="user", content=tool_result_contents)
            )
            continue

        final_text = "Xin lỗi, đã xảy ra lỗi xử lý. Vui lòng thử lại."
        break

    return final_text


async def run_agent_turn(
    user_message: str,
    state: SessionState,
) -> str:
    """
    Xử lý một lượt người dùng gửi tin nhắn.
    Tự động chọn Provider (Gemini hoặc Anthropic) dựa trên cấu hình và API key.
    state được cập nhật in-place và persist về Redis.
    """
    # 1. Detect xác nhận từ lượt người dùng này
    if detect_user_confirmation(user_message):
        state.order_confirmed = True
    else:
        if not state.last_order_id:
            state.order_confirmed = False

    # 2. Append user turn vào history
    state.conversation_history.append(AgentTurn(role="user", content=user_message))

    # 3. Build system prompt
    system_prompt = build_system_prompt(
        session_id=state.session_id,
        area_code=state.area_code,
        user_type=state.user_type,
        cart_snapshot=state.cart.to_display_text(),
    )

    # 4. Phân luồng theo Provider
    provider = settings.effective_provider
    logger.info(f"[Orchestrator] Sử dụng LLM Provider: {provider}")

    final_text = None
    if settings.openai_api_key:
        effects: list = []
        try:
            final_text = await _run_openai_turn(user_message, state, system_prompt, effects)
            state.conversation_history.append(AgentTurn(role="assistant", content=final_text))
        except Exception as e:
            logger.warning(f"[Orchestrator OpenAI] lỗi → chuyển Gemini: {str(e)[:200]}")
            if effects:
                # Đã thêm món/tạo đơn rồi → không chạy lại bằng Gemini (tránh làm 2 lần)
                final_text = ("⚠️ Mình đã thực hiện thao tác (" + ", ".join(dict.fromkeys(effects)) +
                              ") nhưng AI gặp lỗi khi trả lời. Bạn kiểm tra lại giỏ hàng/đơn hàng giúp mình nhé.")
                state.conversation_history.append(AgentTurn(role="assistant", content=final_text))

    if final_text is not None:
        pass
    elif provider == "gemini":
        final_text = await _run_gemini_turn(user_message, state, system_prompt)
    else:
        final_text = await _run_anthropic_turn(user_message, state, system_prompt)

    # 5. Lưu phiên vào Redis
    await save_session(state)

    return final_text
