"""Verbatim transcript, one speech burst at a time, so abandoned attempts can't be merged into retakes."""
import sys, json, wave, numpy as np
from faster_whisper import WhisperModel
wav, out = sys.argv[1], sys.argv[2]
wf = wave.open(wav); sr = wf.getframerate(); a = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).astype(np.float32) / 32768
# speech bursts from 20 ms RMS with an adaptive threshold
hop = int(0.02 * sr); rms = np.array([np.sqrt(np.mean(a[i:i + hop] ** 2)) for i in range(0, len(a) - hop, hop)])
db = 20 * np.log10(rms + 1e-9); floor = np.percentile(db, 10); thr = floor + 12
on = db > thr
chunks = []; i = 0
while i < len(on):
    if on[i]:
        j = i
        while j < len(on) and (on[j] or (j + 15 < len(on) and on[j:j + 15].any())): j += 1   # bridge gaps < 0.3 s
        if j - i >= 5: chunks.append((i * 0.02, j * 0.02))
        i = j
    else: i += 1
from faster_whisper import BatchedInferencePipeline
m = WhisperModel('small', device='cpu', compute_type='int8')
clips = [dict(start=max(0, s - 0.2), end=min(len(a) / sr, e + 0.2)) for s, e in chunks]
W = []
if clips:   # all bursts decoded together in batches (~1.7x faster than one at a time); words mapped back to their burst
    segs, _ = BatchedInferencePipeline(m).transcribe(a, clip_timestamps=clips, vad_filter=False, word_timestamps=True,
                                                     without_timestamps=True, batch_size=8,
                                                     initial_prompt="Um, uh, so, like, I mean, I'm gonna, you know.")
    for sg in segs:
        for x in sg.words:
            mid = (x.start + x.end) / 2
            k = min(range(len(clips)), key=lambda i: 0 if clips[i]['start'] <= mid <= clips[i]['end'] else
                    min(abs(mid - clips[i]['start']), abs(mid - clips[i]['end'])))
            W.append(dict(w=x.word.strip(), s=round(x.start, 3), e=round(x.end, 3), p=round(x.probability, 3), chunk=k))
json.dump(dict(chunks=chunks, words=W, noise_floor_db=float(floor)), open(out, 'w'))
for k, (s, e) in enumerate(chunks):
    print(f"#{k:2d} {s:6.2f}-{e:6.2f}  " + ' '.join(x['w'] for x in W if x['chunk'] == k))
