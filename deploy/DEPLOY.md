# Deploy KLTN DeliveryFood lên AWS

| | |
|---|---|
| Server | EC2 `m7i-flex.large` (2 vCPU, 8 GB), Ubuntu 24.04, Sydney `ap-southeast-2`, id `i-030d6a1dfd4536a07` |
| IP cố định | `3.105.125.29` (Elastic IP) |
| Web khách | https://3-105-125-29.sslip.io |
| Admin / Shop | https://admin.3-105-125-29.sslip.io |
| API Gateway | https://api.3-105-125-29.sslip.io |

HTTPS do Caddy tự xin chứng chỉ Let's Encrypt (domain miễn phí qua sslip.io).

## Bật / tắt server (tiết kiệm tiền)
Mở **AWS CloudShell** (icon `>_` trên thanh AWS Console, region Sydney) rồi gõ:
```bash
./kltn.sh on       # bật — đợi 3-5 phút
./kltn.sh off      # tắt
./kltn.sh status
```
Tắt máy vẫn giữ nguyên dữ liệu, IP và URL. Khi bật, toàn bộ container tự chạy lại.

## CI/CD — mỗi lần merge vào `main`
1. GitHub Actions (`.github/workflows/ci.yml`) build/kiểm tra code.
2. Server tự kiểm tra GitHub mỗi 2 phút (systemd timer `kltn-deploy.timer`). Thấy commit mới trên `main` **và CI xanh** → kéo code, build, chạy lại. CI đỏ → không deploy.
3. Không cần lưu secret/khóa nào trên GitHub.

Log deploy: `ssh -i ~/.ssh/kltn-aws ubuntu@3.105.125.29 tail -f app/deploy.log`
Deploy ngay: `ssh -i ~/.ssh/kltn-aws ubuntu@3.105.125.29 app/DeliveryFood_BackEnd/deploy/deploy.sh --force`

## File cấu hình bí mật
`/home/ubuntu/app/DeliveryFood_BackEnd/.env` trên server (copy từ `.env` local + `DOMAIN=3-105-125-29.sslip.io`). Không commit file này.

## SePay webhook (tuỳ chọn)
URL: `https://api.3-105-125-29.sslip.io/api/v1/payments/sepay/webhook` — không bắt buộc vì hệ thống đã tự dò giao dịch (polling).

## Mobile (Expo)
Build APK trỏ về server: trong `AppCustomer`/`AppShipper` đặt `EXPO_PUBLIC_GATEWAY_URL=https://api.3-105-125-29.sslip.io` rồi `npx eas-cli build -p android --profile preview`.
