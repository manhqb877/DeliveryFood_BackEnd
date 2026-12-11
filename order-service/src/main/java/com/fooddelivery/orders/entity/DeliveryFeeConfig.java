package com.fooddelivery.orders.entity;

import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.OffsetDateTime;

/**
 * Biểu phí giao hàng theo km (1 dòng duy nhất, id = 1) + % phí dùng app mặc định của Shipper.
 * Bảng tạo bởi db/manual/V2__delivery_fee_and_shipper_app_fee.sql
 */
@Entity
@Table(name = "delivery_fee_config", schema = "orders")
@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class DeliveryFeeConfig {

    @Id
    private Long id;

    @Column(name = "base_fee", nullable = false)
    private BigDecimal baseFee;

    @Column(name = "base_km", nullable = false)
    private BigDecimal baseKm;

    @Column(name = "per_km_tier1", nullable = false)
    private BigDecimal perKmTier1;

    @Column(name = "tier1_max_km", nullable = false)
    private BigDecimal tier1MaxKm;

    @Column(name = "per_km_tier2", nullable = false)
    private BigDecimal perKmTier2;

    @Column(name = "max_distance_km", nullable = false)
    private BigDecimal maxDistanceKm;

    @Column(name = "multi_shop_surcharge", nullable = false)
    private BigDecimal multiShopSurcharge;

    @Column(name = "peak_surcharge", nullable = false)
    private BigDecimal peakSurcharge;

    @Column(name = "peak_enabled", nullable = false)
    private Boolean peakEnabled;

    @Column(name = "peak_hours", nullable = false)
    private String peakHours;

    @Column(name = "road_factor", nullable = false)
    private BigDecimal roadFactor;

    @Column(name = "shipper_app_fee_rate", nullable = false)
    private BigDecimal shipperAppFeeRate;

    @Column(name = "updated_at", nullable = false)
    private OffsetDateTime updatedAt;
}
