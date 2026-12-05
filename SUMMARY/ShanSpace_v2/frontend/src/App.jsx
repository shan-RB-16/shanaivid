
import { useEffect, useState } from "react";
import {
  Orbit, LayoutDashboard, FileText, AudioWaveform,
  Image, Video, Scissors, FolderOpen, Settings,
  Plus, Sparkles, Rocket, Clock3, ArrowUpRight,
  Copy, Download, LoaderCircle, Check, Volume2
} from "lucide-react";
import AutoStudio from "./AutoStudio";
import "./App.css";

const API_BASE = "http://127.0.0.1:8000";

const menu = [
  { name: "Dashboard", icon: LayoutDashboard },
  { name: "Auto Studio", icon: Sparkles },
  { name: "Script Studio", icon: FileText },
  { name: "Voice Studio", icon: AudioWaveform },
  { name: "Image Studio", icon: Image },
  { name: "Video Studio", icon: Video },
  { name: "Editor", icon: Scissors },
  { name: "My Projects", icon: FolderOpen },
];

export default function App() {
  const [active, setActive] = useState("Dashboard");

  // Script Studio
  const [topic, setTopic] = useState("");
  const [duration, setDuration] = useState(60);
  const [script, setScript] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  // Image Studio
  const [imagePrompt, setImagePrompt] = useState("");
  const [imageOrientation, setImageOrientation] = useState("portrait");
  const [imageLoading, setImageLoading] = useState(false);
  const [imageProgress, setImageProgress] = useState(0);
  const [imageStage, setImageStage] = useState("Preparing image generation");
  const [imageError, setImageError] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [imageFilename, setImageFilename] = useState("");

  // Voice Studio
  const [voiceText, setVoiceText] = useState("");
  const [speaker, setSpeaker] = useState("Ryan");
  const [voiceLoading, setVoiceLoading] = useState(false);
  const [voiceProgress, setVoiceProgress] = useState(0);
  const [voiceStage, setVoiceStage] = useState("Preparing narration");
  const [voiceError, setVoiceError] = useState("");
  const [audioUrl, setAudioUrl] = useState("");
  const [audioFilename, setAudioFilename] = useState("");

  // Video Studio
  const [videoAssets, setVideoAssets] = useState({ images: [], voices: [], clips: [], music: [], sfx: [] });
  const [videoAssetsLoading, setVideoAssetsLoading] = useState(false);
  const [videoAssetsError, setVideoAssetsError] = useState("");
  const [selectedVideoScenes, setSelectedVideoScenes] = useState([]);
  const [selectedVideoVoice, setSelectedVideoVoice] = useState("");
  const [selectedVideoMusic, setSelectedVideoMusic] = useState("");
  const [selectedVideoSfx, setSelectedVideoSfx] = useState("");
const [videoTransition, setVideoTransition] = useState("dissolve");
const [videoDirectorMode, setVideoDirectorMode] = useState("auto");
const [videoMotion, setVideoMotion] = useState(true);
  const [videoCaptions, setVideoCaptions] = useState(true);
  const [videoLoading, setVideoLoading] = useState(false);
  const [videoProgress, setVideoProgress] = useState(0);
  const [videoStage, setVideoStage] = useState("Ready to create video");
  const [videoError, setVideoError] = useState("");
  const [videoUrl, setVideoUrl] = useState("");
  const [videoFilename, setVideoFilename] = useState("");
  const [storyboardInterval, setStoryboardInterval] = useState(4);
  const [storyboardLoading, setStoryboardLoading] = useState(false);
  const [storyboardProgress, setStoryboardProgress] = useState(0);
  const [storyboardStage, setStoryboardStage] = useState("Ready to generate scene images");
  const [storyboardError, setStoryboardError] = useState("");
  const [subtitlePosition, setSubtitlePosition] = useState("bottom");

  // Generate script
  async function generateScript() {
    if (!topic.trim()) {
      setError("Please enter a video topic.");
      return;
    }

    setLoading(true);
    setError("");
    setScript("");

    try {
      const response = await fetch(
        `${API_BASE}/api/generate-script`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            topic,
            duration
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Script generation failed."
        );
      }

      const generatedScript = data.script || "";

      setScript(generatedScript);
      setVoiceText(generatedScript);

    } catch (err) {
      setError(
        err.message || "Unable to connect to ShanSpace API."
      );
    } finally {
      setLoading(false);
    }
  }

  // Copy script
  async function copyScript() {
    try {
      await navigator.clipboard.writeText(script);

      setCopied(true);

      setTimeout(() => {
        setCopied(false);
      }, 2000);

    } catch {
      setError(
        "Unable to copy. Please copy the script manually."
      );
    }
  }



  const [captionStyle, setCaptionStyle] = useState({
  fontSize: 32,
  fontFamily: "Arial",
  fontWeight: "bold",
  position: "bottom",
  alignment: "center",
  color: "#FFFFFF",
  background: "transparent",
  outline: true,
  shadow: true,
});

