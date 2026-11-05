"""Five-minute local HTTP connectivity probe. No app data or directory serving."""
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import ipaddress,time

ROOT=Path(__file__).resolve().parents[1]
class Probe(BaseHTTPRequestHandler):
    def do_GET(self):
        if not ipaddress.ip_address(self.client_address[0]).is_private:
            self.send_error(403);return
        if self.path.split('?')[0]=='/':
            payload='QatysAI: сеть работает. Следующий шаг — проверка HTTPS-сертификата.'.encode('utf-8');kind='text/plain; charset=utf-8'
        elif self.path.split('?')[0] in ('/ai-camera-local-ca.cer','/qatysai-local-ca.cer'):
            payload=(ROOT/'certs/ai-camera-local-ca.cer').read_bytes();kind='application/x-x509-ca-cert'
        else:self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(payload)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(payload)
    def log_message(self,*args):pass

if __name__=='__main__':
    end=time.monotonic()+300
    with HTTPServer(('0.0.0.0',8080),Probe) as server:
        server.timeout=1
        while time.monotonic()<end:server.handle_request()
