import { useEffect, useRef, useState } from "react";
import {
  Sparkles, ChevronLeft, ChevronRight, LoaderCircle, Download, Copy, Check, X, RotateCcw, Wand2,
} from "lucide-react";
import "./AutoStudio.css";

const STEPS = ["Topic", "Length", "Format", "Subtitles", "Music", "Effects", "Create"];
const DURATION_LABEL = (s) => (s === 120 ? "2 min" : s === 90 ? "90 sec" : `${s} sec`);
const ROLE_HELP = {
  hook: "Stops the scroll", setup: "Context + curiosity gap", escalate: "Raises the stakes / re-hook",
  twist: "The plot twist", payoff: "The answer", loop: "Leads back to the start", cta: "Follow / comment",
};

const DEFAULT_FORM = {
  topic: "", duration: 60, resolution: "1080x1920", speaker: "Ryan",
  subtitles: {
    position: "lower", font: "Anton", size: 1.0, color: "#FFFFFF", highlight: "#FFD400",
    outline_color: "#000000", outline: 1.0, uppercase: true, box: false, words_per_line: 3,
  },
  music: { mode: "builtin", mood: "mysterious", filename: null, volume: 0.28 },
  sfx: true, progress_bar: true, hook_overlay: true, keyword_pops: true, cta_overlay: true,
  transition_style: "mixed", quality: "standard", channel_name: "", review_script: true,
};

function loadSaved() {
  try {
    const saved = JSON.parse(localStorage.getItem("shanspace.auto.form") || "null");
    return saved ? { ...DEFAULT_FORM, ...saved, topic: "", subtitles: { ...DEFAULT_FORM.subtitles, ...saved.subtitles },
      music: { ...DEFAULT_FORM.music, ...saved.music } } : DEFAULT_FORM;
  } catch { return DEFAULT_FORM; }
}

