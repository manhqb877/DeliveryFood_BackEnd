#!/usr/bin/env bash
# Bật/tắt server KLTN trên AWS (chạy trong AWS CloudShell, region Sydney ap-southeast-2)
#   ./kltn.sh on      bật server (~3-5 phút sau web mới chạy đủ)
#   ./kltn.sh off     tắt server (ngừng tính tiền máy; chỉ còn ổ đĩa + IP ~ vài USD/tháng)
#   ./kltn.sh status  xem trạng thái
export AWS_DEFAULT_REGION=ap-southeast-2
IID=i-030d6a1dfd4536a07
D=deliveryfoodmanh.io.vn
case "${1:-status}" in
  on)  aws ec2 start-instances --instance-ids $IID >/dev/null && echo "Đang bật..." \
       && aws ec2 wait instance-running --instance-ids $IID && echo "ĐÃ BẬT. Đợi ~3-5 phút cho các service khởi động:" \
       && echo "  Web khách : https://$D" && echo "  Admin/Shop: https://admin.$D" && echo "  API       : https://api.$D" ;;
  off) aws ec2 stop-instances --instance-ids $IID >/dev/null && echo "Đang tắt..." \
       && aws ec2 wait instance-stopped --instance-ids $IID && echo "ĐÃ TẮT (không còn tính tiền máy)." ;;
  status) aws ec2 describe-instances --instance-ids $IID --query 'Reservations[0].Instances[0].[State.Name,InstanceType,PublicIpAddress]' --output text ;;
  *) echo "Dùng: ./kltn.sh on | off | status" ;;
esac
