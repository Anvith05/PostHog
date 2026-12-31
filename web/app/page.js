"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { NICHES, VOICES, QUALITY, paletteCss } from "../lib/niches";
import { generateDraft, checkCompliance, estDuration, buildSrt } from "../lib/script";
import { thumbnailBlob } from "../lib/scenes";
import { renderVideo } from "../lib/render";
import { supabase, dbConnected, saveVideoToCloud, listVideos, deleteVideo } from "../lib/supabase";

const slugify = (s) => (s || "video").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "video";
const mmss = (sec) => `${Math.floor(sec / 60)}:${String(Math.round(sec % 60)).padStart(2, "0")}`;
const mb = (b) => `${(b / 1048576).toFixed(1)} MB`;

function Logo() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M8 5.5v13l11-6.5-11-6.5z" fill="#1c1503" />
    </svg>
  );
}

export default function Home() {
  const [topic, setTopic] = useState("How index funds work for beginners");
  const [niche, setNiche] = useState("finance");
  const [mode, setMode] = useState("long");
  const [quality, setQuality] = useState("hd");
  const [voice, setVoice] = useState("en-IN-NeerjaNeural");
  const [script, setScript] = useState(() => generateDraft("How index funds work for beginners", "finance", "long"));
  const [selected, setSelected] = useState(0);
  const [genBusy, setGenBusy] = useState(false);
  const [reviewed, setReviewed] = useState(false);

  const [rendering, setRendering] = useState(false);
  const [progress, setProgress] = useState(0);
  const [progressMsg, setProgressMsg] = useState("");
  const [renderError, setRenderError] = useState("");
  const [result, setResult] = useState(null); // {url, durations, srtUrl, thumbUrl, saved}

  const [dbState, setDbState] = useState(dbConnected ? "checking" : "local");
  const [library, setLibrary] = useState([]);
  const [libMsg, setLibMsg] = useState("");
  const resultRef = useRef(null);

  const nicheCfg = NICHES[niche];
  const palette = nicheCfg.palette;
  const accent = nicheCfg.accent;
  const compliance = useMemo(() => checkCompliance(script), [script]);
  const estSec = useMemo(() => estDuration(script), [script]);
  const size = QUALITY[quality][mode === "shorts" ? "shorts" : "long"];

  async function refreshLibrary() {
    if (!supabase) { setDbState("local"); return; }
    try {
      const rows = await listVideos();
      setLibrary(rows); setDbState("connected");
    } catch (e) {
      setDbState("local"); setLibMsg(`Library unavailable: ${String(e?.message || e).slice(0, 120)}`);
    }
  }
  useEffect(() => { refreshLibrary(); /* eslint-disable-next-line */ }, []);

  function applyDraft(draft, providerLabel) {
    setScript({ ...draft, provider: providerLabel });
    setSelected(0); setReviewed(false); setResult(null);
  }

  async function onGenerate() {
    if (!topic.trim()) return;
    setGenBusy(true);
    try {
      const r = await fetch("/api/script", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ topic, niche, mode }),
      });
      const data = await r.json().catch(() => ({}));
      if (data.script) applyDraft(data.script, "ai-draft");
      else applyDraft(generateDraft(topic, niche, mode), "draft");
    } catch {
      applyDraft(generateDraft(topic, niche, mode), "draft");
    } finally { setGenBusy(false); }
  }

  function setScene(i, patch) {
    setScript((s) => ({ ...s, provider: s.provider === "draft" ? "draft-edited" : s.provider, scenes: s.scenes.map((sc, k) => (k === i ? { ...sc, ...patch } : sc)) }));
    setReviewed(false);
  }
  function addScene() {
    setScript((s) => ({ ...s, scenes: [...s.scenes, { text: "", headline: "New point", query: topic, chapter: "" }] }));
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
    setRendering(true); setRenderError(""); setResult(null); setProgress(0);
    try {
      const { blob, durations } = await renderVideo({
        scenes: script.scenes, voice, size, palette, accent,
        onStage: (_stage, msg, p) => { setProgressMsg(msg); if (typeof p === "number") setProgress(Math.round(p * 100)); },
      });
      const srt = buildSrt(script.scenes, durations);
      const thumb = await thumbnailBlob(script.title, palette, accent);
      const out = {
        url: URL.createObjectURL(blob),
        srtUrl: URL.createObjectURL(new Blob([srt], { type: "text/plain" })),
        thumbUrl: thumb ? URL.createObjectURL(thumb) : "",
        durations, sizeBytes: blob.size, savedMsg: "",
      };
      // Save to Supabase library (database + storage) when connected
      if (supabase) {
        try {
          await saveVideoToCloud({
            blob, title: script.title, niche, mode, voice,
            durationSec: durations.reduce((a, b) => a + b, 0),
            project: { topic, title: script.title, scenes: script.scenes },
          });
          out.savedMsg = "Saved to your Supabase library below — download anytime.";
          await refreshLibrary();
        } catch (e) {
          out.savedMsg = `Download ready. Cloud save failed: ${String(e?.message || e).slice(0, 140)}`;
        }
      } else {
        out.savedMsg = "Download ready. (Database not connected in this deployment — see web/.env.example.)";
      }
      setResult(out);
      setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }), 150);
    } catch (e) {
      setRenderError(String(e?.message || e));
    } finally { setRendering(false); setProgress(0); }
  }

  async function onDownloadThumbnail() {
    const blob = await thumbnailBlob(script.title, palette, accent);
    if (!blob) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `${slugify(script.title)}-thumbnail.png`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  async function onDeleteVideo(v) {
    if (!confirm(`Delete "${v.title}" from your library?`)) return;
    try { await deleteVideo(v); await refreshLibrary(); }
    catch (e) { setLibMsg(`Delete failed: ${String(e?.message || e).slice(0, 120)}`); }
  }

  const selScene = script.scenes[selected] || script.scenes[0];
  const thumbPhrase = (script.title || topic).split(/\s+/).filter((w) => !["how", "the", "a", "an", "what", "why"].includes(w.toLowerCase())).slice(0, 5).join(" ");

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="logo"><Logo /></div>
            <div>
              <div className="brand-name">yt-autopilot <span style={{ color: "var(--accent)" }}>studio</span></div>
              <div className="brand-sub">Free YouTube video maker · script → voice → edit → MP4</div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <span className="pill">
              <span className={`dot ${dbState === "connected" ? "on" : dbState === "checking" ? "warn" : ""}`} />
              {dbState === "connected" ? "Supabase connected" : dbState === "checking" ? "Connecting database…" : "Local mode (no database)"}
            </span>
            <a className="pill" href="#library" style={{ textDecoration: "none" }}>Library ({library.length})</a>
          </div>
        </div>
      </header>

      <main className="wrap">
        <section className="hero">
          <h1>Make a monetizable video in minutes</h1>
          <p>Type a topic, polish the draft script in your own words, pick a human-like voice — rendering happens right in your browser and you download a ready-to-upload MP4 with captions.</p>
        </section>

        <div className="layout">
          {/* LEFT: setup + compliance */}
          <div className="col">
            <section className="card">
              <h2><span className="num">1</span> Topic &amp; format</h2>
              <p className="hint">Pick a niche, then generate an editable draft. Your edits are what make it eligible for YouTube monetization.</p>

              <label className="field-label" htmlFor="topic">Video topic</label>
              <input id="topic" type="text" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. How index funds work for beginners" />

              <div className="ideas">
                {nicheCfg.ideas.map((idea) => (
                  <button key={idea} type="button" onClick={() => setTopic(idea)}>› {idea}</button>
                ))}
              </div>

              <label className="field-label">Niche</label>
              <div className="chips">
                {Object.entries(NICHES).map(([key, n]) => (
                  <button key={key} type="button" className={`chip ${niche === key ? "active" : ""}`}
                    onClick={() => { setNiche(key); setVoice(n.voice); }}>{n.label}</button>
                ))}
              </div>

              <label className="field-label">Format</label>
              <div className="segmented">
                <button type="button" className={mode === "long" ? "active" : ""} onClick={() => setMode("long")}>Long video · 16:9</button>
                <button type="button" className={mode === "shorts" ? "active" : ""} onClick={() => setMode("shorts")}>Shorts · 9:16</button>
              </div>

              <label className="field-label" htmlFor="voice">Voice (free neural voices)</label>
              <select id="voice" value={voice} onChange={(e) => setVoice(e.target.value)}>
                {Object.entries(VOICES).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
              </select>

              <label className="field-label" htmlFor="quality">Render quality <span style={{ fontWeight: 400 }}>(in-browser rendering — Fast is gentler on your device)</span></label>
              <select id="quality" value={quality} onChange={(e) => setQuality(e.target.value)}>
                <option value="hd">HD · {QUALITY.hd[mode === "shorts" ? "shorts" : "long"].join("×")}</option>
                <option value="fast">Fast · {QUALITY.fast[mode === "shorts" ? "shorts" : "long"].join("×")}</option>
              </select>

              <div style={{ marginTop: 16 }}>
                <button className="btn btn-primary" type="button" onClick={onGenerate} disabled={genBusy || !topic.trim()}>
                  {genBusy ? "Writing script…" : "✎ Generate script draft"}
                </button>
              </div>

              <label className="field-label" style={{ marginTop: 22 }}>Monetization check</label>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13.5, color: "var(--muted)" }}>
                <span>Score</span><span><b style={{ color: "var(--text)" }}>{compliance.score}/100</b> · {compliance.words} words · ~{mmss(estSec)}</span>
              </div>
              <div className="meter"><div style={{ width: `${compliance.score}%` }} /></div>
              {compliance.blockers.length === 0 && compliance.warnings.length === 0 && <p className="ok-text">All checks passed.</p>}
              {compliance.blockers.length > 0 && (
                <ul className="issue-list">{compliance.blockers.map((b, i) => <li key={i} className="issue-block">{b}</li>)}</ul>
              )}
              {compliance.warnings.length > 0 && (
                <ul className="issue-list">{compliance.warnings.map((w, i) => <li key={i} className="issue-warn">{w}</li>)}</ul>
              )}
            </section>

            <section className="card sticky">
              <h2>Preview</h2>
              <p className="hint">Thumbnail &amp; selected scene — updates live as you edit.</p>
              <div className="thumb-preview" style={{ background: paletteCss(palette) }}>
                <div className="ring" style={{ borderColor: accent }} />
                <div className="thumb-phrase">{thumbPhrase || "Your title"}</div>
                <div className="thumb-bar" style={{ background: accent }} />
              </div>
              <div className="slide-preview" style={{ background: paletteCss(palette), marginTop: 12, ["--sar"]: mode === "shorts" ? "9 / 16" : "16 / 9", maxWidth: mode === "shorts" ? 220 : "none", marginInline: mode === "shorts" ? "auto" : undefined }}>
                <span className="chipnum" style={{ background: accent }}>{String(selected + 1).padStart(2, "0")}</span>
                <div className="slide-headline">{selScene?.headline || "Scene headline"}</div>
                <div className="slide-caption">{(selScene?.text || "Narration text will appear as captions here.").split(/\s+/).slice(0, 9).join(" ")}…</div>
              </div>
              <div style={{ display: "flex", gap: 10, marginTop: 14 }}>
                <button className="btn btn-ghost btn-sm" type="button" onClick={onDownloadThumbnail}>⬇ Thumbnail PNG</button>
              </div>
            </section>
          </div>

          {/* RIGHT: script + render */}
          <div className="col">
            <section className="card">
              <h2><span className="num">2</span> Script — make it yours</h2>
              <p className="hint">{script.scenes.length} scenes · {compliance.words} words · ~{mmss(estSec)} at a natural pace. Rewrite any line; add your own examples.</p>

              <label className="field-label" htmlFor="vtitle">Video title</label>
              <input id="vtitle" type="text" value={script.title || ""} onChange={(e) => { setScript((s) => ({ ...s, title: e.target.value })); setReviewed(false); }} maxLength={110} />
              {Array.isArray(script.titles) && script.titles.length > 0 && (
                <div className="ideas">
                  {script.titles.map((t) => <button key={t} type="button" onClick={() => setScript((s) => ({ ...s, title: t }))}>Use: “{t}”</button>)}
                </div>
              )}

              <label className="field-label">Scenes</label>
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
                  <textarea value={sc.text} rows={3} onChange={(e) => setScene(i, { text: e.target.value })} placeholder="Spoken narration for this scene…" />
                  <div className="scene-grid" style={{ marginTop: 8 }}>
                    <input type="text" value={sc.headline} onChange={(e) => setScene(i, { headline: e.target.value })} placeholder="On-screen headline" />
                    <input type="text" value={sc.query} onChange={(e) => setScene(i, { query: e.target.value })} placeholder="Visual theme (internal)" />
                  </div>
                </div>
              ))}
              <button className="btn btn-ghost btn-sm" type="button" onClick={addScene}>+ Add scene</button>
            </section>

            <section className="card" ref={resultRef}>
              <h2><span className="num">3</span> Render &amp; download</h2>
              <p className="hint">Voiceover (neural voice), visuals, captions and editing all run in your browser with FFmpeg.wasm — keep this tab open. The MP4 is yours to download immediately.</p>

              <label className="review-check">
                <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
                <span>I reviewed the script for accuracy and originality, and I’ll watch the full render before publishing to YouTube (required for monetization).</span>
              </label>

              <div style={{ marginTop: 14 }}>
                <button className="btn btn-primary" type="button" disabled={rendering || compliance.blockers.length > 0} onClick={onRender}>
                  {rendering ? "Rendering… keep this tab open" : compliance.blockers.length ? "Fix blockers above to render" : "▶ Render video (MP4)"}
                </button>
              </div>

              {(rendering || progressMsg) && progress > 0 && (
                <div className="progress-wrap">
                  <div className="progress"><div style={{ width: `${progress}%` }} /></div>
                  <div className="progress-msg">{progressMsg}</div>
                </div>
              )}
              {renderError && <div className="error-box">Render failed: {renderError}</div>}

              {result && (
                <>
                  <video className="result-video" src={result.url} controls playsInline style={mode === "shorts" ? { maxWidth: 320, marginInline: "auto", display: "block" } : undefined} />
                  {result.savedMsg && <div className="success-box">{result.savedMsg}</div>}
                  <div className="result-actions">
                    <a className="btn btn-primary" href={result.url} download={`${slugify(script.title)}.mp4`}>⬇ Download MP4{result.sizeBytes ? ` (${mb(result.sizeBytes)})` : ""}</a>
                    <a className="btn btn-ghost" href={result.srtUrl} download={`${slugify(script.title)}.srt`}>⬇ Captions (.srt)</a>
                    {result.thumbUrl && <a className="btn btn-ghost" href={result.thumbUrl} download={`${slugify(script.title)}-thumbnail.png`}>⬇ Thumbnail</a>}
                  </div>
                  {!reviewed && <p className="hint" style={{ marginTop: 10 }}>Tip: tick the review box above once you’ve watched it — then upload the MP4 to YouTube Studio (private first), attach the .srt as captions, and publish.</p>}
                </>
              )}
            </section>
          </div>
        </div>

        <div className="steps">
          <div className="step-card"><b>1 · Draft, then personalize</b><p>Generate a draft, rewrite scenes with your own examples and opinions. YouTube reviewers reward original commentary — templates alone get rejected.</p></div>
          <div className="step-card"><b>2 · Render in your browser</b><p>Neural voiceover + visuals + burned captions are assembled locally with FFmpeg.wasm. Nothing renders on a server, so it stays free at any scale.</p></div>
          <div className="step-card"><b>3 · Download &amp; publish smart</b><p>Download the MP4, upload to YouTube as <b>private</b>, attach the .srt captions, confirm the AI-voice disclosure, then publish.</p></div>
        </div>

        <section id="library">
          <h2 className="section-title">Your library {dbState === "connected" ? "(Supabase)" : ""}</h2>
          <p className="hint" style={{ color: "var(--muted)", marginTop: 0 }}>
            {dbState === "connected" ? "Videos you render are saved here in the database + storage, ready to re-download anytime." : "Connect Supabase (see web/.env.example) to save videos here permanently. Until then, downloads work immediately after rendering."}
          </p>
          {libMsg && <div className="error-box">{libMsg}</div>}
          {library.length === 0 ? (
            <div className="card" style={{ color: "var(--muted)" }}>No saved videos yet — render your first video above and it will appear here.</div>
          ) : (
            <div className="library-grid">
              {library.map((v) => (
                <div className="lib-card" key={v.id}>
                  <h3>{v.title || "Untitled video"}</h3>
                  <div className="lib-meta">
                    {v.niche} · {v.mode === "shorts" ? "Shorts" : "Long"} · {v.size_bytes ? mb(v.size_bytes) : ""}{v.duration_sec ? ` · ${mmss(Number(v.duration_sec))}` : ""} · {new Date(v.created_at).toLocaleDateString()}
                  </div>
                  <video className="result-video" src={v.url} controls playsInline preload="metadata" />
                  <div className="lib-actions" style={{ marginTop: 12 }}>
                    <a className="btn btn-primary btn-sm" href={v.url} download={`${slugify(v.title)}.mp4`} target="_blank" rel="noreferrer">⬇ Download MP4</a>
                    <button className="btn btn-danger" type="button" onClick={() => onDeleteVideo(v)}>Delete</button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <p className="footer">
          yt-autopilot studio · free &amp; open-source · no paid render APIs · keep AI/template output human-reviewed before YouTube publishing.
        </p>
      </main>
    </>
  );
}
