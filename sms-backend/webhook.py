"""WSGI webhook: fixed canonical URL, signed requests, no public database API."""
import base64
import hashlib
import hmac
import os
import re
from urllib.parse import parse_qsl, urlsplit
from xml.sax.saxutils import escape

from consent import ConsentStore


def signature(token, url, params):
    payload = url + ''.join(key + params[key] for key in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()).decode()


def create_app(store, token, account_sid, public_url, number='+18446112002', enabled=False):
    parsed = urlsplit(public_url)
    if (not token or not re.fullmatch(r'AC[0-9a-fA-F]{32}', account_sid)
            or parsed.scheme != 'https' or not parsed.netloc or parsed.query or parsed.fragment
            or parsed.username or parsed.password or parsed.path != '/twilio/inbound'):
        raise ValueError('Valid secret, account SID and fixed HTTPS webhook URL are required')

    def app(env, start_response):
        def respond(code, body='', content_type='text/plain; charset=utf-8'):
            data = body.encode()
            start_response(code, [('Content-Type', content_type), ('Content-Length',str(len(data))),('Cache-Control','no-store')])
            return [data]
        if env.get('PATH_INFO') != '/twilio/inbound':
            return respond('404 Not Found')
        if env.get('REQUEST_METHOD') != 'POST' or env.get('QUERY_STRING'):
            return respond('405 Method Not Allowed')
        if env.get('CONTENT_TYPE','').split(';')[0].strip().lower() != 'application/x-www-form-urlencoded':
            return respond('415 Unsupported Media Type')
        try:
            length = int(env.get('CONTENT_LENGTH',''))
            if not 0 < length <= 16384:
                return respond('413 Payload Too Large')
            raw = env['wsgi.input'].read(length)
            if len(raw) != length:
                return respond('400 Bad Request')
            pairs = parse_qsl(raw.decode('utf-8'), keep_blank_values=True, max_num_fields=100, errors='strict')
            params = dict(pairs)
            if len(params) != len(pairs):
                return respond('400 Bad Request')
        except (ValueError, UnicodeError, KeyError):
            return respond('400 Bad Request')
        supplied = env.get('HTTP_X_TWILIO_SIGNATURE','')
        if not re.fullmatch(r'[A-Za-z0-9+/]{27}=', supplied) or not hmac.compare_digest(signature(token,public_url,params), supplied):
            return respond('403 Forbidden')
        if (params.get('AccountSid') != account_sid or params.get('To') != number
                or not re.fullmatch(r'\+1[2-9]\d{9}', params.get('From',''))
                or not re.fullmatch(r'(?:SM|MM)[0-9a-fA-F]{32}',params.get('MessageSid',''))
                or params.get('OptOutType','') not in {'','START','STOP','HELP'}):
            return respond('403 Forbidden')
        try:
            reply = store.handle(params['MessageSid'], params['From'], params.get('Body',''),
                params.get('OptOutType',''), enabled=enabled)
        except Exception:
            # Do not log phone numbers, request bodies, credentials, or SQL values.
            return respond('503 Service Unavailable')
        xml = '<Response>' + (f'<Message>{escape(reply)}</Message>' if reply else '') + '</Response>'
        return respond('200 OK',xml,'text/xml; charset=utf-8')
    return app


def from_environment():
    os.umask(0o077)
    store = ConsentStore(os.environ['CONSENT_DB'], os.environ['CONSENT_POLICY_VERSION'])
    return create_app(store, os.environ['TWILIO_AUTH_TOKEN'], os.environ['TWILIO_ACCOUNT_SID'],
        os.environ['PUBLIC_WEBHOOK_URL'], enabled=os.environ.get('LIVE_SMS_ENABLED') == 'true')

