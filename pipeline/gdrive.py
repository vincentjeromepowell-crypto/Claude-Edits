"""Minimal Google Drive client for the overnight runner (stdlib only).

Why not the Drive connector: it refuses uploads over ~7 MB, and a finished cut is 20-90 MB.
This talks to the Drive API directly with an OAuth refresh token that the creator adds once to the
Claude-Edits environment (see pipeline/OVERNIGHT.md):

  GDRIVE_CLIENT_ID, GDRIVE_CLIENT_SECRET, GDRIVE_REFRESH_TOKEN

The token is meant to have the `drive.file` scope: it can only see and change files and folders this
runner created. It can't read or delete anything else in the Drive. So uploads go into a folder tree
the runner owns (config.json drive.output_folder_name); the creator may move that folder anywhere, the runner keeps access.

Every upload carries appProperties {src: <raw Drive file id>}: that is the runner's memory of what is
done, so a fresh cloud session each night knows which raws are already cut without any local state.
"""
import os, sys, json, time, urllib.request, urllib.parse, urllib.error

API = os.environ.get('GDRIVE_API_BASE', 'https://www.googleapis.com')        # override only for tests
SHEETS = os.environ.get('GDRIVE_SHEETS_BASE', 'https://sheets.googleapis.com')
TOKEN_URL = os.environ.get('GDRIVE_TOKEN_URL', 'https://oauth2.googleapis.com/token')
FOLDER = 'application/vnd.google-apps.folder'
CHUNK = 16 * 1024 * 1024        # resumable upload chunk; must be a multiple of 256 KiB


class DriveError(RuntimeError):
    pass


def q_str(s):
    """Quote a value for a Drive query string."""
    return "'" + s.replace('\\', '\\\\').replace("'", "\\'") + "'"


