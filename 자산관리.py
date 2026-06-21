# -*- coding: utf-8 -*-
"""개인 자산관리 웹사이트 — 로그인 + Google Authenticator 2FA
외부 라이브러리 불필요 (Python 표준 라이브러리만 사용)
실행:  python3 자산관리.py   →  http://localhost:8080
"""
import os, socket, webbrowser, json, hashlib, secrets, time, hmac, struct, base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

HERE    = os.path.dirname(os.path.abspath(__file__))
INDEX   = os.path.join(HERE, "index.html")
AUTH    = os.path.join(HERE, "auth.json")
DATA    = os.path.join(HERE, "자산데이터.json")
PORT    = 8080
BASE    = '/property_management_system'
SESSION_TTL = 8 * 3600  # 8시간


# ── TOTP (RFC 6238) — 외부 라이브러리 없이 구현 ─────────────────────────

def _b32decode(secret: str) -> bytes:
    s = secret.upper().replace(' ', '')
    return base64.b32decode(s + '=' * (-len(s) % 8))

def _hotp(key: bytes, counter: int) -> str:
    h = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    o = h[-1] & 0xf
    code = struct.unpack('>I', h[o:o + 4])[0] & 0x7fff_ffff
    return str(code % 1_000_000).zfill(6)

def totp_verify(secret: str, code: str, window: int = 1) -> bool:
    try:
        key = _b32decode(secret)
        t = int(time.time()) // 30
        return any(_hotp(key, t + d) == str(code).strip().zfill(6)
                   for d in range(-window, window + 1))
    except Exception:
        return False

def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


# ── 비밀번호 (PBKDF2-SHA256) ─────────────────────────────────────────────

def hash_pw(pw: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), 200_000).hex()
    return h, salt

def verify_pw(pw: str, stored: str, salt: str) -> bool:
    h, _ = hash_pw(pw, salt)
    return hmac.compare_digest(h, stored)


# ── Auth 설정 파일 ────────────────────────────────────────────────────────

def load_auth() -> dict | None:
    if not os.path.exists(AUTH):
        return None
    with open(AUTH, encoding='utf-8') as f:
        return json.load(f)

