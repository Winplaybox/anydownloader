// OVD Voice: every speech-to-text landing page (route, SEO copy, which input opens first).
// mode: 'record' | 'upload' | 'link'. All pages share one tool; only the copy and default tab change.

const FILE_FAQ = [
  { q: 'Which file types can I upload?', a: 'MP3, M4A, WAV, OGG, OPUS, WEBM, AAC, FLAC, AMR, MP4, MOV, MKV and most other audio or video files, up to 200 MB and 30 minutes.' },
  { q: 'Is it free?', a: 'Yes. You can transcribe up to 20 files a day for free with no sign-up.' },
  { q: 'Is my audio kept?', a: 'No. The file is deleted from our server as soon as the transcript is ready, and the transcript itself is removed within an hour. Your history stays only in your own browser and you can delete it any time.' },
  { q: 'Which languages are supported?', a: 'Around 90 languages are detected automatically, including English, Hindi, Gujarati, Marathi, Tamil, Telugu, Bengali, Urdu, Spanish, Portuguese, French, German, Arabic, Japanese and Korean.' },
];
const AI_FAQ = { q: 'Can AI summarize or translate the transcript?', a: 'Yes. One tap gives you a summary, clean notes, action items, an email draft, a social post or a translation into another language.' };
const LINK_FAQ = [
  { q: 'Does it work with private posts?', a: 'No. Only public videos and reels can be read. For private content, download the file yourself and upload it here.' },
  { q: 'What is the maximum length?', a: 'Videos up to 30 minutes. Most reels and shorts are done in under a minute.' },
];
const RECORD_FAQ = [
  { q: 'Do I need to install an app?', a: 'No. It works in Chrome, Edge, Safari and Firefox on phone and desktop. You can also install OVD Voice to your home screen as an app.' },
  { q: 'Does it show text while I speak?', a: 'Yes, in browsers with built-in speech recognition (Chrome, Edge, Safari) you see a live preview. When you stop, OVD makes a more accurate, punctuated transcript.' },
];

const T = (path, mode, title, h1, intro, extra = {}) => ({ path, mode, title, h1, intro, ...extra });