function updateCaptionStyle(key, value) {
  setCaptionStyle((current) => ({
    ...current,
    [key]: value,
  }));
}

  // Download script
  function downloadScript() {
    const blob = new Blob(
      [script],
      { type: "text/plain" }
    );

    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");

    link.href = url;
    link.download = "shan-space-script.txt";

    link.click();

    URL.revokeObjectURL(url);
  }

  // Generate voice and poll the backend for measured chunk progress
  async function generateVoice() {
    if (!voiceText.trim()) {
      setVoiceError("Please enter narration text first.");
      return;
    }

    setVoiceLoading(true);
    setVoiceProgress(0);
    setVoiceStage("Starting voice generation");
    setVoiceError("");
    setAudioUrl("");
    setAudioFilename("");

    try {
      const startResponse = await fetch(`${API_BASE}/api/generate-voice`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: voiceText.trim(),
          speaker
        }),
      });

      const startData = await startResponse.json();

      if (!startResponse.ok) {
        throw new Error(startData.detail || "Voice generation failed.");
      }
      if (!startData.job_id) {
        throw new Error("The server did not return a generation job ID.");
      }

      let finished = false;

      while (!finished) {
        await new Promise((resolve) => window.setTimeout(resolve, 900));

        const progressResponse = await fetch(
          `${API_BASE}/api/voice-progress/${startData.job_id}`
        );
        const progressData = await progressResponse.json();

        if (!progressResponse.ok) {
          throw new Error(progressData.detail || "Unable to read generation progress.");
        }

        setVoiceProgress(progressData.progress ?? 0);
        setVoiceStage(progressData.stage || "Generating narration");

        if (progressData.status === "failed") {
          throw new Error(progressData.error || "Voice generation failed.");
        }

        if (progressData.status === "completed") {
          if (!progressData.audio_url) {
            throw new Error("The server completed generation but returned no audio URL.");
          }

          setVoiceProgress(100);
          setVoiceStage("Completed");
          setAudioUrl(
            progressData.audio_url.startsWith("http")
              ? progressData.audio_url
              : `${API_BASE}${progressData.audio_url}`
          );
          setAudioFilename(progressData.filename || "shan-space-narration.wav");
          finished = true;
        }
      }
    } catch (err) {
      setVoiceError(
        err.message || "Unable to connect to ShanSpace voice service."
      );
    } finally {
      setVoiceLoading(false);
    }
  }


  // Download generated voice
  function downloadVoice() {
    if (!audioUrl) return;

    const link = document.createElement("a");

    link.href = audioUrl;
    link.download =
      audioFilename || "shan-space-narration.wav";

    document.body.appendChild(link);

    link.click();

    link.remove();
  }


  async function loadVideoAssets() {
    setVideoAssetsLoading(true);
    setVideoAssetsError("");
    try {
      const response = await fetch(`${API_BASE}/api/video-assets`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Unable to load video assets.");
      const nextAssets = {
        images: data.images || [], voices: data.voices || [],
        clips: data.clips || [], music: data.music || [], sfx: data.sfx || [],
      };
      setVideoAssets(nextAssets);
      setSelectedVideoScenes((current) => current.filter((scene) =>
        (scene.kind === "image" ? nextAssets.images : nextAssets.clips).some((item) => item.filename === scene.filename)
      ));
      setSelectedVideoVoice((current) => current || nextAssets.voices?.[0]?.filename || "");
      setSelectedVideoMusic((current) => current || "");
      setSelectedVideoSfx((current) => current || "");
    } catch (err) {
      setVideoAssetsError(err.message || "Unable to connect to the video service.");
    } finally {
      setVideoAssetsLoading(false);
    }
  }

  useEffect(() => {
    if (active === "Video Studio") loadVideoAssets();
  }, [active]);

  function toggleVideoScene(kind, filename) {
    setSelectedVideoScenes((current) => {
      const exists = current.some((scene) => scene.kind === kind && scene.filename === filename);
      return exists
        ? current.filter((scene) => !(scene.kind === kind && scene.filename === filename))
        : [...current, { kind, filename }];
    });
  }

  function moveVideoScene(index, direction) {
    setSelectedVideoScenes((current) => {
      const target = index + direction;
      if (target < 0 || target >= current.length) return current;
      const copy = [...current];
      [copy[index], copy[target]] = [copy[target], copy[index]];
      return copy;
    });
  }

  async function generateStoryboardImages() {
    const storyboardScript = (voiceText.trim() || script.trim()).trim();
    if (!storyboardScript) {
      setStoryboardError("Generate a script in Script Studio or add narration text in Voice Studio first.");
      return;
    }
    setStoryboardLoading(true);
    setStoryboardProgress(0);
    setStoryboardStage("Planning your visual scenes");
    setStoryboardError("");
    try {
      const startResponse = await fetch(`${API_BASE}/api/generate-storyboard-images`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          script_text: storyboardScript,
          interval_seconds: Number(storyboardInterval),
          duration_seconds: Number(duration),
          voice_filename: selectedVideoVoice || null,
            subtitle_position: subtitlePosition,
          orientation: "portrait",
        }),
      });
      const startData = await startResponse.json();
      if (!startResponse.ok) throw new Error(startData.detail || "Could not start storyboard generation.");
      if (!startData.job_id) throw new Error("The server did not return a storyboard job ID.");

      let finished = false;
      while (!finished) {
        await new Promise((resolve) => window.setTimeout(resolve, 1800));
        const progressResponse = await fetch(`${API_BASE}/api/storyboard-images-progress/${startData.job_id}`);
        const progressData = await progressResponse.json();
        if (!progressResponse.ok) throw new Error(progressData.detail || "Unable to read storyboard progress.");
        setStoryboardProgress(progressData.progress ?? 0);
        setStoryboardStage(progressData.stage || "Generating scene images");
        if (progressData.status === "failed") throw new Error(progressData.error || "Storyboard generation failed.");
        if (progressData.status === "completed") {
          const scenes = progressData.scenes || [];
          const refreshed = await fetch(`${API_BASE}/api/video-assets`);
          const assetsData = await refreshed.json();
          if (!refreshed.ok) throw new Error(assetsData.detail || "Images generated, but the library could not refresh.");
          const nextAssets = {
            images: assetsData.images || [], voices: assetsData.voices || [],
            clips: assetsData.clips || [], music: assetsData.music || [], sfx: assetsData.sfx || [],
          };
          setVideoAssets(nextAssets);
          setSelectedVideoScenes((current) => [
            ...current,
            ...scenes
              .filter((scene) => !current.some((item) => item.kind === "image" && item.filename === scene.filename))
            .map((scene) => ({
  kind: "image",
  filename: scene.filename,
  narration: scene.narration || "",
  prompt: scene.prompt || "",
  scene_number: scene.scene_number || null,
  start_seconds: scene.start_seconds ?? null,
  end_seconds: scene.end_seconds ?? null,
})),
          ]);
          setStoryboardProgress(100);
          setStoryboardStage(`Added ${scenes.length} generated images to your timeline`);
          finished = true;
        }
      }
    } catch (err) {
      setStoryboardError(err.message || "Unable to generate storyboard images.");
    } finally {
      setStoryboardLoading(false);
    }
  }

  async function generateVideo() {
    if (!selectedVideoScenes.length) {
      setVideoError("Select at least one image or video clip for your timeline.");
      return;
    }
    if (!selectedVideoVoice) {
      setVideoError("Select a narration WAV file.");
      return;
    }
    setVideoLoading(true);
    setVideoProgress(0);
    setVideoStage("Building your cinematic timeline");
    setVideoError("");
    setVideoUrl("");
    setVideoFilename("");
    try {
      const startResponse = await fetch(`${API_BASE}/api/generate-video`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
     body: JSON.stringify({
  scenes: selectedVideoScenes,
  voice_filename: selectedVideoVoice,
  music_filename: selectedVideoMusic || null,
  sfx_filename: selectedVideoSfx || null,

  transition: videoTransition,
  motion: videoMotion,

  director_mode: videoDirectorMode,
  subtitle_position: subtitlePosition,
  subtitle_font: captionStyle.fontFamily,

  captions_text: videoCaptions
    ? (voiceText.trim() || script.trim())
    : "",
}),
      });
      const startData = await startResponse.json();
      if (!startResponse.ok) throw new Error(startData.detail || "Could not start video generation.");
      if (!startData.job_id) throw new Error("The server did not return a video job ID.");

      let finished = false;
      while (!finished) {
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
        const progressResponse = await fetch(`${API_BASE}/api/video-progress/${startData.job_id}`);
        const progressData = await progressResponse.json();
        if (!progressResponse.ok) throw new Error(progressData.detail || "Unable to read video progress.");
        setVideoProgress(progressData.progress ?? 0);
        setVideoStage(progressData.stage || "Rendering video");
        if (progressData.status === "failed") throw new Error(progressData.error || "Video generation failed.");
        if (progressData.status === "completed") {
          if (!progressData.video_url) throw new Error("The server completed the job but returned no video URL.");
          setVideoProgress(100);
          setVideoStage("Your cinematic video is ready");
          setVideoUrl(progressData.video_url.startsWith("http") ? progressData.video_url : `${API_BASE}${progressData.video_url}`);
          setVideoFilename(progressData.filename || "shanspace-video.mp4");
          finished = true;
        }
      }
    } catch (err) {
      setVideoError(err.message || "Unable to generate video.");
    } finally {
      setVideoLoading(false);
    }
  }

  function downloadVideo() {
    if (!videoUrl) return;
    const link = document.createElement("a");
    link.href = videoUrl;
    link.download = videoFilename || "shanspace-video.mp4";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  // Generate an image through local ComfyUI / SDXL
  async function generateImage() {
    if (!imagePrompt.trim()) {
      setImageError("Please enter an image prompt.");
      return;
    }
    setImageLoading(true);
    setImageProgress(0);
    setImageStage("Starting image generation");
    setImageError("");
    setImageUrl("");
    setImageFilename("");

    try {
      const startResponse = await fetch(`${API_BASE}/api/generate-image`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt: imagePrompt.trim(),
          orientation: imageOrientation,
        }),
      });
      const startData = await startResponse.json();
      if (!startResponse.ok) {
        throw new Error(startData.detail || "Image generation failed.");
      }
      if (!startData.job_id) {
        throw new Error("The server did not return an image job ID.");
      }

      let finished = false;
      while (!finished) {
        await new Promise((resolve) => window.setTimeout(resolve, 1200));
        const progressResponse = await fetch(
          `${API_BASE}/api/image-progress/${startData.job_id}`
        );
        const progressData = await progressResponse.json();
        if (!progressResponse.ok) {
          throw new Error(progressData.detail || "Unable to read image progress.");
        }
        setImageProgress(progressData.progress ?? 0);
        setImageStage(progressData.stage || "Generating image");
        if (progressData.status === "failed") {
          throw new Error(progressData.error || "Image generation failed.");
        }
        if (progressData.status === "completed") {
          if (!progressData.image_url) {
            throw new Error("The server completed generation but returned no image URL.");
          }
          setImageProgress(100);
          setImageStage("Completed");
          setImageUrl(
            progressData.image_url.startsWith("http")
              ? progressData.image_url
              : `${API_BASE}${progressData.image_url}`
          );
          setImageFilename(progressData.filename || "shan-space-image.png");
          finished = true;
        }
      }
    } catch (err) {
      setImageError(err.message || "Unable to connect to the image generation service.");
    } finally {
      setImageLoading(false);
    }
  }

  function downloadImage() {
    if (!imageUrl) return;
    const link = document.createElement("a");
    link.href = imageUrl;
    link.download = imageFilename || "shan-space-image.png";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  return (
    <div className="app-shell">

      {/* SIDEBAR */}

      <aside className="sidebar">

        <div className="brand">
          <div className="brand-icon">
            <Orbit size={25} />
          </div>

          <div>
            <h2>ShanSpace</h2>
            <span>AI CREATOR STUDIO</span>
          </div>
        </div>

        <p className="nav-label">WORKSPACE</p>

        <nav>
          {menu.map(({ name, icon: Icon }) => (
            <button
              key={name}
              className={`nav-item ${
                active === name ? "active" : ""
              }`}
              onClick={() => { setActive(name); if (name === "Video Studio") loadVideoAssets(); }}
            >
              <Icon size={18} />
              {name}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">

          <button className="nav-item">
            <Settings size={18} />
            Settings
          </button>

          <div className="local-status">
            <span />
            LOCAL AI SYSTEM
            <b>ONLINE</b>
          </div>

        </div>
      </aside>

      {/* MAIN CONTENT */}

      <main className="main-content">

        <header className="topbar">

          <div>
            <span className="breadcrumb">
              WORKSPACE /
            </span>
            {active}
          </div>

          <div className="profile">
            <span className="online-dot" />
            Local environment
          </div>

        </header>

        {/* SCRIPT STUDIO */}

        {active === "Auto Studio" ? (

          <AutoStudio apiBase={API_BASE} />

        ) : active === "Script Studio" ? (

          <section className="script-page">

            <div className="page-heading">

              <span className="eyebrow">
                <Sparkles size={14} />
                POWERED BY QWEN3 4B
              </span>

              <h1>Script Studio</h1>

              <p>
                Turn your space ideas into cinematic narration.
              </p>

            </div>

            <div className="script-panel">

              <label htmlFor="topic">
                What is your video about?
              </label>

              <textarea
                id="topic"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="Example: What would happen if Saturn lost its rings?"
                rows={3}
              />

              <label htmlFor="duration">
                Video duration
              </label>

              <select
                id="duration"
                value={duration}
                onChange={(e) =>
                  setDuration(Number(e.target.value))
                }
              >
                <option value={45}>45 seconds</option>
                <option value={60}>60 seconds</option>
                <option value={90}>90 seconds</option>
                <option value={120}>2 minutes</option>
              </select>

              <button
                className="primary-btn generate-btn"
                onClick={generateScript}
                disabled={loading}
              >
                {loading ? (
                  <>
                    <LoaderCircle
                      className="spin"
                      size={17}
                    />
                    Generating...
                  </>
                ) : (
                  <>
                    <Sparkles size={17} />
                    Generate Script
                  </>
                )}
              </button>

              {error && (
                <p className="error-message">
                  {error}
                </p>
              )}

            </div>

            {script && (

              <div className="script-result">

                <div className="result-header">

                  <div>
                    <h2>Generated script</h2>
                    <p>
                      Review and edit your narration below.
                    </p>
                  </div>

                  <div className="result-actions">

                    <button
                      className="secondary-btn"
                      onClick={copyScript}
                    >
                      {copied ? (
                        <Check size={15} />
                      ) : (
                        <Copy size={15} />
                      )}

                      {copied ? "Copied" : "Copy"}
                    </button>

                    <button
                      className="secondary-btn"
                      onClick={downloadScript}
                    >
                      <Download size={15} />
                      Download
                    </button>

                    <button
                      className="secondary-btn"
                      onClick={() => {
                        setVoiceText(script);
                        setActive("Voice Studio");
                      }}
                    >
                      <AudioWaveform size={15} />
                      Create voice
                    </button>

                  </div>
                </div>

                <textarea
                  className="script-editor"
                  value={script}
                  onChange={(e) => {
                    setScript(e.target.value);
                    setVoiceText(e.target.value);
                  }}
                  rows={12}
                />

              </div>
            )}

          </section>

        ) : active === "Voice Studio" ? (

          /* VOICE STUDIO */

          <section className="script-page voice-page">

            <div className="page-heading">

              <span className="eyebrow">
                <AudioWaveform size={14} />
                POWERED BY QWEN3-TTS
              </span>

              <h1>Voice Studio</h1>

              <p>
                Turn your script into narration using your local AI voice model.
              </p>

            </div>

            <div className="script-panel voice-panel">

              <div className="voice-label-row">

                <label htmlFor="voice-text">
                  Narration text
                </label>

                <button
                  type="button"
                  className="text-btn"
                  onClick={() => setVoiceText(script)}
                  disabled={!script.trim()}
                >
                  <FileText size={14} />
                  Use latest script
                </button>

              </div>

              <textarea
                id="voice-text"
                value={voiceText}
                onChange={(e) =>
                  setVoiceText(e.target.value)
                }
                placeholder="Paste your narration here, or generate a script in Script Studio..."
                rows={10}
              />

              <label htmlFor="speaker">
                AI voice
              </label>

              <select
                id="speaker"
                value={speaker}
                onChange={(e) =>
                  setSpeaker(e.target.value)
                }
              >
                <option value="Ryan">
                  Ryan — energetic male voice
                </option>

                <option value="Aiden">
                  Aiden — clear male voice
                </option>
              </select>

              <div className="voice-meta">

                <span>
                  {voiceText.trim().length.toLocaleString()} characters
                </span>

                <span>
                  Local GPU generation
                </span>

              </div>

              <button
                className="primary-btn generate-btn"
                onClick={generateVoice}
                disabled={
                  voiceLoading || !voiceText.trim()
                }
              >
                {voiceLoading ? (
                  <>
                    <LoaderCircle
                      className="spin"
                      size={17}
                    />
                    Generating voice...
                  </>
                ) : (
                  <>
                    <Sparkles size={17} />
                    Generate Voice
                  </>
                )}
              </button>

              {/* MEASURED CHUNK PROGRESS */}
              {(voiceLoading || voiceProgress === 100) && (
                <div
                  className="voice-progress-panel"
                  role="status"
                  aria-live="polite"
                >
                  <div className="voice-progress-heading">
                    <span>
                      {voiceLoading && (
                        <LoaderCircle className="spin" size={15} />
                      )}
                      {voiceStage}
                    </span>
                    <strong>{voiceProgress}%</strong>
                  </div>

                  <div
                    className="voice-progress-track"
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={voiceProgress}
                  >
                    <div
                      className="voice-progress-fill"
                      style={{ width: `${voiceProgress}%` }}
                    />
                  </div>

                  <p>
                    Progress is based on completed narration chunks. The final
                    audio is combined and saved after all chunks are generated.
                  </p>
                </div>
              )}

              {voiceError && (
                <p className="error-message">
                  {voiceError}
                </p>
              )}

            </div>

            {/* GENERATED AUDIO */}

            {audioUrl && (

              <div className="script-result voice-result">

                <div className="result-header">

                  <div>

                    <h2>
                      <Volume2 size={19} />
                      Generated narration
                    </h2>

                    <p>
                      {audioFilename} · Voice: {speaker}
                    </p>

                  </div>

                  <button
                    className="secondary-btn"
                    onClick={downloadVoice}
                  >
                    <Download size={15} />
                    Download WAV
                  </button>

                </div>

                <audio
                  className="voice-audio"
                  controls
                  src={audioUrl}
                >
                  Your browser does not support audio playback.
                </audio>

                <p className="voice-success">
                  <Check size={14} />
                  Narration generated successfully.
                </p>

              </div>
            )}

          </section>

        ) : active === "Video Studio" ? (

          /* CINEMATIC VIDEO STUDIO */
          <section className="script-page video-page">
            <div className="page-heading">
              <span className="eyebrow"><Video size={14} /> CINEMATIC CREATOR WORKFLOW</span>
              <h1>Video Studio</h1>
              <p>Build a fast-paced YouTube video from images, B-roll footage, narration, music and cinematic transitions.</p>
            </div>

            <div className="video-workflow-note">
              <strong>Creator tip</strong>
              <span>For a 60-second Short, aim for 12–20 visual beats. Mix generated artwork with real footage, and change the shot every 2–5 seconds to keep the visual story moving.</span>
            </div>

            <div className="script-panel video-panel">
              <div className="video-section-heading">
                <div><h2>1. Build your visual timeline</h2><p>Choose images and video clips. Selected assets are added in the order you click them.</p></div>
                <button type="button" className="text-btn" onClick={loadVideoAssets} disabled={videoAssetsLoading}>
                  {videoAssetsLoading ? <LoaderCircle className="spin" size={14} /> : <FolderOpen size={14} />} Refresh library
                </button>
              </div>

              {videoAssetsLoading && <p className="video-muted">Loading your media library…</p>}
              {videoAssetsError && <p className="error-message">{videoAssetsError}</p>}

              <div className="video-auto-storyboard">
                <div className="video-section-heading">
                  <div><h2>Automatic scene images</h2><p>Turn your script into a sequence of fresh AI images, one every few seconds.</p></div>
                  <span className="video-storyboard-count">{Math.ceil(Number(duration) / Number(storyboardInterval))} planned images*</span>
                </div>
                <div className="video-storyboard-controls">
                  <label htmlFor="storyboard-interval">Generate a new image every</label>
                  <select id="storyboard-interval" value={storyboardInterval} onChange={(e) => setStoryboardInterval(Number(e.target.value))}>
                    <option value={3}>3 seconds (more visual changes)</option>
                    <option value={4}>4 seconds (recommended)</option>
                    <option value={5}>5 seconds (fewer images)</option>
                  </select>
                  <button type="button" className="primary-btn" onClick={generateStoryboardImages} disabled={storyboardLoading}>
                    {storyboardLoading ? <><LoaderCircle className="spin" size={16} /> Generating scene images…</> : <><Sparkles size={16} /> Generate images for this video</>}
                  </button>
                </div>
                <small>*Uses the selected narration WAV duration when available; otherwise uses Script Studio duration.</small>
                {(storyboardLoading || storyboardProgress === 100) && <div className="voice-progress-panel" role="status" aria-live="polite">
                  <div className="voice-progress-heading"><span>{storyboardStage}</span><strong>{storyboardProgress}%</strong></div>
                  <div className="voice-progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={storyboardProgress}><div className="voice-progress-fill" style={{ width: `${storyboardProgress}%` }} /></div>
                </div>}
                {storyboardError && <p className="error-message">{storyboardError}</p>}
              </div>

              <div className="video-library-block">
                <h3><Image size={15} /> Generated images <span>{videoAssets.images.length}</span></h3>
                {videoAssets.images.length ? (
                  <div className="video-image-grid">
                    {videoAssets.images.map((item) => {
                      const selected = selectedVideoScenes.some((scene) => scene.kind === "image" && scene.filename === item.filename);
                      return <button type="button" key={item.filename} className={`video-image-card ${selected ? "selected" : ""}`} onClick={() => toggleVideoScene("image", item.filename)} aria-pressed={selected}>
                        <img src={`${API_BASE}${item.url}`} alt={item.filename} />
                        <span className="video-image-check">{selected ? <Check size={14} /> : <Plus size={14} />}</span>
                        <span className="video-image-name">{item.filename}</span>
                      </button>;
                    })}
                  </div>
                ) : <p className="video-muted">No generated images yet. Create several in Image Studio.</p>}
              </div>

              <div className="video-library-block">
                <h3><Video size={15} /> B-roll video clips <span>{videoAssets.clips.length}</span></h3>
                {videoAssets.clips.length ? (
                  <div className="video-image-grid">
                    {videoAssets.clips.map((item) => {
                      const selected = selectedVideoScenes.some((scene) => scene.kind === "video" && scene.filename === item.filename);
                      return <button type="button" key={item.filename} className={`video-image-card video-clip-card ${selected ? "selected" : ""}`} onClick={() => toggleVideoScene("video", item.filename)} aria-pressed={selected}>
                        <video src={`${API_BASE}${item.url}`} muted playsInline preload="metadata" />
                        <span className="video-image-check">{selected ? <Check size={14} /> : <Plus size={14} />}</span>
                        <span className="video-image-name">{item.filename}</span>
                      </button>;
                    })}
                  </div>
                ) : <div className="video-empty-inline"><span>No B-roll clips found.</span><small>Add licensed MP4, MOV, MKV or WebM footage to <code>X:\ShanSpace\assets\footage</code>.</small></div>}
              </div>

              <div className="video-timeline-selected">
                <div className="video-section-heading"><div><h3>Selected timeline <span>{selectedVideoScenes.length} shots</span></h3><p>Use the arrows to adjust the sequence.</p></div></div>
                {selectedVideoScenes.length ? selectedVideoScenes.map((scene, index) => {
                  const asset = (scene.kind === "image" ? videoAssets.images : videoAssets.clips).find((item) => item.filename === scene.filename);
                  return <div className="video-timeline-row" key={`${scene.kind}-${scene.filename}`}>
                    <b>{String(index + 1).padStart(2, "0")}</b>
                    <span className="video-timeline-kind">{scene.kind === "image" ? "IMAGE" : "VIDEO"}</span>
                    <span className="video-timeline-filename">{scene.filename}</span>
                    <button type="button" title="Move earlier" disabled={index === 0} onClick={() => moveVideoScene(index, -1)}>↑</button>
                    <button type="button" title="Move later" disabled={index === selectedVideoScenes.length - 1} onClick={() => moveVideoScene(index, 1)}>↓</button>
                    <button type="button" title="Remove scene" onClick={() => toggleVideoScene(scene.kind, scene.filename)}>×</button>
                  </div>;
                }) : <p className="video-muted">Your selected shots will appear here.</p>}
              </div>

              <label htmlFor="video-voice">2. Narration track</label>
              <select id="video-voice" value={selectedVideoVoice} onChange={(e) => setSelectedVideoVoice(e.target.value)}>
                <option value="">Choose a WAV narration…</option>
                {videoAssets.voices.map((voice) => <option key={voice.filename} value={voice.filename}>{voice.filename}</option>)}
              </select>
              {videoAssets.voices.length === 0 && <p className="video-muted">Generate narration in Voice Studio first.</p>}
              {selectedVideoVoice && <audio className="voice-audio" controls src={`${API_BASE}/api/voice/${encodeURIComponent(selectedVideoVoice)}`} />}

              <div className="video-options-grid">
                <div>
                  <label htmlFor="video-music">3. Background music</label>
                  <select id="video-music" value={selectedVideoMusic} onChange={(e) => setSelectedVideoMusic(e.target.value)}>
                    <option value="">No background music</option>
                    {videoAssets.music.map((item) => <option key={item.filename} value={item.filename}>{item.filename}</option>)}
                  </select>
                  <small>Add royalty-free music to <code>X:\ShanSpace\assets\music</code>.</small>
                </div>
                <div>
                  <label htmlFor="video-sfx">4. Transition sound effect</label>
                  <select id="video-sfx" value={selectedVideoSfx} onChange={(e) => setSelectedVideoSfx(e.target.value)}>
                    <option value="">No sound effect</option>
                    {videoAssets.sfx.map((item) => <option key={item.filename} value={item.filename}>{item.filename}</option>)}
                  </select>
                  <small>Add whooshes or impacts to <code>X:\ShanSpace\assets\sound_effects</code>.</small>
                </div>
                <div>
                  <label htmlFor="video-transition">5. Visual transition</label>
                  <select id="video-transition" value={videoTransition} onChange={(e) => setVideoTransition(e.target.value)}>
                    <option value="dissolve">Cinematic dissolve</option>
                    <option value="fade">Fade</option>
                    <option value="smoothleft">Smooth slide</option>
                    <option value="wipeleft">Wipe</option>
                    <option value="circleopen">Circle reveal</option>
                    <option value="pixelize">Pixelize</option>
                    <option value="radial">Radial reveal</option>
                  </select>
                </div>
              </div>

              <div className="video-toggle-row">
  <label>
    <input
      type="checkbox"
      checked={videoDirectorMode === "auto"}
      onChange={(e) =>
        setVideoDirectorMode(e.target.checked ? "auto" : "off")
      }
    />
    Enable AI Cinematic Director (automatic scene movement)
  </label>
              </div>


<div className="caption-settings">
  <div className="video-section-heading">
    <div>
      <h2>6. Subtitle customization</h2>
      <p>Customize how subtitles appear in your final video.</p>
    </div>
  </div>

  <label className="caption-enable">
    <input
      type="checkbox"
      checked={videoCaptions}
      onChange={(e) => setVideoCaptions(e.target.checked)}
    />
    Enable subtitles
  </label>

  {videoCaptions && (
    <>
      <div className="caption-controls-grid">
        <div>
          <label htmlFor="caption-size">
            Font size: {captionStyle.fontSize}px
          </label>
          <input
            id="caption-size"
            type="range"
            min="12"
            max="64"
            value={captionStyle.fontSize}
            onChange={(e) =>
              updateCaptionStyle("fontSize", Number(e.target.value))
            }
          />
        </div>

        <div>
          <label htmlFor="caption-font">Font family</label>
          <select
            id="caption-font"
            value={captionStyle.fontFamily}
            onChange={(e) =>
              updateCaptionStyle("fontFamily", e.target.value)
            }
          >
            <option value="Arial">Arial</option>
            <option value="Roboto">Roboto</option>
            <option value="Montserrat">Montserrat</option>
            <option value="Poppins">Poppins</option>
          </select>
        </div>

        <div>
          <label htmlFor="caption-weight">Font weight</label>
          <select
            id="caption-weight"
            value={captionStyle.fontWeight}
            onChange={(e) =>
              updateCaptionStyle("fontWeight", e.target.value)
            }
          >
            <option value="normal">Normal</option>
            <option value="bold">Bold</option>
            <option value="900">Extra Bold</option>
          </select>
        </div>

        <div>
          <label htmlFor="caption-position">Subtitle position</label>
          <select
            id="caption-position"
            value={captionStyle.position}
            onChange={(e) =>
              updateCaptionStyle("position", e.target.value)
            }
          >
            <option value="top">Top</option>
            <option value="center">Center</option>
            <option value="bottom">Bottom</option>
          </select>
        </div>

        <div>
          <label htmlFor="caption-alignment">Text alignment</label>
          <select
            id="caption-alignment"
            value={captionStyle.alignment}
            onChange={(e) =>
              updateCaptionStyle("alignment", e.target.value)
            }
          >
            <option value="left">Left</option>
            <option value="center">Center</option>
            <option value="right">Right</option>
          </select>
        </div>

        <div>
          <label htmlFor="caption-color">Font color</label>
          <input
            id="caption-color"
            type="color"
            value={captionStyle.color}
            onChange={(e) =>
              updateCaptionStyle("color", e.target.value)
            }
          />
        </div>

        <div>
          <label htmlFor="caption-background">Text background</label>
          <select
            id="caption-background"
            value={captionStyle.background}
            onChange={(e) =>
              updateCaptionStyle("background", e.target.value)
            }
          >
            <option value="transparent">Transparent</option>
            <option value="black">Black</option>
            <option value="semi-transparent">Semi-transparent</option>
          </select>
        </div>
      </div>

      <div className="caption-effects">
        <label>
          <input
            type="checkbox"
            checked={captionStyle.outline}
            onChange={(e) =>
              updateCaptionStyle("outline", e.target.checked)
            }
          />
          Text outline
        </label>

        <label>
          <input
            type="checkbox"
            checked={captionStyle.shadow}
            onChange={(e) =>
              updateCaptionStyle("shadow", e.target.checked)
            }
          />
          Text shadow
        </label>
      </div>

      <div className="caption-preview-section">
        <strong>Live subtitle preview</strong>

        <div
          className={`caption-preview-frame caption-${captionStyle.position}`}
          style={{
            justifyContent:
              captionStyle.position === "top"
                ? "flex-start"
                : captionStyle.position === "center"
                ? "center"
                : "flex-end",
          }}
        >
          <span
            className="caption-preview-text"
            style={{
              fontSize: `${captionStyle.fontSize}px`,
              fontFamily: captionStyle.fontFamily,
              fontWeight: captionStyle.fontWeight,
              color: captionStyle.color,
              textAlign: captionStyle.alignment,
              background:
                captionStyle.background === "black"
                  ? "#000000"
                  : captionStyle.background === "semi-transparent"
                  ? "rgba(0,0,0,0.65)"
                  : "transparent",
              WebkitTextStroke: captionStyle.outline
                ? "1px black"
                : "0px transparent",
              textShadow: captionStyle.shadow
                ? "2px 2px 5px rgba(0,0,0,0.9)"
                : "none",
            }}
          >
            Your subtitles will look like this.
          </span>
        </div>
      </div>
    </>
  )}
</div>




              {videoCaptions && !voiceText.trim() && !script.trim() && <p className="video-muted">No script text is available for captions. Add narration text in Voice Studio or disable captions.</p>}

              <div className="video-output-info">
                <div><span>Format</span><strong>MP4 · H.264 + AAC</strong></div>
                <div><span>Resolution</span><strong>1080 × 1920 · 9:16</strong></div>
                <div><span>Frame rate</span><strong>30 FPS</strong></div>
                <div><span>Editing style</span><strong>Motion + transitions + mix</strong></div>
              </div>

              <button className="primary-btn generate-btn" onClick={generateVideo} disabled={videoLoading || !selectedVideoScenes.length || !selectedVideoVoice}>
                {videoLoading ? <><LoaderCircle className="spin" size={17} /> Creating cinematic video…</> : <><Sparkles size={17} /> Render YouTube Video</>}
              </button>

              {(videoLoading || videoProgress === 100) && <div className="voice-progress-panel" role="status" aria-live="polite">
                <div className="voice-progress-heading"><span>{videoLoading && <LoaderCircle className="spin" size={15} />}{videoStage}</span><strong>{videoProgress}%</strong></div>
                <div className="voice-progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={videoProgress}><div className="voice-progress-fill" style={{ width: `${videoProgress}%` }} /></div>
                <p>FFmpeg is assembling your scenes, transitions, captions and audio mix. Keep the backend running until rendering completes.</p>
              </div>}
              {videoError && <p className="error-message">{videoError}</p>}
            </div>

            {videoUrl && <div className="script-result video-result">
              <div className="result-header"><div><h2>Your cinematic video is ready</h2><p>{videoFilename} · Saved in X:/ShanSpace/assets/videos</p></div><button className="secondary-btn" onClick={downloadVideo}><Download size={15} /> Download MP4</button></div>
              <video className="generated-video" controls playsInline src={videoUrl}>Your browser does not support video playback.</video>
              <p className="voice-success"><Check size={14} /> Video rendered successfully.</p>
            </div>}
          </section>

        ) : active === "Image Studio" ? (

          /* IMAGE STUDIO */

          <section className="script-page image-page">
            <div className="page-heading">
              <span className="eyebrow">
                <Image size={14} />
                POWERED BY SDXL + COMFYUI
              </span>
              <h1>Image Studio</h1>
              <p>Generate cinematic visuals locally with your RTX 4060.</p>
            </div>

            <div className="script-panel image-panel">
              <label htmlFor="image-prompt">Describe the image you want</label>
              <textarea
                id="image-prompt"
                value={imagePrompt}
                onChange={(e) => setImagePrompt(e.target.value)}
                placeholder="Example: A scientifically realistic view of Saturn and its rings, seen from space, dramatic sunlight, cinematic documentary photography..."
                rows={6}
              />

              <label htmlFor="image-orientation">Image orientation</label>
              <select
                id="image-orientation"
                value={imageOrientation}
                onChange={(e) => setImageOrientation(e.target.value)}
              >
                <option value="portrait">Portrait — 832 × 1216 (Shorts)</option>
                <option value="landscape">Landscape — 1216 × 832</option>
                <option value="square">Square — 1024 × 1024</option>
              </select>

              <div className="image-meta">
                <span>{imagePrompt.trim().length.toLocaleString()} characters</span>
                <span>Local SDXL generation · RTX 4060</span>
              </div>

              <button
                className="primary-btn generate-btn"
                onClick={generateImage}
                disabled={imageLoading || !imagePrompt.trim()}
              >
                {imageLoading ? (
                  <>
                    <LoaderCircle className="spin" size={17} />
                    Generating image...
                  </>
                ) : (
                  <>
                    <Sparkles size={17} />
                    Generate Image
                  </>
                )}
              </button>

              {(imageLoading || imageProgress === 100) && (
                <div className="voice-progress-panel image-progress-panel" role="status" aria-live="polite">
                  <div className="voice-progress-heading">
                    <span>
                      {imageLoading && <LoaderCircle className="spin" size={15} />}
                      {imageStage}
                    </span>
                    <strong>{imageProgress}%</strong>
                  </div>
                  <div
                    className="voice-progress-track"
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={imageProgress}
                  >
                    <div
                      className="voice-progress-fill"
                      style={{ width: `${imageProgress}%` }}
                    />
                  </div>
                  <p>
                    Progress reflects generation stages; ComfyUI history polling
                    does not expose an exact per-step percentage. The image is
                    copied into your ShanSpace images folder when complete.
                  </p>
                </div>
              )}

              {imageError && <p className="error-message">{imageError}</p>}
            </div>

            {imageUrl && (
              <div className="script-result image-result">
                <div className="result-header">
                  <div>
                    <h2>Generated image</h2>
                    <p>{imageFilename} · Saved in X:/ShanSpace/assets/images</p>
                  </div>
                  <button className="secondary-btn" onClick={downloadImage}>
                    <Download size={15} />
                    Download PNG
                  </button>
                </div>
                <img className="generated-image" src={imageUrl} alt="Generated ShanSpace artwork" />
                <p className="voice-success">
                  <Check size={14} />
                  Image generated successfully and saved locally.
                </p>
              </div>
            )}
          </section>

        ) : (

          /* DASHBOARD */

          <>

            <section className="welcome">

              <div>

                <span className="eyebrow">
                  <Sparkles size={14} />
                  YOUR CREATIVE UNIVERSE
                </span>

                <h1>
                  Turn your ideas into
                  <span> reality.</span>
                </h1>

                <p>
                  Create cinematic space documentaries with your own local AI studio.
                </p>

              </div>

              <div className="planet-art">
                <div className="planet" />
              </div>

            </section>

            <div className="section-heading">

              <div>
                <h2>Creator workspace</h2>
                <p>
                  Everything you need to create your next Short.
                </p>
              </div>

              <button
                className="primary-btn"
                onClick={() => setActive("Auto Studio")}
              >
                <Plus size={17} />
                New project
              </button>

            </div>

            <div className="studio-grid">

              {[
                {
                  name: "Script Studio",
                  desc: "Generate scripts with Qwen3.",
                  icon: FileText,
                  color: "violet"
                },
                {
                  name: "Voice Studio",
                  desc: "Create narration with Qwen3-TTS.",
                  icon: AudioWaveform,
                  color: "blue"
                },
                {
                  name: "Image Studio",
                  desc: "Generate realistic space imagery.",
                  icon: Image,
                  color: "pink"
                },
                {
                  name: "Video Studio",
                  desc: "Bring your scenes to life with AI video.",
                  icon: Video,
                  color: "orange"
                }
              ].map(({ name, desc, icon: Icon, color }) => (

                <button
                  className="studio-card"
                  key={name}
                  onClick={() => setActive(name)}
                >

                  <div className={`studio-icon ${color}`}>
                    <Icon size={21} />
                  </div>

                  <h3>{name}</h3>

                  <p>{desc}</p>

                  <span className="card-arrow">
                    <ArrowUpRight size={17} />
                  </span>

                </button>

              ))}

            </div>

            <div className="empty-projects">

              <Rocket size={26} />

              <h3>Your universe is waiting.</h3>

              <p>
                Create your first project and bring an idea to life.
              </p>

              <button
                className="secondary-btn"
                onClick={() => setActive("Auto Studio")}
              >
                <Plus size={16} />
                Create first project
              </button>

            </div>

          </>

        )}

        <footer>

          <span>SHANSPACE © 2026</span>

          <span>
            <Clock3 size={13} />
            RUNNING LOCALLY
          </span>

        </footer>

      </main>

    </div>
  );
}
