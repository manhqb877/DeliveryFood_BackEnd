package com.fooddelivery.payment.repository;

import com.fooddelivery.payment.entity.Transaction;
import com.fooddelivery.payment.enums.TransactionStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.Comparator;
import java.util.List;
import java.util.Optional;

@Repository
public interface TransactionRepository extends JpaRepository<Transaction, Long> {

    List<Transaction> findAllByOrderId(Long orderId);

    Optional<Transaction> findByGatewayTransactionId(String gatewayTransactionId);

    List<Transaction> findAllByGatewayTransactionId(String gatewayTransactionId);

    Optional<Transaction> findByIdempotencyKey(String idempotencyKey);

    /**
     * Lấy giao dịch đại diện của một đơn hàng.
     * <p>
     * Kafka listener (ORDER_CREATED) và API tạo QR (/payments/sepay/qr) có thể chạy song song
     * và cùng tạo bản ghi PENDING cho một đơn. Nếu dùng truy vấn trả về một kết quả duy nhất,
     * Hibernate sẽ ném lỗi "Query did not return a unique result" và luồng kiểm tra thanh toán bị hỏng.
     * Vì vậy: ưu tiên bản ghi SUCCESS, nếu không có thì lấy bản ghi được tạo sớm nhất.
     */
    default Optional<Transaction> findByOrderId(Long orderId) {
        List<Transaction> transactions = findAllByOrderId(orderId);
        if (transactions.isEmpty()) {
            return Optional.empty();
        }
        return transactions.stream()
                .filter(tx -> tx.getStatus() == TransactionStatus.SUCCESS)
                .findFirst()
                .or(() -> transactions.stream().min(Comparator.comparing(Transaction::getId)));
    }
}
