# Licensing & AI Disclosure Reference

## 1. Four independent rights layers (do not conflate)
| Layer | Who owns it | What a UTAU cover typically does |
|---|---|---|
| Musical composition & lyrics (词曲著作权) | Songwriter/lyricist or publisher/collective society | Copying melody/lyrics into a new performance and distributing online involves reproduction & information network transmission rights |
| Original singer's performance right (表演者权) | Original singer / performers | Independent UTAU vocal synthesis does NOT copy original singer's performance (do not market as original singer's AI voice clone) |
| Master recording right (录音制作者权) | Record label | Self-arranged MIDI piano rendered via SoundFont uses NO master recording → avoids direct master-track fingerprint claims (but composition layer remains) |
| Voicebank & character rights (声库/角色规约) | Voicebank producer / voice actor / character illustrator | Governed by the voicebank's readme/terms (credit, non-redistribution, non-commercial vs commercial, derivative design rules) |

Plus sample/library licenses inside the backing track: e.g., SoundFont SF2 under **CC BY 3.0**:
`https://creativecommons.org/licenses/by/3.0/` — attribution must name creator, include license link, and note modifications ("音频经剪辑与混音处理" / "adapted and remixed"). If SF2 is CC BY-SA or CC BY-NC, honor those conditions too (check the SF2 `readme` inside the zip, not just website assumptions).

## 2. How to check permissions properly (generic workflow, no personal contacts)
1. Read every `readme.txt` / `readme_J.txt` / license file inside the voicebank zip/folder and any license URL mentioned there.
2. Original composition management lookup:
   - JASRAC works database: `https://www2.jasrac.or.jp/eJwid/` (search Japanese title)
   - NexTone works search: `https://www.nex-tone.co.jp/` or NexTone database portal
   - Label official contact page (e.g., a label's official `/contact/` page) — check official fan-work / derivative creation guidelines first (many Japanese virtual-artist labels publish non-commercial secondary-creation guidelines).
   - China Music Copyright Association (MCSC): `https://www.mcsc.com.cn/` for domestic licensing inquiries.
3. Check whether the platform (Bilibili / YouTube) has licensed music libraries for the track. Explain to users:
   - Platform music-library matching may offer licensed usage paths, but mismatched fingerprints (if an instrumental or sample got matched to original audio) should be checked.
   - Keeping non-commercial monetization off is the safest default until both voicebank commercial permission and composition rights are clear.
   - "If rightsholders object, we will promptly remove upon notice" is a courteous good-faith statement, **not** a substitute for a license — keep it alongside proper attribution, never instead of permission where permission is required.

## 3. Voice synthesis vs AI voice synthesis — precise terminology
- **Traditional UTAU (WORLD / WORLDLINE-R / resampling concatenation)**: takes recorded waveforms from a human singer's voicebank and pitch/time-shifts and crossfades them. This is classic voice synthesis, not neural deep-learning voice generation, and not voice conversion of the original singer.
- **Neural singing synthesis** (DiffSinger, SynthV AI, CeVIO AI, etc.) or **RVC/So-VITS voice conversion**: AI models involved in generating or converting timbre. Saying "使用 AI 换声" for a classic UTAU bank is wrong and can also violate voicebank trust terms.
- **AI-assisted production**: tuning curve generation, code written by an LLM assistant for mixing/PV/arrangement MIDI, machine-assisted translation, or AI-generated illustration drafts edited by the human — these ARE real AI involvement in the **production process** and should be described honestly without calling the vocal itself "AI singing".

## 4. AI content labeling rules (China & Bilibili)
- **《人工智能生成合成内容标识办法》** (issued by CAC, MIIT, MPS, NRTA; effective **2025-09-01**):
  - Article 10: when users publish AI-generated/synthesized content via online information dissemination services, they should proactively declare and use the platform's labeling function.
  - Users must not maliciously delete, alter, forge, or conceal required AI labels added by platforms.
- **Platform "AI 创作声明" nuance**: on Bilibili, the option (worded along the lines of 【该视频使用人工智能合成技术】 under 【创作声明】) applies to the **video as a whole** (visuals, cover art, text, audio), not solely the singing voice. Therefore:
  - For a classic UTAU vocal with a ChatGPT-drafted (user-edited) illustration: it is reasonable and prudent to suggest the user check that declaration, explaining clearly that checking it refers to AI technology used in the video (art draft/code assistance) and does not contradict stating "vocals use traditional UTAU synthesis, not AI singing".
  - Leave the final checkbox decision to the user; never claim on their behalf that it has already been checked.

## 5. Bilibili upload checklist best practices
- **Title**: prefer UTAU circle format `【音源名】曲名【UTAU翻唱】`. Never write "原创曲" or imply the UTAU character is the original singer of the song.
- **Original vs reprint (自制/转载)**:
  - Community norm for self-tuned, self-arranged covers is often 自制, with full original credits and official link in description; if user chooses 转载, fill the official original video URL in the source field.
  - Advise NOT checking "未经作者授权，禁止转载" on someone else's composition (user isn't the song composer).
- **Category**: 音乐区 → VOCALOID·UTAU (or 翻唱 per current uploader categories).
- **Tags**: UTAU, 歌声合成, 音源名, 原曲名, 原唱名, 翻唱 (keep tag strings concise; avoid tag spam).
- **Monetization / 创作激励**: advise leaving off when any underlying license (voicebank commercial permission or song rights) has not been secured for monetization.