class Drive:
    def __init__(self, client_id, client_secret, refresh_token):
        self.cid, self.secret, self.refresh = client_id, client_secret, refresh_token
        self.token, self.expires = None, 0
        self.refresh_expires_in = None      # seconds left on the refresh token, when Google limits it (Testing mode)

    @classmethod
    def from_env(cls):
        need = ['GDRIVE_CLIENT_ID', 'GDRIVE_CLIENT_SECRET', 'GDRIVE_REFRESH_TOKEN']
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            raise DriveError('missing environment variables ' + ', '.join(missing) +
                             ': add them in the settings of your editing environment (see pipeline/OVERNIGHT.md), then start a new session')
        # Values pasted from a template often keep its wrapping, e.g. GDRIVE_CLIENT_ID=<123-abc...>;
        # Google then answers "OAuth client was not found". Strip whitespace, quotes and angle brackets.
        return cls(*(os.environ[k].strip().strip('<>"\'').strip() for k in need))

    # ---------- HTTP ----------
    def _auth(self):
        if self.token and time.time() < self.expires - 120:
            return self.token
        body = urllib.parse.urlencode(dict(client_id=self.cid, client_secret=self.secret,
                                           refresh_token=self.refresh, grant_type='refresh_token')).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, body), timeout=60) as r:
                d = json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors='ignore')
            hint = (' The refresh token was revoked or has expired. If the OAuth app is still in "Testing", Google expires '
                    'its tokens after 7 days: publish it ("In production") and make a new token.') if 'invalid_grant' in msg else ''
            raise DriveError(f'Google refused the refresh token ({e.code}): {msg[:300]}{hint}') from None
        self.token, self.expires = d['access_token'], time.time() + int(d.get('expires_in', 3600))
        self.refresh_expires_in = int(d['refresh_token_expires_in']) if 'refresh_token_expires_in' in d else None
        return self.token

    def _req(self, method, url, data=None, headers=None, ok=(200,), tries=5):
        for attempt in range(tries):
            h = {'Authorization': 'Bearer ' + self._auth(), **(headers or {})}
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    return r.status, dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                body = e.read()
                if e.code in ok:
                    return e.code, dict(e.headers), body
                if e.code == 401 and attempt == 0:
                    self.token = None; continue
                if e.code in (429, 500, 502, 503, 504) or (e.code == 403 and b'rateLimitExceeded' in body):
                    time.sleep(2 ** attempt); continue
                raise DriveError(f'{method} {url.split("?")[0]} -> {e.code}: {body.decode(errors="ignore")[:400]}') from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == tries - 1:
                    raise DriveError(f'{method} {url.split("?")[0]} failed: {e}') from None
                time.sleep(2 ** attempt)
        raise DriveError(f'{method} {url.split("?")[0]} kept failing')

    def _json(self, method, path, params=None, body=None):
        url = API + path + ('?' + urllib.parse.urlencode(params) if params else '')
        data = json.dumps(body).encode() if body is not None else None
        _, _, out = self._req(method, url, data, {'Content-Type': 'application/json'} if data else None)
        return json.loads(out or b'{}')

    # ---------- queries ----------
    def search(self, q, fields='id,name,webViewLink,appProperties,parents'):
        out, token = [], None
        while True:
            p = dict(q=q + ' and trashed=false', fields=f'nextPageToken,files({fields})', pageSize=200, spaces='drive')
            if token: p['pageToken'] = token
            d = self._json('GET', '/drive/v3/files', p)
            out += d.get('files', [])
            token = d.get('nextPageToken')
            if not token: return out

    def done_sources(self):
        """{raw file id: uploaded cut} for every cut this runner has uploaded (one query for the whole night)."""
        found = {}
        for f in self.search("appProperties has { key='role' and value='cut' }"):
            src = (f.get('appProperties') or {}).get('src')
            if src: found[src] = f
        return found

    def done_jobs(self):
        """{queue job id: uploaded cut} for cuts made from the Edit queue (a re-queued video is a new job)."""
        return {f['appProperties']['job']: f for f in self.search("appProperties has { key='role' and value='cut' }")
                if (f.get('appProperties') or {}).get('job')}

    def folder(self, name, parent=None, props=None):
        """Find or create a folder by name under parent (None = My Drive root)."""
        q = f"mimeType={q_str(FOLDER)} and name={q_str(name)} and {q_str(parent or 'root')} in parents"
        hit = self.search(q)
        if hit: return hit[0]
        meta = dict(name=name, mimeType=FOLDER, appProperties=props or {})
        if parent: meta['parents'] = [parent]
        return self._json('POST', '/drive/v3/files', dict(fields='id,name,webViewLink'), meta)

    def root(self, name):
        """The runner's output folder: found by its role tag wherever the creator moved it, else created in My Drive."""
        hit = self.search(f"appProperties has {{ key='role' and value='ai-cuts-root' }} and mimeType={q_str(FOLDER)}")
        return hit[0] if hit else self.folder(name, None, dict(role='ai-cuts-root'))

    def path(self, root_id, parts):
        pid = root_id
        for p in parts:
            pid = self.folder(p, pid)['id']
        return pid

    # ---------- uploads ----------
    def upload(self, path, name, parent, props=None, description='', mime='video/mp4'):
        """Resumable upload; survives dropped connections by asking Drive how much it already has."""
        size = os.path.getsize(path)
        meta = dict(name=name, parents=[parent], appProperties=props or {}, description=description)
        url = API + '/upload/drive/v3/files?' + urllib.parse.urlencode(dict(uploadType='resumable', fields='id,name,webViewLink,size'))
        _, h, _ = self._req('POST', url, json.dumps(meta).encode(),
                            {'Content-Type': 'application/json; charset=UTF-8', 'X-Upload-Content-Type': mime,
                             'X-Upload-Content-Length': str(size)})
        session = {k.lower(): v for k, v in h.items()}['location']
        sent, stalls = 0, 0
        with open(path, 'rb') as f:
            while True:
                f.seek(sent); chunk = f.read(CHUNK)
                end = sent + len(chunk) - 1
                rng = f'bytes {sent}-{end}/{size}' if chunk else f'bytes */{size}'
                try:
                    code, h, body = self._req('PUT', session, chunk, {'Content-Range': rng}, ok=(200, 201, 308), tries=1)
                except DriveError:
                    stalls += 1
                    if stalls > 6: raise
                    time.sleep(2 ** min(stalls, 5))
                    code, h, body = self._req('PUT', session, b'', {'Content-Range': f'bytes */{size}'}, ok=(200, 201, 308))
                if code in (200, 201):
                    return json.loads(body)
                r = {k.lower(): v for k, v in h.items()}.get('range')       # e.g. "bytes=0-16777215"
                sent = int(r.split('-')[1]) + 1 if r else 0

    # ---------- the AI Edits log sheet ----------
    def log_sheet(self, parent, name, header, role='edit-log', tab='AI Edits'):
        """A Google Sheet the runner made itself (so drive.file can write it), found by its role tag."""
        hit = self.search(f"appProperties has {{ key='role' and value={q_str(role)} }} and "
                          "mimeType='application/vnd.google-apps.spreadsheet'")
        if hit: return hit[0]
        f = self._json('POST', '/drive/v3/files', dict(fields='id,name,webViewLink'),
                       dict(name=name, parents=[parent], mimeType='application/vnd.google-apps.spreadsheet',
                            appProperties=dict(role=role)))
        sheet = self._sheets('GET', f"/v4/spreadsheets/{f['id']}", dict(fields='sheets.properties'))['sheets'][0]['properties']
        self.append_rows(f['id'], [header])
        self._sheets('POST', f"/v4/spreadsheets/{f['id']}:batchUpdate", body=dict(requests=[
            dict(updateSheetProperties=dict(properties=dict(sheetId=sheet['sheetId'], title=tab,
                                                            gridProperties=dict(frozenRowCount=1)),
                                            fields='title,gridProperties.frozenRowCount')),
            dict(repeatCell=dict(range=dict(sheetId=sheet['sheetId'], startRowIndex=0, endRowIndex=1),
                                 cell=dict(userEnteredFormat=dict(textFormat=dict(bold=True))),
                                 fields='userEnteredFormat.textFormat.bold'))]))
        f['sheetId'], f['created'] = sheet['sheetId'], True
        return f

    def append_rows(self, sheet_id, rows):
        """Append rows under the last filled row of the first tab. Values starting with = are formulas (e.g. HYPERLINK)."""
        title = self._sheets('GET', f'/v4/spreadsheets/{sheet_id}', dict(fields='sheets.properties.title'))['sheets'][0]['properties']['title']
        rng = urllib.parse.quote("'" + title.replace("'", "''") + "'!A1", safe='')
        return self._sheets('POST', f'/v4/spreadsheets/{sheet_id}/values/{rng}:append',
                            dict(valueInputOption='USER_ENTERED', insertDataOption='INSERT_ROWS'), dict(values=rows))

    def set_header(self, sheet_id, header):
        title = self._sheets('GET', f'/v4/spreadsheets/{sheet_id}', dict(fields='sheets.properties.title'))['sheets'][0]['properties']['title']
        rng = urllib.parse.quote("'" + title.replace("'", "''") + "'!A1", safe='')
        return self._sheets('PUT', f'/v4/spreadsheets/{sheet_id}/values/{rng}', dict(valueInputOption='RAW'), dict(values=[header]))

    def set_cells(self, sheet_id, a1, rows):
        """Write rows of values at an A1 cell of the first tab (e.g. 'F7'); values starting with = are formulas."""
        title = self._sheets('GET', f'/v4/spreadsheets/{sheet_id}', dict(fields='sheets.properties.title'))['sheets'][0]['properties']['title']
        rng = urllib.parse.quote("'" + title.replace("'", "''") + "'!" + a1, safe='')
        return self._sheets('PUT', f'/v4/spreadsheets/{sheet_id}/values/{rng}', dict(valueInputOption='USER_ENTERED'), dict(values=rows))

    def copy(self, file_id, name, parent=None, props=None):
        """Copy a file this runner made (an extra copy of a cut)."""
        meta = dict(name=name, appProperties=props or {})
        if parent: meta['parents'] = [parent]
        return self._json('POST', f'/drive/v3/files/{file_id}/copy', dict(fields='id,name,webViewLink'), meta)

    def read_rows(self, sheet_id):
        title = self._sheets('GET', f'/v4/spreadsheets/{sheet_id}', dict(fields='sheets.properties.title'))['sheets'][0]['properties']['title']
        rng = urllib.parse.quote("'" + title.replace("'", "''") + "'", safe='')
        return self._sheets('GET', f'/v4/spreadsheets/{sheet_id}/values/{rng}').get('values', [])

    def _sheets(self, method, path, params=None, body=None):
        url = SHEETS + path + ('?' + urllib.parse.urlencode(params) if params else '')
        data = json.dumps(body).encode() if body is not None else None
        _, _, out = self._req(method, url, data, {'Content-Type': 'application/json'} if data else None)
        return json.loads(out or b'{}')

