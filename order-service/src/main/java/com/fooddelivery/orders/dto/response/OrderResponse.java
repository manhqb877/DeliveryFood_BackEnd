package com.fooddelivery.orders.dto.response;

import lombok.Builder;
import lombok.Data;
import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;

@Data
@Builder
public class OrderResponse {
    private Long id;
    private String orderCode;
    private Long userId;
    private Long guestSessionId;
    private Long shopId;
    private String shopName;
    private Long shop2Id;
    private String shop2Name;
    private Boolean isMultiShop;
    private Boolean shop1Confirmed;
    private Boolean shop2Confirmed;
    private Map<String, Object> deliveryAddress;
    
    private BigDecimal subtotal;
    private BigDecimal deliveryFee;
    private BigDecimal distanceKm;
    private String escrowStatus; // HELD (sàn đang tạm giữ tiền) | RELEASED (đã giải ngân cho quán/shipper) | REFUND (cần hoàn tiền) | NONE
    private BigDecimal discountAmount;
    private BigDecimal totalAmount;
    
    private String promotionCode;
    private Long promotionId;
    
    private String paymentMethod;
    private String paymentStatus;
    private String orderStatus;
    
    private String orderNote;
    private String cancelReason;
    private String cancelledBy;
    
    private OffsetDateTime placedAt;
    private OffsetDateTime confirmedAt;
    private OffsetDateTime readyAt;
    private OffsetDateTime completedAt;
    private OffsetDateTime cancelledAt;
    
    private List<OrderItemResponse> items;
}