export const TRANSCRIBE_TOOLS = [
  T('/voice-to-text', 'record', 'Voice to Text - Record and Transcribe with AI Summary',
    'Voice to text with AI summaries',
    'Tap record, speak, and get clean punctuated text in seconds. Summarize, translate or turn it into an email with one click. Free, no sign-up.',
    { group: 'Convert & Transcribe', label: 'Voice to Text', faqs: [...RECORD_FAQ, AI_FAQ, ...FILE_FAQ.slice(2)] }),
  T('/speech-to-text', 'record', 'Speech to Text Online - Free, Accurate, 90+ Languages',
    'Speech to text, free and online',
    'Speak into your microphone or upload a recording and get an accurate transcript with punctuation. Works in 90+ languages.',
    { group: 'Convert & Transcribe', label: 'Speech to Text', faqs: [...RECORD_FAQ, ...FILE_FAQ] }),
  T('/mp3-to-text', 'upload', 'Convert MP3 to Text Online - Free MP3 Transcription',
    'Convert MP3 to text',
    'Upload an MP3 file and get a clean text transcript with timestamps. Export as TXT, Word, SRT or VTT.',
    { group: 'Convert & Transcribe', label: 'MP3 to Text', accept: 'audio/mpeg,.mp3', faqs: [...FILE_FAQ, AI_FAQ] }),
  T('/video-to-text', 'upload', 'Convert Video to Text - Free Video Transcription Online',
    'Convert video to text',
    'Upload an MP4, MOV or WEBM video and get the spoken words as text, plus SRT and VTT subtitles.',
    { group: 'Convert & Transcribe', label: 'Video to Text', accept: 'video/*', faqs: [...FILE_FAQ, AI_FAQ] }),
  T('/audio-to-text', 'upload', 'Transcribe Audio to Text - Free Online Audio Transcription',
    'Transcribe audio to text',
    'Turn any recording into text: interviews, podcasts, calls and voice notes. Accurate, punctuated and free.',
    { group: 'Convert & Transcribe', label: 'Audio to Text', faqs: [...FILE_FAQ, AI_FAQ] }),
  T('/m4a-to-text', 'upload', 'Convert M4A to Text - iPhone Voice Memo Transcription',
    'Convert M4A to text',
    'Upload M4A recordings from iPhone Voice Memos, WhatsApp or any recorder and get the transcript in seconds.',
    { group: 'Convert & Transcribe', label: 'M4A to Text', accept: 'audio/mp4,audio/x-m4a,.m4a', faqs: [...FILE_FAQ, AI_FAQ] }),
  T('/audio-to-word', 'upload', 'Convert Audio to Word Document (DOCX) - Free',
    'Convert audio to a Word document',
    'Upload audio or video and download the transcript as a ready-to-edit Word (.docx) file.',
    { group: 'Convert & Transcribe', label: 'Audio to Word', faqs: [{ q: 'How do I get a Word file?', a: 'When the transcript is ready, tap "Word" in the export bar. You get a .docx file that opens in Microsoft Word, Google Docs and Pages.' }, ...FILE_FAQ] }),
  T('/meeting-transcription', 'record', 'Transcribe Meetings - Free AI Meeting Notes and Summary',
    'Meeting transcription with AI notes',
    'Record a meeting or upload the recording and get a transcript, summary, decisions and action items in one click.',
    { group: 'Convert & Transcribe', label: 'Transcribe Meetings', faqs: [{ q: 'Can I get action items?', a: 'Yes. Tap "Action items" after transcribing to get decisions, tasks and open questions.' }, { q: 'How do I transcribe a Zoom, Google Meet or Teams call?', a: 'Download the meeting recording (MP4 or M4A) and upload it here, or record the meeting audio directly with the Record tab.' }, ...FILE_FAQ] }),
  T('/voice-memo-to-text', 'record', 'Voice Memo to Text - Transcribe Voice Notes Instantly',
    'Voice memo to text',
    'Record a quick voice note or upload a memo and get it as text you can copy, share or summarize.',
    { group: 'Convert & Transcribe', label: 'Voice Memo Transcribe', faqs: [...RECORD_FAQ, ...FILE_FAQ] }),
  T('/teams-meeting-transcript', 'upload', 'How to Get the Meeting Transcript from Microsoft Teams',
    'Get a transcript of a Teams meeting',
    'Teams only creates transcripts on some plans. Download the meeting recording from Teams or OneDrive, upload it here, and get the full transcript plus AI meeting notes.',
    { group: 'Convert & Transcribe', label: 'Teams Meeting Transcript', steps: [
      ['Open the recording', 'In Teams, open the meeting chat and click the recording. It opens in Stream or OneDrive.'],
      ['Download it', 'Click Download to save the MP4 file.'],
      ['Upload it here', 'Drop the file into the box above and get the transcript, summary and action items.'],
    ], faqs: [{ q: 'Why is there no transcript in Teams?', a: 'Transcription must be turned on by the organizer and is not available on every Microsoft 365 plan. Uploading the recording here works for any meeting you have a recording of.' }, ...FILE_FAQ] }),
  T('/lecture-transcription', 'record', 'Transcribe Lectures - Free Lecture to Text and Notes',
    'Lecture transcription and study notes',
    'Record a class or upload the lecture recording and get the transcript plus organised notes for revision.',
    { group: 'Education', label: 'Transcribe Lectures', faqs: [{ q: 'Can it make study notes?', a: 'Yes. Tap "Notes" after transcribing to get headings and bullet points.' }, ...RECORD_FAQ, ...FILE_FAQ] }),
  T('/youtube-to-text', 'link', 'Transcribe YouTube Video to Text - Free YouTube Transcript',
    'YouTube video to text',
    'Paste a YouTube link and get the full transcript with timestamps. Summarize long videos with AI in one click.',
    { group: 'YouTube', label: 'YouTube Video to Text', placeholder: 'https://www.youtube.com/watch?v=...', faqs: [...LINK_FAQ, AI_FAQ, FILE_FAQ[3]] }),
  T('/instagram-reel-to-text', 'link', 'Instagram Reel to Text Transcription - Free Online',
    'Instagram Reel to text',
    'Paste any public Instagram Reel link and get an accurate transcript in seconds. Copy it, download it or turn it into a caption.',
    { group: 'Instagram', label: 'Instagram Reel to Text', placeholder: 'https://www.instagram.com/reel/...', faqs: [{ q: 'How do I copy a Reel link?', a: 'Open the Reel, tap the share (paper plane) icon and choose Copy link, then paste it above.' }, ...LINK_FAQ, AI_FAQ] }),
  T('/instagram-video-transcript', 'link', 'Transcribe Instagram Video to Text - Free',
    'Transcribe Instagram videos',
    'Get the text of any public Instagram video or Reel. Great for captions, subtitles and repurposing content.',
    { group: 'Instagram', label: 'Transcribe Instagram Video', placeholder: 'https://www.instagram.com/p/...', faqs: [...LINK_FAQ, AI_FAQ, FILE_FAQ[3]] }),
  T('/translate-voice-message', 'upload', 'Translate Voice Message - Voice Note Translator',
    'Translate a voice message',
    'Upload a voice message in any language, get the transcript, and translate it into English, Hindi or 40+ other languages.',
    { group: 'Messaging', label: 'Translate Voice Message', faqs: [{ q: 'Which languages can I translate to?', a: 'English, Hindi, Gujarati, Marathi, Tamil, Telugu, Bengali, Urdu, Spanish, French, German, Arabic, Portuguese, Russian, Japanese, Korean, Chinese and more.' }, ...FILE_FAQ] }),
  T('/whatsapp-voice-to-text', 'upload', 'WhatsApp Voice to Text Transcription - Free',
    'WhatsApp voice note to text',
    'Share or upload a WhatsApp voice note (.opus) and read it as text. Translate it if it is in another language.',
    { group: 'Messaging', label: 'WhatsApp Voice to Text', steps: [
      ['Save or share the voice note', 'On Android, long-press the voice note, tap Share and pick OVD Voice (after installing the app). On iPhone, tap Share > Save to Files.'],
      ['Upload it', 'Choose the .opus or .m4a file in the box above.'],
      ['Read or translate', 'Get the text in seconds, then translate or summarize it.'],
    ], faqs: FILE_FAQ }),
  T('/telegram-voice-to-text', 'upload', 'Telegram Voice to Text Transcription - Free',
    'Telegram voice message to text',
    'Upload a Telegram voice message (.ogg or .oga) and get the text instantly, in any language.',
    { group: 'Messaging', label: 'Telegram Voice to Text', steps: [
      ['Save the voice message', 'In Telegram Desktop right-click the message and choose Save As. On Android tap the three dots > Save to Downloads, or Share to OVD Voice.'],
      ['Upload it', 'Choose the .ogg file in the box above.'],
      ['Read or translate', 'Copy the text or translate it into your language.'],
    ], faqs: FILE_FAQ }),
];

