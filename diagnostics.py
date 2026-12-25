"""Bounded diagnostics: no request bodies, tokens, personal data or query strings."""
import logging
from logging.handlers import RotatingFileHandler
import traceback
from flask import has_request_context, request

log = logging.getLogger('clipcut.diagnostics')

def start(directory):
    if log.handlers:
        return
    handler = RotatingFileHandler(directory / 'requests.log', maxBytes=2097152,
                                  backupCount=3, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    logging.getLogger('waitress.queue').addHandler(handler)

def context():
    if not has_request_context():
        return 'background'
    route = request.url_rule.rule if request.url_rule else 'unknown'
    return f"{request.environ.get('cc.id','-')} {request.method} {route}"

def failure(label, exc):
    # Include every frame without request data, credentials or external error bodies.
    parts = []
    seen = set()
    while exc and id(exc) not in seen:
        seen.add(id(exc))
        frames = ''.join(traceback.format_tb(exc.__traceback__))
        parts.append('Traceback (most recent call last):\n'+frames+type(exc).__name__)
        exc = exc.__cause__ or exc.__context__
    log.error('%s %s\n%s',context(),label,'\nCaused by: '.join(parts))
