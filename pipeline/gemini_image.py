"""Overlay images straight from Google's Gemini API (the `[IMG-ID]` cues in his script docs).

    python3 -I pipeline/gemini_image.py SCRIPT.txt OUTDIR            # every "IMG-ID: "prompt"" in the script doc
    python3 -I pipeline/gemini_image.py --prompt="..." --id=IMG-X OUTDIR
    python3 -I pipeline/gemini_image.py --models                     # list the image models the key can use

Options: --model=<id> (default: the newest Gemini "flash-image" model the key lists), --aspect=16:9
(default: the ratio written in the prompt, else 16:9), --redo (make all again) or --redo=IMG-A,IMG-B (just those).

"Same" prompts: a prompt that says "same" ("Same driveway, soft evening light") is sent with the image before it
in the script as a reference, so the pair matches. The prompt itself is sent word for word, with a one-line note
that the attached image is the earlier picture. If that earlier image is made again, this one is too.
--ref=<file> gives a reference by hand; --no-ref turns the automatic one off.

The script doc's Gemini prompts look like:  **IMG-WJ1:** *"Realistic photo of ..."*
Each one is saved as OUTDIR/<ID>.png and listed in OUTDIR/gemini_images.json (id, prompt, model), so a rerun
skips what's already made. The plan for overlays.py then uses "src": "IMG-WJ1.png".

Key: a network secret on the environment (host generativelanguage.googleapis.com, header x-goog-api-key);
the proxy adds it to the request. GEMINI_API_KEY in the environment is used instead when set.
"""
import sys, os, re, json, base64, ssl, urllib.request, urllib.error

API = 'https://generativelanguage.googleapis.com/v1beta'
RATIOS = ['1:1', '2:3', '3:2', '3:4', '4:3', '4:5', '5:4', '9:16', '16:9', '21:9']


def ctx():
    ca = '/root/.ccr/ca-bundle.crt'
    return ssl.create_default_context(cafile=ca) if os.path.exists(ca) else ssl.create_default_context()


def call(path, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json',
                                          'x-goog-api-key': os.environ.get('GEMINI_API_KEY', 'set-by-proxy')})
    try:
        with urllib.request.urlopen(req, context=ctx(), timeout=180) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors='replace')[:1500]
        if e.code in (400, 401, 403) and 'API key' in msg:
            sys.exit('Gemini API key missing or refused. Add it as a network secret on the environment: host '
                     'generativelanguage.googleapis.com, header x-goog-api-key.\n' + msg)
        if e.code == 429 and 'free_tier' in msg and 'limit: 0' in msg:
            sys.exit('Gemini says this key is on the free tier, which allows no image generation (limit 0). '
                     'Turn on billing for the key\'s project in Google AI Studio (Get API key > Set up billing), '
                     'then run again; the same key keeps working.')
        sys.exit(f'Gemini API {e.code}: {msg}')


def image_models():
    out, tok = [], ''
    while True:
        r = call('/models?pageSize=200' + (f'&pageToken={tok}' if tok else ''))
        out += [m['name'].split('/', 1)[1] for m in r.get('models', [])
                if 'image' in m['name'] and 'generateContent' in m.get('supportedGenerationMethods', [])]
        tok = r.get('nextPageToken')
        if not tok: return out


def pick_model():
    ms = image_models()
    if not ms: sys.exit('The key lists no Gemini image model.')
    ver = lambda m: [float(x) for x in re.findall(r'(\d+(?:\.\d+)?)', m)[:1]] or [0]
    flash = [m for m in ms if 'flash' in m] or ms
    return sorted(flash, key=lambda m: (ver(m), 'preview' not in m, 'lite' not in m))[-1]


def prompts_from(text):
    """IMG-ID: "prompt" pairs from a script doc's text (markdown bold/italic and curly quotes allowed)."""
    t = text.replace('\\[', '[').replace('\\]', ']').replace('\\_', '_')
    return [(m.group(1), m.group(2).strip()) for m in
            re.finditer(r'(IMG-[A-Za-z0-9_]+)\W*?:\W*["“](.+?)["”]', t)]


REF_NOTE = ('The attached image is the earlier picture in this series. Keep from it only what the prompt calls '
            '"same" (for example the place). This is a new photo, not an edit of that one: the pose and action, '
            'camera angle, time of day, light, and how old any person or animal looks all follow the prompt.')
SAME = re.compile(r'\bsame\b', re.I)


def generate(prompt, model, aspect, ref=None):
    parts = [{'text': prompt}]
    if ref:
        mime = 'image/png' if ref.lower().endswith('.png') else 'image/jpeg'
        parts = [{'inlineData': {'mimeType': mime, 'data': base64.b64encode(open(ref, 'rb').read()).decode()}},
                 {'text': REF_NOTE}] + parts
    body = {'contents': [{'parts': parts}],
            'generationConfig': {'responseModalities': ['IMAGE'], 'imageConfig': {'aspectRatio': aspect}}}
    r = call(f'/models/{model}:generateContent', body)
    for c in r.get('candidates', []):
        for p in c.get('content', {}).get('parts', []):
            d = p.get('inlineData') or p.get('inline_data')
            if d and d.get('data'): return base64.b64decode(d['data'])
    why = (r.get('promptFeedback') or {}).get('blockReason') or (r.get('candidates') or [{}])[0].get('finishReason')
    raise RuntimeError(f'no image returned ({why})')


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    if 'models' in opt:
        print('\n'.join(image_models())); return
    if 'prompt' in opt:
        out, jobs = args[0], [(opt.get('id') or 'IMG-1', opt['prompt'])]
    else:
        out, jobs = args[1], prompts_from(open(args[0]).read())
    if not jobs: sys.exit('No "IMG-ID: \\"prompt\\"" lines found.')
    os.makedirs(out, exist_ok=True)
    model = opt.get('model') or pick_model()
    log_path = os.path.join(out, 'gemini_images.json')
    log = json.load(open(log_path)) if os.path.exists(log_path) else {}
    redo = set(opt['redo'].split(',')) if opt.get('redo') else ('all' if 'redo' in opt else set())
    failed, prev = 0, None
    for iid, prompt in jobs:
        dst = os.path.join(out, f'{iid}.png')
        ref = opt.get('ref') or (prev if prev and SAME.search(prompt) and 'no-ref' not in opt else None)
        stale = ref and os.path.exists(dst) and os.path.getmtime(ref) > os.path.getmtime(dst)   # its reference was remade
        if (os.path.exists(dst) and redo != 'all' and iid not in redo and not stale
                and log.get(iid, {}).get('prompt') == prompt):
            print(f'{iid}: already made'); prev = dst; continue
        aspect = opt.get('aspect') or next((r for r in RATIOS if re.search(rf'(?<![\d:]){re.escape(r)}(?![\d:])', prompt)), '16:9')
        try:
            data = generate(prompt, model, aspect, ref)
        except RuntimeError as e:
            print(f'{iid}: FAILED, {e}'); failed += 1; continue
        open(dst, 'wb').write(data); prev = dst
        log[iid] = dict(prompt=prompt, model=model, aspect=aspect, ref=os.path.basename(ref) if ref else None)
        json.dump(log, open(log_path, 'w'), indent=1)
        print(f'{iid}: {aspect} on {model}' + (f', referencing {os.path.basename(ref)}' if ref else '') + f' → {dst}')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
