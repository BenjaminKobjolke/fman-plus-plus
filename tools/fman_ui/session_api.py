"""Local scripting API access for one UI automation session."""

import json
import math
from pathlib import Path
import socket
from urllib.error import HTTPError
from urllib.request import Request, urlopen


DEFAULT_REQUEST_TIMEOUT = 3


def api(session, method, path, payload=None, *, timeout=DEFAULT_REQUEST_TIMEOUT):
	if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or \
			not math.isfinite(timeout) or timeout <= 0:
		raise ValueError('Request timeout must be a positive finite number.')
	token = Path(session['token_path']).read_text(encoding='utf-8').strip()
	data = None if payload is None else json.dumps(payload).encode('utf-8')
	request = Request(
		'http://127.0.0.1:%d%s' % (session['port'], path), data=data,
		headers={'Authorization': 'Bearer ' + token}, method=method,
	)
	try:
		with urlopen(request, timeout=timeout) as response:
			if response.headers.get_content_type() == 'image/png':
				return response.read()
			return json.loads(response.read().decode('utf-8'))
	except HTTPError as error:
		try:
			message = json.loads(error.read().decode('utf-8')).get('error')
		except (ValueError, AttributeError):
			message = str(error)
		raise RuntimeError(message or str(error)) from error


def reserve_port():
	with socket.socket() as listener:
		listener.bind(('127.0.0.1', 0))
		return listener.getsockname()[1]
