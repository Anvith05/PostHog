export const NICHES = {
  finance:      { label: "Finance",      emoji: "₹", palette: [18, 38, 72],  accent: "#F5B544", voice: "en-IN-NeerjaNeural",
                  ideas: ["How index funds work for beginners", "Why inflation quietly eats your savings", "Emergency fund or invest first?", "How compound interest beats salary hikes"] },
  technology:   { label: "Technology",   emoji: "⚙", palette: [14, 54, 62],  accent: "#3EC6B8", voice: "en-US-ChristopherNeural",
                  ideas: ["What happens when you send a WhatsApp message", "How GPS works without internet", "Why your phone slows down over time"] },
  science:      { label: "Science",      emoji: "◉", palette: [22, 62, 44],  accent: "#8BD450", voice: "en-US-AvaNeural",
                  ideas: ["Why is the sky blue and sunsets red?", "What your brain does at 3 a.m. while you sleep", "How vaccines train your immune system"] },
  history:      { label: "History",      emoji: "⬢", palette: [64, 40, 20],  accent: "#E8A15C", voice: "en-GB-SoniaNeural",
                  ideas: ["The day the printing press changed reading", "Why Roman roads still shape Europe today"] },
  productivity: { label: "Productivity", emoji: "✦", palette: [50, 34, 74],  accent: "#B79CFF", voice: "en-IN-PrabhatNeural",
                  ideas: ["Why rereading notes fails — and retrieval works", "Plan your week in 20 minutes, without over-planning"] },
};

export const VOICES = {
  "en-US-AndrewNeural": "Andrew · Documentary narrator · Male ★ most natural",
  "en-IN-NeerjaNeural": "Neerja · Indian English · Female",
  "en-IN-PrabhatNeural": "Prabhat · Indian English · Male",
  "en-US-AvaNeural": "Ava · US English · Female",
  "en-US-JennyNeural": "Jenny · US English · Female",
  "en-US-ChristopherNeural": "Christopher · US English · Male",
  "en-GB-SoniaNeural": "Sonia · British · Female",
  "en-GB-RyanNeural": "Ryan · British · Male",
  "en-GB-LibbyNeural": "Libby · British · Female",
};

export const LANGUAGES = {
  en: {
    label: "English",
    sample: "Hello, and welcome back. In this video, I'll walk you through this step by step — no jargon, just the ideas that actually matter.",
    voices: VOICES,
  },
  hi: {
    label: "हिन्दी · Hindi",
    sample: "नमस्ते! मैं आपकी वीडियो में इसी आवाज़ में बोलूँगा। सुनिए और अपना पसंदीदा चुनिए।",
    voices: {
      "hi-IN-SwaraNeural": "Swara · हिन्दी · महिला",
      "hi-IN-MadhurNeural": "Madhur · हिन्दी · पुरुष",
    },
    ideas: [
      "इंडेक्स फंड आसान भाषा में कैसे काम करते हैं",
      "महंगाई आपकी बचत को चुपके से कैसे खा जाती है",
      "सुबह जल्दी उठने का सही तरीका",
      "मोबाइल धीरे क्यों हो जाता है और कैसे ठीक करें",
      "नींद के दौरान दिमाग में क्या होता है",
    ],
  },
};

export const QUALITY = {
  hd:   { label: "HD 720p",   long: [1280, 720],  epic: [1280, 720],  shorts: [720, 1280] },
  fast: { label: "Fast 480p", long: [854, 480],   epic: [854, 480],   shorts: [540, 960] },
};

export function paletteCss(p) { return `rgb(${p[0]},${p[1]},${p[2]})`; }
