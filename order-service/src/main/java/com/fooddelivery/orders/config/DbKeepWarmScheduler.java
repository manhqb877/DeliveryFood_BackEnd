package com.fooddelivery.orders.config;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * Giữ DB Neon (free tier) không bị "ngủ" (scale-to-zero sau ~5 phút rảnh) khi backend đang chạy.
 * Ping HikariCP keepalive đi qua pgbouncer (host -pooler) nên không đánh thức compute;
 * truy vấn SELECT 1 thật mỗi 4 phút thì có → tránh request đầu tiên chờ 3–8 giây.
 * Tắt bằng DB_KEEP_WARM_ENABLED=false.
 */
@Slf4j
@Component
@EnableScheduling
@RequiredArgsConstructor
@ConditionalOnProperty(name = "db.keep-warm.enabled", havingValue = "true", matchIfMissing = true)
public class DbKeepWarmScheduler {

    private final JdbcTemplate jdbcTemplate;

    @Scheduled(initialDelay = 60_000, fixedDelayString = "${db.keep-warm.interval-ms:240000}")
    public void keepWarm() {
        try {
            jdbcTemplate.queryForObject("SELECT 1", Integer.class);
        } catch (Exception e) {
            log.warn("[DbKeepWarm] Ping DB lỗi: {}", e.getMessage());
        }
    }
}
