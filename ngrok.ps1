# ============================================================
# ngrok tunnel script for DeliveryFood Backend
# Domain: carpool-penalty-dragster.ngrok-free.dev -> :8080
# ============================================================

$NGROK_DOMAIN = "carpool-penalty-dragster.ngrok-free.dev"
$LOCAL_PORT   = 8080

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  DeliveryFood - ngrok Tunnel" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Domain : https://$NGROK_DOMAIN" -ForegroundColor Green
Write-Host "  Port   : $LOCAL_PORT (API Gateway)" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

npx ngrok http --url=$NGROK_DOMAIN $LOCAL_PORT
