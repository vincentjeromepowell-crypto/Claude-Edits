"""Personal settings: who the creator is and where their Drive folders are. One file, `config.json` at the repo root.

    python3 -I pipeline/config.py          # print the settings (the skill reads folder ids from here)

Fields (see config.example.json):
  name                         the creator's first name, used in replies
  environment                  the cloud environment the sessions run in
  drive.campaigns_root_name    the Drive folder that holds every campaign (and its 1-Drafts raws)
  drive.campaigns_root_id      that folder's id (the part after /folders/ in its link)
  drive.broll_folder_id        the reusable B-roll folder's id; leave "" if there isn't one
  drive.output_folder_name     the folder the overnight runner creates for finished cuts

Everything else (captions, hook text, dates) is in pipeline/overnight.json.
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'config.json')
EXAMPLE = os.path.join(ROOT, 'config.example.json')


def load():
    if not os.path.exists(PATH):
        sys.exit('config.json is missing: copy config.example.json to config.json and fill it in (see SETUP.md)')
    return json.load(open(PATH))


def drive(key, default=''):
    return (load().get('drive') or {}).get(key) or default


def missing(cfg=None):
    cfg = cfg or load()
    d = cfg.get('drive') or {}
    out = []
    if not cfg.get('name') or cfg['name'] == json.load(open(EXAMPLE))['name']: out.append('name')
    if not d.get('campaigns_root_id'): out.append('drive.campaigns_root_id')
    return out


if __name__ == '__main__':
    cfg = load()
    print(json.dumps(cfg, indent=1))
    m = missing(cfg)
    if m: print('not filled in yet:', ', '.join(m), '(see SETUP.md)')
