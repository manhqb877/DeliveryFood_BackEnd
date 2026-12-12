# Deploy KLTN DeliveryFood lên AWS

| | |
|---|---|
| Server | EC2 `m7i-flex.large` (2 vCPU, 8 GB), Ubuntu 24.04, Sydney `ap-southeast-2`, id `i-030d6a1dfd4536a07` |
| IP cố định | `3.105.125.29` (Elastic IP) |
| Web khách | https://deliveryfoodmanh.io.vn (dự phòng: https://3-105-125-29.sslip.io) |
| Admin / Shop | https://admin.deliveryfoodmanh.io.vn |
| API Gateway | https://api.deliveryfoodmanh.io.vn |

HTTPS do Caddy tự xin chứng chỉ Let's Encrypt. Tên miền `deliveryfoodmanh.io.vn` (iNET, DNS: 4 bản ghi A `@`, `www`, `api`, `admin` → 3.105.125.29, tắt OneShield). Địa chỉ sslip.io vẫn chạy song song làm dự phòng.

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
`/home/ubuntu/app/DeliveryFood_BackEnd/.env` trên server (copy từ `.env` local + `DOMAIN=deliveryfoodmanh.io.vn` + `ALT_DOMAIN=3-105-125-29.sslip.io`). Không commit file này.

## SePay webhook (tuỳ chọn)
URL: `https://api.deliveryfoodmanh.io.vn/api/v1/payments/sepay/webhook` (hoặc bản sslip), xác thực **API Key** = `SEPAY_WEBHOOK_API_KEY` trong `.env`. Hệ thống vẫn tự dò giao dịch (polling) nếu webhook lỗi.

## Mobile (Expo)
Build APK trỏ về server: trong `AppCustomer`/`AppShipper` đặt `EXPO_PUBLIC_GATEWAY_URL=https://api.deliveryfoodmanh.io.vn` (đã có trong `eas.json`) rồi `npx eas-cli build -p android --profile preview`.