export default function AutoStudio({ apiBase }) {
  const [opts, setOpts] = useState(null);
  const [offline, setOffline] = useState("");
  const [form, setForm] = useState(loadSaved);
  const [step, setStep] = useState(0);
  const [jobId, setJobId] = useState("");
  const [job, setJob] = useState(null);
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");
  const [previewBusy, setPreviewBusy] = useState(false);
  const [copied, setCopied] = useState("");
  const lastPreview = useRef("");

  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const setSub = (patch) => setForm((f) => ({ ...f, subtitles: { ...f.subtitles, ...patch } }));
  const setMusic = (patch) => setForm((f) => ({ ...f, music: { ...f.music, ...patch } }));

  // ---- options from backend
  useEffect(() => {
    fetch(`${apiBase}/api/auto/options`)
      .then((r) => r.json()).then(setOpts)
      .catch(() => setOffline("Cannot reach the ShanSpace backend. Start it with start_backend.bat."));
  }, [apiBase]);

  // ---- remember settings (not the topic)
  useEffect(() => {
    try { localStorage.setItem("shanspace.auto.form", JSON.stringify({ ...form, topic: "" })); } catch { /* ignore */ }
  }, [form]);

  // ---- live subtitle preview
  useEffect(() => {
    if (step !== 3 || !opts) return undefined;
    const key = JSON.stringify([form.subtitles, form.resolution]);
    if (key === lastPreview.current) return undefined;
    const timer = setTimeout(async () => {
      setPreviewBusy(true);
      try {
        const r = await fetch(`${apiBase}/api/auto/preview-subtitles`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ subtitles: form.subtitles, resolution: form.resolution }),
        });
        if (!r.ok) throw new Error((await r.json()).detail || "Preview failed");
        const blob = await r.blob();
        lastPreview.current = key;
        setPreviewUrl((old) => { if (old) URL.revokeObjectURL(old); return URL.createObjectURL(blob); });
      } catch (e) { setError(String(e.message || e)); } finally { setPreviewBusy(false); }
    }, 450);
    return () => clearTimeout(timer);
  }, [step, form.subtitles, form.resolution, opts, apiBase]);

  // ---- poll job
  useEffect(() => {
    if (!jobId) return undefined;
    let stop = false;
    const tick = async () => {
      try {
        const r = await fetch(`${apiBase}/api/auto/job/${jobId}`);
        const j = await r.json();
        if (stop) return;
        setJob(j);
        if (j.status === "awaiting_review") setDraft((d) => d || JSON.parse(JSON.stringify(j.script)));
        if (["completed", "failed", "cancelled", "awaiting_review"].includes(j.status)) return;
      } catch { /* keep polling */ }
      if (!stop) setTimeout(tick, 1500);
    };
    tick();
    return () => { stop = true; };
  }, [jobId, apiBase]);

  async function post(path, body) {
    const r = await fetch(`${apiBase}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || "Request failed");
    return data;
  }

  async function startJob() {
    setError(""); setDraft(null); setJob(null);
    try {
      const { job_id } = await post("/api/auto/start", form);
      setJobId(job_id);
    } catch (e) { setError(String(e.message || e)); }
  }

  async function approve() {
    setError("");
    try {
      await post(`/api/auto/job/${jobId}/continue`, { script: draft });
      const id = jobId; setJobId(""); setTimeout(() => setJobId(id), 50);
    } catch (e) { setError(String(e.message || e)); }
  }

  const reset = () => { setJobId(""); setJob(null); setDraft(null); setError(""); setStep(0); };
  const copy = async (key, text) => { try { await navigator.clipboard.writeText(text); setCopied(key); setTimeout(() => setCopied(""), 1500); } catch { /* ignore */ } };

  if (offline) return <section className="as-page"><div className="as-card as-error">{offline}</div></section>;
  if (!opts) return <section className="as-page"><div className="as-card"><LoaderCircle className="as-spin" size={18} /> Loading studio…</div></section>;

  const res = opts.resolutions.find((r) => r.id === form.resolution);
  const [rw, rh] = form.resolution.split("x").map(Number);
  const estMinutes = Math.round(2 + (form.duration / 4) * 0.28 + form.duration / 30);

  // =========================== RUNNING / RESULT VIEW ===========================
  if (jobId && job) {
    return (
      <section className="as-page">
        <div className="as-head"><h1>Auto Studio</h1><p>Topic: <b>{form.topic || job.script?.topic}</b></p></div>

        {["queued", "running"].includes(job.status) && (
          <div className="as-card">
            <div className="as-stage"><LoaderCircle className="as-spin" size={18} /> {job.stage}</div>
            <div className="as-bar"><div style={{ width: `${job.progress}%` }} /></div>
            <small>{job.progress}% — keep this tab open. Models load one at a time to protect your 8&nbsp;GB GPU.</small>
            <div className="as-actions"><button className="as-ghost" onClick={() => post(`/api/auto/job/${jobId}/cancel`).catch(() => {})}><X size={15} /> Cancel</button></div>
          </div>
        )}

        {job.status === "awaiting_review" && draft && (
          <div className="as-card">
            <h3>Review your script <span className="as-tag">recommended — AI can get facts wrong</span></h3>
            {job.script?.claims_to_verify?.length > 0 && (
              <div className="as-warn"><b>Double-check these claims before publishing:</b>
                <ul>{job.script.claims_to_verify.map((c, i) => <li key={i}>{c}</li>)}</ul></div>
            )}
            <div className="as-grid2">
              <label>Title<input value={draft.title || ""} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></label>
              <label>Hook text on screen<input value={draft.hook_text || ""} onChange={(e) => setDraft({ ...draft, hook_text: e.target.value.toUpperCase() })} /></label>
            </div>
            {draft.beats.map((b, i) => (
              <div className="as-beat" key={i}>
                <div className="as-beat-top"><span className={`as-role r-${b.role}`}>{b.role}</span><small>{ROLE_HELP[b.role]}</small>
                  <button className="as-x" title="Remove beat" onClick={() => setDraft({ ...draft, beats: draft.beats.filter((_, k) => k !== i) })}><X size={14} /></button></div>
                <textarea rows={2} value={b.narration} onChange={(e) => { const beats = [...draft.beats]; beats[i] = { ...b, narration: e.target.value }; setDraft({ ...draft, beats }); }} />
                <div className="as-grid2">
                  <input placeholder="Image prompt" value={b.visual} onChange={(e) => { const beats = [...draft.beats]; beats[i] = { ...b, visual: e.target.value }; setDraft({ ...draft, beats }); }} />
                  <input placeholder="On-screen keyword (optional)" value={b.keyword} onChange={(e) => { const beats = [...draft.beats]; beats[i] = { ...b, keyword: e.target.value.toUpperCase() }; setDraft({ ...draft, beats }); }} />
                </div>
              </div>
            ))}
            <label>Closing line (spoken)<input value={draft.cta || ""} onChange={(e) => setDraft({ ...draft, cta: e.target.value })} /></label>
            <div className="as-actions">
              <button className="as-ghost" onClick={reset}><RotateCcw size={15} /> Start over</button>
              <button className="as-primary" onClick={approve}><Wand2 size={16} /> Looks good — make the video</button>
            </div>
          </div>
        )}

        {job.status === "completed" && (
          <div className="as-card as-result">
            <div className="as-video" style={{ aspectRatio: `${rw} / ${rh}` }}>
              <video src={`${apiBase}${job.video_url}`} controls playsInline loop />
            </div>
            <div className="as-result-info">
              <h3>{job.meta?.title || "Your Short"}</h3>
              <div className="as-actions left">
                <a className="as-primary" href={`${apiBase}${job.video_url}`} download={job.filename}><Download size={16} /> Download MP4</a>
                <a className="as-ghost" href={`${apiBase}${job.srt_url}`} download><Download size={15} /> Captions .srt</a>
              </div>
              <label>Description<textarea rows={3} readOnly value={job.meta?.description || ""} /></label>
              <label>Hashtags<input readOnly value={(job.meta?.hashtags || []).join(" ")} /></label>
              <div className="as-actions left">
                <button className="as-ghost" onClick={() => copy("d", `${job.meta?.title}\n\n${job.meta?.description}\n\n${(job.meta?.hashtags || []).join(" ")}`)}>
                  {copied === "d" ? <Check size={15} /> : <Copy size={15} />} Copy title + description
                </button>
                <button className="as-ghost" onClick={reset}><Sparkles size={15} /> New video</button>
              </div>
              {job.meta?.claims_to_verify?.length > 0 && <div className="as-warn"><b>Fact-check before posting:</b><ul>{job.meta.claims_to_verify.map((c, i) => <li key={i}>{c}</li>)}</ul></div>}
              {job.warnings?.length > 0 && <div className="as-warn"><ul>{job.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></div>}
              <small>Saved in your ShanSpace videos folder together with the .srt and a .json of every setting used.</small>
            </div>
          </div>
        )}

        {["failed", "cancelled"].includes(job.status) && (
          <div className="as-card as-error"><h3>{job.status === "failed" ? "Something went wrong" : "Cancelled"}</h3>
            {job.error && <pre>{job.error}</pre>}
            <div className="as-actions"><button className="as-primary" onClick={reset}><RotateCcw size={15} /> Back to settings</button></div></div>
        )}
        {error && <div className="as-card as-error">{error}</div>}
      </section>
    );
  }

  // =========================== WIZARD ===========================
  const canNext = step !== 0 || form.topic.trim().length >= 3;
  return (
    <section className="as-page">
      <div className="as-head"><h1>Auto Studio</h1><p>Type a topic, answer a few questions, get a finished Short with hooks, a twist, captions, music and effects.</p></div>

      <ol className="as-steps">{STEPS.map((s, i) => (
        <li key={s} className={i === step ? "on" : i < step ? "done" : ""} onClick={() => i <= step && setStep(i)}><span>{i < step ? <Check size={12} /> : i + 1}</span>{s}</li>))}</ol>

      <div className="as-card">
        {step === 0 && (<>
          <h3>What is the video about?</h3>
          <textarea rows={3} autoFocus placeholder="e.g. The star that vanished without a supernova" value={form.topic} onChange={(e) => set({ topic: e.target.value })} />
          <div className="as-chips">{["Why Venus is hell", "What is inside a black hole", "The loneliest star in the universe", "Could we live on Europa?"].map((t) => (
            <button key={t} className="as-chip" onClick={() => set({ topic: t })}>{t}</button>))}</div>
        </>)}

        {step === 1 && (<>
          <h3>How long should the video be?</h3>
          <div className="as-chips big">{opts.durations.map((d) => (
            <button key={d} className={`as-chip ${form.duration === d ? "on" : ""}`} onClick={() => set({ duration: d })}>{DURATION_LABEL(d)}</button>))}</div>
          <small>Shorts under ~60 s usually get the best completion rate; 90 s–2 min suits bigger stories with a real twist.</small>
        </>)}

        {step === 2 && (<>
          <h3>Resolution &amp; format</h3>
          <div className="as-chips big">{opts.resolutions.map((r) => (
            <button key={r.id} className={`as-chip ${form.resolution === r.id ? "on" : ""}`} onClick={() => set({ resolution: r.id })}>{r.label}</button>))}</div>
          <div className="as-grid2">
            <label>Narrator voice<select value={form.speaker} onChange={(e) => set({ speaker: e.target.value })}>{opts.speakers.map((s) => <option key={s}>{s}</option>)}</select></label>
            <label>Render quality<select value={form.quality} onChange={(e) => set({ quality: e.target.value })}>{opts.qualities.map((q) => <option key={q.id} value={q.id}>{q.label}</option>)}</select></label>
          </div>
          <small>Video encoder in use: <b>{opts.encoder === "h264_nvenc" ? "NVIDIA GPU (fast)" : opts.encoder}</b></small>
        </>)}

        {step === 3 && (
          <div className="as-sub">
            <div className="as-sub-controls">
              <h3>Subtitles</h3>
              <label>Position</label>
              <div className="as-chips">{opts.positions.map((p) => (
                <button key={p.id} className={`as-chip ${form.subtitles.position === p.id ? "on" : ""}`} onClick={() => setSub({ position: p.id })}>{p.label}</button>))}</div>
              <div className="as-grid2">
                <label>Font<select value={form.subtitles.font} onChange={(e) => setSub({ font: e.target.value })}>
                  {opts.fonts.map((f) => <option key={f.family} value={f.family}>{f.family}</option>)}</select></label>
                <label>Words per line: {form.subtitles.words_per_line}
                  <input type="range" min="1" max="5" value={form.subtitles.words_per_line} onChange={(e) => setSub({ words_per_line: +e.target.value })} /></label>
                <label>Size: {form.subtitles.size.toFixed(1)}×
                  <input type="range" min="0.6" max="1.6" step="0.1" value={form.subtitles.size} onChange={(e) => setSub({ size: +e.target.value })} /></label>
                <label>Outline: {form.subtitles.outline.toFixed(1)}×
                  <input type="range" min="0" max="2" step="0.1" value={form.subtitles.outline} onChange={(e) => setSub({ outline: +e.target.value })} /></label>
              </div>
              <div className="as-colors">
                <label>Text<input type="color" value={form.subtitles.color} onChange={(e) => setSub({ color: e.target.value })} /></label>
                <label>Active word<input type="color" value={form.subtitles.highlight} onChange={(e) => setSub({ highlight: e.target.value })} /></label>
                <label>Outline<input type="color" value={form.subtitles.outline_color} onChange={(e) => setSub({ outline_color: e.target.value })} /></label>
              </div>
              <label className="as-check"><input type="checkbox" checked={form.subtitles.uppercase} onChange={(e) => setSub({ uppercase: e.target.checked })} /> UPPERCASE</label>
              <label className="as-check"><input type="checkbox" checked={form.subtitles.box} onChange={(e) => setSub({ box: e.target.checked })} /> Dark box behind text</label>
              <small>“Lower third” keeps captions clear of the YouTube Shorts buttons and title overlay. More fonts: drop .ttf files into <code>assets\fonts</code> and restart.</small>
            </div>
            <div className="as-phone" style={{ aspectRatio: `${rw} / ${rh}` }}>
              {previewUrl ? <img src={previewUrl} alt="Subtitle preview" /> : <div className="as-ph">Rendering preview…</div>}
              {previewBusy && <div className="as-busy"><LoaderCircle className="as-spin" size={16} /></div>}
            </div>
          </div>
        )}

        {step === 4 && (<>
          <h3>Background music <span className="as-tag">royalty-free</span></h3>
          <div className="as-chips">
            <button className={`as-chip ${form.music.mode === "builtin" ? "on" : ""}`} onClick={() => setMusic({ mode: "builtin" })}>Generated by ShanSpace (100% free)</button>
            <button className={`as-chip ${form.music.mode === "library" ? "on" : ""}`} onClick={() => setMusic({ mode: "library" })}>My library ({opts.library.length})</button>
            <button className={`as-chip ${form.music.mode === "none" ? "on" : ""}`} onClick={() => setMusic({ mode: "none" })}>No music</button>
          </div>
          {form.music.mode === "builtin" && (<>
            <label>Mood</label>
            <div className="as-chips">{opts.moods.map((m) => (
              <button key={m.id} className={`as-chip ${form.music.mood === m.id ? "on" : ""}`} onClick={() => setMusic({ mood: m.id })}>{m.label}</button>))}</div>
            <small>Composed from scratch by the app for every video — no licence, no attribution, no Content-ID claims.</small>
          </>)}
          {form.music.mode === "library" && (opts.library.length === 0
            ? <div className="as-warn">Your music folder is empty. Put downloaded tracks in <code>assets\music</code> and (optionally) list their licences in <code>music_licenses.json</code>.</div>
            : <div className="as-list">{opts.library.map((t) => (
              <button key={t.filename} className={`as-row ${form.music.filename === t.filename ? "on" : ""}`} onClick={() => setMusic({ filename: t.filename })}>
                <span>{t.filename}</span><em className={t.license === "unknown" ? "bad" : "ok"}>{t.license === "unknown" ? "licence unknown" : t.license}</em></button>))}</div>)}
          {form.music.mode !== "none" && <label>Music level: {Math.round(form.music.volume * 100)}% <small>(auto-lowers while the narrator speaks)</small>
            <input type="range" min="0.05" max="0.8" step="0.01" value={form.music.volume} onChange={(e) => setMusic({ volume: +e.target.value })} /></label>}
        </>)}

        {step === 5 && (<>
          <h3>Engagement effects</h3>
          <div className="as-toggles">
            {[["hook_overlay", "Hook title in the first 3 seconds"], ["keyword_pops", "Keyword pop-ups on key moments"],
              ["sfx", "Sound effects: whoosh, riser + boom on the twist"], ["cta_overlay", "“Follow” nudge mid-video + end card (like / comment / subscribe)"],
              ["progress_bar", "Progress bar (keeps people watching to the end)"]].map(([k, label]) => (
              <label className="as-check" key={k}><input type="checkbox" checked={form[k]} onChange={(e) => set({ [k]: e.target.checked })} /> {label}</label>))}
          </div>
          <div className="as-grid2">
            <label>Transitions<select value={form.transition_style} onChange={(e) => set({ transition_style: e.target.value })}>{opts.transitions.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</select></label>
            <label>Channel watermark (optional)<input placeholder="@YourChannel" value={form.channel_name} onChange={(e) => set({ channel_name: e.target.value })} /></label>
          </div>
          <label className="as-check"><input type="checkbox" checked={form.review_script} onChange={(e) => set({ review_script: e.target.checked })} /> Let me review &amp; edit the script before rendering (recommended)</label>
        </>)}

        {step === 6 && (<>
          <h3>Ready to create</h3>
          <ul className="as-summary">
            <li><b>Topic</b>{form.topic}</li><li><b>Length</b>{DURATION_LABEL(form.duration)}</li><li><b>Format</b>{res?.label}</li>
            <li><b>Subtitles</b>{form.subtitles.font}, {opts.positions.find((p) => p.id === form.subtitles.position)?.label}</li>
            <li><b>Music</b>{form.music.mode === "builtin" ? `Generated – ${opts.moods.find((m) => m.id === form.music.mood)?.label}` : form.music.mode === "library" ? form.music.filename || "choose a track" : "none"}</li>
            <li><b>Estimated time</b>about {estMinutes}–{estMinutes + 4} min on your PC (first run is slower while models load)</li>
          </ul>
          <small>The script, voice, pictures and video are made one after another so the 8&nbsp;GB GPU is never overloaded.</small>
        </>)}

        {error && <div className="as-error-line">{error}</div>}
        <div className="as-nav">
          <button className="as-ghost" disabled={step === 0} onClick={() => setStep(step - 1)}><ChevronLeft size={16} /> Back</button>
          {step < 6
            ? <button className="as-primary" disabled={!canNext} onClick={() => { setError(""); setStep(step + 1); }}>Next <ChevronRight size={16} /></button>
            : <button className="as-primary" disabled={form.music.mode === "library" && !form.music.filename} onClick={startJob}><Sparkles size={16} /> Create my Short</button>}
        </div>
      </div>
    </section>
  );
}
