import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  BookOpen,
  CheckCircle2,
  Clock,
  Eye,
  Feather,
  GripVertical,
  ImagePlus,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  SpellCheck,
  Trash2,
  Upload,
  Wand2,
} from "lucide-react";
import { api, apiStreamNdjson } from "../api/client";
import {
  RichStoryEditor,
  RichStoryEditorHandle,
  extractNarrativeTextFromHtml,
  plainTextToHtml,
} from "../components/RichStoryEditor";
import { GrammarCheckerDialog } from "../components/GrammarCheckerDialog";
import { RichChapterContent } from "../components/RichChapterContent";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { useToast } from "../context/ToastContext";
import { LANGUAGE_LABELS, LanguageCode } from "../i18n/translations";
import { Chapter, Genre, GrammarCheckResult, ImageProviderStatus, SceneSuggestion, Story } from "../types";

interface CharacterSketch {
  name: string;
  role: string;
  trait: string;
}

const WRITING_STYLES = [
  "Cinematic & Vivid",
  "Emotional & Literary",
  "Fast-Paced Thriller",
  "Folklore & Mythic",
  "Humorous & Witty",
  "Children's Warmth",
  "Poetic & Reflective",
];

function escapeAttr(val: string): string {
  return (val || "")
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function buildStoryFigureHtml(attrs: {
  src: string;
  caption?: string;
  align?: "left" | "center" | "right";
  width?: number;
  source?: "upload" | "ai_generated";
  prompt?: string;
}): string {
  const align = attrs.align || "center";
  const width = Math.max(25, Math.min(100, Number(attrs.width) || 85));
  const source = attrs.source || "upload";
  const cap = (attrs.caption || "").trim();
  const promptAttr = attrs.prompt ? ` data-prompt="${escapeAttr(attrs.prompt)}"` : "";
  const capAttr = cap ? ` data-caption="${escapeAttr(cap)}"` : "";
  const capHtml = cap ? `<figcaption>${escapeAttr(cap)}</figcaption>` : "";
  return `<figure class="sv-story-figure sv-align-${align}" data-type="story-image" data-align="${align}" data-width="${width}" data-source="${source}"${promptAttr}><img src="${escapeAttr(attrs.src)}" alt="${escapeAttr(cap || "Story illustration")}" data-align="${align}" data-width="${width}"${capAttr} data-source="${source}" style="width: ${width}%">${capHtml}</figure>`;
}

function insertFigureAfterParagraph(html: string, plainFallback: string, afterIdx: number, figureHtml: string): string {
  const baseHtml = html?.trim() ? html : plainTextToHtml(plainFallback);
  const doc = new DOMParser().parseFromString(baseHtml, "text/html");
  const blocks = Array.from(doc.body.children);
  const temp = new DOMParser().parseFromString(figureHtml, "text/html");
  const figNode = temp.body.firstElementChild;
  if (!figNode) return baseHtml;

  const textBlocks = blocks.filter((el) => el.tagName !== "FIGURE");
  if (!textBlocks.length) {
    doc.body.appendChild(figNode);
  } else {
    const safeIdx = Math.max(0, Math.min(afterIdx, textBlocks.length - 1));
    const anchor = textBlocks[safeIdx];
    anchor.insertAdjacentElement("afterend", figNode);
  }
  return doc.body.innerHTML;
}

function removeImageSrcFromHtml(html: string, imageUrl: string): string {
  if (!html || !imageUrl) return html;
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("figure").forEach((fig) => {
    const img = fig.querySelector("img");
    if (img?.getAttribute("src") === imageUrl) fig.remove();
  });
  return doc.body.innerHTML;
}

export function AIWriterPage() {
  const { user } = useAuth();
  const { language: globalLanguage, t, tg } = useLanguage();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [genres, setGenres] = useState<Genre[]>([]);
  const [aiStatus, setAiStatus] = useState<any>(null);
  const [imageProviderStatus, setImageProviderStatus] = useState<ImageProviderStatus | null>(null);

  // Story document state
  const [editingStoryId, setEditingStoryId] = useState<number | null>(null);
  const [storyAuthorId, setStoryAuthorId] = useState<number | null>(null);
  const [storyStatus, setStoryStatus] = useState<"draft" | "published">("draft");
  const [genre, setGenre] = useState("Adventure");
  const [language, setLanguage] = useState<LanguageCode>(globalLanguage);
  const [title, setTitle] = useState("");
  const [incident, setIncident] = useState("");
  const [description, setDescription] = useState("");
  const [numChapters, setNumChapters] = useState(2);
  const [storyLength, setStoryLength] = useState<"short" | "medium" | "long">("medium");
  const [writingStyle, setWritingStyle] = useState(WRITING_STYLES[0]);

  // Outline & Visual Scenes
  const [characters, setCharacters] = useState<CharacterSketch[]>([]);
  const [beginning, setBeginning] = useState("");
  const [mainConflict, setMainConflict] = useState("");
  const [climax, setClimax] = useState("");
  const [ending, setEnding] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const [characterStyleGuide, setCharacterStyleGuide] = useState("");
  const [visualScenes, setVisualScenes] = useState<SceneSuggestion[]>([]);
  const [analyzingScenes, setAnalyzingScenes] = useState(false);

  // Chapters initialized with a blank ready Chapter 1 for immediate manual writing
  const [chapters, setChapters] = useState<Chapter[]>([
    {
      chapter_number: 1,
      title: "Chapter 1",
      content: "",
      content_html: "<p></p>",
      content_json: "",
      is_published: true,
    },
  ]);
  const [activeChapterIdx, setActiveChapterIdx] = useState(0);
  const [editorRevision, setEditorRevision] = useState(0);

  // Workspace layout state
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [aiDrawerOpen, setAiDrawerOpen] = useState(true);
  const [draggedIdx, setDraggedIdx] = useState<number | null>(null);
  const [confirmDeleteIdx, setConfirmDeleteIdx] = useState<number | null>(null);
  const [autosaveState, setAutosaveState] = useState<"idle" | "dirty" | "saving" | "saved" | "error">("idle");
  const [lastSavedAt, setLastSavedAt] = useState<string>("");

  // Publish modal fields
  const [coverUrl, setCoverUrl] = useState("");
  const [tagsInput, setTagsInput] = useState("");
  const [chapterGuidance, setChapterGuidance] = useState("");

  const [generating, setGenerating] = useState(false);
  const [generationStatus, setGenerationStatus] = useState("");
  const [generationError, setGenerationError] = useState("");
  const [chapterLoading, setChapterLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  // AI Grammar Checker & Writing Improver modal state
  const [grammarOpen, setGrammarOpen] = useState(false);
  const [grammarMode, setGrammarMode] = useState<"grammar" | "improve">("grammar");
  const [grammarLoading, setGrammarLoading] = useState(false);
  const [grammarError, setGrammarError] = useState("");
  const [grammarResult, setGrammarResult] = useState<GrammarCheckResult | null>(null);

  const previewDialogRef = useRef<HTMLDialogElement | null>(null);
  const publishDialogRef = useRef<HTMLDialogElement | null>(null);
  const deleteDialogRef = useRef<HTMLDialogElement | null>(null);
  const skipNextAutosaveRef = useRef<boolean>(false);
  const editorApiRef = useRef<RichStoryEditorHandle | null>(null);

  useEffect(() => {
    if (!editingStoryId) {
      setLanguage(globalLanguage);
    }
  }, [globalLanguage, editingStoryId]);

  useEffect(() => {
    api
      .get<{ genres: Genre[] }>("/api/genres")
      .then((r) => setGenres(Array.isArray(r?.genres) ? r.genres : []))
      .catch(() => setGenres([]));
    api
      .get("/api/ai/status")
      .then((res: any) => {
        setAiStatus(res);
        if (res?.image_provider_status) setImageProviderStatus(res.image_provider_status);
      })
      .catch(() => {});
  }, []);

  // Load existing draft/story when ?storyId= is present
  useEffect(() => {
    const sid = searchParams.get("storyId");
    if (!sid) return;
    api
      .get<{ story: Story; chapters: Chapter[] }>(`/api/stories/${sid}`)
      .then((res) => {
        if (!res?.story || typeof res.story !== "object") return;
        const s = res.story;
        skipNextAutosaveRef.current = true;
        setEditingStoryId(s.id);
        setStoryAuthorId(s.author_id);
        setStoryStatus(s.status === "published" ? "published" : "draft");
        setTitle(s.title);
        setDescription(s.description);
        setGenre(s.genre);
        setLanguage(s.language);
        setCoverUrl(s.cover_url);
        setTags(s.tags || []);
        setTagsInput((s.tags || []).join(", "));
        const meta = s.ai_metadata || {};
        setIncident(meta.incident || "");
        setWritingStyle(meta.writing_style || WRITING_STYLES[0]);
        setStoryLength(meta.story_length || "medium");
        setCharacters(meta.main_characters || []);
        setBeginning(meta.story_beginning || meta.beginning || "");
        setMainConflict(meta.main_conflict || "");
        setClimax(meta.climax || "");
        setEnding(meta.ending || "");
        setCharacterStyleGuide(meta.character_style_guide || "");
        setVisualScenes(meta.visual_scenes || []);
        const loadedChapters = (Array.isArray(res.chapters) ? res.chapters : []).map((ch) => ({
          ...ch,
          content_html: ch.content_html?.trim() ? ch.content_html : plainTextToHtml(ch.content || ""),
        }));
        setChapters(
          loadedChapters.length
            ? loadedChapters
            : [{ chapter_number: 1, title: "Chapter 1", content: "", content_html: "<p></p>", is_published: true }]
        );
        setActiveChapterIdx(0);
        setEditorRevision((r) => r + 1);
        setAutosaveState("saved");
        setLastSavedAt(new Date(s.updated_at || Date.now()).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      })
      .catch((err) => notify(err?.message || "Could not load story draft.", "error"));
  }, [searchParams]);

  const activeChapter = chapters[activeChapterIdx] || chapters[0];
  const canEditStory =
    !editingStoryId || storyAuthorId === null || !user || storyAuthorId === user.id || user.role === "admin";

  // Live Word Count, Character Count & Reading Time Metrics
  const stats = useMemo(() => {
    const activePlain = activeChapter?.content || extractNarrativeTextFromHtml(activeChapter?.content_html || "");
    const activeWords = activePlain.trim() ? activePlain.trim().split(/\s+/).length : 0;
    const activeChars = activePlain.length;
    const totalWords = chapters.reduce((acc, ch) => {
      const txt = ch.content || extractNarrativeTextFromHtml(ch.content_html || "");
      return acc + (txt.trim() ? txt.trim().split(/\s+/).length : 0);
    }, 0);
    const readMins = Math.max(1, Math.round(totalWords / 180));
    return { activeWords, activeChars, totalWords, readMins };
  }, [activeChapter, chapters]);

  const buildPayload = useCallback(
    (targetStatus: "draft" | "published", chaptersOverride?: Chapter[]) => {
      const parsedTags = tagsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const sourceChapters = chaptersOverride || chapters;
      const cleanChapters = sourceChapters.map((c, idx) => {
        const html = (c.content_html || "").trim() || plainTextToHtml(c.content || "");
        const plain = (c.content || extractNarrativeTextFromHtml(html)).trim();
        return {
          chapter_number: idx + 1,
          title: (c.title || "").trim() || `Chapter ${idx + 1}`,
          content: plain,
          content_html: html,
          content_json: c.content_json || "",
          summary: c.summary || plain.slice(0, 140),
          is_published: c.is_published ?? true,
        };
      });

      return {
        title: title.trim() || "Untitled Draft",
        description: description.trim() || beginning.slice(0, 260),
        genre,
        language,
        cover_url: coverUrl,
        tags: parsedTags.length ? parsedTags : tags,
        status: targetStatus,
        is_ai_generated: Boolean(incident.trim() || characters.length > 0 || beginning.trim()),
        ai_metadata: {
          incident,
          writing_style: writingStyle,
          story_length: storyLength,
          main_characters: characters,
          story_beginning: beginning,
          main_conflict: mainConflict,
          climax,
          ending,
          character_style_guide: characterStyleGuide,
          visual_scenes: visualScenes,
        },
        chapters: cleanChapters,
      };
    },
    [
      tagsInput,
      chapters,
      title,
      description,
      beginning,
      genre,
      language,
      coverUrl,
      tags,
      incident,
      characters,
      writingStyle,
      storyLength,
      mainConflict,
      climax,
      ending,
      characterStyleGuide,
      visualScenes,
    ]
  );

  // Silent background DB autosave (only preserves current status: drafts stay drafts, published stay published)
  useEffect(() => {
    if (!user || !canEditStory) return;
    if (skipNextAutosaveRef.current) {
      skipNextAutosaveRef.current = false;
      return;
    }
    const hasContent =
      Boolean(title.trim()) ||
      chapters.some((c) => (c.content || "").trim().length >= 8 || (c.content_html || "").includes("<img"));
    if (!hasContent) return;

    setAutosaveState("dirty");
    const timer = window.setTimeout(async () => {
      setAutosaveState("saving");
      try {
        const payload = buildPayload(editingStoryId ? storyStatus : "draft");
        const res = editingStoryId
          ? await api.put<{ story: Story; chapters: Chapter[] }>(`/api/stories/${editingStoryId}`, payload)
          : await api.post<{ story: Story; chapters: Chapter[] }>("/api/stories", payload);
        skipNextAutosaveRef.current = true;
        if (!editingStoryId) {
          setEditingStoryId(res.story.id);
          setStoryStatus(res.story.status === "published" ? "published" : "draft");
        }
        setAutosaveState("saved");
        setLastSavedAt(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      } catch {
        setAutosaveState("error");
      }
    }, 2400);

    return () => window.clearTimeout(timer);
  }, [user?.id, title, description, genre, language, chapters, editingStoryId, storyStatus, buildPayload]);

  const handleRegenerateAIImage = useCallback(
    async (prompt: string, caption: string): Promise<string | null> => {
      try {
        const res = await api.post<{ generated: boolean; image_url?: string; reason?: string }>(
          "/api/ai/writer/generate-image",
          {
            story_id: editingStoryId || undefined,
            chapter_number: activeChapterIdx + 1,
            prompt,
            character_style: characterStyleGuide,
            genre,
            caption,
            force_regenerate: true,
          },
          { timeoutMs: 120000 }
        );
        if (res.generated && res.image_url) {
          notify("Scene illustration regenerated!", "success");
          return res.image_url;
        }
        notify(res.reason || "Image generation provider is unavailable.", "error");
        return null;
      } catch (err: any) {
        notify(err?.message || "Failed to regenerate image.", "error");
        return null;
      }
    },
    [editingStoryId, activeChapterIdx, characterStyleGuide, genre, notify]
  );

  if (!user) {
    return (
      <main id="main-content" className="container" style={{ paddingBlock: "3rem", maxInlineSize: "620px" }}>
        <div className="panel" style={{ textAlign: "center", display: "grid", gap: "0.85rem", justifyItems: "center" }}>
          <Sparkles size={34} color="#f59e0b" />
          <h1 style={{ fontFamily: "var(--font-serif)" }}>Sign In to Use AI Story Writer</h1>
          <p style={{ color: "var(--text-secondary)" }}>
            Sign in or create an account to craft richly formatted chapters, insert illustrations, and publish stories.
          </p>
          <div style={{ display: "flex", gap: "0.75rem" }}>
            <Link to="/login" className="btn btn-primary">{t("nav_login")}</Link>
            <Link to="/signup" className="btn btn-secondary">{t("nav_signup")}</Link>
          </div>
        </div>
      </main>
    );
  }

  const fillTigerExample = () => {
    setGenre("Adventure");
    setLanguage(globalLanguage);
    setTitle("");
    setIncident("A girl walks alone through an ancient misty forest at dusk when she discovers a glowing lantern beside a fallen bridge.");
    setDescription("An atmospheric adventure blending forest mystery, quiet bravery, and unexpected discovery.");
    setNumChapters(2);
    setStoryLength("medium");
    setWritingStyle("Cinematic & Vivid");
    setGenerationError("");
  };

  const runVisualScenePipeline = async (
    storyTitleVal: string,
    generatedChapters: Chapter[],
    generatedChars: CharacterSketch[]
  ) => {
    if (!generatedChapters.length) return;
    setAnalyzingScenes(true);
    try {
      const analysis = await api.post<{
        character_style_guide: string;
        scenes: SceneSuggestion[];
        image_provider_status: ImageProviderStatus;
      }>(
        "/api/ai/writer/analyze-scenes",
        {
          story_title: storyTitleVal || "Untitled Story",
          genre,
          language,
          characters: generatedChars,
          chapters: generatedChapters.map((c, idx) => ({
            chapter_number: c.chapter_number || idx + 1,
            title: c.title,
            content: c.content,
          })),
        },
        { timeoutMs: 120000 }
      );

      setCharacterStyleGuide(analysis.character_style_guide || "");
      setImageProviderStatus(analysis.image_provider_status);
      const scenesList: SceneSuggestion[] = analysis.scenes || [];
      setVisualScenes(scenesList);

      if (!analysis.image_provider_status?.available || !scenesList.length) {
        return;
      }

      // Auto-generate and insert images for the analyzed scene transitions
      const updatedScenes: SceneSuggestion[] = [...scenesList];
      let nextChapters = [...generatedChapters];

      for (let sIdx = 0; sIdx < updatedScenes.length; sIdx++) {
        const sc = updatedScenes[sIdx];
        updatedScenes[sIdx] = { ...sc, generating: true };
        setVisualScenes([...updatedScenes]);

        try {
          const gRes = await api.post<{
            generated: boolean;
            image_url?: string;
            provider?: string;
            reason?: string;
          }>(
            "/api/ai/writer/generate-image",
            {
              story_id: editingStoryId || undefined,
              chapter_number: sc.chapter_number,
              prompt: sc.visual_prompt,
              character_style: analysis.character_style_guide || "",
              genre,
              caption: sc.caption,
            },
            { timeoutMs: 120000 }
          );

          if (gRes.generated && gRes.image_url) {
            updatedScenes[sIdx] = {
              ...sc,
              generating: false,
              image_url: gRes.image_url,
              provider: gRes.provider,
              error: "",
            };
            const chTargetIdx = nextChapters.findIndex((c) => (c.chapter_number || 0) === sc.chapter_number);
            if (chTargetIdx >= 0) {
              const target = nextChapters[chTargetIdx];
              const figHtml = buildStoryFigureHtml({
                src: gRes.image_url,
                caption: sc.caption || sc.scene_title,
                align: "center",
                width: 85,
                source: "ai_generated",
                prompt: sc.visual_prompt,
              });
              const mergedHtml = insertFigureAfterParagraph(
                target.content_html || "",
                target.content || "",
                sc.insert_after_paragraph,
                figHtml
              );
              nextChapters = nextChapters.map((c, idx) =>
                idx === chTargetIdx ? { ...c, content_html: mergedHtml } : c
              );
            }
          } else {
            updatedScenes[sIdx] = {
              ...sc,
              generating: false,
              error: gRes.reason || "Image generation failed.",
            };
          }
        } catch (err: any) {
          updatedScenes[sIdx] = {
            ...sc,
            generating: false,
            error: err?.message || "Image generation request failed.",
          };
        }
        setVisualScenes([...updatedScenes]);
      }

      setChapters(nextChapters);
      setEditorRevision((r) => r + 1);
      const insertedCount = updatedScenes.filter((s) => s.image_url).length;
      if (insertedCount > 0) {
        notify(`Generated and placed ${insertedCount} scene illustration${insertedCount > 1 ? "s" : ""}!`, "success");
      }
    } catch (err: any) {
      notify(err?.message || "Could not analyze visual scenes.", "error");
    } finally {
      setAnalyzingScenes(false);
    }
  };

  const handleGenerateStory = async (e: FormEvent) => {
    e.preventDefault();
    if (!incident.trim()) {
      const msg = "Please describe an incident or story idea first.";
      setGenerationError(msg);
      notify(msg, "error");
      return;
    }

    setGenerating(true);
    setGenerationError("");
    setGenerationStatus("Connecting to AI Story Engine...");
    setVisualScenes([]);

    let receivedBlueprint = false;
    let receivedChaptersCount = 0;
    let latestTitle = title;
    let latestChars: CharacterSketch[] = characters;
    const streamedChapters: Chapter[] = [];
    let finalChapters: Chapter[] = [];

    try {
      await apiStreamNdjson(
        "/api/ai/writer/generate-stream",
        {
          genre,
          language,
          title: title.trim() || undefined,
          incident,
          description,
          num_chapters: numChapters,
          story_length: storyLength,
          writing_style: writingStyle,
        },
        (evt) => {
          if (evt.event === "status") {
            setGenerationStatus(evt.message || "Generating story...");
          } else if (evt.event === "blueprint") {
            receivedBlueprint = true;
            if (evt.title) {
              latestTitle = evt.title;
              setTitle(evt.title);
            }
            if (evt.short_description) setDescription(evt.short_description);
            if (evt.main_characters) {
              latestChars = evt.main_characters;
              setCharacters(evt.main_characters);
            }
            setBeginning(evt.story_beginning || "");
            setMainConflict(evt.main_conflict || "");
            setClimax(evt.climax || "");
            setEnding(evt.ending || "");
            setTags(evt.tags || []);
            setTagsInput((evt.tags || []).join(", "));
          } else if (evt.event === "chapter" && evt.chapter) {
            receivedChaptersCount += 1;
            const richCh: Chapter = {
              ...evt.chapter,
              content_html: plainTextToHtml(evt.chapter.content || ""),
            };
            streamedChapters.push(richCh);
            setChapters((prev) => (receivedChaptersCount === 1 ? [richCh] : [...prev, richCh]));
            if (receivedChaptersCount === 1) {
              setActiveChapterIdx(0);
              setEditorRevision((r) => r + 1);
            }
          } else if (evt.event === "complete") {
            if (evt.title) {
              latestTitle = evt.title;
              setTitle(evt.title);
            }
            if (evt.short_description) setDescription(evt.short_description);
            if (Array.isArray(evt.chapters) && evt.chapters.length > 0) {
              finalChapters = evt.chapters.map((c: Chapter) => ({
                ...c,
                content_html: plainTextToHtml(c.content || ""),
              }));
              setChapters(finalChapters);
              receivedChaptersCount = finalChapters.length;
              setEditorRevision((r) => r + 1);
            }
            setGenerationStatus("");
            notify(`Story generated via ${evt.provider} (${evt.model})!`, "success");
          } else if (evt.event === "error") {
            throw new Error(evt.detail || "AI generation failed.");
          }
        },
        360000
      );

      if (!receivedBlueprint && receivedChaptersCount === 0) {
        throw new Error("The AI engine finished without returning story content. Please try again.");
      }

      const resolvedForScenes = finalChapters.length > 0 ? finalChapters : streamedChapters;
      if (resolvedForScenes.length > 0) {
        await runVisualScenePipeline(latestTitle, resolvedForScenes, latestChars);
      }
    } catch (err: any) {
      const msg = err?.message || "AI generation failed. Please check your AI provider configuration or retry.";
      setGenerationError(msg);
      notify(msg, "error");
    } finally {
      setGenerating(false);
      setGenerationStatus("");
    }
  };

  const handleChapterAI = async (mode: "generate" | "regenerate" | "continue") => {
    setChapterLoading(true);
    setGenerationError("");
    try {
      const curPlain = activeChapter?.content || extractNarrativeTextFromHtml(activeChapter?.content_html || "");
      const targetNum =
        mode === "continue" || (mode === "generate" && chapters.length === 0)
          ? chapters.length + 1
          : activeChapter?.chapter_number || activeChapterIdx + 1;

      const prevContext =
        mode === "continue" && chapters.length > 0
          ? (chapters[chapters.length - 1].content || "").slice(-1400)
          : `Beginning: ${beginning}\nConflict: ${mainConflict}\nClimax: ${climax}\nEnding: ${ending}`;

      const res = await api.post<{ chapter: Chapter }>(
        "/api/ai/writer/chapter",
        {
          story_id: editingStoryId || undefined,
          story_title: title || "Untitled Story",
          genre,
          language,
          writing_style: writingStyle,
          story_length: storyLength,
          chapter_number: targetNum,
          chapter_title: mode === "regenerate" ? activeChapter?.title : "",
          previous_summary: prevContext,
          guidance: chapterGuidance,
          existing_content: mode === "regenerate" ? curPlain : "",
          mode,
        },
        { timeoutMs: 240000 }
      );

      if (!res?.chapter?.content?.trim()) {
        throw new Error("AI returned empty chapter content. Please try again.");
      }

      const richChapter: Chapter = {
        ...res.chapter,
        content_html: plainTextToHtml(res.chapter.content),
      };

      if (mode === "regenerate" && activeChapter) {
        setChapters((prev) =>
          prev.map((c, idx) => (idx === activeChapterIdx ? { ...c, ...richChapter, chapter_number: idx + 1 } : c))
        );
        setEditorRevision((r) => r + 1);
        notify("Chapter regenerated!", "success");
      } else {
        setChapters((prev) => {
          const next = [...prev, { ...richChapter, chapter_number: prev.length + 1 }];
          setActiveChapterIdx(next.length - 1);
          return next;
        });
        setEditorRevision((r) => r + 1);
        notify(`Chapter ${targetNum} added!`, "success");
      }
      setChapterGuidance("");
    } catch (err: any) {
      const msg = err?.message || "Chapter generation failed.";
      setGenerationError(msg);
      notify(msg, "error");
    } finally {
      setChapterLoading(false);
    }
  };

  const handleEditorChange = (idx: number, payload: { html: string; json: string; plain: string }) => {
    setChapters((prev) =>
      prev.map((c, i) =>
        i === idx ? { ...c, content: payload.plain, content_html: payload.html, content_json: payload.json } : c
      )
    );
  };

  const updateChapterTitle = (idx: number, newTitle: string) => {
    setChapters((prev) => prev.map((c, i) => (i === idx ? { ...c, title: newTitle } : c)));
  };

  const addBlankChapter = () => {
    setChapters((prev) => {
      const next = [
        ...prev,
        {
          chapter_number: prev.length + 1,
          title: `Chapter ${prev.length + 1}`,
          content: "",
          content_html: "<p></p>",
          content_json: "",
          is_published: true,
        },
      ];
      setActiveChapterIdx(next.length - 1);
      return next;
    });
    setEditorRevision((r) => r + 1);
  };

  const reorderChapter = (fromIdx: number, toIdx: number) => {
    if (fromIdx === toIdx || toIdx < 0 || toIdx >= chapters.length) return;
    setChapters((prev) => {
      const copy = [...prev];
      const [moved] = copy.splice(fromIdx, 1);
      copy.splice(toIdx, 0, moved);
      return copy.map((c, i) => ({ ...c, chapter_number: i + 1 }));
    });
    if (activeChapterIdx === fromIdx) {
      setActiveChapterIdx(toIdx);
    } else if (activeChapterIdx > fromIdx && activeChapterIdx <= toIdx) {
      setActiveChapterIdx(activeChapterIdx - 1);
    } else if (activeChapterIdx < fromIdx && activeChapterIdx >= toIdx) {
      setActiveChapterIdx(activeChapterIdx + 1);
    }
    setEditorRevision((r) => r + 1);
  };

  const requestDeleteChapter = (idx: number) => {
    if (chapters.length <= 1) {
      notify("Keep at least one chapter in your story.", "error");
      return;
    }
    setConfirmDeleteIdx(idx);
    deleteDialogRef.current?.showModal();
  };

  const confirmDeleteChapter = () => {
    if (confirmDeleteIdx === null) return;
    const targetIdx = confirmDeleteIdx;
    setChapters((prev) => prev.filter((_, i) => i !== targetIdx).map((c, i) => ({ ...c, chapter_number: i + 1 })));
    setActiveChapterIdx((prevIdx) => {
      if (prevIdx >= targetIdx && prevIdx > 0) return prevIdx - 1;
      return 0;
    });
    setEditorRevision((r) => r + 1);
    setConfirmDeleteIdx(null);
    deleteDialogRef.current?.close();
    notify("Chapter removed.", "info");
  };

  const handleCoverUpload = async (file?: File) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api.post<{ cover_url: string }>("/api/stories/upload-cover", fd);
      setCoverUrl(res.cover_url);
      notify("Cover image uploaded!", "success");
    } catch (err: any) {
      notify(err?.message || "Cover upload failed.", "error");
    }
  };

  const handleSceneManualUpload = async (sceneIdx: number, file?: File) => {
    if (!file) return;
    const sc = visualScenes[sceneIdx];
    if (!sc) return;

    const fd = new FormData();
    fd.append("file", file);
    if (editingStoryId) fd.append("story_id", String(editingStoryId));
    fd.append("chapter_number", String(sc.chapter_number));
    fd.append("caption", sc.caption || sc.scene_title);
    fd.append("align", "center");
    fd.append("width_percent", "85");

    setVisualScenes((prev) => prev.map((s, idx) => (idx === sceneIdx ? { ...s, generating: true, error: "" } : s)));
    try {
      const res = await api.post<{ image_url: string }>("/api/stories/upload-image", fd);
      const figHtml = buildStoryFigureHtml({
        src: res.image_url,
        caption: sc.caption || sc.scene_title,
        align: "center",
        width: 85,
        source: "upload",
      });
      setChapters((prev) =>
        prev.map((c) => {
          if ((c.chapter_number || 0) !== sc.chapter_number) return c;
          const baseHtml = sc.image_url ? removeImageSrcFromHtml(c.content_html || "", sc.image_url) : c.content_html || "";
          const merged = insertFigureAfterParagraph(
            baseHtml,
            c.content || "",
            sc.insert_after_paragraph,
            figHtml
          );
          return { ...c, content_html: merged };
        })
      );
      setVisualScenes((prev) =>
        prev.map((s, idx) =>
          idx === sceneIdx ? { ...s, generating: false, image_url: res.image_url, provider: "upload", error: "" } : s
        )
      );
      setEditorRevision((r) => r + 1);
      notify("Scene image uploaded and inserted!", "success");
    } catch (err: any) {
      setVisualScenes((prev) =>
        prev.map((s, idx) =>
          idx === sceneIdx ? { ...s, generating: false, error: err?.message || "Upload failed." } : s
        )
      );
      notify(err?.message || "Upload failed.", "error");
    }
  };

  const handleSingleSceneGenerate = async (sceneIdx: number, force = false) => {
    const sc = visualScenes[sceneIdx];
    if (!sc) return;
    setVisualScenes((prev) => prev.map((s, idx) => (idx === sceneIdx ? { ...s, generating: true, error: "" } : s)));
    try {
      const res = await api.post<{ generated: boolean; image_url?: string; provider?: string; reason?: string }>(
        "/api/ai/writer/generate-image",
        {
          story_id: editingStoryId || undefined,
          chapter_number: sc.chapter_number,
          prompt: sc.visual_prompt,
          character_style: characterStyleGuide,
          genre,
          caption: sc.caption,
          force_regenerate: force,
        },
        { timeoutMs: 120000 }
      );
      if (res.generated && res.image_url) {
        const figHtml = buildStoryFigureHtml({
          src: res.image_url,
          caption: sc.caption || sc.scene_title,
          align: "center",
          width: 85,
          source: "ai_generated",
          prompt: sc.visual_prompt,
        });
        setChapters((prev) =>
          prev.map((c) => {
            if ((c.chapter_number || 0) !== sc.chapter_number) return c;
            const cleanedPrev = sc.image_url ? removeImageSrcFromHtml(c.content_html || "", sc.image_url) : c.content_html || "";
            const merged = insertFigureAfterParagraph(cleanedPrev, c.content || "", sc.insert_after_paragraph, figHtml);
            return { ...c, content_html: merged };
          })
        );
        setVisualScenes((prev) =>
          prev.map((s, idx) =>
            idx === sceneIdx ? { ...s, generating: false, image_url: res.image_url, provider: res.provider, error: "" } : s
          )
        );
        setEditorRevision((r) => r + 1);
        notify("AI illustration generated!", "success");
      } else {
        setVisualScenes((prev) =>
          prev.map((s, idx) =>
            idx === sceneIdx ? { ...s, generating: false, error: res.reason || "Provider unavailable." } : s
          )
        );
        notify(res.reason || "AI image provider unavailable.", "error");
      }
    } catch (err: any) {
      setVisualScenes((prev) =>
        prev.map((s, idx) =>
          idx === sceneIdx ? { ...s, generating: false, error: err?.message || "Generation failed." } : s
        )
      );
    }
  };

  const handleRemoveSceneImage = (sceneIdx: number) => {
    const sc = visualScenes[sceneIdx];
    if (!sc?.image_url) return;
    setChapters((prev) =>
      prev.map((c) =>
        (c.chapter_number || 0) === sc.chapter_number
          ? { ...c, content_html: removeImageSrcFromHtml(c.content_html || "", sc.image_url!) }
          : c
      )
    );
    setVisualScenes((prev) => prev.map((s, idx) => (idx === sceneIdx ? { ...s, image_url: undefined } : s)));
    setEditorRevision((r) => r + 1);
    notify("Removed image from chapter.", "info");
  };

  const persistStory = async (targetStatus: "draft" | "published") => {
    if (!title.trim()) {
      notify("Please provide a story title.", "error");
      return;
    }
    const payload = buildPayload(targetStatus);
    const hasSubstance = payload.chapters.some(
      (c) => c.content.trim().length > 0 || (c.content_html || "").includes("<img")
    );
    if (!hasSubstance) {
      notify("Write or generate at least one chapter with content or imagery before saving.", "error");
      return;
    }

    setSaving(true);
    try {
      const res = editingStoryId
        ? await api.put<{ story: Story; chapters: Chapter[] }>(`/api/stories/${editingStoryId}`, payload)
        : await api.post<{ story: Story; chapters: Chapter[] }>("/api/stories", payload);

      skipNextAutosaveRef.current = true;
      setEditingStoryId(res.story.id);
      setStoryAuthorId(res.story.author_id);
      setStoryStatus(res.story.status === "published" ? "published" : "draft");
      setCoverUrl(res.story.cover_url);
      setChapters(
        res.chapters.map((c) => ({
          ...c,
          content_html: c.content_html?.trim() ? c.content_html : plainTextToHtml(c.content || ""),
        }))
      );
      setEditorRevision((r) => r + 1);
      setAutosaveState("saved");
      setLastSavedAt(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      publishDialogRef.current?.close();

      if (targetStatus === "published") {
        notify("Story published to StoryVerse AI!", "success");
        navigate(`/stories/${res.story.id}`);
      } else {
        notify("Saved to My Library → Saved Drafts!", "success");
      }
    } catch (err: any) {
      notify(err?.message || "Failed to save story.", "error");
    } finally {
      setSaving(false);
    }
  };

  const runGrammarCheck = async (mode: "grammar" | "improve" = "grammar") => {
    if (!canEditStory) {
      notify("You can only edit and run grammar checks on your own drafts or published stories.", "error");
      return;
    }
    const htmlSnap = activeChapter?.content_html?.trim()
      ? activeChapter.content_html
      : plainTextToHtml(activeChapter?.content || "");
    const plainSnap = (activeChapter?.content || extractNarrativeTextFromHtml(htmlSnap)).trim();
    if (!plainSnap) {
      notify("Please write some chapter text before running Check Grammar with AI.", "error");
      return;
    }

    setGrammarMode(mode);
    setGrammarError("");
    setGrammarOpen(true);
    setGrammarLoading(true);
    try {
      const res = await api.post<GrammarCheckResult>(
        "/api/ai/writer/grammar-check",
        {
          story_id: editingStoryId || undefined,
          chapter_number: activeChapter?.chapter_number || activeChapterIdx + 1,
          chapter_title: activeChapter?.title || "",
          content: plainSnap,
          content_html: htmlSnap,
          language,
          genre,
          writing_style: writingStyle,
          mode,
        },
        { timeoutMs: 240000 }
      );
      setGrammarResult(res);
    } catch (err: any) {
      setGrammarError(err?.message || "AI Grammar Checker is currently unavailable. Please retry.");
    } finally {
      setGrammarLoading(false);
    }
  };

  const handleApplyGrammarChanges = (correctedHtml: string) => {
    if (!canEditStory || !correctedHtml.trim()) return;
    if (editorApiRef.current) {
      editorApiRef.current.applyHtml(correctedHtml);
    } else {
      const plain = extractNarrativeTextFromHtml(correctedHtml);
      setChapters((prev) =>
        prev.map((c, idx) =>
          idx === activeChapterIdx ? { ...c, content_html: correctedHtml, content: plain } : c
        )
      );
      setEditorRevision((r) => r + 1);
    }
    setGrammarOpen(false);
    notify(
      grammarMode === "improve" ? "Applied AI writing improvements to chapter!" : "Applied AI grammar corrections to chapter!",
      "success"
    );
  };

  return (
    <main id="main-content" className="container" style={{ paddingBlock: "1.4rem", display: "grid", gap: "1.15rem" }}>
      {!canEditStory && (
        <div role="alert" className="panel" style={{ borderColor: "rgba(248,113,113,0.45)", background: "rgba(220,38,38,0.14)", display: "flex", alignItems: "center", gap: "0.65rem" }}>
          <AlertTriangle size={18} color="#fca5a5" />
          <span>You are viewing another author&apos;s story in read-only mode. Only your own drafts or published stories can be edited or checked with AI Grammar Checker.</span>
        </div>
      )}
      {/* Distraction-Free Document Top Bar */}
      <section className="panel" style={{ display: "grid", gap: "0.85rem", padding: "1rem 1.2rem" }} aria-label="Story Document Header">
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "0.75rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flex: "1 1 300px", minInlineSize: 0 }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              aria-label={sidebarOpen ? "Collapse chapter sidebar" : "Open chapter sidebar"}
              onClick={() => setSidebarOpen((v) => !v)}
            >
              {sidebarOpen ? <PanelLeftClose size={16} /> : <PanelLeftOpen size={16} />}
            </button>
            <input
              aria-label={t("ai_title_lbl")}
              className="input"
              style={{
                fontFamily: "var(--font-serif)",
                fontSize: "1.18rem",
                fontWeight: 700,
                background: "transparent",
                borderColor: "transparent",
                paddingInline: "0.45rem",
              }}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Untitled Story — Click to add title..."
            />
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.5rem" }}>
            <button
              type="button"
              className={`btn btn-sm ${aiDrawerOpen ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setAiDrawerOpen((v) => !v)}
            >
              <Wand2 size={15} /> {aiDrawerOpen ? "Hide AI Panel" : "AI Assistant"}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" disabled={saving || !canEditStory} onClick={() => persistStory("draft")}>
              <Save size={15} /> {t("save_draft")}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => previewDialogRef.current?.showModal()}>
              <Eye size={15} /> {t("ai_preview_btn")}
            </button>
            <button type="button" className="btn btn-amber btn-sm" disabled={!canEditStory} onClick={() => publishDialogRef.current?.showModal()}>
              <CheckCircle2 size={15} /> {t("publish_story")}
            </button>
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))", gap: "0.65rem", alignItems: "center" }}>
          <select aria-label={t("ai_genre_lbl")} className="select" style={{ minBlockSize: "38px" }} value={genre} onChange={(e) => setGenre(e.target.value)}>
            {(genres.length ? genres.map((g) => g.name) : ["Adventure", "Emotional Stories", "Mystery", "Fantasy", "Romance", "Thriller"]).map((name) => (
              <option key={name} value={name}>{tg(name)}</option>
            ))}
          </select>

          <select aria-label={t("ai_lang_lbl")} className="select" style={{ minBlockSize: "38px" }} value={language} onChange={(e) => setLanguage(e.target.value as LanguageCode)}>
            {(Object.keys(LANGUAGE_LABELS) as LanguageCode[]).map((code) => (
              <option key={code} value={code}>
                {LANGUAGE_LABELS[code].native} ({LANGUAGE_LABELS[code].name})
              </option>
            ))}
          </select>

          <input
            aria-label={t("ai_desc_lbl")}
            className="input"
            style={{ minBlockSize: "38px", gridColumn: "1 / -1" }}
            placeholder={t("ai_desc_ph")}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>
      </section>

      {/* Collapsible AI Generator & Scene Visuals Panel */}
      {aiDrawerOpen && (
        <section className="panel" aria-label="AI Story Generation and Scene Visuals" style={{ display: "grid", gap: "1rem" }}>
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.65rem" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
              <span className="badge badge-amber">
                <Sparkles size={13} /> {t("ai_writer_title")}
                {aiStatus?.active_provider && aiStatus.active_provider !== "none" ? ` · ${aiStatus.active_provider.toUpperCase()} (${aiStatus.ollama_model || aiStatus.gemini_model || aiStatus.openai_model})` : ""}
              </span>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={fillTigerExample}>
              <Feather size={14} /> {t("ai_fill_example")}
            </button>
          </div>

          <form onSubmit={handleGenerateStory} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "0.9rem", alignItems: "end" }}>
            <div>
              <label htmlFor="aw-incident" className="field-label">{t("ai_incident_lbl")}</label>
              <textarea
                id="aw-incident"
                className="textarea"
                style={{ minBlockSize: "76px" }}
                value={incident}
                onChange={(e) => setIncident(e.target.value)}
                placeholder={t("ai_incident_ph")}
              />
            </div>

            <div style={{ display: "grid", gap: "0.55rem" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: "0.5rem" }}>
                <div>
                  <label htmlFor="aw-chs" className="field-label">{t("ai_chapters_lbl")}</label>
                  <input
                    id="aw-chs"
                    type="number"
                    min={1}
                    max={10}
                    className="input"
                    style={{ minBlockSize: "38px" }}
                    value={numChapters}
                    onChange={(e) => setNumChapters(Math.max(1, Math.min(10, Number(e.target.value))))}
                  />
                </div>
                <div>
                  <label htmlFor="aw-len" className="field-label">{t("ai_length_lbl")}</label>
                  <select id="aw-len" className="select" style={{ minBlockSize: "38px" }} value={storyLength} onChange={(e) => setStoryLength(e.target.value as any)}>
                    <option value="short">{t("ai_len_short")}</option>
                    <option value="medium">{t("ai_len_medium")}</option>
                    <option value="long">{t("ai_len_long")}</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="aw-style" className="field-label">{t("ai_style_lbl")}</label>
                  <select id="aw-style" className="select" style={{ minBlockSize: "38px" }} value={writingStyle} onChange={(e) => setWritingStyle(e.target.value)}>
                    {WRITING_STYLES.map((st) => (
                      <option key={st} value={st}>{st}</option>
                    ))}
                  </select>
                </div>
              </div>

              <button type="submit" className="btn btn-amber" disabled={generating}>
                <Sparkles size={16} />
                {generating ? (generationStatus || t("ai_generating")) : t("generate_story")}
              </button>
            </div>
          </form>

          {generationError && (
            <div role="alert" style={{ padding: "0.75rem", borderRadius: "10px", background: "rgba(220,38,38,0.16)", border: "1px solid rgba(248,113,113,0.45)", fontSize: "0.86rem" }}>
              <strong>Generation Issue:</strong> {generationError}
            </div>
          )}

          {/* Visual Scene Suggestions & AI Image Integration Cards */}
          {(analyzingScenes || visualScenes.length > 0 || chapters.some((c) => (c.content || "").trim().length > 40)) && (
            <div style={{ paddingTop: "0.75rem", borderTop: "1px solid var(--border-subtle)", display: "grid", gap: "0.65rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
                <div style={{ fontSize: "0.88rem", fontWeight: 700, display: "flex", alignItems: "center", gap: "0.45rem" }}>
                  <ImagePlus size={16} color="#fbbf24" />
                  <span>Scene Illustrations {characterStyleGuide ? `· Character Sheet: ${characterStyleGuide.slice(0, 90)}...` : ""}</span>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={analyzingScenes}
                  onClick={() => runVisualScenePipeline(title, chapters, characters)}
                >
                  <RefreshCw size={13} className={analyzingScenes ? "sv-spin" : ""} />{" "}
                  {analyzingScenes ? "Analyzing Story Scenes..." : "Analyze Scenes for Illustrations"}
                </button>
              </div>

              {visualScenes.length > 0 && (
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "0.75rem" }}>
                  {visualScenes.map((sc, sIdx) => (
                    <article key={sIdx} style={{ padding: "0.75rem", borderRadius: "12px", background: "var(--bg-elevated)", border: "1px solid var(--border-subtle)", display: "grid", gap: "0.45rem" }}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                        <span className="badge" style={{ fontSize: "0.68rem" }}>
                          Ch. {sc.chapter_number} · After Para {sc.insert_after_paragraph + 1}
                        </span>
                        <span style={{ fontSize: "0.75rem", color: "#fbbf24", fontWeight: 700 }}>{sc.scene_title}</span>
                      </div>
                      <p style={{ fontSize: "0.76rem", color: "var(--text-muted)", lineHeight: 1.4 }}>{sc.visual_prompt}</p>
                      {sc.image_url && (
                        <img
                          src={sc.image_url}
                          alt={sc.caption || sc.scene_title}
                          style={{ inlineSize: "100%", blockSize: "130px", objectFit: "cover", borderRadius: "8px" }}
                        />
                      )}
                      {sc.error && <p style={{ fontSize: "0.75rem", color: "#fca5a5" }}>{sc.error}</p>}
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginTop: "auto" }}>
                        {imageProviderStatus?.available && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={sc.generating}
                            onClick={() => handleSingleSceneGenerate(sIdx, Boolean(sc.image_url))}
                          >
                            <RefreshCw size={12} className={sc.generating ? "sv-spin" : ""} />{" "}
                            {sc.generating ? "Generating..." : sc.image_url ? "Regenerate" : "Generate AI"}
                          </button>
                        )}
                        <label className="btn btn-primary btn-sm" style={{ cursor: "pointer" }}>
                          <Upload size={12} /> {sc.image_url ? "Replace" : "Upload for Scene"}
                          <input
                            type="file"
                            accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                            className="visually-hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              e.target.value = "";
                              handleSceneManualUpload(sIdx, f);
                            }}
                          />
                        </label>
                        {sc.image_url && (
                          <button type="button" className="btn btn-danger btn-sm" onClick={() => handleRemoveSceneImage(sIdx)}>
                            <Trash2 size={12} />
                          </button>
                        )}
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Main Document Workspace: Collapsible Chapter Sidebar + Rich Text Editor */}
      <div className={`sv-writer-workspace ${sidebarOpen ? "" : "sidebar-collapsed"}`}>
        {sidebarOpen && (
          <aside className="sv-chapter-sidebar" aria-label="Chapter List & Management">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 style={{ fontSize: "0.95rem", fontWeight: 700 }}>Chapters ({chapters.length})</h2>
              <button type="button" className="btn btn-primary btn-sm" onClick={addBlankChapter}>
                <Plus size={14} /> {t("ai_add_chapter")}
              </button>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: "0.45rem", minInlineSize: 0 }}>
              {chapters.map((ch, idx) => {
                const isActive = idx === activeChapterIdx;
                const chWords = (ch.content || extractNarrativeTextFromHtml(ch.content_html || "")).trim().split(/\s+/).filter(Boolean).length;
                return (
                  <div
                    key={ch.id || `ch-${idx}`}
                    draggable
                    onDragStart={() => setDraggedIdx(idx)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      if (draggedIdx !== null) reorderChapter(draggedIdx, idx);
                      setDraggedIdx(null);
                    }}
                    onDragEnd={() => setDraggedIdx(null)}
                    className={`sv-chapter-item ${isActive ? "active" : ""} ${draggedIdx === idx ? "dragging" : ""}`}
                    onClick={() => setActiveChapterIdx(idx)}
                  >
                    <GripVertical size={15} color="#94a3b8" aria-hidden="true" style={{ cursor: "grab", flexShrink: 0 }} />
                    <div style={{ flex: 1, minInlineSize: 0 }}>
                      <div style={{ fontSize: "0.84rem", fontWeight: 700, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                        {idx + 1}. {ch.title || `Chapter ${idx + 1}`}
                      </div>
                      <div style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>{chWords} words</div>
                    </div>
                    <div style={{ display: "flex", gap: "0.15rem" }} onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        className="sv-tb-btn"
                        aria-label={`Move chapter ${idx + 1} up`}
                        disabled={idx === 0}
                        onClick={() => reorderChapter(idx, idx - 1)}
                      >
                        <ArrowUp size={13} />
                      </button>
                      <button
                        type="button"
                        className="sv-tb-btn"
                        aria-label={`Move chapter ${idx + 1} down`}
                        disabled={idx === chapters.length - 1}
                        onClick={() => reorderChapter(idx, idx + 1)}
                      >
                        <ArrowDown size={13} />
                      </button>
                      <button
                        type="button"
                        className="sv-tb-btn danger"
                        aria-label={`Delete chapter ${idx + 1}`}
                        onClick={() => requestDeleteChapter(idx)}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Chapter AI Actions inside Sidebar */}
            <div style={{ paddingTop: "0.65rem", borderTop: "1px solid var(--border-subtle)", display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: "0.45rem", minInlineSize: 0 }}>
              <input
                className="input"
                style={{ minBlockSize: "36px", fontSize: "0.8rem", inlineSize: "100%", minInlineSize: 0 }}
                placeholder={t("ai_regen_ph")}
                value={chapterGuidance}
                onChange={(e) => setChapterGuidance(e.target.value)}
              />
              <button type="button" className="btn btn-secondary btn-sm" disabled={chapterLoading} onClick={() => handleChapterAI("continue")}>
                <Sparkles size={13} /> {chapterLoading ? t("ai_writing") : t("ai_continue_story")}
              </button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={chapterLoading} onClick={() => handleChapterAI("regenerate")}>
                <RefreshCw size={13} /> {t("ai_regen_btn")}
              </button>
            </div>
          </aside>
        )}

        {/* Active Chapter Rich Editor Area */}
        <section style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: "0.75rem", minInlineSize: 0, maxInlineSize: "100%" }} aria-label="Chapter Rich Text Workspace">
          {activeChapter && (
            <>
              <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "0.65rem" }}>
                <input
                  aria-label="Chapter Title"
                  className="input"
                  style={{ flex: "1 1 240px", fontFamily: "var(--font-serif)", fontSize: "1.12rem", fontWeight: 700 }}
                  disabled={!canEditStory}
                  value={activeChapter.title}
                  onChange={(e) => updateChapterTitle(activeChapterIdx, e.target.value)}
                  placeholder={`Chapter ${activeChapterIdx + 1} title...`}
                />
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.65rem" }}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={!canEditStory || grammarLoading}
                    onClick={() => runGrammarCheck("grammar")}
                  >
                    <SpellCheck size={15} /> {grammarLoading ? "Checking..." : "Check Grammar with AI"}
                  </button>
                  <span style={{ fontSize: "0.8rem", color: "var(--text-muted)", display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                    <Clock size={14} />
                    {autosaveState === "saving"
                      ? "Autosaving draft..."
                      : autosaveState === "saved"
                      ? `Saved ${lastSavedAt}`
                      : autosaveState === "dirty"
                      ? "Unsaved edits..."
                      : autosaveState === "error"
                      ? "Autosave paused"
                      : "Ready"}
                  </span>
                </div>
              </div>

              <RichStoryEditor
                chapterKey={`${activeChapterIdx}-${editorRevision}`}
                storyId={editingStoryId}
                chapterNumber={activeChapterIdx + 1}
                initialHtml={activeChapter.content_html || ""}
                initialPlainText={activeChapter.content || ""}
                editable={canEditStory}
                editorApiRef={editorApiRef}
                onChange={(pl) => handleEditorChange(activeChapterIdx, pl)}
                onRegenerateAIImage={imageProviderStatus?.available ? handleRegenerateAIImage : undefined}
              />

              {/* Live Document Stats Bar */}
              <div
                className="panel"
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "0.75rem",
                  padding: "0.65rem 1rem",
                  fontSize: "0.82rem",
                  color: "var(--text-secondary)",
                }}
              >
                <div style={{ display: "flex", flexWrap: "wrap", gap: "1rem" }}>
                  <span><strong>{stats.activeWords}</strong> chapter words</span>
                  <span><strong>{stats.activeChars}</strong> characters</span>
                  <span><strong>{stats.totalWords}</strong> total story words</span>
                  <span>~<strong>{stats.readMins}</strong> {t("min_read")}</span>
                </div>
                <div style={{ color: "var(--text-muted)" }}>
                  Shortcuts: Ctrl+B · Ctrl+I · Ctrl+U · Drag &amp; Drop / Paste Images
                </div>
              </div>
            </>
          )}
        </section>
      </div>

      {/* AI Grammar Checker & Improver Preview Modal */}
      <GrammarCheckerDialog
        open={grammarOpen}
        chapterTitle={activeChapter?.title || ""}
        loading={grammarLoading}
        activeMode={grammarMode}
        error={grammarError}
        result={grammarResult}
        onRunMode={(mode) => runGrammarCheck(mode)}
        onApplyChanges={handleApplyGrammarChanges}
        onCancel={() => setGrammarOpen(false)}
      />

      {/* Delete Chapter Confirmation Dialog */}
      <dialog ref={deleteDialogRef} className="sv-dialog" closedby="any" aria-labelledby="del-ch-title">
        <div className="sv-dialog-inner" style={{ maxInlineSize: "420px" }}>
          <h2 id="del-ch-title" style={{ fontFamily: "var(--font-serif)", fontSize: "1.3rem" }}>Delete Chapter?</h2>
          <p style={{ color: "var(--text-secondary)", fontSize: "0.92rem" }}>
            Are you sure you want to delete{" "}
            <strong>
              Chapter {(confirmDeleteIdx ?? 0) + 1}: {confirmDeleteIdx !== null ? chapters[confirmDeleteIdx]?.title : ""}
            </strong>
            ? This cannot be undone once saved.
          </p>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.6rem" }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => deleteDialogRef.current?.close()}>
              {t("report_cancel")}
            </button>
            <button type="button" className="btn btn-danger btn-sm" onClick={confirmDeleteChapter}>
              <Trash2 size={14} /> Delete Chapter
            </button>
          </div>
        </div>
      </dialog>

      {/* Preview Complete Story Modal (renders formatted HTML & inline images) */}
      <dialog ref={previewDialogRef} className="sv-dialog" closedby="any" aria-labelledby="preview-title">
        <div className="sv-dialog-inner">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h1 id="preview-title" style={{ fontFamily: "var(--font-serif)", fontSize: "1.6rem" }}>
              {title || t("ai_preview_btn")}
            </h1>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => previewDialogRef.current?.close()}>
              {t("btn_close")}
            </button>
          </div>
          <p style={{ color: "var(--text-secondary)" }}>{description}</p>
          <div style={{ maxBlockSize: "62dvh", overflowY: "auto", display: "grid", gap: "1.5rem", paddingInlineEnd: "0.4rem" }}>
            {chapters.map((ch, idx) => (
              <article key={idx} className="reader-surface" data-theme="dark-navy">
                <h2 style={{ fontFamily: "var(--font-serif)", marginBottom: "0.85rem" }}>
                  {t("reader_chapter_label")} {idx + 1}: {ch.title}
                </h2>
                <RichChapterContent
                  htmlContent={ch.content_html?.trim() ? ch.content_html : plainTextToHtml(ch.content || "")}
                  plainContent={ch.content || ""}
                  chapterIdx={idx}
                  isAudioSyncedStory={false}
                  activeWord={null}
                  fontSize={18}
                />
              </article>
            ))}
          </div>
        </div>
      </dialog>

      {/* Guided Publishing Workflow Modal */}
      <dialog ref={publishDialogRef} className="sv-dialog" closedby="any" aria-labelledby="pub-title">
        <div className="sv-dialog-inner">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h1 id="pub-title" style={{ fontFamily: "var(--font-serif)", fontSize: "1.55rem" }}>
              {t("ai_pub_modal_title")}
            </h1>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => publishDialogRef.current?.close()}>
              {t("report_cancel")}
            </button>
          </div>

          <div style={{ maxBlockSize: "68dvh", overflowY: "auto", display: "grid", gap: "0.95rem", paddingInlineEnd: "0.25rem" }}>
            <div className="field-group">
              <label htmlFor="pub-story-title" className="field-label">{t("ai_pub_step1")}</label>
              <input id="pub-story-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} required />
            </div>

            <div className="field-group">
              <span className="field-label">{t("ai_pub_step2")}</span>
              <div style={{ display: "flex", alignItems: "center", gap: "1rem", flexWrap: "wrap" }}>
                {coverUrl && (
                  <img src={coverUrl} alt="Selected cover preview" style={{ inlineSize: "74px", blockSize: "100px", objectFit: "cover", borderRadius: "10px" }} />
                )}
                <label htmlFor="pub-cover-file" className="btn btn-secondary btn-sm" style={{ cursor: "pointer" }}>
                  <Upload size={15} /> {t("ai_pub_upload_cover")}
                </label>
                <input id="pub-cover-file" type="file" accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp" className="visually-hidden" onChange={(e) => handleCoverUpload(e.target.files?.[0])} />
                {coverUrl && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCoverUrl("")}>
                    {t("ai_pub_use_genre_cover")}
                  </button>
                )}
              </div>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.85rem" }}>
              <div className="field-group">
                <label htmlFor="pub-genre" className="field-label">{t("ai_pub_step3")}</label>
                <select id="pub-genre" className="select" value={genre} onChange={(e) => setGenre(e.target.value)}>
                  {genres.map((g) => (
                    <option key={g.id} value={g.name}>{tg(g.name)}</option>
                  ))}
                </select>
              </div>
              <div className="field-group">
                <label htmlFor="pub-lang" className="field-label">{t("ai_pub_step6")}</label>
                <select id="pub-lang" className="select" value={language} onChange={(e) => setLanguage(e.target.value as LanguageCode)}>
                  {(Object.keys(LANGUAGE_LABELS) as LanguageCode[]).map((code) => (
                    <option key={code} value={code}>
                      {LANGUAGE_LABELS[code].native} ({LANGUAGE_LABELS[code].name})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="field-group">
              <label htmlFor="pub-desc" className="field-label">{t("ai_pub_step4")}</label>
              <textarea id="pub-desc" className="textarea" value={description} onChange={(e) => setDescription(e.target.value)} />
              <input
                aria-label="Story keywords"
                className="input"
                placeholder="forest, mystery, lantern, adventure"
                value={tagsInput}
                onChange={(e) => setTagsInput(e.target.value)}
                style={{ marginTop: "0.4rem" }}
              />
            </div>

            <div>
              <span className="field-label">{t("ai_pub_step5")} ({chapters.length})</span>
              <div style={{ display: "grid", gap: "0.45rem", marginTop: "0.45rem" }}>
                {chapters.map((c, idx) => (
                  <div key={idx} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.5rem", padding: "0.5rem 0.75rem", borderRadius: "10px", background: "var(--bg-surface)" }}>
                    <span style={{ fontSize: "0.9rem", fontWeight: 600 }}>{t("lbl_chapter_short")} {idx + 1}: {c.title}</span>
                    <div style={{ display: "flex", gap: "0.3rem" }}>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => reorderChapter(idx, idx - 1)} disabled={idx === 0}><ArrowUp size={13} /></button>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => reorderChapter(idx, idx + 1)} disabled={idx === chapters.length - 1}><ArrowDown size={13} /></button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <button type="button" className="btn btn-amber" disabled={saving} onClick={() => persistStory("published")}>
              <BookOpen size={17} /> {saving ? t("ai_publishing") : t("ai_pub_step7")}
            </button>
          </div>
        </div>
      </dialog>
    </main>
  );
}
