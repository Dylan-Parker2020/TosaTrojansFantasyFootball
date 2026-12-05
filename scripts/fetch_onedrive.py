"""Download the league history folder from a OneDrive "anyone with the link" share.

Usage: ONEDRIVE_SHARE_URL=... python scripts/fetch_onedrive.py <download folder>

The share link is read from the ONEDRIVE_SHARE_URL environment variable (a GitHub
secret), so it never appears in the repository. Only .docx and .xlsx files inside
the league history folder are downloaded.
"""
import base64
import os
import sys
import time
from urllib.parse import parse_qs, urlparse

import requests

WANTED = ('.docx', '.xlsx')
MAX_DEPTH = 5
S = requests.Session()
S.headers['User-Agent'] = 'TosaTrojans-site-updater'


def share_link(raw):
    """Accept a 1drv.ms link or an onedrive.live.com address with a redeem= parameter."""
    raw = raw.strip()
    q = parse_qs(urlparse(raw).query)
    if 'redeem' in q:
        code = q['redeem'][0]
        return base64.urlsafe_b64decode(code + '=' * (-len(code) % 4)).decode()
    return raw


def share_id(url):
    return 'u!' + base64.urlsafe_b64encode(url.encode()).decode().rstrip('=')


def get(url, **kw):
    for attempt in range(4):
        r = S.get(url, timeout=60, **kw)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt * 3)
            continue
        return r
    return r


class Badger:
    """The anonymous access the OneDrive website itself uses for shared links (personal accounts on the newer storage)."""
    name = 'personal content API'
    base = 'https://my.microsoftpersonalcontent.com/_api/v2.0'

    def __init__(self, sid):
        tok = S.post('https://api-badgerp.svc.ms/v1.0/token',
                     json={'appId': '5cbed6ac-a083-4e14-b191-b4ba07653de2'}, timeout=30)
        tok.raise_for_status()
        self.h = {'Authorization': 'Badger ' + tok.json()['token'], 'Prefer': 'autoredeem'}
        self.sid = sid

    def root(self):
        r = get(f'{self.base}/shares/{self.sid}/driveItem?$expand=children', headers=self.h)
        r.raise_for_status()
        return r.json()

    def children(self, item):
        drive = item['parentReference']['driveId']
        url = f"{self.base}/drives/{drive}/items/{item['id']}/children"
        out = []
        while url:
            r = get(url, headers=self.h)
            r.raise_for_status()
            j = r.json()
            out += j.get('value', [])
            url = j.get('@odata.nextLink')
        return out

    def download(self, item):
        url = item.get('@content.downloadUrl') or item.get('@microsoft.graph.downloadUrl')
        if url:
            return get(url)
        drive = item['parentReference']['driveId']
        return get(f"{self.base}/drives/{drive}/items/{item['id']}/content", headers=self.h)


class Legacy:
    """The older public OneDrive API, which allowed anonymous share access."""
    name = 'legacy OneDrive API'
    base = 'https://api.onedrive.com/v1.0'

    def __init__(self, sid):
        self.sid = sid

    def root(self):
        r = get(f'{self.base}/shares/{self.sid}/root?expand=children')
        r.raise_for_status()
        return r.json()

    def children(self, item):
        url = f"{self.base}/shares/{self.sid}/items/{item['id']}/children"
        out = []
        while url:
            r = get(url)
            r.raise_for_status()
            j = r.json()
            out += j.get('value', [])
            url = j.get('@odata.nextLink')
        return out

    def download(self, item):
        url = item.get('@content.downloadUrl')
        return get(url) if url else get(f"{self.base}/shares/{self.sid}/items/{item['id']}/content")


def kids(api, item):
    if 'children' in item and len(item['children']) == item.get('folder', {}).get('childCount', -1):
        return item['children']
    return api.children(item)


def find_history_root(api, root):
    """Breadth-first search for the folder that holds 'Season Recaps'."""
    queue = [(root, 0)]
    while queue:
        item, depth = queue.pop(0)
        children = kids(api, item)
        names = {c['name'] for c in children}
        if 'Season Recaps' in names or any(n.endswith(' Season.docx') for n in names):
            return item, children
        if depth < MAX_DEPTH:
            queue += [(c, depth + 1) for c in children if 'folder' in c]
    return None, None


def pull(api, folder, children, dest):
    os.makedirs(dest, exist_ok=True)
    count = 0
    for c in children:
        if 'folder' in c:
            count += pull(api, c, kids(api, c), os.path.join(dest, c['name']))
        elif c['name'].lower().endswith(WANTED) and not c['name'].startswith('~$'):
            r = api.download(c)
            r.raise_for_status()
            with open(os.path.join(dest, c['name']), 'wb') as fh:
                fh.write(r.content)
            count += 1
    return count


def main(dest):
    raw = os.environ.get('ONEDRIVE_SHARE_URL', '')
    if not raw:
        sys.exit('ONEDRIVE_SHARE_URL is not set (add it as a repository secret).')
    link = share_link(raw)
    sid = share_id(link)
    # Hide every form of the link in the (public) Actions log.
    for secret in {raw.strip(), link, sid, sid[2:]}:
        print(f'::add-mask::{secret}')
    errors = []
    for cls in (Badger, Legacy):
        try:
            api = cls(sid)
            root = api.root()
            folder, children = find_history_root(api, root)
            if not folder:
                errors.append(f'{cls.name}: opened the share but found no "Season Recaps" folder in it')
                continue
            n = pull(api, folder, children, dest)
            print(f'Downloaded {n} files from "{folder["name"]}" using the {cls.name}.')
            return
        except Exception as e:  # try the next method
            msg = str(e)
            if isinstance(e, requests.HTTPError) and e.response is not None:
                msg = f'HTTP {e.response.status_code}: {e.response.text[:300]}'
            for secret in {raw.strip(), link, sid, sid[2:]}:
                msg = msg.replace(secret, '<share link>')
            errors.append(f'{cls.name}: {msg}')
    sys.exit('Could not download the OneDrive folder.\n' + '\n'.join(errors))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'history')