def expiry_text(left):
    if left is None:
        return 'token expiry: none (the Google app is published; the token lasts until revoked)'
    return (f'token expiry: in {left / 86400:.1f} days, at ' + time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(time.time() + left))
            + ' (the Google app is in Testing: make a new token before then, see OVERNIGHT.md step 4)')


if __name__ == '__main__':
    # `python3 -I pipeline/gdrive.py check` : confirm the token works (makes the output folder the first time)
    # `python3 -I pipeline/gdrive.py token` : read-only: token expiry, and whether it sees the runner's existing files
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config
    d = Drive.from_env()
    if sys.argv[1:2] == ['token']:
        d._auth()
        print('token ok;', expiry_text(d.refresh_expires_in))
        n = len(d.search("appProperties has { key='role' and value='ai-cuts-root' }"))
        print('existing output folder visible:', 'yes' if n else
              'NO: either nothing has been made yet, or this token is from a different OAuth client than the one that made '
              'the AI Cuts folder (then the runner starts a new AI Cuts folder and sheets)')
        sys.exit(0)
    r = d.root(os.environ.get('GDRIVE_ROOT_NAME') or config.drive('output_folder_name', 'AI Cuts'))
    print('token ok; output folder:', r.get('webViewLink') or r['id'], '; cuts uploaded so far:', len(d.done_sources()))
    print(expiry_text(d.refresh_expires_in))
