"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { NICHES, LANGUAGES, QUALITY, paletteCss } from "../lib/niches";
import { generateDraft, checkCompliance, estDuration, buildSrt } from "../lib/script";
import { thumbnailBlob } from "../lib/scenes";
import { renderVideo } from "../lib/render";
import { synthesizeSpeech, playVoiceSample } from "../lib/voices";
import { supabase, dbConnected, saveVideoToCloud, listVideos, deleteVideo } from "../lib/supabase";

const slugify = (s) => (s || "video").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "video";
const mmss = (sec) => `${Math.floor(sec / 60)}:${String(Math.round(sec % 60)).padStart(2, "0")}`;
const mb = (b) => `${(b / 1048576).toFixed(1)} MB`;

const STEPS = [
  { id: "topic", label: "Topic & format", sub: "Language, niche, format" },
  { id: "script", label: "Script", sub: "Edit scenes in your words" },
  { id: "voice", label: "Voice", sub: "Listen, then pick a narrator" },
  { id: "render", label: "Render & download", sub: "MP4 + captions + thumbnail" },
];

function Logo() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M8 5.5v13l11-6.5-11-6.5z" fill="#1c1503" />
    </svg>
  );
}

export default function Home() {
  const [step, setStep] = useState(0);
  const [lang, setLang] = useState("en");
  const [topic, setTopic] = useState("How index funds work for beginners");
  const [niche, setNiche] = useState("finance");
  const [mode, setMode] = useState("long");
  const [quality, setQuality] = useState("hd");
  const [voice, setVoice] = useState("en-IN-NeerjaNeural");
  const [script, setScript] = useState(() => generateDraft("How index funds work for beginners", "finance", "long", "en"));
  const [selected, setSelected] = useState(0);
  const [genBusy, setGenBusy] = useState(false);
  const [reviewed, setReviewed] = useState(false);

  const [rendering, setRendering] = useState(false);
  const [progress, setProgress] = useState(0);
  const [progressMsg, setProgressMsg] = useState("");
  const [renderError, setRenderError] = useState("");
  const [copied, setCopied] = useState(false);
  const [result, setResult] = useState(null);

  const [dbState, setDbState] = useState(dbConnected ? "checking" : "local");
  const [library, setLibrary] = useState([]);
  const [libMsg, setLibMsg] = useState("");

  // Voice samples
  const [sampleState, setSampleState] = useState({}); // voiceId -> loading|playing
  const [sampleError, setSampleError] = useState("");
  const [testLine, setTestLine] = useState("");
  const audioRef = useRef(null);

  const nicheCfg = NICHES[niche];
  const palette = nicheCfg.palette;
  const accent = nicheCfg.accent;
  const langCfg = LANGUAGES[lang];
  const compliance = useMemo(() => checkCompliance({ ...script, provider: script.provider }), [script]);
  const estSec = useMemo(() => estDuration(script), [script]);
  const size = QUALITY[quality][mode === "shorts" ? "shorts" : "long"];
  const voiceMeta = langCfg.voices[voice] || voice;

  async function refreshLibrary() {
    if (!supabase) { setDbState("local"); return; }
    try { setLibrary(await listVideos()); setDbState("connected"); }
    catch (e) { setDbState("local"); setLibMsg(`Library unavailable: ${String(e?.message || e).slice(0, 120)}`); }
  }
  useEffect(() => { refreshLibrary(); /* eslint-disable-next-line */ }, []);

  function applyDraft(draft) {
    setScript(draft); setSelected(0); setReviewed(false); setResult(null);
  }

  function onLangChange(next) {
    setLang(next);
    const first = Object.keys(LANGUAGES[next].voices)[0];
    setVoice(first);
    stopSample();
  }

  async function onGenerate() {
    if (!topic.trim()) return;
    setGenBusy(true);
    try {
      const r = await fetch("/api/script", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ topic, niche, mode, lang }),
      });
      const data = await r.json().catch(() => ({}));
      if (data.script) applyDraft({ ...data.script, provider: "ai-draft" });
      else applyDraft(generateDraft(topic, niche, mode, lang));
    } catch {
      applyDraft(generateDraft(topic, niche, mode, lang));
    } finally { setGenBusy(false); }
  }

  function stopSample() {
    if (audioRef.current) { try { audioRef.current.pause(); audioRef.current.currentTime = 0; } catch {} audioRef.current = null; }
    try { window.speechSynthesis?.cancel(); } catch {}
    setSampleState({});
  }

  async function onPlaySample(voiceId) {
    setSampleError("");
    if (sampleState[voiceId] === "playing") { stopSample(); return; }
    stopSample();
    setSampleState({ [voiceId]: "loading" });
    try {
      const res = await playVoiceSample(langCfg.sample, voiceId, lang);
      if (res.via === "system") {
        setSampleState({ [voiceId]: "playing" });
        setSampleError("Network voice is unavailable right now, so this preview uses your device's built-in voice. (Video rendering needs the network voice — please try again shortly.)");
        res.done.then(() => setSampleState({}));
        return;
      }
      audioRef.current = res.audio;
      setSampleState({ [voiceId]: "playing" });
      res.audio.onended = () => setSampleState({});
      res.audio.onerror = () => setSampleState({});
    } catch (e) {
      setSampleState({});
      setSampleError(`Sample failed for ${voiceId}: ${String(e?.message || e).slice(0, 180)}`);
    }
  }

  async function onTestVoice() {
    const text = testLine.trim() || langCfg.sample;
    setSampleError(""); stopSample();
    setSampleState({ [voice]: "loading" });
    try {
      const { blob } = await synthesizeSpeech(text, voice);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      await audio.play();
      setSampleState({ [voice]: "playing" });
      audio.onended = () => setSampleState({});
    } catch (e) {
      setSampleState({});
      setSampleError(`Voice test failed: ${String(e?.message || e).slice(0, 200)}`);
    }
  }

  function setScene(i, patch) {
    setScript((s) => ({ ...s, provider: s.provider === "draft" ? "draft-edited" : s.provider, scenes: s.scenes.map((sc, k) => (k === i ? { ...sc, ...patch } : sc)) }));
    setReviewed(false);
  }
  function addScene() {
    setScript((s) => ({ ...s, scenes: [...s.scenes, { text: "", headline: lang === "hi" ? "नया बिंदु" : "New point", query: topic, chapter: "" }] }));
    setSelected(script.scenes.length);
  }
  function removeScene(i) {
    if (script.scenes.length <= 1) return;
    setScript((s) => ({ ...s, scenes: s.scenes.filter((_, k) => k !== i) }));
    setSelected(Math.max(0, i - 1));
  }
  function moveScene(i, dir) {
    const j = i + dir; if (j < 0 || j >= script.scenes.length) return;
    const scenes = [...script.scenes]; [scenes[i], scenes[j]] = [scenes[j], scenes[i]];
    setScript((s) => ({ ...s, scenes })); setSelected(j);
  }

  async function onRender() {
    if (compliance.blockers.length || rendering) return;
    setRendering(true); setRenderError(""); setResult(null); setProgress(0); setCopied(false);
    try {
      const out = await renderVideo({
        scenes: script.scenes, voice, size, palette, accent,
        onStage: (_stage, msg, p) => { setProgressMsg(msg); if (typeof p === "number") setProgress(Math.round(p * 100)); },
      });
      const srt = buildSrt(script.scenes, out.durations);
      const thumb = await thumbnailBlob(script.title, palette, accent);
      const resultObj = {
        url: URL.createObjectURL(out.blob),
        ext: out.ext || "mp4",
        fallbackNote: out.fallbackNote || "",
        srtUrl: URL.createObjectURL(new Blob([srt], { type: "text/plain" })),
        thumbUrl: thumb ? URL.createObjectURL(thumb) : "",
        sizeBytes: out.blob.size, savedMsg: "",
      };
      if (supabase) {
        try {
          await saveVideoToCloud({
            blob: out.blob, title: script.title, niche, mode, voice, ext: resultObj.ext,
            durationSec: out.durations.reduce((a, b) => a + b, 0),
            project: { topic, title: script.title, scenes: script.scenes },
          });
          resultObj.savedMsg = "Saved to your Supabase library below — re-download anytime.";
          await refreshLibrary();
        } catch (e) {
          resultObj.savedMsg = `Download ready. Cloud save failed: ${String(e?.message || e).slice(0, 140)}`;
        }
      } else {
        resultObj.savedMsg = "Download ready. (Database not connected in this deployment.)";
      }
      setResult(resultObj);
    } catch (e) {
      setRenderError(String(e?.message || e));
    } finally { setRendering(false); setProgress(0); setProgressMsg(""); }
  }

  async function onDownloadThumbnail() {
    const blob = await thumbnailBlob(script.title, palette, accent);
    if (!blob) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `${slugify(script.title)}-thumbnail.png`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  async function copyError() {
    try { await navigator.clipboard.writeText(`yt-autopilot render error\nStep: ${progressMsg || "n/a"}\nVoice: ${voice}\nQuality: ${quality} ${size.join("×")}\nError: ${renderError}`); setCopied(true); } catch {}
  }

  async function onDeleteVideo(v) {
    if (!confirm(`Delete "${v.title}" from your library?`)) return;
    try { await deleteVideo(v); await refreshLibrary(); }
    catch (e) { setLibMsg(`Delete failed: ${String(e?.message || e).slice(0, 120)}`); }
  }

  const selScene = script.scenes[selected] || script.scenes[0];
  const thumbPhrase = (script.title || topic).split(/\s+/).filter((w) => !["how", "the", "a", "an", "what", "why"].includes(w.toLowerCase())).slice(0, 5).join(" ");
  const stepDone = [Boolean(topic.trim()), compliance.blockers.length === 0, Boolean(voice), Boolean(result)];

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="logo"><Logo /></div>
            <div>
              <div className="brand-name">yt-autopilot <span style={{ color: "var(--accent)" }}>studio</span></div>
              <div className="brand-sub">Free YouTube video maker · voiceover in English &amp; Hindi</div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <span className="pill"><span className={`dot ${dbState === "connected" ? "on" : dbState === "checking" ? "warn" : ""}`} />{dbState === "connected" ? "Supabase connected" : dbState === "checking" ? "Connecting…" : "Local mode"}</span>
            <a className="pill" href="#library" style={{ textDecoration: "none" }}>Library ({library.length})</a>
          </div>
        </div>
      </header>

      <main className="wrap">
        <section className="hero">
          <h1>Make a monetizable video, step by step</h1>
          <p>One step at a time: topic → script → voice → render. Everything is free; rendering runs in your browser and you download the finished MP4.</p>
        </section>

        {/* Stepper */}
        <nav className="stepper" aria-label="Creation steps">
          {STEPS.map((s, i) => (
            <button key={s.id} type="button" className={`step-btn ${step === i ? "active" : ""} ${stepDone[i] && step !== i ? "done" : ""}`} onClick={() => setStep(i)}>
              <span className="n">{stepDone[i] && step !== i ? "✓" : i + 1}</span>
              <span className="step-txt"><b>{s.label}</b><small>{s.sub}</small></span>
            </button>
          ))}
        </nav>

        <div className="wizard">
          {/* ───── STEP 1 · TOPIC ───── */}
          {step === 0 && (
            <section>
              <h2><span className="num">1</span> Topic &amp; format</h2>
              <p className="hint">Choose the video language first — voices, sample audio and the script draft will follow it.</p>

              <label className="field-label">Video language</label>
              <div className="segmented" style={{ maxWidth: 420 }}>
                <button type="button" className={lang === "en" ? "active" : ""} onClick={() => onLangChange("en")}>English</button>
                <button type="button" className={lang === "hi" ? "active" : ""} onClick={() => onLangChange("hi")}>हिन्दी · Hindi</button>
              </div>

              <label className="field-label" htmlFor="topic">Video topic</label>
              <input id="topic" type="text" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder={lang === "hi" ? "जैसे: इंडेक्स फंड आसान भाषा में कैसे काम करते हैं" : "e.g. How index funds work for beginners"} />
              <div className="ideas">
                {(lang === "hi" ? langCfg.ideas : nicheCfg.ideas).map((idea) => (
                  <button key={idea} type="button" onClick={() => setTopic(idea)}>› {idea}</button>
                ))}
              </div>

              <label className="field-label">Niche</label>
              <div className="chips">
                {Object.entries(NICHES).map(([key, n]) => (
                  <button key={key} type="button" className={`chip ${niche === key ? "active" : ""}`} onClick={() => setNiche(key)}>{n.label}</button>
                ))}
              </div>

              <div className="two-col">
                <div>
                  <label className="field-label">Format</label>
                  <div className="segmented">
                    <button type="button" className={mode === "long" ? "active" : ""} onClick={() => setMode("long")}>Long · 16:9</button>
                    <button type="button" className={mode === "shorts" ? "active" : ""} onClick={() => setMode("shorts")}>Shorts · 9:16</button>
                  </div>
                </div>
                <div>
                  <label className="field-label" htmlFor="quality">Render quality</label>
                  <select id="quality" value={quality} onChange={(e) => setQuality(e.target.value)}>
                    <option value="hd">HD · {QUALITY.hd[mode === "shorts" ? "shorts" : "long"].join("×")}</option>
                    <option value="fast">Fast · {QUALITY.fast[mode === "shorts" ? "shorts" : "long"].join("×")} (recommended first try)</option>
                  </select>
                </div>
              </div>
            </section>
          )}

          {/* ───── STEP 2 · SCRIPT ───── */}
          {step === 1 && (
            <section>
              <h2><span className="num">2</span> Script — make it yours</h2>
              <p className="hint">Generate a draft, then rewrite scenes in your own words. Your edits and examples are what make a channel eligible for monetization.</p>

              <button className="btn btn-ghost btn-sm" type="button" onClick={onGenerate} disabled={genBusy || !topic.trim()}>
                {genBusy ? "Writing…" : `✎ ${script.scenes.length ? "Regenerate draft" : "Generate draft"} from topic`}
              </button>

              <label className="field-label" htmlFor="vtitle" style={{ marginTop: 16 }}>Video title</label>
              <input id="vtitle" type="text" value={script.title || ""} onChange={(e) => { setScript((s) => ({ ...s, title: e.target.value })); setReviewed(false); }} maxLength={110} />
              {Array.isArray(script.titles) && script.titles.length > 0 && (
                <div className="ideas">
                  {script.titles.map((t) => <button key={t} type="button" onClick={() => setScript((s) => ({ ...s, title: t }))}>Use: “{t}”</button>)}
                </div>
              )}

              <div className="preview-row">
                <div>
                  <label className="field-label">Thumbnail preview</label>
                  <div className="thumb-preview" style={{ background: paletteCss(palette) }}>
                    <div className="ring" style={{ borderColor: accent }} />
                    <div className="thumb-phrase">{thumbPhrase || "Your title"}</div>
                    <div className="thumb-bar" style={{ background: accent }} />
                  </div>
                  <button className="btn btn-ghost btn-sm" type="button" onClick={onDownloadThumbnail} style={{ marginTop: 10 }}>⬇ Thumbnail PNG</button>
                </div>
                <div>
                  <label className="field-label">Scene preview (tap a scene below)</label>
                  <div className="slide-preview" style={{ background: paletteCss(palette), ["--sar"]: mode === "shorts" ? "9 / 16" : "16 / 9", maxWidth: mode === "shorts" ? 200 : "none", marginInline: mode === "shorts" ? "auto" : undefined }}>
                    <span className="chipnum" style={{ background: accent }}>{String(selected + 1).padStart(2, "0")}</span>
                    <div className="slide-headline">{selScene?.headline || "Scene headline"}</div>
                    <div className="slide-caption">{(selScene?.text || "").split(/\s+/).slice(0, 9).join(" ")}…</div>
                  </div>
                </div>
              </div>

              <label className="field-label" style={{ marginTop: 18 }}>Scenes · {script.scenes.length} · {compliance.words} words · ~{mmss(estSec)} spoken</label>
              {script.scenes.map((sc, i) => (
                <div key={i} className={`scene-card ${selected === i ? "selected" : ""}`} onClick={() => setSelected(i)}>
                  <div className="scene-head">
                    <span className="scene-num">{i + 1}</span>
                    <span style={{ color: "var(--muted)", fontSize: 13 }}>{sc.chapter || "Scene"}</span>
                    <span className="spacer" />
                    <button type="button" className="icon-btn" title="Move up" onClick={(e) => { e.stopPropagation(); moveScene(i, -1); }}>↑</button>
                    <button type="button" className="icon-btn" title="Move down" onClick={(e) => { e.stopPropagation(); moveScene(i, 1); }}>↓</button>
                    <button type="button" className="icon-btn" title="Delete scene" onClick={(e) => { e.stopPropagation(); removeScene(i); }}>✕</button>
                  </div>
                  <textarea value={sc.text} rows={3} onChange={(e) => setScene(i, { text: e.target.value })} placeholder={lang === "hi" ? "इस दृश्य के लिए बोलने वाला पाठ लिखें…" : "Spoken narration for this scene…"} />
                  <div className="scene-grid" style={{ marginTop: 8 }}>
                    <input type="text" value={sc.headline} onChange={(e) => setScene(i, { headline: e.target.value })} placeholder="On-screen headline" />
                    <input type="text" value={sc.query} onChange={(e) => setScene(i, { query: e.target.value })} placeholder="Visual theme (internal)" />
                  </div>
                </div>
              ))}
              <button className="btn btn-ghost btn-sm" type="button" onClick={addScene}>+ Add scene</button>

              <div className="compliance-box">
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13.5, color: "var(--muted)" }}>
                  <span>Monetization check</span><span><b style={{ color: "var(--text)" }}>{compliance.score}/100</b></span>
                </div>
                <div className="meter"><div style={{ width: `${compliance.score}%` }} /></div>
                {compliance.blockers.length === 0 && compliance.warnings.length === 0 && <p className="ok-text">All checks passed.</p>}
                <ul className="issue-list">
                  {compliance.blockers.map((b, i) => <li key={`b${i}`} className="issue-block">{b}</li>)}
                  {compliance.warnings.map((w, i) => <li key={`w${i}`} className="issue-warn">{w}</li>)}
                </ul>
              </div>
            </section>
          )}

          {/* ───── STEP 3 · VOICE ───── */}
          {step === 2 && (
            <section>
              <h2><span className="num">3</span> Voice — listen before you choose</h2>
              <p className="hint">Tap <b>▶ Listen</b> on any narrator to hear a real sample in the selected language, then tap the card to select it. All voices are free neural voices.</p>

              <div className="voice-grid">
                {Object.entries(langCfg.voices).map(([voiceId, label]) => {
                  const name = label.split(" · ")[0];
                  const desc = label.split(" · ").slice(1).join(" · ");
                  const st = sampleState[voiceId];
                  return (
                    <div key={voiceId} className={`voice-card ${voice === voiceId ? "selected" : ""}`} onClick={() => setVoice(voiceId)}>
                      <div className="voice-top">
                        <span className="avatar" style={{ background: accent }}>{name.slice(0, 2).toUpperCase()}</span>
                        <span>
                          <b style={{ display: "block", fontSize: 16 }}>{name}</b>
                          <small style={{ color: "var(--muted)" }}>{desc}</small>
                        </span>
                        <span className="spacer" />
                        {voice === voiceId && <span className="badge-selected">Selected</span>}
                      </div>
                      <button type="button" className="btn btn-ghost btn-sm play-btn"
                        onClick={(e) => { e.stopPropagation(); onPlaySample(voiceId); }}>
                        {st === "loading" ? "Loading sample…" : st === "playing" ? "■ Stop sample" : "▶ Listen to sample"}
                      </button>
                    </div>
                  );
                })}
              </div>
              {sampleError && <div className="error-box">{sampleError}</div>}

              <label className="field-label" style={{ marginTop: 20 }}>Try the selected voice with your own line</label>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                <input type="text" style={{ flex: "1 1 260px" }} value={testLine} onChange={(e) => setTestLine(e.target.value)}
                  placeholder={lang === "hi" ? "अपनी लाइन लिखें… जैसे: स्वागत है आपकी वीडियो में" : "Type a line… e.g. Welcome back to the channel"} />
                <button type="button" className="btn btn-ghost btn-sm" onClick={onTestVoice}>
                  {sampleState[voice] === "playing" ? "Playing…" : `▶ Hear ${voiceMeta.split(" · ")[0]}`}
                </button>
              </div>
              <p className="hint" style={{ marginTop: 10 }}>Currently selected: <b style={{ color: "var(--text)" }}>{voiceMeta}</b> · Language: <b style={{ color: "var(--text)" }}>{langCfg.label}</b></p>
            </section>
          )}

          {/* ───── STEP 4 · RENDER ───── */}
          {step === 3 && (
            <section>
              <h2><span className="num">4</span> Render &amp; download</h2>
              <p className="hint">Voiceover, visuals, captions and editing run in your browser (FFmpeg.wasm, with a backup recorder if needed) — keep this tab open, then download your file.</p>

              <div className="summary">
                <div><small>Title</small><b>{script.title || "—"}</b></div>
                <div><small>Format</small><b>{mode === "shorts" ? "Shorts 9:16" : "Long 16:9"} · {size.join("×")}</b></div>
                <div><small>Voice</small><b>{voiceMeta}</b></div>
                <div><small>Script</small><b>{compliance.words} words · ~{mmss(estSec)}</b></div>
                <div><small>Compliance</small><b>{compliance.score}/100</b></div>
              </div>
              {compliance.blockers.length > 0 && (
                <ul className="issue-list" style={{ marginBottom: 6 }}>{compliance.blockers.map((b, i) => <li key={i} className="issue-block">{b}</li>)}</ul>
              )}

              <label className="review-check">
                <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
                <span>I reviewed the script for accuracy and originality, and I’ll watch the full render before publishing to YouTube (required for monetization).</span>
              </label>

              <div style={{ marginTop: 16 }}>
                <button className="btn btn-primary" type="button" disabled={rendering || compliance.blockers.length > 0} onClick={onRender}>
                  {rendering ? "Rendering… keep this tab open" : compliance.blockers.length ? "Fix blockers above to render" : `▶ Render video (${size.join("×")})`}
                </button>
              </div>

              {(rendering || progress > 0) && (
                <div className="progress-wrap">
                  <div className="progress"><div style={{ width: `${progress}%` }} /></div>
                  <div className="progress-msg">{progressMsg}</div>
                </div>
              )}
              {renderError && (
                <div className="error-box">
                  <b>Render failed.</b> {renderError}
                  <div style={{ marginTop: 8 }}><button type="button" className="btn btn-ghost btn-sm" onClick={copyError}>{copied ? "Copied ✓" : "Copy error details"}</button></div>
                </div>
              )}

              {result && (
                <>
                  <video className="result-video" src={result.url} controls playsInline style={mode === "shorts" ? { maxWidth: 320, marginInline: "auto", display: "block" } : undefined} />
                  {result.savedMsg && <div className="success-box">{result.savedMsg}</div>}
                  {result.fallbackNote && <div className="error-box" style={{ background: "#2a2113", borderColor: "#5c4a2b", color: "#ffd9a0" }}>{result.fallbackNote}</div>}
                  <div className="result-actions">
                    <a className="btn btn-primary" href={result.url} download={`${slugify(script.title)}.${result.ext}`}>⬇ Download {result.ext.toUpperCase()}{result.sizeBytes ? ` (${mb(result.sizeBytes)})` : ""}</a>
                    <a className="btn btn-ghost" href={result.srtUrl} download={`${slugify(script.title)}.srt`}>⬇ Captions (.srt)</a>
                    {result.thumbUrl && <a className="btn btn-ghost" href={result.thumbUrl} download={`${slugify(script.title)}-thumbnail.png`}>⬇ Thumbnail</a>}
                  </div>
                  <p className="hint" style={{ marginTop: 10 }}>Upload to YouTube Studio as <b>private</b> first, attach the .srt as captions, confirm the AI-voice disclosure, then publish.</p>
                </>
              )}
            </section>
          )}

          {/* Wizard navigation */}
          <div className="wizard-nav">
            <button type="button" className="btn btn-ghost btn-nav" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0 || rendering}>← Back</button>
            <span className="step-count">Step {step + 1} of 4 · {STEPS[step].label}</span>
            {step < 3 ? (
              <button type="button" className="btn btn-primary btn-nav" disabled={step === 0 && !topic.trim()} onClick={() => setStep(step + 1)}>Continue →</button>
            ) : <span style={{ width: 110 }} />}
          </div>
        </div>

        <div className="steps">
          <div className="step-card"><b>Draft, then personalize</b><p>Generate a draft, rewrite scenes with your own examples. YouTube reviewers reward original commentary — templates alone get rejected.</p></div>
          <div className="step-card"><b>Listen, then choose a voice</b><p>Every narrator has a real audio sample. Hindi and English neural voices are free — no API key, no per-video fee.</p></div>
          <div className="step-card"><b>Download &amp; publish smart</b><p>Download the MP4 + captions, upload private in YouTube Studio, attach the .srt, confirm AI disclosure, then publish.</p></div>
        </div>

        <section id="library">
          <h2 className="section-title">Your library {dbState === "connected" ? "(Supabase)" : ""}</h2>
          <p className="hint" style={{ color: "var(--muted)", marginTop: 0 }}>
            {dbState === "connected" ? "Rendered videos are saved in the database + storage and can be re-downloaded anytime." : "Connect Supabase (web/.env.example) to save videos here permanently. Downloads still work right after rendering."}
          </p>
          {libMsg && <div className="error-box">{libMsg}</div>}
          {library.length === 0 ? (
            <div className="card" style={{ color: "var(--muted)" }}>No saved videos yet — finish Step 4 and your video will appear here.</div>
          ) : (
            <div className="library-grid">
              {library.map((v) => (
                <div className="lib-card" key={v.id}>
                  <h3>{v.title || "Untitled video"}</h3>
                  <div className="lib-meta">{v.niche} · {v.mode === "shorts" ? "Shorts" : "Long"} · {v.size_bytes ? mb(v.size_bytes) : ""}{v.duration_sec ? ` · ${mmss(Number(v.duration_sec))}` : ""} · {new Date(v.created_at).toLocaleDateString()}</div>
                  <video className="result-video" src={v.url} controls playsInline preload="metadata" />
                  <div className="lib-actions" style={{ marginTop: 12 }}>
                    <a className="btn btn-primary btn-sm" href={v.url} download={`${slugify(v.title)}.${(v.storage_path.split(".").pop() || "mp4")}`} target="_blank" rel="noreferrer">⬇ Download</a>
                    <button className="btn btn-danger" type="button" onClick={() => onDeleteVideo(v)}>Delete</button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <p className="footer">yt-autopilot studio · free &amp; open-source · keep AI/template output human-reviewed before YouTube publishing.</p>
      </main>
    </>
  );
}
