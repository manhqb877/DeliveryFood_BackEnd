package com.fooddelivery.orders.controller;

import com.fooddelivery.orders.entity.DeliveryFeeConfig;
import com.fooddelivery.orders.entity.ShipperFeeOverride;
import com.fooddelivery.orders.service.DeliveryFeeService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * Phí giao hàng theo km + phí dùng app của Shipper.
 *  GET    /orders/delivery-fee/quote?shopId=&shop2Id=&lat=&lng=   báo giá phí ship
 *  GET    /orders/delivery-fee/config                              biểu phí hiện tại
 *  PUT    /orders/delivery-fee/config/admin                        Admin cập nhật biểu phí
 *  GET    /orders/delivery-fee/shipper-rate/{shipperId}            % phí dùng app áp cho shipper
 *  GET    /orders/delivery-fee/shipper-overrides                   danh sách % riêng
 *  PUT    /orders/delivery-fee/shipper-overrides/{shipperId}       đặt % riêng
 *  DELETE /orders/delivery-fee/shipper-overrides/{shipperId}       bỏ % riêng (về mặc định)
 */
@RestController
@RequestMapping("/orders/delivery-fee")
@RequiredArgsConstructor
public class DeliveryFeeController {

    private final DeliveryFeeService deliveryFeeService;

    @GetMapping("/quote")
    public ResponseEntity<Map<String, Object>> quote(
            @RequestParam Long shopId,
            @RequestParam(required = false) Long shop2Id,
            @RequestParam(required = false) Double lat,
            @RequestParam(required = false) Double lng) {
        return ResponseEntity.ok(deliveryFeeService.quote(shopId, shop2Id, lat, lng));
    }

    @GetMapping("/config")
    public ResponseEntity<DeliveryFeeConfig> getConfig() {
        return ResponseEntity.ok(deliveryFeeService.getConfig());
    }

    @PutMapping("/config/admin")
    public ResponseEntity<?> updateConfig(@RequestBody Map<String, Object> body) {
        try {
            return ResponseEntity.ok(deliveryFeeService.updateConfig(body));
        } catch (IllegalArgumentException e) {
            return ResponseEntity.badRequest().body(Map.of("message", e.getMessage()));
        }
    }

    @GetMapping("/shipper-rate/{shipperId}")
    public ResponseEntity<Map<String, Object>> shipperRate(@PathVariable Long shipperId) {
        return ResponseEntity.ok(deliveryFeeService.getShipperRate(shipperId));
    }

    @GetMapping("/shipper-overrides")
    public ResponseEntity<List<ShipperFeeOverride>> overrides() {
        return ResponseEntity.ok(deliveryFeeService.listOverrides());
    }

    @PutMapping("/shipper-overrides/{shipperId}")
    public ResponseEntity<?> upsertOverride(@PathVariable Long shipperId, @RequestBody Map<String, Object> body) {
        try {
            return ResponseEntity.ok(deliveryFeeService.upsertOverride(shipperId, body));
        } catch (IllegalArgumentException e) {
            return ResponseEntity.badRequest().body(Map.of("message", e.getMessage()));
        }
    }

    @DeleteMapping("/shipper-overrides/{shipperId}")
    public ResponseEntity<Void> deleteOverride(@PathVariable Long shipperId) {
        deliveryFeeService.deleteOverride(shipperId);
        return ResponseEntity.noContent().build();
    }
}
