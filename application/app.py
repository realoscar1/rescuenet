"""Run one RescueNet zone. Flask is preferred; preview uses only Python stdlib."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from core import Node

STATIC = Path(__file__).parent / 'static'


def flask_server(node, host, port):
    from flask import Flask, request, jsonify, send_from_directory
    app = Flask(__name__, static_folder=None)
    app.config['MAX_CONTENT_LENGTH'] = 4096

    @app.get('/')
    def home():
        return send_from_directory(STATIC, 'index.html')

    @app.get('/static/<path:name>')
    def assets(name):
        return send_from_directory(STATIC, name)

    @app.route('/api/<path:rest>', methods=['GET','POST'])
    @app.route('/peer/<path:rest>', methods=['GET','POST'])
    def api(rest):
        status, result = node.dispatch(request.method,request.path,request.get_json(silent=True))
        return jsonify(result),status

    app.run(host=host,port=port,debug=False,threaded=True,use_reloader=False)


def preview_server(node, host, port):
    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            path = urlsplit(self.path).path
            if self.command == 'GET' and path in ('/','/static/style.css','/static/script.js'):
                filename, mime = {'/':('index.html','text/html'),'/static/style.css':('style.css','text/css'),'/static/script.js':('script.js','text/javascript')}[path]
                body = (STATIC / filename).read_bytes()
                status = 200
            else:
                mime = 'application/json'
                try:
                    size = int(self.headers.get('Content-Length',0))
                    if not 0 <= size <= 4096:
                        raise ValueError('Pedido demasiado grande')
                    data = json.loads(self.rfile.read(size)) if size else None
                    status, result = node.dispatch(self.command,path,data)
                except ValueError as exc:
                    status,result = 400,{'error':str(exc)}
                body = json.dumps(result,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type',mime+'; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = handle_request
        def log_message(self,*args):
            pass
    ThreadingHTTPServer((host,port),Handler).serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='RescueNet gateway')
    parser.add_argument('--zone', choices=['A','B'], required=True)
    parser.add_argument('--port', type=int, default=5000)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--peer', required=True)
    parser.add_argument('--db')
    parser.add_argument('--simulate', action='store_true')
    parser.add_argument('--radio-port', default='auto', help='USB serial port, auto (one detected port), or off')
    parser.add_argument('--radio-dir', default='runtime/radio')
    parser.add_argument('--preview', action='store_true', help='Local simulator without external dependencies')
    args = parser.parse_args()
    if args.preview and (not args.simulate or args.host != '127.0.0.1'):
        parser.error('Preview is only for local simulation on 127.0.0.1')
    node = Node(args.zone,args.peer,args.db or f'runtime/zone_{args.zone}.db',args.simulate,args.radio_dir,radio_port=args.radio_port)
    node.start()
    print(f'RescueNet Zone {args.zone}: http://{args.host}:{args.port}',flush=True)
    try:
        if args.preview:
            preview_server(node,args.host,args.port)
        else:
            flask_server(node,args.host,args.port)
    finally:
        node.stop()
