package com.fooddelivery.tracking.config;

import com.fooddelivery.tracking.entity.Delivery;
import com.fooddelivery.tracking.repository.DeliveryRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestTemplate;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

/**
 * Bổ sung dữ liệu cho các chuyến giao tạo TRƯỚC khi có phí ship theo km:
 * lấy paymentMethod / deliveryFee / distanceKm từ order-service. Đơn ONLINE thì không thu hộ COD.
 * Chỉ xử lý các dòng còn thiếu paymentMethod nên chạy định kỳ rất nhẹ.
 */
@Slf4j
@Component
@EnableScheduling
@RequiredArgsConstructor
public class DeliveryBackfillScheduler {

    private final DeliveryRepository deliveryRepository;

    @Scheduled(initialDelay = 45_000, fixedDelay = 600_000)
    @SuppressWarnings("unchecked")
    public void backfill() {
        List<Delivery> missing = deliveryRepository.findByPaymentMethodIsNullOrShippingFeeIsNullOrDistanceKmIsNull();
        if (missing.isEmpty()) return;
        SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
        f.setConnectTimeout(2000);
        f.setReadTimeout(5000);
        RestTemplate rt = new RestTemplate(f);
        int ok = 0;
        for (Delivery d : missing) {
            try {
                Map<String, Object> res = rt.getForObject("http://order-service:8083/orders/" + d.getOrderId(), Map.class);
                Map<String, Object> o = res != null && res.get("data") instanceof Map ? (Map<String, Object>) res.get("data") : res;
                if (o == null) continue;
                boolean changed = false;
                if (d.getPaymentMethod() == null && o.get("paymentMethod") != null) {
                    String pm = o.get("paymentMethod").toString();
                    d.setPaymentMethod(pm);
                    if (!"COD".equalsIgnoreCase(pm)) d.setCodAmount(BigDecimal.ZERO);
                    changed = true;
                }
                if (d.getShippingFee() == null && o.get("deliveryFee") != null) {
                    d.setShippingFee(new BigDecimal(o.get("deliveryFee").toString()));
                    changed = true;
                }
                if (d.getDistanceKm() == null && o.get("distanceKm") != null) {
                    d.setDistanceKm(new BigDecimal(o.get("distanceKm").toString()));
                    changed = true;
                }
                if (!changed) continue;
                // Đơn đã chốt thu nhập theo phí cố định cũ mà chưa giao xong → tính lại theo phí thật
                if (d.getShipperAppFeeRate() != null && d.getShippingFee() != null
                        && d.getStatus() != com.fooddelivery.tracking.enums.DeliveryStatus.DELIVERED) {
                    BigDecimal appFee = d.getShippingFee().multiply(d.getShipperAppFeeRate())
                            .divide(new BigDecimal("100"), 0, java.math.RoundingMode.HALF_UP);
                    d.setShipperAppFee(appFee);
                    d.setShipperEarning(d.getShippingFee().subtract(appFee));
                }
                deliveryRepository.save(d);
                ok++;
            } catch (Exception e) {
                log.debug("[Backfill] Bỏ qua delivery {}: {}", d.getId(), e.getMessage());
            }
        }
        log.info("[Backfill] Đã bổ sung paymentMethod/phí ship cho {}/{} chuyến giao cũ", ok, missing.size());
    }
}
