#!/bin/bash
# 더블클릭하면 자산 대시보드 웹 서버가 켜집니다.
cd "$(dirname "$0")"
echo "필요한 구성요소(openpyxl) 확인 중..."
python3 -m pip install --user --quiet openpyxl 2>/dev/null
echo "서버를 시작합니다. 브라우저가 자동으로 열립니다."
python3 app.py