export const TRANSCRIBE_GROUPS = [...new Set(TRANSCRIBE_TOOLS.map((t) => t.group))];

export const TRANSCRIBE_REDIRECTS = {
  '/transcribe': '/voice-to-text',
  '/voice': '/voice-to-text',
  '/ovd-voice': '/voice-to-text',
  '/youtube-transcript': '/youtube-to-text',
  '/instagram-transcript': '/instagram-reel-to-text',
  '/transcribe-meetings': '/meeting-transcription',
};

export const TRANSLATE_LANGUAGES = ['English', 'Hindi', 'Gujarati', 'Marathi', 'Bengali', 'Tamil', 'Telugu', 'Kannada',
  'Malayalam', 'Punjabi', 'Urdu', 'Spanish', 'French', 'German', 'Portuguese', 'Italian', 'Russian', 'Arabic', 'Turkish',
  'Indonesian', 'Japanese', 'Korean', 'Chinese (Simplified)', 'Thai', 'Vietnamese', 'Dutch', 'Polish'];

export const SPOKEN_LANGUAGES = [['auto', 'Detect automatically'], ['en', 'English'], ['hi', 'Hindi'], ['gu', 'Gujarati'],
  ['mr', 'Marathi'], ['bn', 'Bengali'], ['ta', 'Tamil'], ['te', 'Telugu'], ['kn', 'Kannada'], ['ml', 'Malayalam'],
  ['pa', 'Punjabi'], ['ur', 'Urdu'], ['es', 'Spanish'], ['fr', 'French'], ['de', 'German'], ['pt', 'Portuguese'],
  ['it', 'Italian'], ['ru', 'Russian'], ['ar', 'Arabic'], ['tr', 'Turkish'], ['id', 'Indonesian'], ['ja', 'Japanese'],
  ['ko', 'Korean'], ['zh', 'Chinese'], ['th', 'Thai'], ['vi', 'Vietnamese'], ['nl', 'Dutch'], ['pl', 'Polish']];
