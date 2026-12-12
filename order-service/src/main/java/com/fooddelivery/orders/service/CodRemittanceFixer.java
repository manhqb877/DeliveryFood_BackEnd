package com.fooddelivery.orders.service;

import com.fooddelivery.orders.entity.CodRemittance;
import com.fooddelivery.orders.repository.CodRemittanceRepository;
import com.fooddelivery.orders.repository.OrderRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;

/**
 * Sửa các phiếu nộp COD CHƯA NỘP (PENDING) tạo theo logic cũ: amount = tổng đơn (gồm cả phí ship).
 * Đúng: shipper chỉ nộp tiền món (sau giảm giá) cho quán, phí ship shipper giữ lại.
 * Phiếu đã nộp (COMPLETED) giữ nguyên làm lịch sử.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class CodRemittanceFixer implements ApplicationRunner {

    private final CodRemittanceRepository codRemittanceRepository;
    private final OrderRepository orderRepository;

    @Override
    public void run(ApplicationArguments args) {
        try {
            int fixed = 0;
            for (CodRemittance r : codRemittanceRepository.findAll()) {
                if (!"PENDING".equalsIgnoreCase(r.getStatus())) continue;
                BigDecimal correct = null;
                if (Boolean.TRUE.equals(r.getIsMultiShop()) && r.getShop1Amount() != null && r.getShop2Amount() != null) {
                    correct = r.getShop1Amount().add(r.getShop2Amount());
                } else {
                    var order = orderRepository.findById(r.getOrderId()).orElse(null);
                    if (order == null || order.getSubtotal() == null) continue;
                    correct = order.getSubtotal().subtract(CodRemittanceService.shopDiscountOf(order)).max(BigDecimal.ZERO);
                    r.setShop1Amount(correct);
                }
                if (r.getAmount() == null || r.getAmount().compareTo(correct) != 0) {
                    r.setAmount(correct);
                    codRemittanceRepository.save(r);
                    fixed++;
                }
            }
            if (fixed > 0) log.info("[CodRemittanceFixer] Đã sửa {} phiếu nộp COD chưa nộp (bỏ phí ship khỏi số tiền nộp quán)", fixed);
        } catch (Exception e) {
            log.warn("[CodRemittanceFixer] Bỏ qua: {}", e.getMessage());
        }
    }
}
