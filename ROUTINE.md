# Daily digest job

Instructions for the scheduled Claude Code routine that fills this site. It runs unattended every day at about 03:30 KST (inside the owner's overnight usage window, so it must finish well before 04:00 KST): do not ask questions, make reasonable choices and proceed. Never invent details you did not read.

The routine's sandbox can reach GitHub but not the paper and news sites. So a GitHub Actions workflow (`.github/workflows/collect.yml`, running `scripts/collect.py`, scheduled at 02:23 KST) downloads everything first and force-pushes it to the `raw` branch. This job reads only those files: **do not use WebFetch, WebSearch or curl** for the sources below.

## 0. Setup

- `TODAY=$(TZ=Asia/Seoul date +%F)`
- `python3 scripts/publish_day.py seen --today $TODAY` → `ids` already published (skip these) and `recentKeywords` (reuse these exact spellings when a theme recurs).
- `python3 scripts/publish_day.py study --today $TODAY` → today's study unit (section 3b).
- Get the raw files: `git fetch origin raw && rm -rf /tmp/raw && mkdir -p /tmp/raw && git archive origin/raw | tar -x -C /tmp/raw`
- Check `/tmp/raw/manifest.json`: `date` must be `$TODAY`. GitHub often starts the scheduled collection late, so if it is older, start the collection yourself and wait for it:
  1. `git push -f origin "$(git commit-tree 'HEAD^{tree}' -p HEAD -m "collect request $TODAY"):refs/heads/claude/collect-request"` (an empty commit on that branch starts the workflow; it changes nothing in your checkout).
  2. Every 60 seconds, for up to 20 minutes: `git fetch -q origin raw` and read `git show origin/raw:manifest.json`. As soon as `date` is `$TODAY`, extract it again with the `git archive` command above and continue. Collection itself takes about 2 minutes.
  3. If it is still not today's after 20 minutes, stop: write and publish nothing, and report "raw data missing for $TODAY".
- `manifest.json` → `status` holds `"ok"` or an error per source key. Every key that is not `"ok"` goes into the day file's `failed`.

## 1. Collect

The site shows each platform on its own tab: the top 5 papers / top 10 news per platform, with the rest behind "더보기". News is collected **per platform**, walking down each list and skipping every id in `seen` until you have the target number of new items (or the list runs out). Papers are a short selection across all lists, built around the owner's two interests (spatial AI and robotics): walk the lists below as candidates and pick by the **paper budget** in section 2. The raw files mark items that were already published with `"seen": true`; skip those too.

| key | raw file and list | take (new items only) |
|---|---|---|
| `alphaxiv` | `papers.json` → `lists.alphaxiv` (alphaXiv front page, trending order) | candidates, see "Paper budget" in section 2 |
| `hf` | `papers.json` → `lists.hf` (HF Daily Papers, already sorted by `upvotes`) | candidates, see "Paper budget" in section 2 |
| `hftrend` | `papers.json` → `lists.hftrend` (HF Trending order, with `githubStars`; many overlap with `hf`/`alphaxiv`, which is fine) | candidates, see "Paper budget" in section 2 |
| `arxiv` | `papers.json` → `lists.arxiv` (new cs.RO submissions), `lists.arxivCross` (papers of other categories cross-listed to cs.RO) and `lists.arxivCv` (new cs.CV submissions whose title or abstract matched a spatial-AI keyword). Rows with `"spatial": true` matched that keyword filter: a hint for where to look, not a decision | spatial-AI picks and robotics fill, see "Spatial AI lane" and "Robotics lane" in section 2 |
| `geeknews` | `news.json` → `geeknews` (front pages 1–2, in page order) | up to 15 AI/ML items |
| `hn` | `news.json` → `hn` (top 60 stories, in page order, with `points`) | up to 15 AI/ML stories |
| `openai` `anthropic` `deepmind` `google` `nvidia` `meta` | `news.json` → the key (posts from the last 3 days, newest first) | AI/ML posts (up to 15 each); for `nvidia` only research or technical posts, skip marketing, gaming, partner promos and event recaps |

A source missing from the file, or with an empty list, simply yields nothing.

News is AI/ML only: LLMs, agents, vision, multimodal, robotics, RL, AI infra/tools, major AI industry news.

## 2. Rank

- One item per paper (dedupe by arXiv id) and per story. A paper on both alphaXiv and HF, or a story on both GeekNews and HN, is **one** item whose `sources` lists both platforms; put the other platform's link in `altUrl` (papers) or `discussUrl` (news).
- News on more than one platform also gets `sourceUrls`: the item's own page on each platform in `sources`, e.g. `{"hn": "https://news.ycombinator.com/item?id=41234567", "geeknews": "https://news.hada.io/topic?id=34500", "openai": "https://openai.com/index/…"}`. The site turns each platform name into a link with it. Papers and single-platform news do not need it (the links are derived from the id and `url`).
- A company-blog post that is also on GeekNews or HN is one item too: `sources` lists the blog and the site(s), `url` is the blog post, `discussUrl` the discussion page.
- `ranks`: the item's position on each platform it came from, e.g. `{"hf": 2, "alphaxiv": 7}` (HF by upvotes, alphaXiv/HF Trending by trending order, GeekNews/HN by page order, blogs newest first). The publish script renumbers them 1..n per platform, so only the order matters.
- `rank`: overall importance within papers and within news (1 = most important). The top 5 papers and top 10 news are the "전체" headline view:
  - Papers: prefer papers on more than one list, then HF upvotes / alphaXiv rank / HF Trending order, for all lanes alike; spatial-AI and robotics picks from the arXiv lists have no popularity signal, so order them among themselves by your preference and interleave them with the rest. The top 5 hold at least 2 spatial-AI papers and at least 2 robotics papers when the day has that many (the publish script moves the best-ranked ones up if you leave fewer there).
  - News: in the top 10, at most 4 company-blog posts (OpenAI, Anthropic, DeepMind, Google Research, Meta, NVIDIA; prefer model/research announcements); fill the rest from GeekNews and HN by relevance and points. Rank everything else after the top 10.
- Award-winning robotics conference papers live in the separate, hand-curated `data/conferences/` files; the daily job never touches them.

**Paper budget** (at most **14 papers a day**; the owner works on SLAM / spatial AI, also reads robotics, and is not interested in LLM agents)

- **Spatial AI lane: up to 4**, chosen first and independent of the other lanes. See "Spatial AI lane" below.

- **Robotics lane: up to 6** (robotics other than spatial AI), of which **2 slots are reserved for arXiv-only picks** so papers without a popularity signal are not crowded out. Take robotics papers on alphaXiv, HF and HF Trending that have an entry in `papers` (best-ranked first, up to 4), then pick up to 2 from `lists.arxiv` / `lists.arxivCross` as described in "Robotics lane" below. Slots left unused go to the other source: more popular-list papers when fewer than 2 arXiv papers qualify, more arXiv papers when the popular lists have fewer than 4.
- **Other papers (`"trending"` lane): up to 4**, and only papers that are on two or more of alphaXiv / HF / HF Trending, or have at least 30 HF upvotes. Among those, take the best-ranked by the "Papers" order above.
- **Skip LLM-agent papers entirely** in the other-papers lane: agent frameworks and harnesses, multi-agent systems, coding / web / computer-use / tool-use agents, agent memory or skills, agent benchmarks, and RL or self-improvement methods aimed at LLM agents. Judge from the abstract. Embodied agents acting in the physical world are robotics, not this.
- Do not pad. On a day with fewer qualifying papers, publish fewer.

**Spatial AI lane** (the site shows these under a "SLAM·Spatial" chip, whichever list they came from)

- A paper gets `"lane": "spatial"` when its main contribution is one of:
  - SLAM and state estimation: LiDAR / visual / radar / inertial / legged odometry, sensor fusion, degeneracy handling, localization and place recognition, bundle adjustment, factor-graph and other back-end optimization, calibration, point-cloud or cross-modal registration.
  - Feed-forward 3D reconstruction and visual geometry foundation models (DUSt3R / VGGT-style), especially when used for SLAM, streaming or long-sequence reconstruction, or metric scale.
  - Gaussian-splatting or neural mapping for robots: real-time or incremental mapping, GS-SLAM, loop closure, surface reconstruction for mapping.
  - 3D scene graphs, open-vocabulary and semantic mapping, spatial / spatio-temporal memory, change detection and long-term mapping.
  - Navigation built on such maps or on world models: visual and vision-language navigation, off-road and legged navigation, exploration and path planning in unknown space.
- Not this lane: object-level 3D generation, novel-view synthesis or avatars with no mapping or localization use, 2D scene-graph generation, remote-sensing change detection, driving perception that is only detection or segmentation. Manipulation, VLA and locomotion-control papers belong to the robotics lane.
- Candidates, in this order: spatial-AI papers on alphaXiv, HF and HF Trending (rare), then `lists.arxiv`, `lists.arxivCross` and `lists.arxivCv` (skip ids in `seen`; start with the rows marked `"spatial": true`, but a row without the mark can qualify and a marked row can fail). Read the abstract of every candidate before choosing.
- Pick up to 4 by reading the abstracts: prefer real-world or real-robot evaluation, released code or datasets, methods that hold up at scale or in hard conditions (degenerate geometry, long sequences, dynamic scenes), and clear, general contributions over narrow incremental ones. Do not pick on author or lab names you cannot verify from the abstract. Fewer is fine; do not pad.
- A pick from the arXiv lists has `"source": "arxiv"`, `"sources": ["arxiv"]`, `"ranks": {"arxiv": n}`, no `score`, and `"scoreLabel"` naming its primary category: `"arXiv cs.RO"` or `"arXiv cs.CV"`.
- Keywords: use these exact spellings when they fit, so the lane stays searchable: `SLAM`, `State Estimation`, `LiDAR`, `3D Reconstruction`, `Gaussian Splatting`, `Scene Graph`, `Spatial Memory`, `Localization`, `Navigation`.

**Robotics lane** (the site shows these under a "로보틱스" chip, whichever list they came from)

- Every paper gets `"lane"`: `"spatial"` as defined above; else `"robotics"` when its subject is robotics — arXiv primary category cs.RO, or robot learning, manipulation, locomotion, humanoids, VLA / embodied agents acting in the physical world, autonomous driving — otherwise `"trending"`. Decide from the abstract, not from the title alone.
- Aim for **up to 6 robotics papers a day: up to 4 from alphaXiv, HF and HF Trending, and up to 2 from `lists.arxiv` and `lists.arxivCross`** (skip ids in `seen`, the day's spatial-AI picks and papers already taken from the popular lists). Always read the arXiv candidates, even on a day when the popular lists alone have 6 or more robotics papers: the 2 arXiv slots exist so a strong paper that only appeared on arXiv still gets in. Take arXiv papers only when they clearly meet the bar below; if fewer than 2 do, give the free slots to the next popular-list robotics papers. If the popular lists have fewer than 4, fill the rest from arXiv as well (up to 6 in total). Fewer is fine.
- These lists have no popularity signal, so pick by reading the abstracts: prefer real-robot experiments over simulation-only results, new datasets/benchmarks or open-sourced systems, and clear, general contributions over narrow incremental ones. Do not pick on author or lab names you cannot verify from the abstract.
- A fill paper has `"source": "arxiv"`, `"sources": ["arxiv"]`, `"ranks": {"arxiv": n}` (your order of preference among all the day's arXiv picks, spatial ones included), `"scoreLabel": "arXiv cs.RO"` and no `score`.

## 3. Read and summarize (Korean, keep technical terms in English where natural)

Every collected item gets a summary, not only the top ones.

- Paper: `papers.json` → `papers.<arxivId>` holds `title`, `abstract`, `published` (v1 submission), `primaryCategory`, `subjects`, `comments` and `authors`. Summarize from the abstract. `image` is the first figure of the arXiv HTML version, already absolute: copy it as `image`, and omit `image` when it is null (the page then falls back to the HF thumbnail, or shows no figure). A paper without an entry in `papers` was not fetched in detail; pick another one.
- Paper code: when the paper's code is public, set `codeUrl` to the repository (`https://github.com/<owner>/<repo>`, GitHub or GitLab only) and `codeStars` to its star count if known. Take them from `githubRepo` / `githubStars` in the paper's entry, or from a repository URL written in the abstract or `comments`. Leave both out when no repository is stated; never guess a URL, and do not use project pages or "code coming soon" notes.
- News: summarize from the item's `text` (the article, the GeekNews topic page or the HN post) and `summary` (the RSS text for blogs, the front-page excerpt for GeekNews). When `text` is null the page could not be read: summarize from the title, `summary` and the GeekNews topic of the same story if there is one, using only facts stated there, or skip the item if that is too thin.
- `keywords` per item: 1–3 short English terms, reusing `recentKeywords` spellings when they fit.
- Day `keywords`: write `[]`. The site no longer shows a daily keyword summary; its word cloud is built from the items' own `keywords`, so make those consistent (same spelling for the same theme).

**`published`: when the item was originally posted** (the site shows "N시간 전 / N일 전" and the full date). ISO 8601 with a timezone offset, or `YYYY-MM-DD` when the source gives only a date. Never guess a time you did not read.

| item | where the time comes from |
|---|---|
| paper | `published` in the paper's entry (arXiv v1 submission) |
| news | `published` in the item (HN post time, GeekNews topic time, RSS `pubDate`, or the date printed on the post, e.g. Anthropic's `YYYY-MM-DD`) |

For a story on both GeekNews and HN, use the time of the platform in `source`.

## 3b. Study unit: one concept and one classic paper

Besides the news, the site teaches one fundamental a day from a fixed curriculum, `data/study/curriculum.json` (verified titles, authors and links; the routine never edits it). Each unit pairs an **essential concept** with a **classic paper** built on it.

- `python3 scripts/publish_day.py study --today $TODAY` → `next` is today's unit (`null` when the curriculum is finished: then leave `study` out of the day file). Always take exactly this unit; do not skip or reorder.
- `/tmp/raw/study.json` → `unit` is the same unit with `classic.abstract` added when the paper is on arXiv. Use it only if `unit.id` matches `next.id`.
- Write in Korean, for a graduate student who works on SLAM and reads robotics; keep standard terms in English. Explain from well-established textbook knowledge. No benchmark numbers, dates or claims you cannot back: for the classic paper, figures come only from `classic.abstract`; without an abstract, describe the problem, the idea and its influence, and no numbers.
- **Concept**:
  - `oneLine`: what the concept is, in one sentence.
  - `bullets` (3–4, labels `직관`, `핵심`, `주의`, and `연결` when useful):
    - `직관`: the picture to keep in mind.
    - `핵심`: how it works, step by step in prose.
    - `주의`: a common pitfall or misconception.
    - `연결`: where it shows up in today's papers, or in the classic paper.
  - `formulas` (1–3): `{"expr": "…", "note": "…"}`, written in plain Unicode math the browser can show without a renderer, e.g. `x̂ₖ = x̂ₖ⁻ + Kₖ(zₖ − Hₖx̂ₖ⁻)`, `p ≃ K [R | t] P`. `note` defines the symbols.
  - `related`: ids of today's papers (`p-…`) that actually rely on the concept, judged from their abstracts. Empty when none does; do not stretch.
- **Classic**:
  - `oneLine`: why the paper matters.
  - `bullets` (3–4, labels `문제`, `방법`, `의의`, and `읽는 팁` when useful). `읽는 팁` says which section or figure to read first.
- Titles, authors, links and references are copied from the curriculum by the publish script; do not write them.

## 4. Write `data/days/$TODAY.json`

Replace the file if it already exists. Shape:

```json
{
  "date": "2026-09-30",
  "keywords": [],
  "failed": [],
  "items": [
    {
      "id": "p-2609.38172",
      "kind": "paper",
      "source": "hf",
      "sources": ["hf", "alphaxiv"],
      "ranks": {"hf": 1, "alphaxiv": 3},
      "lane": "trending",
      "rank": 1,
      "published": "2026-09-28T17:59:59Z",
      "title": "Original English title",
      "url": "https://arxiv.org/abs/2609.38172",
      "image": "https://arxiv.org/html/2609.38172v1/x1.png",
      "figureUrl": "https://arxiv.org/html/2609.38172",
      "altUrl": "https://www.alphaxiv.org/abs/2609.38172",
      "codeUrl": "https://github.com/owner/repo",
      "codeStars": 1234,
      "score": 44,
      "scoreLabel": "HF 44▲ · alphaXiv #3",
      "oneLine": "한 줄 요약",
      "bullets": [{"label": "문제", "text": "…"}, {"label": "방법", "text": "…"}, {"label": "결과", "text": "…"}],
      "keywords": ["Humanoid", "World Model"]
    },
    {
      "id": "hn-41234567",
      "kind": "news",
      "source": "hn",
      "sources": ["hn"],
      "ranks": {"hn": 4},
      "rank": 1,
      "published": "2026-09-29T21:14:03Z",
      "title": "Story title as posted",
      "url": "https://original-article.example/…",
      "discussUrl": "https://news.ycombinator.com/item?id=41234567",
      "score": 844,
      "scoreLabel": "844P",
      "oneLine": "한 줄 요약",
      "bullets": [{"label": "", "text": "왜 중요한지 1~2줄"}],
      "keywords": ["Open Weights"]
    }
  ],
  "study": {
    "unit": "s01",
    "concept": {
      "oneLine": "한 줄 정의",
      "bullets": [{"label": "직관", "text": "…"}, {"label": "핵심", "text": "…"}, {"label": "주의", "text": "…"}, {"label": "연결", "text": "…"}],
      "formulas": [{"expr": "p ≃ K [R | t] P", "note": "K: 내부 파라미터, [R | t]: 외부 파라미터, P: 3D 점"}],
      "related": ["p-2609.38172"]
    },
    "classic": {
      "oneLine": "왜 중요한 논문인지 한 줄",
      "bullets": [{"label": "문제", "text": "…"}, {"label": "방법", "text": "…"}, {"label": "의의", "text": "…"}, {"label": "읽는 팁", "text": "…"}]
    }
  }
}
```

- ids: papers `p-<arxivId>` (no version suffix), GeekNews `gn-<topicId>`, HN `hn-<itemId>`, blogs `openai-<slug>` / `anthropic-<slug>` / `deepmind-<slug>` / `google-<slug>` / `meta-<slug>` / `nvidia-<slug>` (lowercase URL slug).
- Paper `source` is the main list it came from (`alphaxiv`, `hf`, `hftrend`, or `arxiv` for a pick from the arXiv lists); `sources` lists every list it appeared on.
- News `bullets`: 1–2 items with an empty `label`.
- All URLs must be https.

## 4b. GitHub dashboard: `data/github/trending.json`

The site's GitHub tab is a dashboard, not part of the daily digest: one file holding the **current** trending AI/ML repositories, replaced on every run. It is not checked against `seen`, so a repository that trends again simply shows up again, and repositories never go into the day file.

1. `github.json` → `lists.daily`, `lists.weekly`, `lists.monthly` are the three trending pages in page order, each row with `repo`, `description`, `language`, `stars` and `gained` (stars gained in that period). From each take, in order, up to 15 AI/ML repositories (models, agents and agent tooling, LLM tools, ML libraries, AI learning material); skip everything else.
2. Read the existing `data/github/trending.json` first. For a repository already in it (same `owner/repo`, case-insensitive) reuse its `oneLine`, `bullets`, `keywords` and `created`, and only refresh the numbers.
3. For a new repository, `github.json` → `repos.<owner/repo>` holds `readme` (the start of the README), `topics` and `created`. Write `oneLine` (Korean, what it is), 1–2 `bullets` (Korean, plain strings, only facts from the README), 1–3 `keywords` (reuse `recentKeywords` spellings and the ones already in the file), and copy `created`.
4. Write the file with one entry per repository; `periods` holds each list it is on:

```json
{
  "repos": [
    {
      "repo": "owner/name",
      "description": "The repository's own description, as shown on GitHub",
      "language": "Python",
      "stars": 50649,
      "periods": {"daily": {"rank": 2, "gained": 3483}, "weekly": {"rank": 4, "gained": 15186}},
      "created": "2026-04-09T21:40:26Z",
      "oneLine": "한 줄 요약",
      "bullets": ["README에 적힌 사실 1", "README에 적힌 사실 2"],
      "keywords": ["Coding Agents"]
    }
  ]
}
```

5. `python3 scripts/publish_day.py github data/github/trending.json` — it validates, renumbers the ranks 1..15 per period and stamps `updated`. Fix what it reports and run it again.

If `manifest.json` → `status.github` is not `"ok"`, leave the existing file untouched (`github` is already in `failed` from step 0).

## 5. Publish

1. `python3 scripts/publish_day.py publish data/days/$TODAY.json` — it validates, drops already-published ids, checks the study unit and fills in its titles and links from the curriculum, keeps at most 14 papers / 80 news, makes sure up to 2 spatial-AI and 2 robotics papers are in the top 5, renumbers `rank` and per-platform `ranks`, and rebuilds `data/index.json` and `feed.xml`. Fix anything it reports as an error and run it again; fix `missing published` warnings when the time can be read. Keep its JSON output for the final response.
2. `git add data feed.xml && git commit -m "digest: $TODAY"` and push to `main`. If the push is rejected, pull with rebase and push again once.

## 6. Finish

Do not send any notification (Slack or otherwise), even if the routine prompt mentions one.

Final response: one line with paper/news counts, the study unit id (`study`), per-platform counts (`perSource`), GitHub dashboard counts (`perPeriod`), dropped duplicates, failed sources, and whether the push succeeded.
