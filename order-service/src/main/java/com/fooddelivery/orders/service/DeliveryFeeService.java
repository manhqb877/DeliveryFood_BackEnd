package com.fooddelivery.orders.service;

import com.fooddelivery.orders.client.CoreServiceClient;
import com.fooddelivery.orders.entity.DeliveryFeeConfig;
import com.fooddelivery.orders.entity.ShipperFeeOverride;
import com.fooddelivery.orders.repository.DeliveryFeeConfigRepository;
import com.fooddelivery.orders.repository.ShipperFeeOverrideRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.client.RestTemplate;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.*;

/**
 * Tính phí giao hàng theo quãng đường thực tế (tham khảo GrabFood/ShopeeFood):
 *   - base_km đầu: base_fee
 *   - base_km → tier1_max_km: per_km_tier1 / km (km lẻ làm tròn lên)
 *   - tier1_max_km → max_distance_km: per_km_tier2 / km
 *   - Đơn ghép 2 quán: + multi_shop_surcharge (quãng đường tính theo tuyến quán 1 → quán 2 → khách)
 *   - Giờ cao điểm: + peak_surcharge
 * Quãng đường lấy từ Vietmap Route API (xe máy); lỗi/timeout → đường chim bay × road_factor.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class DeliveryFeeService {

    private static final ZoneId VN_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");

    private final DeliveryFeeConfigRepository configRepository;
    private final ShipperFeeOverrideRepository overrideRepository;
    private final CoreServiceClient coreServiceClient;

    @Value("${vietmap.api.key:${VIETMAP_API_KEY:}}")
    private String vietmapApiKey;

    private final RestTemplate vietmapClient = buildVietmapClient();

    private static RestTemplate buildVietmapClient() {
        SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
        f.setConnectTimeout(2000);
        f.setReadTimeout(2500);
        return new RestTemplate(f);
    }

    // ───────────────────────── Config ─────────────────────────

    // ───── Cache trong bộ nhớ (giảm gọi Neon/core/Vietmap mỗi lần báo giá) ─────
    private volatile DeliveryFeeConfig configCache;
    private volatile long configCacheAt;
    private static final long CONFIG_TTL_MS = 30_000;
    private static final long SHOP_TTL_MS = 10 * 60_000;
    private static final long ROUTE_TTL_MS = 30 * 60_000;
    private final java.util.concurrent.ConcurrentHashMap<Long, Object[]> shopCoordsCache = new java.util.concurrent.ConcurrentHashMap<>();
    private final java.util.concurrent.ConcurrentHashMap<String, Object[]> routeCache = new java.util.concurrent.ConcurrentHashMap<>();

    public DeliveryFeeConfig getConfig() {
        DeliveryFeeConfig cached = configCache;
        if (cached != null && System.currentTimeMillis() - configCacheAt < CONFIG_TTL_MS) return cached;
        DeliveryFeeConfig fresh = loadConfig();
        configCache = fresh;
        configCacheAt = System.currentTimeMillis();
        return fresh;
    }

    private DeliveryFeeConfig loadConfig() {
        return configRepository.findById(1L).orElseGet(() -> DeliveryFeeConfig.builder()
                .id(1L)
                .baseFee(new BigDecimal("16000")).baseKm(new BigDecimal("3"))
                .perKmTier1(new BigDecimal("5000")).tier1MaxKm(new BigDecimal("10"))
                .perKmTier2(new BigDecimal("6000")).maxDistanceKm(new BigDecimal("15"))
                .multiShopSurcharge(new BigDecimal("5000")).peakSurcharge(new BigDecimal("3000"))
                .peakEnabled(true).peakHours("11-13,17-20").roadFactor(new BigDecimal("1.3"))
                .shipperAppFeeRate(new BigDecimal("10")).updatedAt(OffsetDateTime.now())
                .build());
    }

    @Transactional
    public DeliveryFeeConfig updateConfig(Map<String, Object> body) {
        configCache = null; // admin sửa biểu phí → áp dụng ngay
        DeliveryFeeConfig c = loadConfig();
        c.setId(1L);
        if (body.get("baseFee") != null) c.setBaseFee(dec(body.get("baseFee")));
        if (body.get("baseKm") != null) c.setBaseKm(dec(body.get("baseKm")));
        if (body.get("perKmTier1") != null) c.setPerKmTier1(dec(body.get("perKmTier1")));
        if (body.get("tier1MaxKm") != null) c.setTier1MaxKm(dec(body.get("tier1MaxKm")));
        if (body.get("perKmTier2") != null) c.setPerKmTier2(dec(body.get("perKmTier2")));
        if (body.get("maxDistanceKm") != null) c.setMaxDistanceKm(dec(body.get("maxDistanceKm")));
        if (body.get("multiShopSurcharge") != null) c.setMultiShopSurcharge(dec(body.get("multiShopSurcharge")));
        if (body.get("peakSurcharge") != null) c.setPeakSurcharge(dec(body.get("peakSurcharge")));
        if (body.get("peakEnabled") != null) c.setPeakEnabled(Boolean.valueOf(body.get("peakEnabled").toString()));
        if (body.get("peakHours") != null) c.setPeakHours(body.get("peakHours").toString());
        if (body.get("roadFactor") != null) c.setRoadFactor(dec(body.get("roadFactor")));
        if (body.get("shipperAppFeeRate") != null) {
            BigDecimal r = dec(body.get("shipperAppFeeRate"));
            if (r.compareTo(BigDecimal.ZERO) < 0 || r.compareTo(new BigDecimal("100")) > 0)
                throw new IllegalArgumentException("Tỉ lệ phí dùng app phải trong khoảng 0–100%");
            c.setShipperAppFeeRate(r);
        }
        c.setUpdatedAt(OffsetDateTime.now());
        DeliveryFeeConfig saved = configRepository.save(c);
        configCache = null;
        return saved;
    }

    // ───────────────────── Phí dùng app Shipper ─────────────────────

    public Map<String, Object> getShipperRate(Long shipperId) {
        Optional<ShipperFeeOverride> o = shipperId != null ? overrideRepository.findById(shipperId) : Optional.empty();
        Map<String, Object> res = new LinkedHashMap<>();
        res.put("shipperId", shipperId);
        res.put("rate", o.map(ShipperFeeOverride::getRate).orElse(getConfig().getShipperAppFeeRate()));
        res.put("isOverride", o.isPresent());
        return res;
    }

    public List<ShipperFeeOverride> listOverrides() {
        return overrideRepository.findAll();
    }

    @Transactional
    public ShipperFeeOverride upsertOverride(Long shipperId, Map<String, Object> body) {
        BigDecimal rate = dec(body.get("rate"));
        if (rate.compareTo(BigDecimal.ZERO) < 0 || rate.compareTo(new BigDecimal("100")) > 0)
            throw new IllegalArgumentException("Tỉ lệ phí dùng app phải trong khoảng 0–100%");
        ShipperFeeOverride o = overrideRepository.findById(shipperId).orElse(new ShipperFeeOverride());
        o.setShipperId(shipperId);
        if (body.get("shipperName") != null) o.setShipperName(body.get("shipperName").toString());
        o.setRate(rate);
        o.setUpdatedAt(OffsetDateTime.now());
        return overrideRepository.save(o);
    }

    @Transactional
    public void deleteOverride(Long shipperId) {
        overrideRepository.deleteById(shipperId);
    }

    // ───────────────────────── Báo giá phí ship ─────────────────────────

    /**
     * Báo giá phí ship. Trả về map gồm: distanceKm, distanceSource (VIETMAP|ESTIMATE|NONE),
     * baseFee, distanceFee, multiShopSurcharge, peakSurcharge, deliveryFee, outOfRange, maxDistanceKm, breakdown.
     */
    public Map<String, Object> quote(Long shopId, Long shop2Id, Double lat, Double lng) {
        DeliveryFeeConfig c = getConfig();

        List<double[]> points = new ArrayList<>();
        double[] s1 = shopCoords(shopId);
        if (s1 != null) points.add(s1);
        if (shop2Id != null) {
            double[] s2 = shopCoords(shop2Id);
            if (s2 != null) points.add(s2);
        }
        boolean hasCustomer = lat != null && lng != null && !(lat == 0 && lng == 0);
        if (hasCustomer) points.add(new double[]{lat, lng});

        Double distanceKm = null;
        String source = "NONE";
        if (s1 != null && hasCustomer && points.size() >= 2) {
            Double road = vietmapDistanceKm(points);
            if (road != null) {
                distanceKm = road;
                source = "VIETMAP";
            } else {
                double straight = 0;
                for (int i = 1; i < points.size(); i++) straight += haversineKm(points.get(i - 1), points.get(i));
                distanceKm = straight * c.getRoadFactor().doubleValue();
                source = "ESTIMATE";
            }
            distanceKm = Math.round(distanceKm * 10) / 10.0;
        }
        return computeFee(c, distanceKm, source, shop2Id != null, ZonedDateTime.now(VN_ZONE).getHour());
    }

    /** Tính phí từ quãng đường (tách riêng để dễ kiểm thử). */
    static Map<String, Object> computeFee(DeliveryFeeConfig c, Double distanceKm, String source, boolean multiShop, int hourVN) {
        BigDecimal base = c.getBaseFee();
        BigDecimal distanceFee = BigDecimal.ZERO;
        List<String> breakdown = new ArrayList<>();
        breakdown.add(String.format("%s km đầu: %,.0fđ", c.getBaseKm().stripTrailingZeros().toPlainString(), base.doubleValue()));

        if (distanceKm != null) {
            double baseKm = c.getBaseKm().doubleValue();
            double t1Max = c.getTier1MaxKm().doubleValue();
            if (distanceKm > baseKm) {
                int t1Km = (int) Math.ceil(Math.min(distanceKm, t1Max) - baseKm - 1e-9);
                if (t1Km > 0) {
                    BigDecimal f = c.getPerKmTier1().multiply(BigDecimal.valueOf(t1Km));
                    distanceFee = distanceFee.add(f);
                    breakdown.add(String.format("+%d km × %,.0fđ: %,.0fđ", t1Km, c.getPerKmTier1().doubleValue(), f.doubleValue()));
                }
            }
            if (distanceKm > t1Max) {
                int t2Km = (int) Math.ceil(distanceKm - t1Max - 1e-9);
                if (t2Km > 0) {
                    BigDecimal f = c.getPerKmTier2().multiply(BigDecimal.valueOf(t2Km));
                    distanceFee = distanceFee.add(f);
                    breakdown.add(String.format("+%d km × %,.0fđ: %,.0fđ", t2Km, c.getPerKmTier2().doubleValue(), f.doubleValue()));
                }
            }
        }

        BigDecimal multi = multiShop ? c.getMultiShopSurcharge() : BigDecimal.ZERO;
        if (multi.signum() > 0) breakdown.add(String.format("Ghép 2 quán: +%,.0fđ", multi.doubleValue()));

        BigDecimal peak = (Boolean.TRUE.equals(c.getPeakEnabled()) && isPeakHour(c.getPeakHours(), hourVN))
                ? c.getPeakSurcharge() : BigDecimal.ZERO;
        if (peak.signum() > 0) breakdown.add(String.format("Giờ cao điểm: +%,.0fđ", peak.doubleValue()));

        BigDecimal total = base.add(distanceFee).add(multi).add(peak);
        // Làm tròn tới 1.000đ
        total = total.divide(new BigDecimal("1000"), 0, RoundingMode.HALF_UP).multiply(new BigDecimal("1000"));

        boolean outOfRange = distanceKm != null && distanceKm > c.getMaxDistanceKm().doubleValue();

        Map<String, Object> res = new LinkedHashMap<>();
        res.put("distanceKm", distanceKm);
        res.put("distanceSource", source);
        res.put("baseFee", base);
        res.put("distanceFee", distanceFee);
        res.put("multiShopSurcharge", multi);
        res.put("peakSurcharge", peak);
        res.put("deliveryFee", total);
        res.put("outOfRange", outOfRange);
        res.put("maxDistanceKm", c.getMaxDistanceKm());
        res.put("breakdown", breakdown);
        return res;
    }

    static boolean isPeakHour(String peakHours, int hour) {
        if (peakHours == null || peakHours.isBlank()) return false;
        for (String range : peakHours.split(",")) {
            String[] p = range.trim().split("-");
            if (p.length != 2) continue;
            try {
                int from = Integer.parseInt(p[0].trim());
                int to = Integer.parseInt(p[1].trim());
                if (hour >= from && hour < to) return true;
            } catch (NumberFormatException ignored) {
            }
        }
        return false;
    }

    private double[] shopCoords(Long shopId) {
        if (shopId == null) return null;
        Object[] hit = shopCoordsCache.get(shopId);
        if (hit != null && System.currentTimeMillis() - (Long) hit[1] < SHOP_TTL_MS) return (double[]) hit[0];
        double[] v = fetchShopCoords(shopId);
        if (v != null) shopCoordsCache.put(shopId, new Object[]{v, System.currentTimeMillis()});
        return v;
    }

    private double[] fetchShopCoords(Long shopId) {
        try {
            Map<String, Object> s = coreServiceClient.getShopDetails(shopId);
            if (s == null) return null;
            Object la = firstNonNull(s.get("shopLat"), s.get("latitude"), s.get("lat"));
            Object lo = firstNonNull(s.get("shopLng"), s.get("longitude"), s.get("lng"));
            if (la == null || lo == null) return null;
            return new double[]{Double.parseDouble(la.toString()), Double.parseDouble(lo.toString())};
        } catch (Exception e) {
            log.warn("[DeliveryFee] Không lấy được toạ độ quán {}: {}", shopId, e.getMessage());
            return null;
        }
    }

    @SuppressWarnings("unchecked")
    private Double vietmapDistanceKm(List<double[]> points) {
        if (vietmapApiKey == null || vietmapApiKey.isBlank()) return null;
        StringBuilder key = new StringBuilder();
        for (double[] p : points) key.append(String.format(java.util.Locale.ROOT, "%.5f,%.5f;", p[0], p[1]));
        Object[] hit = routeCache.get(key.toString());
        if (hit != null && System.currentTimeMillis() - (Long) hit[1] < ROUTE_TTL_MS) return (Double) hit[0];
        Double km = fetchVietmapDistanceKm(points);
        if (km != null) {
            if (routeCache.size() > 5000) routeCache.clear();
            routeCache.put(key.toString(), new Object[]{km, System.currentTimeMillis()});
        }
        return km;
    }

    @SuppressWarnings("unchecked")
    private Double fetchVietmapDistanceKm(List<double[]> points) {
        try {
            StringBuilder url = new StringBuilder("https://maps.vietmap.vn/api/route?api-version=1.1&vehicle=motorcycle&points_encoded=true&apikey=")
                    .append(vietmapApiKey);
            for (double[] p : points) url.append("&point=").append(p[0]).append(",").append(p[1]);
            Map<String, Object> res = vietmapClient.getForObject(url.toString(), Map.class);
            if (res == null) return null;
            List<Map<String, Object>> paths = (List<Map<String, Object>>) res.get("paths");
            if (paths == null || paths.isEmpty() || paths.get(0).get("distance") == null) return null;
            return Double.parseDouble(paths.get(0).get("distance").toString()) / 1000.0;
        } catch (Exception e) {
            log.warn("[DeliveryFee] Vietmap route lỗi, dùng ước lượng: {}", e.getMessage());
            return null;
        }
    }

    static double haversineKm(double[] a, double[] b) {
        double R = 6371.0;
        double dLat = Math.toRadians(b[0] - a[0]);
        double dLng = Math.toRadians(b[1] - a[1]);
        double h = Math.sin(dLat / 2) * Math.sin(dLat / 2)
                + Math.cos(Math.toRadians(a[0])) * Math.cos(Math.toRadians(b[0])) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
        return 2 * R * Math.asin(Math.sqrt(h));
    }

    private static Object firstNonNull(Object... vals) {
        for (Object v : vals) if (v != null) return v;
        return null;
    }

    private static BigDecimal dec(Object v) {
        if (v == null) throw new IllegalArgumentException("Thiếu giá trị");
        return new BigDecimal(v.toString());
    }
}
