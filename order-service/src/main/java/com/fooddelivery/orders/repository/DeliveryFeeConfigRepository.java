package com.fooddelivery.orders.repository;

import com.fooddelivery.orders.entity.DeliveryFeeConfig;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

@Repository
public interface DeliveryFeeConfigRepository extends JpaRepository<DeliveryFeeConfig, Long> {
}
