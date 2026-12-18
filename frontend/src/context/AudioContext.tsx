import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, buildApiUrl } from "../api/client";
import { Chapter, Story, VoiceOption, WordTiming } from "../types";
import { useAuth } from "./AuthContext";
import { useToast } from "./ToastContext";

function findActiveWord(words: WordTiming[] | undefined, tSec: number): WordTiming | null {
  if (!words || !words.length) return null;
  if (tSec < words[0].s - 0.04) return null;

  let lo = 0;
  let hi = words.length - 1;
  let best = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (words[mid].s <= tSec + 0.025) {
      best = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  if (best < 0) return null;
  const cand = words[best];
  // Clear highlight cleanly after a noticeable pause (>0.22s past word end) until next word starts
  if (tSec > cand.e + 0.22) {
    return null;
  }
  return cand;
}

function getTimingsForActiveChunk(t: AudioTrackState | null): WordTiming[] {
  if (!t) return [];
  if (t.chunkUrls.length > 1) {
    return t.chunkTimings?.[t.activeChunkIdx] || [];
  }
  return (t.fullTimings?.length ? t.fullTimings : t.chunkTimings?.[0]) || [];
}

export const LANGUAGE_VOICES_MAP: Record<string, VoiceOption[]> = {
  en: [
    { id: "en-IN-NeerjaNeural", label: "Neerja (Indian English · Female)", gender: "Female", locale: "en-IN" },
    { id: "en-IN-PrabhatNeural", label: "Prabhat (Indian English · Male)", gender: "Male", locale: "en-IN" },
    { id: "en-US-AriaNeural", label: "Aria (US English · Female)", gender: "Female", locale: "en-US" },
    { id: "en-GB-SoniaNeural", label: "Sonia (British English · Female)", gender: "Female", locale: "en-GB" },
  ],
  ta: [
    { id: "ta-IN-PallaviNeural", label: "Pallavi (தமிழ் · Female)", gender: "Female", locale: "ta-IN" },
    { id: "ta-IN-ValluvarNeural", label: "Valluvar (தமிழ் · Male)", gender: "Male", locale: "ta-IN" },
  ],
  hi: [
    { id: "hi-IN-SwaraNeural", label: "Swara (हिन्दी · Female)", gender: "Female", locale: "hi-IN" },
    { id: "hi-IN-MadhurNeural", label: "Madhur (हिन्दी · Male)", gender: "Male", locale: "hi-IN" },
  ],
  te: [
    { id: "te-IN-ShrutiNeural", label: "Shruti (తెలుగు · Female)", gender: "Female", locale: "te-IN" },
    { id: "te-IN-MohanNeural", label: "Mohan (తెలుగు · Male)", gender: "Male", locale: "te-IN" },
  ],
  ml: [
    { id: "ml-IN-SobhanaNeural", label: "Sobhana (മലയാളം · Female)", gender: "Female", locale: "ml-IN" },
    { id: "ml-IN-MidhunNeural", label: "Midhun (മലയാളം · Male)", gender: "Male", locale: "ml-IN" },
  ],
};

interface AudioTrackState {
  story: Story;
  chapters: Chapter[];
  currentChapterIndex: number;
  mode: "chapter" | "story";
  audioUrl: string;
  chunkUrls: string[];
  chunkDurations: number[];
  chunkTimings: WordTiming[][];
  fullTimings: WordTiming[];
  activeChunkIdx: number;
  totalChunks: number;
  completedChunks: number;
  jobId?: string | null;
  fullAudioUrl?: string | null;
  voice: string;
  availableVoices: VoiceOption[];
  engine: string;
}

interface AudioContextValue {
  track: AudioTrackState | null;
  isPlaying: boolean;
  isSynthesizing: boolean;
  startupMs: number | null;
  currentTime: number;
  duration: number;
  playbackRate: number;
  activeWord: WordTiming | null;
  playStoryChapter: (
    story: Story,
    chapters: Chapter[],
    chapterIndex?: number,
    voice?: string,
    resumeSeconds?: number
  ) => Promise<void>;
  playFullStory: (
    story: Story,
    chapters: Chapter[],
    voice?: string,
    resumeSeconds?: number
  ) => Promise<void>;
  togglePlay: () => void;
  seekTo: (seconds: number) => void;
  setPlaybackRate: (rate: number) => void;
  changeVoice: (voiceId: string) => Promise<void>;
  nextChapter: () => Promise<void>;
  prevChapter: () => Promise<void>;
  stopAndClose: () => void;
}

const AudioContext = createContext<AudioContextValue | null>(null);

export function AudioProvider({ children }: { children: React.ReactNode }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const { user } = useAuth();
  const { notify } = useToast();

  const [track, setTrack] = useState<AudioTrackState | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isSynthesizing, setIsSynthesizing] = useState(false);
  const [startupMs, setStartupMs] = useState<number | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playbackRate, setPlaybackRateState] = useState(1.0);
  const [activeWord, setActiveWord] = useState<WordTiming | null>(null);

  const trackRef = useRef<AudioTrackState | null>(null);
  const durationRef = useRef<number>(0);
  const playbackRateRef = useRef<number>(1.0);
  const activeWordKeyRef = useRef<string>("");
  const rafRef = useRef<number | null>(null);
  const lastSavedRef = useRef<number>(0);
  const pollTimerRef = useRef<number | null>(null);
  const pendingChunkWaitRef = useRef<boolean>(false);

  const syncWordAtLocalTime = useCallback((t: AudioTrackState | null, localTime: number) => {
    const next = findActiveWord(getTimingsForActiveChunk(t), localTime);
    const key = next ? `${next.sec}:${next.ch}:${next.p}:${next.w}` : "";
    if (key !== activeWordKeyRef.current) {
      activeWordKeyRef.current = key;
      setActiveWord(next);
    }
  }, []);

  useEffect(() => {
    trackRef.current = track;
  }, [track]);

  useEffect(() => {
    durationRef.current = duration;
  }, [duration]);

  useEffect(() => {
    playbackRateRef.current = playbackRate;
  }, [playbackRate]);

  const clearPoller = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => clearPoller, [clearPoller]);

  const persistProgress = useCallback(
    async (t: AudioTrackState | null, pos: number, dur: number, rate: number) => {
      if (!user || !t) return;
      const ch = t.chapters[t.currentChapterIndex];
      try {
        await api.post("/api/audio/progress", {
          story_id: t.story.id,
          chapter_id: t.mode === "chapter" ? ch?.id || null : null,
          position_seconds: pos,
          duration_seconds: dur,
          playback_rate: rate,
          voice: t.voice,
        });
      } catch {
        // non-blocking progress sync
      }
    },
    [user]
  );

  const playChunkAt = useCallback(
    async (urls: string[], idx: number, offsetSeconds = 0) => {
      const el = audioRef.current;
      const url = buildApiUrl(urls[idx]);
      if (!el || !url) return;
      pendingChunkWaitRef.current = false;
      el.src = url;
      el.playbackRate = playbackRateRef.current;
      if (offsetSeconds > 0.2) {
        const onReady = () => {
          el.currentTime = Math.min(offsetSeconds, el.duration || offsetSeconds);
          el.removeEventListener("loadedmetadata", onReady);
        };
        el.addEventListener("loadedmetadata", onReady);
      }
      try {
        await el.play();
        setIsPlaying(true);
      } catch {
        // Browsers without prior user gesture may delay autoplay; keep controls ready
        setIsPlaying(false);
      }
    },
    []
  );

  const _startAudioPlayback = useCallback(
    async (
      story: Story,
      chapters: Chapter[],
      mode: "chapter" | "story",
      chapterIndex: number,
      voice?: string,
      resumeSeconds = 0
    ) => {
      if (!chapters.length) {
        notify("This story has no chapters ready for audio.", "error");
        return;
      }
      const safeIndex = Math.max(0, Math.min(chapterIndex, chapters.length - 1));
      const ch = chapters[safeIndex];
      if (mode === "chapter" && !ch?.id) {
        notify("Please save the story before synthesizing chapter audio.", "error");
        return;
      }

      clearPoller();
      pendingChunkWaitRef.current = false;
      if (audioRef.current && !audioRef.current.paused) {
        audioRef.current.pause();
      }
      setIsPlaying(false);
      activeWordKeyRef.current = "";
      setActiveWord(null);
      const tStart = performance.now();
      const staticVoices = LANGUAGE_VOICES_MAP[story.language] || LANGUAGE_VOICES_MAP.en;
      const initialVoice = voice || staticVoices[0]?.id || "";

      // Show dock non-blockingly right away so UI updates without stall
      setIsSynthesizing(true);
      setTrack({
        story,
        chapters,
        currentChapterIndex: safeIndex,
        mode,
        audioUrl: "",
        chunkUrls: [],
        chunkDurations: [],
        chunkTimings: [],
        fullTimings: [],
        activeChunkIdx: 0,
        totalChunks: 1,
        completedChunks: 0,
        jobId: null,
        fullAudioUrl: null,
        voice: initialVoice,
        availableVoices: staticVoices,
        engine: "edge-tts-progressive",
      });

      try {
        const synthRes = await api.post<{
          job_id: string | null;
          status: "ready" | "processing";
          audio_url: string;
          full_audio_url: string | null;
          chunk_urls: string[];
          durations: number[];
          chunk_timings?: WordTiming[][];
          full_timings?: WordTiming[];
          total_duration: number;
          total_chunks: number;
          completed_chunks: number;
          voice: string;
          available_voices?: VoiceOption[];
          engine: string;
          cached: boolean;
        }>(
          "/api/audio/synthesize-start",
          {
            story_id: story.id,
            chapter_id: mode === "chapter" ? ch.id : null,
            mode,
            voice: voice || undefined,
          },
          { timeoutMs: 120000 }
        );

        const elapsed = Math.round(performance.now() - tStart);
        setStartupMs(elapsed);

        const rawUrls = synthRes.chunk_urls?.length ? synthRes.chunk_urls : [synthRes.audio_url];
        const urls = rawUrls.map((u) => buildApiUrl(u)).filter(Boolean);
        const durs = synthRes.durations?.length ? synthRes.durations : [synthRes.total_duration || 0];

        const nextTrack: AudioTrackState = {
          story,
          chapters,
          currentChapterIndex: safeIndex,
          mode,
          audioUrl: buildApiUrl(synthRes.audio_url),
          chunkUrls: urls,
          chunkDurations: durs,
          chunkTimings: synthRes.chunk_timings || [],
          fullTimings: synthRes.full_timings || [],
          activeChunkIdx: 0,
          totalChunks: synthRes.total_chunks || urls.length,
          completedChunks: synthRes.completed_chunks || urls.length,
          jobId: synthRes.job_id,
          fullAudioUrl: synthRes.full_audio_url ? buildApiUrl(synthRes.full_audio_url) : synthRes.full_audio_url,
          voice: synthRes.voice,
          availableVoices: synthRes.available_voices || staticVoices,
          engine: synthRes.engine,
        };
        trackRef.current = nextTrack;
        setTrack(nextTrack);
        setDuration(synthRes.total_duration || durs[0] || 0);
        setCurrentTime(0);
        setIsSynthesizing(false);

        await playChunkAt(urls, 0, resumeSeconds);
        persistProgress(nextTrack, resumeSeconds, synthRes.total_duration || 0, playbackRateRef.current);

        // Background poll for remaining chunks while Chunk 0 is already playing aloud
        if (synthRes.job_id && synthRes.status === "processing") {
          const jobId = synthRes.job_id;
          pollTimerRef.current = window.setInterval(async () => {
            try {
              const job = await api.get<{
                status: "processing" | "ready" | "error";
                chunk_urls: string[];
                durations: number[];
                chunk_timings?: WordTiming[][];
                full_timings?: WordTiming[];
                completed_chunks: number;
                total_chunks: number;
                total_duration: number;
                full_audio_url: string | null;
                error?: string | null;
              }>(`/api/audio/job/${jobId}`);

              const cur = trackRef.current;
              if (!cur || cur.jobId !== jobId) {
                clearPoller();
                return;
              }

              const updated: AudioTrackState = {
                ...cur,
                chunkUrls: job.chunk_urls?.length ? job.chunk_urls.map((u) => buildApiUrl(u)).filter(Boolean) : cur.chunkUrls,
                chunkDurations: job.durations || cur.chunkDurations,
                chunkTimings: job.chunk_timings || cur.chunkTimings,
                fullTimings: job.full_timings || cur.fullTimings,
                completedChunks: job.completed_chunks ?? cur.completedChunks,
                totalChunks: job.total_chunks ?? cur.totalChunks,
                fullAudioUrl: job.full_audio_url ? buildApiUrl(job.full_audio_url) : cur.fullAudioUrl,
              };
              trackRef.current = updated;
              setTrack(updated);
              if (job.total_duration > 0) {
                setDuration(job.total_duration);
              }

              // If audio paused waiting on next chunk, resume immediately once it arrives
              if (pendingChunkWaitRef.current && updated.chunkUrls[updated.activeChunkIdx + 1]) {
                const nextIdx = updated.activeChunkIdx + 1;
                const moved = { ...updated, activeChunkIdx: nextIdx, audioUrl: updated.chunkUrls[nextIdx] };
                trackRef.current = moved;
                setTrack(moved);
                await playChunkAt(updated.chunkUrls, nextIdx, 0);
              }

              if (job.status === "ready" || job.status === "error") {
                clearPoller();
              }
            } catch {
              clearPoller();
            }
          }, 550);
        }
      } catch (err: any) {
        setIsSynthesizing(false);
        setTrack(null);
        notify(err?.message || "Failed to generate audio.", "error");
      }
    },
    [clearPoller, notify, persistProgress, playChunkAt]
  );

  const playStoryChapter = useCallback(
    async (story: Story, chapters: Chapter[], chapterIndex = 0, voice?: string, resumeSeconds = 0) => {
      await _startAudioPlayback(story, chapters, "chapter", chapterIndex, voice, resumeSeconds);
    },
    [_startAudioPlayback]
  );

  const playFullStory = useCallback(
    async (story: Story, chapters: Chapter[], voice?: string, resumeSeconds = 0) => {
      await _startAudioPlayback(story, chapters, "story", 0, voice, resumeSeconds);
    },
    [_startAudioPlayback]
  );

  const togglePlay = () => {
    const el = audioRef.current;
    const t = trackRef.current;
    if (!el || !t || !el.src) return;
    if (el.paused) {
      el.play().then(() => setIsPlaying(true)).catch(() => {});
    } else {
      el.pause();
      setIsPlaying(false);
      persistProgress(t, currentTime, durationRef.current, playbackRateRef.current);
    }
  };

  const seekTo = (targetSeconds: number) => {
    const el = audioRef.current;
    const t = trackRef.current;
    if (!el || !t) return;
    const maxDur = durationRef.current || 1;
    const clamped = Math.max(0, Math.min(targetSeconds, maxDur));

    if (t.chunkUrls.length <= 1) {
      const target = Math.min(clamped, el.duration || clamped);
      el.currentTime = target;
      setCurrentTime(target);
      syncWordAtLocalTime(t, target);
      return;
    }

    let acc = 0;
    for (let i = 0; i < t.chunkUrls.length; i++) {
      const cdur = t.chunkDurations[i] || 0;
      if (clamped <= acc + cdur || i === t.chunkUrls.length - 1) {
        const localOffset = Math.max(0, clamped - acc);
        if (i === t.activeChunkIdx) {
          const target = Math.min(localOffset, el.duration || localOffset);
          el.currentTime = target;
          syncWordAtLocalTime(t, target);
        } else {
          const moved = { ...t, activeChunkIdx: i, audioUrl: t.chunkUrls[i] };
          trackRef.current = moved;
          setTrack(moved);
          syncWordAtLocalTime(moved, localOffset);
          playChunkAt(t.chunkUrls, i, localOffset);
        }
        setCurrentTime(clamped);
        return;
      }
      acc += cdur;
    }
  };

  const setPlaybackRate = (rate: number) => {
    setPlaybackRateState(rate);
    if (audioRef.current) {
      audioRef.current.playbackRate = rate;
    }
  };

  const changeVoice = async (voiceId: string) => {
    const t = trackRef.current;
    if (!t) return;
    await _startAudioPlayback(t.story, t.chapters, t.mode, t.currentChapterIndex, voiceId, currentTime);
  };

  const nextChapter = async () => {
    const t = trackRef.current;
    if (!t || t.mode !== "chapter") return;
    if (t.currentChapterIndex + 1 < t.chapters.length) {
      await playStoryChapter(t.story, t.chapters, t.currentChapterIndex + 1, t.voice, 0);
    }
  };

  const prevChapter = async () => {
    const t = trackRef.current;
    if (!t || t.mode !== "chapter") return;
    if (t.currentChapterIndex > 0) {
      await playStoryChapter(t.story, t.chapters, t.currentChapterIndex - 1, t.voice, 0);
    }
  };

  const stopAndClose = useCallback(() => {
    clearPoller();
    pendingChunkWaitRef.current = false;
    const el = audioRef.current;
    const t = trackRef.current;
    if (el) {
      if (t) {
        persistProgress(t, currentTime, durationRef.current, playbackRateRef.current);
      }
      el.pause();
      el.removeAttribute("src");
    }
    setIsPlaying(false);
    setIsSynthesizing(false);
    activeWordKeyRef.current = "";
    setActiveWord(null);
    setTrack(null);
    trackRef.current = null;
    setCurrentTime(0);
    setDuration(0);
  }, [clearPoller, currentTime, persistProgress]);

  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;

    const onLoadedMeta = () => {
      const t = trackRef.current;
      if (!t || !el.duration || !Number.isFinite(el.duration)) return;
      if (t.chunkUrls.length <= 1 && t.completedChunks >= t.totalChunks) {
        setDuration(el.duration);
      } else {
        const durs = [...t.chunkDurations];
        durs[t.activeChunkIdx] = el.duration;
        const updated = { ...t, chunkDurations: durs };
        trackRef.current = updated;
        setTrack(updated);
      }
    };

    const onTimeUpdate = () => {
      const t = trackRef.current;
      if (!t) return;
      const offsetBefore = t.chunkDurations.slice(0, t.activeChunkIdx).reduce((a, b) => a + b, 0);
      const totalPos = offsetBefore + el.currentTime;
      setCurrentTime(totalPos);
      syncWordAtLocalTime(t, el.currentTime);

      const now = Date.now();
      if (now - lastSavedRef.current > 5000) {
        lastSavedRef.current = now;
        persistProgress(t, totalPos, durationRef.current, playbackRateRef.current);
      }
    };

    const onEnded = async () => {
      const t = trackRef.current;
      if (!t) {
        setIsPlaying(false);
        return;
      }

      const nextIdx = t.activeChunkIdx + 1;
      if (nextIdx < t.chunkUrls.length) {
        const moved = { ...t, activeChunkIdx: nextIdx, audioUrl: t.chunkUrls[nextIdx] };
        trackRef.current = moved;
        setTrack(moved);
        await playChunkAt(t.chunkUrls, nextIdx, 0);
        return;
      }

      if (nextIdx < t.totalChunks) {
        // Next background chunk is still finishing; auto-resume immediately when poll fetches it
        pendingChunkWaitRef.current = true;
        setIsPlaying(false);
        return;
      }

      setIsPlaying(false);
      if (t.mode === "chapter" && t.currentChapterIndex + 1 < t.chapters.length) {
        await playStoryChapter(t.story, t.chapters, t.currentChapterIndex + 1, t.voice, 0);
      } else {
        activeWordKeyRef.current = "";
        setActiveWord(null);
      }
    };

    el.addEventListener("loadedmetadata", onLoadedMeta);
    el.addEventListener("timeupdate", onTimeUpdate);
    el.addEventListener("ended", onEnded);
    return () => {
      el.removeEventListener("loadedmetadata", onLoadedMeta);
      el.removeEventListener("timeupdate", onTimeUpdate);
      el.removeEventListener("ended", onEnded);
    };
  }, [persistProgress, playChunkAt, playStoryChapter]);

  useEffect(() => {
    if (!isPlaying) {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      return;
    }
    const tick = () => {
      const el = audioRef.current;
      const t = trackRef.current;
      if (el && t && !el.paused) {
        syncWordAtLocalTime(t, el.currentTime);
        const offsetBefore = t.chunkDurations.slice(0, t.activeChunkIdx).reduce((a, b) => a + b, 0);
        setCurrentTime(offsetBefore + el.currentTime);
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [isPlaying, syncWordAtLocalTime]);

  return (
    <AudioContext.Provider
      value={{
        track,
        isPlaying,
        isSynthesizing,
        startupMs,
        currentTime,
        duration,
        playbackRate,
        activeWord,
        playStoryChapter,
        playFullStory,
        togglePlay,
        seekTo,
        setPlaybackRate,
        changeVoice,
        nextChapter,
        prevChapter,
        stopAndClose,
      }}
    >
      {children}
      <audio ref={audioRef} preload="auto" />
    </AudioContext.Provider>
  );
}

export function useAudio() {
  const ctx = useContext(AudioContext);
  if (!ctx) throw new Error("useAudio must be used within AudioProvider");
  return ctx;
}
