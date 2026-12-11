package com.fooddelivery.tracking.dto.response;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.math.BigDecimal;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class WalletResponse {
    private Long shipperId;
    private BigDecimal totalCodCollected;
    private int totalCompletedDeliveries;
    private BigDecimal totalShippingFee;   // Tổng phí ship của các đơn đã giao
    private BigDecimal totalAppFee;        // Tổng phí dùng app sàn thu
    private BigDecimal totalEarnings;      // Tổng thu nhập thực nhận
    private BigDecimal onlineEarnings;     // Thu nhập từ đơn trả online → sàn chuyển vào ví
    private BigDecimal codAppFeeOwed;      // Phí dùng app của đơn COD (shipper đã cầm tiền mặt) → trừ vào ví
    private BigDecimal walletBalance;      // Số dư ví = onlineEarnings - codAppFeeOwed
    private BigDecimal currentAppFeeRate;  // % phí dùng app đang áp dụng
}
