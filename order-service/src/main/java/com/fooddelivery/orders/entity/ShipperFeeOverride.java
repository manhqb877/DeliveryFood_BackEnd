package com.fooddelivery.orders.entity;

import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.OffsetDateTime;

/** % phí dùng app riêng cho từng Shipper (ghi đè mức mặc định trong delivery_fee_config). */
@Entity
@Table(name = "shipper_fee_overrides", schema = "orders")
@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ShipperFeeOverride {

    @Id
    @Column(name = "shipper_id")
    private Long shipperId;

    @Column(name = "shipper_name")
    private String shipperName;

    @Column(nullable = false)
    private BigDecimal rate;

    @Column(name = "updated_at", nullable = false)
    private OffsetDateTime updatedAt;
}
