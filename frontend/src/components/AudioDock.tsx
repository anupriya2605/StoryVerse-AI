import { Link } from "react-router-dom";
import { Pause, Play, SkipBack, SkipForward, Volume2, X } from "lucide-react";
import { useAudio } from "../context/AudioContext";
import { useLanguage } from "../context/LanguageContext";

function fmtTime(sec: number) {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s < 10 ? "0" : ""}${s}`;
}

export function AudioDock() {
  const { t } = useLanguage();
  const {
    track,
    isPlaying,
    isSynthesizing,
    currentTime,
    duration,
    playbackRate,
    togglePlay,
    seekTo,
    setPlaybackRate,
    changeVoice,
    nextChapter,
    prevChapter,
    stopAndClose,
  } = useAudio();

  if (!track && !isSynthesizing) return null;

  const ch = track?.chapters[track.currentChapterIndex];

  return (
    <aside className="audio-dock" aria-label="Audio Story Player">
      <div
        className="container"
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.85rem",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", minInlineSize: "200px", flex: "1 1 220px" }}>
          <Volume2 size={20} color="#f59e0b" aria-hidden="true" />
          <div style={{ minInlineSize: 0 }}>
            <div style={{ fontWeight: 700, fontSize: "0.9rem", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              {isSynthesizing
                ? t("audio_starting_dock")
                : track
                ? <Link to={`/stories/${track.story.id}`}>{track.story.title}</Link>
                : ""}
            </div>
            <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
              {track?.mode === "story"
                ? `${t("audio_complete_story")} (${track.chapters.length} ${t("audio_chapters_word")})${
                    track.completedChunks < track.totalChunks ? ` · ${t("audio_streaming")} ${track.completedChunks}/${track.totalChunks}` : ""
                  }`
                : ch
                ? `${t("lbl_chapter_short")} ${ch.chapter_number}: ${ch.title}`
                : t("audio_preparing_voice")}
            </div>
          </div>
        </div>

        {track && track.audioUrl && (
          <>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("audio_prev_chapter")}
                disabled={track.mode === "story" || track.currentChapterIndex === 0}
                onClick={prevChapter}
              >
                <SkipBack size={16} />
              </button>
              <button
                type="button"
                className="btn btn-amber btn-sm"
                style={{ borderRadius: "999px", minInlineSize: "44px" }}
                aria-label={isPlaying ? t("audio_pause") : t("audio_play")}
                onClick={togglePlay}
              >
                {isPlaying ? <Pause size={17} /> : <Play size={17} />}
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("audio_next_chapter")}
                disabled={track.mode === "story" || track.currentChapterIndex + 1 >= track.chapters.length}
                onClick={nextChapter}
              >
                <SkipForward size={16} />
              </button>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flex: "2 1 260px", minInlineSize: "200px" }}>
              <span style={{ fontSize: "0.76rem", color: "var(--text-muted)", fontVariantNumeric: "tabular-nums" }}>
                {fmtTime(currentTime)}
              </span>
              <input
                type="range"
                aria-label="Audio progress"
                min={0}
                max={Math.max(duration, 1)}
                step={0.5}
                value={Math.min(currentTime, Math.max(duration, 1))}
                onChange={(e) => seekTo(Number(e.target.value))}
                style={{ flex: 1, accentColor: "#f59e0b", cursor: "pointer" }}
              />
              <span style={{ fontSize: "0.76rem", color: "var(--text-muted)", fontVariantNumeric: "tabular-nums" }}>
                {fmtTime(duration)}
              </span>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
              <select
                aria-label="Playback speed"
                className="lang-select"
                value={playbackRate}
                onChange={(e) => setPlaybackRate(Number(e.target.value))}
              >
                {[0.75, 1, 1.25, 1.5, 1.75, 2].map((r) => (
                  <option key={r} value={r}>
                    {r}x
                  </option>
                ))}
              </select>

              {track.availableVoices.length > 0 && (
                <select
                  aria-label="Narrator voice"
                  className="lang-select"
                  value={track.voice}
                  onChange={(e) => changeVoice(e.target.value)}
                  style={{ maxInlineSize: "170px" }}
                >
                  {track.availableVoices.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label}
                    </option>
                  ))}
                </select>
              )}

              <button type="button" className="icon-btn" aria-label={t("audio_close")} onClick={stopAndClose}>
                <X size={16} />
              </button>
            </div>
          </>
        )}
      </div>
    </aside>
  );
}
