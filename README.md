# StoryVerse AI

**AI-Powered Multilingual Storytelling Platform** supporting **Tamil (`ta`)**, **English (`en`)**, **Hindi (`hi`)**, **Telugu (`te`)**, and **Malayalam (`ml`)**.

## Features Implemented
- **Authentication & Role-Based Access**: Login, Signup (Reader, Writer, Author, Content Creator), Forgot/Reset Password, Profile Setup, Avatar Upload, and Admin governance.
- **Home & Genre Navigation**: 18 scrollable literary genres, Featured, Trending, Recently Published, Most Popular, Personalized Recommendations, Continue Reading, New Authors, and Latest AI Stories.
- **Semantic Discover & Search**: Search by title, author, genre, keywords, and natural-language queries powered by TF-IDF + character n-gram similarity, with multi-criteria filters and sorting.
- **AI Writer**: Incident-to-story generation (Title, Description, Characters, Beginning, Conflict, Climax, Ending, Chapters), chapter editing/regeneration/continuation, Draft saving, Story preview, and 7-step Publish workflow with cover upload or SVG cover generation.
- **AI Story Studio**: 10 creative tools (Story, Plot, Character, Character Background, Continuation, Chapter, Story Idea, Improvement, Dialogue, Ending) + Studio Notebook + AI Provider configuration (Local Ollama `qwen3.5:4b` out-of-the-box, Google Gemini, or OpenAI-compatible APIs).
- **Story Reading Experience**: Adjustable font size, 4 reading themes, automatic reading progress persistence, bookmark, like, comments with comment likes, star ratings/reviews, feedback tags, share, follow authors, content reporting, and explicit on-demand chapter translation.
- **Audio Stories**: Real multilingual neural Text-to-Speech (`edge-tts` with offline Windows SAPI fallback), persistent bottom audio player dock, chapter-wise playback, speed control (`0.75x`–`2.0x`), voice selector per language, and saved listening resume history.
- **Author Profiles & Collections**: Public profiles, follower counts, collections, popular/recent stories, activity stream, and story management.
- **Admin Dashboard**: Platform analytics, user/role moderation, story & AI story management, genre management, report resolution, and reader feedback queue.

## Quick Start

### 1. Run Backend API (FastAPI + SQLite)
```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Run Frontend (Vite Dev Server) or Serve Built Bundle
In development:
```powershell
cd frontend
npm run dev
```
Or simply open `http://127.0.0.1:8000` directly when `frontend/dist` is built (`npm run build`), because FastAPI serves the production SPA automatically!

## Seeded Test Accounts
- **Admin**: `admin@storyverse.ai` / `Admin@123`
- **Author**: `meera@storyverse.ai` / `Story@123`
- **Content Creator**: `kavya@storyverse.ai` / `Story@123`
- **Reader**: `reader@storyverse.ai` / `Story@123`
