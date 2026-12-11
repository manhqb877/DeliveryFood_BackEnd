package com.fooddelivery.orders.repository;

import com.fooddelivery.orders.entity.ShipperFeeOverride;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

@Repository
public interface ShipperFeeOverrideRepository extends JpaRepository<ShipperFeeOverride, Long> {
}
