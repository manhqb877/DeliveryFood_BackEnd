#!/usr/bin/env bash
# Chạy 1 lần trên server mới: clone code, cài timer auto-deploy, deploy lần đầu.
set -e
APP=/home/ubuntu/app; mkdir -p $APP; cd $APP
[ -d DeliveryFood_BackEnd ] || git clone -q https://github.com/manhqb877/DeliveryFood_BackEnd.git
[ -d DeliveryFood_FrontEnd ] || git clone -q https://github.com/manhqb877/DeliveryFood_FrontEnd.git
sudo cp DeliveryFood_BackEnd/deploy/kltn-deploy.service DeliveryFood_BackEnd/deploy/kltn-deploy.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now kltn-deploy.timer
DeliveryFood_BackEnd/deploy/deploy.sh --force
