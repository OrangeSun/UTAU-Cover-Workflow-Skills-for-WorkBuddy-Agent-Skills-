---
name: cover-release-compliance
description: Write accurate copyright disclosures, AI involvement statements, and Bilibili upload titles/descriptions for UTAU and cover-song videos. This skill should be used when preparing a cover upload (Bilibili, YouTube, etc.), checking whether copyright permission is needed, attributing voicebanks/SoundFonts correctly, or writing AI-assisted creation disclosures.
agent_created: true
---

# Cover Release Compliance & Platform Copywriting

Produce accurate, non-fabricated Bilibili titles, descriptions, STAFF credits, and AI/copyright disclosure documents for a cover song release.

## Non-negotiable integrity rules

1. **Never fabricate links or IDs.** Never invent a BV number, YouTube ID, or URL. If the official original-song link is unknown, insert a clear placeholder `[请填入官方原曲视频链接]` and tell the user to search the artist's official channel or label account.
2. **Never state unchecked actions as completed.** Do NOT write "已在投稿页勾选 AI 声明" in a copy-paste description before the user has actually submitted. Write factual statements about the content and put checkbox instructions in a separate checklist.
3. **Separate voice synthesis type from AI involvement.** Classic UTAU with WORLDLINE-R / conventional resampling is **traditional voice synthesis** (concatenative/parametric), NOT neural "AI singing" or RVC voice conversion. Never write "AI 合成歌声" for it. List AI-assisted steps truthfully (pitch/dyn curve assistance, MIDI arrangement, mixing/PV code generation, translation, artwork draft generation, etc.).
4. **Protect privacy in public outputs.** Never put private QQ/email addresses of voicebank creators into public repos or skills; instruct users to find official contact forms published in the voicebank readme or label official site. Read the bank's actual `readme` terms — do not apply one singer's rules to another.

## Workflow

1. Collect facts from user/project files (ask when missing or ambiguous):
   - Original song: title, original singer, lyricist, composer, arranger, source (game/anime/album), official URL (or leave placeholder).
   - Voicebank: singer name, voicebank phonation type, recording/producer credit and character designer credit **copied from the bank's readme**.
   - Artwork origin: e.g. hand-drawn by user, ChatGPT-generated draft manually edited by user, commissioned art. (Note whether AI was used.)
   - Monetization plan: non-commercial only, or planning creator incentive / charging / ads? (Affects whether voicebank commercial permission and song licensing must be obtained first.)
2. Read `references/licensing-and-ai-disclosure.md` to determine the four copyright layers and the AI declaration explanation for the user's situation.
3. Generate deliverables from templates:
   - Platform title candidates + paste-ready description + tags + upload-page checklist → base on `assets/description_template.md` (save e.g. `B站投稿文案.md`).
   - Detailed local disclosure & copyright archive → base on `assets/copyright_disclosure_template.md` (save e.g. `AI披露与版权信息.md`).
4. Verify that every `<...>` placeholder except the deliberate official-link placeholder has been replaced with real facts, and verify credits against the voicebank readme.

## Quick reference answers for users (adapt to actual license check)

- **Voicebank non-commercial cover**: often allowed with required credits and no redistribution of samples — check bank readme. Commercial monetization usually requires creator permission.
- **Self-made piano MIDI with CC BY 3.0 SoundFont**: allowed including commercial video platforms IF you credit author, link license, and state changes; no original master recording used (helps avoid master-audio fingerprint claims, but composition rights still apply).
- **Original composition lyrics/melody**: composition copyright belongs to songwriter/rightsholders. Strictly public network distribution involves reproduction/communication rights; personal non-commercial fan covers commonly follow label fan-work guidelines and platform practice, but monetization or commercial release should get permission first (label official contact form, JASRAC/NexTone, or local MCSC).