def save_auth(d: dict) -> None:
    with open(AUTH, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


# ── 세션 (인메모리, 서버 재시작 시 초기화) ───────────────────────────────

_sessions: dict[str, float] = {}

def new_session() -> str:
    tok = secrets.token_urlsafe(32)
    _sessions[tok] = time.time() + SESSION_TTL
    return tok

def valid_session(tok: str | None) -> bool:
    exp = _sessions.get(tok) if tok else None
    if exp and time.time() < exp:
        return True
    if tok:
        _sessions.pop(tok, None)
    return False

def get_cookie(headers, name: str) -> str | None:
    for part in (headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k == name:
            return v
    return None


# ── HTML 페이지 ───────────────────────────────────────────────────────────

_CSS = """<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;
  background:#f6f7f9;display:flex;align-items:center;justify-content:center;min-height:100vh}
.card{background:#fff;border:1px solid #e6e8ec;border-radius:16px;padding:36px 32px;
  width:100%;max-width:400px;box-shadow:0 4px 24px rgba(0,0,0,.06)}
h1{font-size:20px;font-weight:700;margin:0 0 6px;color:#1a1c1e}
.sub{font-size:13px;color:#6b7280;margin:0 0 24px;line-height:1.55}
.field{display:flex;flex-direction:column;gap:5px;margin-bottom:14px}
label{font-size:12px;color:#6b7280;font-weight:500}
input{width:100%;font-size:15px;padding:10px 12px;border:1px solid #e6e8ec;
  border-radius:9px;outline:none;transition:border .15s;font-family:inherit}
input:focus{border-color:#185fa5}
.btn{width:100%;padding:11px;background:#185fa5;color:#fff;border:none;border-radius:9px;
  font-size:15px;font-weight:600;cursor:pointer;margin-top:10px}
.btn:hover{opacity:.92}
.err{color:#c0392b;font-size:13px;margin:0 0 16px;padding:10px 12px;
  background:#fff0f0;border-radius:8px;border:1px solid #f5c6cb}
.secret{background:#f0f2f5;border-radius:10px;padding:14px;font-family:monospace;
  font-size:16px;letter-spacing:.15em;text-align:center;color:#1a1c1e;margin:14px 0;word-break:break-all}
.note{font-size:12px;color:#6b7280;line-height:1.65;margin-top:6px}
.step{font-size:11px;font-weight:600;color:#9aa1ab;margin:0 0 20px;
  letter-spacing:.05em;text-transform:uppercase}
#qr{display:flex;justify-content:center;margin:14px 0}
</style>"""

def _page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="ko"><head>{_CSS}'
            f'<title>{title} — 자산관리</title></head>'
            f'<body><div class="card">{body}</div></body></html>')

def login_page(err: str = '') -> str:
    e = f'<div class="err">{err}</div>' if err else ''
    return _page('로그인', f'''
<h1>💼 개인 자산관리</h1>
<p class="sub">로그인하여 계속하세요.</p>
{e}
<form method="POST" action="{BASE}/login">
  <div class="field"><label>비밀번호</label>
    <input type="password" name="pw" autofocus placeholder="비밀번호 입력"></div>
  <div class="field"><label>Google OTP (6자리)</label>
    <input type="text" name="otp" inputmode="numeric" maxlength="6"
      placeholder="000000" autocomplete="one-time-code"></div>
  <button class="btn">로그인</button>
</form>''')

def setup_pw_page(err: str = '') -> str:
    e = f'<div class="err">{err}</div>' if err else ''
    return _page('초기 설정', f'''
<p class="step">1 / 2 — 비밀번호 설정</p>
<h1>초기 설정</h1>
<p class="sub">처음 사용하시는군요. 접속 비밀번호를 설정하세요.</p>
{e}
<form method="POST" action="{BASE}/setup/password">
  <div class="field"><label>비밀번호 (6자 이상)</label>
    <input type="password" name="pw" autofocus placeholder="비밀번호 입력"></div>
  <div class="field"><label>비밀번호 확인</label>
    <input type="password" name="pw2" placeholder="비밀번호 재입력"></div>
  <button class="btn">다음 →</button>
</form>''')

def setup_otp_page(secret: str, err: str = '') -> str:
    uri = (f'otpauth://totp/%EC%9E%90%EC%82%B0%EA%B4%80%EB%A6%AC'
           f'?secret={secret}&issuer=%EC%9E%90%EC%82%B0%EA%B4%80%EB%A6%AC')
    e = f'<div class="err" style="margin-top:14px">{err}</div>' if err else ''
    return _page('OTP 설정', f'''
<p class="step">2 / 2 — Google Authenticator 등록</p>
<h1>OTP 설정</h1>
<p class="sub">Google Authenticator 앱으로 QR코드를 스캔하거나,
  앱에서 <b>설정 키 입력</b>으로 아래 키를 직접 입력하세요.</p>
<div id="qr"></div>
<div class="secret">{secret}</div>
<p class="note">Google Authenticator → <b>+</b> → <b>설정 키 입력</b>에서 위 키 입력 가능</p>
{e}
<form method="POST" action="{BASE}/setup/verify">
  <div class="field" style="margin-top:20px">
    <label>앱에 표시된 6자리 코드로 확인</label>
    <input type="text" name="otp" inputmode="numeric" maxlength="6"
      placeholder="000000" autofocus autocomplete="one-time-code"></div>
  <button class="btn">등록 완료</button>
</form>
<script src="https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js"></script>
<script>
try{{new QRCode(document.getElementById('qr'),{{
  text:"{uri}",width:180,height:180,
  colorDark:"#1a1c1e",colorLight:"#ffffff"}})}}catch(e){{}}
</script>''')


# ── HTTP 핸들러 ───────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):

    def _send(self, code: int, body: str, ct: str = 'text/html;charset=utf-8',
              extra: dict | None = None) -> None:
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ct)
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def _redirect(self, loc: str, extra: dict | None = None) -> None:
        self.send_response(303)
        self.send_header('Location', loc)
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _body_params(self) -> dict[str, str]:
        n = int(self.headers.get('Content-Length', 0))
        return {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}

    def _tok(self) -> str | None:
        return get_cookie(self.headers, 'session')

    def _authed(self) -> bool:
        return valid_session(self._tok())

    def _cookie_set(self, tok: str) -> dict:
        return {'Set-Cookie':
                f'session={tok}; Max-Age={SESSION_TTL}; Path={BASE}; HttpOnly; SameSite=Strict'}

    def _cookie_clear(self) -> dict:
        return {'Set-Cookie': f'session=; Max-Age=0; Path={BASE}; HttpOnly'}

    # ── GET ──────────────────────────────────────────────────────────────

    def do_GET(self) -> None:
        auth = load_auth()
        path = self.path.split('?')[0]

        # 초기 설정 필요
        if not auth:
            if path != f'{BASE}/setup':
                self._redirect(f'{BASE}/setup')
            else:
                self._send(200, setup_pw_page())
            return

        # 비밀번호는 설정됐지만 OTP 미완료
        if not auth.get('totp_done'):
            if path != f'{BASE}/setup/verify':
                self._redirect(f'{BASE}/setup/verify')
            else:
                self._send(200, setup_otp_page(auth['totp_secret']))
            return

        # 로그인 페이지
        if path == f'{BASE}/login':
            if self._authed():
                self._redirect(f'{BASE}/')
            else:
                self._send(200, login_page())
            return

        # 로그아웃
        if path == f'{BASE}/logout':
            _sessions.pop(self._tok(), None)
            self._redirect(f'{BASE}/login', self._cookie_clear())
            return

        # 보호된 영역
        if not self._authed():
            self._redirect(f'{BASE}/login')
            return

        if path in (f'{BASE}/', f'{BASE}/index.html', BASE):
            try:
                self._send(200, open(INDEX, encoding='utf-8').read())
            except FileNotFoundError:
                self._send(500, 'index.html을 찾을 수 없습니다.', 'text/plain;charset=utf-8')
            return

        if path == f'{BASE}/data':
            try:
                with open(DATA, encoding='utf-8') as f:
                    d = f.read()
            except FileNotFoundError:
                d = '{"accounts":[],"history":[]}'
            self._send(200, d, 'application/json;charset=utf-8')
            return

        self._send(404, '찾을 수 없습니다.', 'text/plain;charset=utf-8')

    # ── POST ─────────────────────────────────────────────────────────────

    def do_POST(self) -> None:
        auth = load_auth()
        path = self.path.split('?')[0]

        # 데이터 저장 (JSON body, 인증 필요)
        if path == f'{BASE}/data':
            if not self._authed():
                self._send(401, '{"error":"unauthorized"}', 'application/json')
                return
            n = int(self.headers.get('Content-Length', 0) or 0)
            body = self.rfile.read(n) if n else b''
            try:
                d = json.loads(body)
                with open(DATA, 'w', encoding='utf-8') as f:
                    json.dump(d, f, ensure_ascii=False, indent=2)
                self._send(200, '{"ok":true}', 'application/json')
            except Exception:
                self._send(400, '{"error":"invalid"}', 'application/json')
            return

        p = self._body_params()

        # 비밀번호 설정
        if path == f'{BASE}/setup/password':
            pw, pw2 = p.get('pw', ''), p.get('pw2', '')
            if len(pw) < 6:
                self._send(200, setup_pw_page('비밀번호는 6자 이상이어야 합니다.'))
                return
            if pw != pw2:
                self._send(200, setup_pw_page('비밀번호가 일치하지 않습니다.'))
                return
            h, s = hash_pw(pw)
            save_auth({'pw_hash': h, 'pw_salt': s,
                       'totp_secret': new_totp_secret(), 'totp_done': False})
            self._redirect(f'{BASE}/setup/verify')
            return

        # OTP 등록 확인
        if path == f'{BASE}/setup/verify':
            if not auth:
                self._redirect(f'{BASE}/setup'); return
            if not totp_verify(auth['totp_secret'], p.get('otp', '')):
                self._send(200, setup_otp_page(
                    auth['totp_secret'], 'OTP 코드가 올바르지 않습니다. 다시 시도하세요.'))
                return
            auth['totp_done'] = True
            save_auth(auth)
            self._redirect(f'{BASE}/', self._cookie_set(new_session()))
            return

        # 로그인
        if path == f'{BASE}/login':
            if not auth or not auth.get('totp_done'):
                self._redirect(f'{BASE}/setup'); return
            pw, otp = p.get('pw', ''), p.get('otp', '')
            if (not verify_pw(pw, auth['pw_hash'], auth['pw_salt'])
                    or not totp_verify(auth['totp_secret'], otp)):
                self._send(200, login_page('비밀번호 또는 OTP가 올바르지 않습니다.'))
                return
            self._redirect(f'{BASE}/', self._cookie_set(new_session()))
            return

        self._send(404, 'not found', 'text/plain')

    def log_message(self, *_) -> None:
        pass


# ── 실행 ──────────────────────────────────────────────────────────────────

def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'

if __name__ == '__main__':
    ip = lan_ip()
    auth = load_auth()
    print('\n  💼  개인 자산관리 웹사이트 실행 중')
    print('  ────────────────────────────────────────')
    print(f'   이 PC          :  http://localhost:{PORT}')
    print(f'   집 네트워크 기기:  http://{ip}:{PORT}')
    print('  ────────────────────────────────────────')
    if not auth or not auth.get('totp_done'):
        print('   ⚠  초기 설정이 필요합니다 → 브라우저에서 진행하세요')
    else:
        print('   ✓  로그인 + 2FA 활성화됨')
    print('   종료하려면 이 창에서 Ctrl + C\n')
    try:
        webbrowser.open(f'http://localhost:{PORT}')
    except Exception:
        pass
    try:
        ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print('\n  서버를 종료했습니다.')
