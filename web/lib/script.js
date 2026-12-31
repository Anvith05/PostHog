// Script draft generator (browser port of the Python template writer in
// src/yt_autopilot/script_generator.py) + lightweight compliance checks.
// Drafts are intentionally editable — in the UI every scene can be rewritten
// before rendering, which is what makes the video *yours* for YouTube review.
// Modes: shorts (<60s) · long (~3 min) · epic (9-12 min, ~1400 words).

function hashStr(s) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}
function seededRand(seed) {
  let a = seed || 1;
  return () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

const HOOKS = [
  "Most people get {t} wrong in exactly the same way — and fixing that one misunderstanding changes everything downstream.",
  "Here's what nobody tells you about {t}: the obvious explanation is the least useful part.",
  "What if {t} is actually simpler than it looks — once you see the one mechanism underneath it?",
  "Think about {t} for a second. The version in your head is probably missing the piece that matters most.",
];
const POINTS = [
  ["Start with the mechanism, not the label", "Strip away the jargon first. {T} becomes clear when you ask one plain question: what is actually happening, step by step, in order? Once you can tell that story without any technical words, you understand it. Every label you've ever memorized is just a shortcut for this sequence — and shortcuts are exactly where misunderstandings hide."],
  ["Why the obvious answer misleads", "The obvious answer feels right because it's familiar, not because it's complete. With {t}, the shortcut hides the trade-off — and the trade-off is where all the real decisions live. Familiarity is a feeling, not evidence. Whenever an answer about {t} feels satisfying instantly, that's your signal to slow down and ask what it left out."],
  ["A concrete example you can check", "Take a tiny, everyday example and walk it through slowly. If your explanation of {t} can't survive contact with one specific example, it's a slogan, not an explanation. Specifics are unforgiving: they force every vague word in your explanation to either become real or get exposed. One honest example beats ten abstract claims, every single time."],
  ["The mistake almost everyone makes", "The common error with {t} is treating it as one thing instead of a chain. Break the chain into links, check each link separately, and the mystery disappears — each link is ordinary on its own. Most confusion about {t} isn't deep; it's just several simple steps wearing a trench coat and pretending to be one complicated thing."],
  ["The constraint that decides the outcome", "Every good explanation of {t} ends at the same place: one constraint that limits everything else. Find yours, respect it in your decisions, and you stop fighting the system and start using it. Constraints feel like walls, but they're actually information — they tell you exactly where effort pays off and where it's wasted."],
  ["What changes when you apply this", "So the practical move is small and specific: apply the mechanism, not the label. Explain {t} to yourself in one sentence, test it against one example, and you'll remember it far longer than any list of facts. Understanding you can rebuild from scratch is worth more than a hundred facts you borrowed — borrowed facts evaporate at the first real question."],
  ["A quick bit of background", "Every idea has a before picture. {T} didn't appear out of nowhere — it grew out of an older problem that people kept hitting. When you see what problem it was solving, the modern version suddenly makes sense, because you're seeing the shape of the solution, not just its surface. Background isn't decoration; it's the reason the thing looks the way it does today."],
  ["The numbers that change the picture", "Feelings about {t} shift fast once you attach real numbers to it. How big is it, how fast does it move, and compared to what? A single honest number — a rate, a cost, a count — usually does more teaching than ten qualitative claims. Whenever {t} feels fuzzy, ask for the number first and the story second."],
  ["What the experts actually agree on", "Strip away the loudest opinions and there's usually a quiet core that serious people agree on about {t}. That core is boring in the best way: it's the part that survives data, replication, and time. If you build your understanding on that core instead of the loudest take, you'll rarely be led astray — and you'll spot hype quickly."],
  ["The trade-offs nobody advertises", "Nothing about {t} is free — every benefit arrives attached to a cost, a risk, or a maintenance bill. The honest question is never 'is it good?' but 'good compared to what, and at what price?' People who ask the second question make far fewer expensive mistakes than people who only ever ask the first one."],
  ["Myth versus reality", "Somewhere along the way {t} picked up a few myths that sound true because they're repeated often. The test is simple: does the claim still work when you check it against one real example and one real number? Most myths about {t} collapse the moment you make them survive contact with specifics — which is exactly why myths avoid specifics."],
  ["Edge cases that break the rule", "Every clean rule about {t} has edges — situations where it bends or snaps. Those exceptions aren't trivia; they're where the real understanding lives, because they show you which parts of the rule were load-bearing and which were decoration. If you know the edges, you actually know the rule. If you only know the middle, you know a slogan."],
  ["A checklist you can use today", "Here's the practical version you can keep: name the mechanism in one sentence, run one concrete example through it, find the constraint that binds hardest, and check the trade-off you're accepting. Four moves, thirty seconds each. Run {t} through that checklist and you'll understand it better than most explanations that take ten times longer to say."],
  ["Where this is heading next", "Finally, look forward. {t} is not finished changing — the pressures acting on it today will reshape it over the next few years. The mechanisms you've seen in this video are the lens for judging those changes: when something new arrives, ask which mechanism it touches and which constraint it loosens, and you'll know what it really means before the headlines do."],
];
const CHAPTERS = ["The hook", "The mechanism", "Why the obvious answer misleads", "A concrete example", "The common mistake", "The deciding constraint", "Applying it right", "Background", "The numbers", "What experts agree on", "Hidden trade-offs", "Myth vs reality", "Edge cases", "Your checklist", "The road ahead", "Conclusion"];
const FOLLOWUPS_EN = [
  "Notice something subtle here: the mechanism doesn't care about your intentions — it just responds to the inputs it's given. That's why the same setup can produce opposite outcomes for two people who changed only one variable. Small input, big difference.",
  "Here's a way to test your understanding: explain the point above out loud, in your own words, without looking at anything. Wherever you stumble is exactly where your understanding is thin — and that's useful information, not failure.",
  "It helps to contrast this with the nearest alternative. Alternatives fail in different places, and comparing failure points is often faster than comparing feature lists. You'll learn more from where each option breaks than from where it shines.",
  "There's also a timing dimension people miss. The same move, made early, can be brilliant; made late, it can be pointless. {T} rewards those who act while the mechanism is still cheap to influence — and punishes those who wait for certainty.",
  "Watch out for the survivorship trap: the visible successes of {t} often had favorable constraints you may not share. Before copying any winner's approach, ask which of their advantages were structural and which were luck wearing a suit.",
  "A useful habit: keep a one-line log of decisions and outcomes. Within weeks, patterns you can't see in the moment become obvious — and patterns are where {t} quietly teaches its real lessons to anyone paying attention.",
  "This is also where most guides stop too early. The first-order effect is the headline, but the second-order effect — how people adapt once everyone knows — is usually what decides long-term outcomes for {t}.",
  "If you remember one sentence from this section, make it this: the constraint is not your enemy, it's your information. It tells you exactly where effort pays, and just as importantly, where it's wasted.",
  "Try it at small scale first. A tiny, cheap experiment with {t} will teach you more in one afternoon than a month of reading opinions about it — including, honestly, more than this video can.",
  "And notice how this connects back to the start: the label was never the point. Once you see the machinery, the name becomes almost irrelevant — you could rename {t} entirely and lose nothing that matters.",
];

const HOOKS_HI = [
  "ज़्यादातर लोग {t} को बिल्कुल गलत तरीके से समझते हैं — और यही एक गलतफ़हमी आगे चलकर सबसे बड़ी रुकावट बनती है।",
  "यहाँ वह बात है जो कोई नहीं बताता {t} के बारे में: सबसे आसान जवाब ही सबसे कम काम का होता है।",
  "क्या होगा अगर {t} असल में आपकी सोच से कहीं ज़्यादा आसान हो — बस एक मैकेनिज़्म समझना हो?",
  "एक सेकंड सोचिए {t} के बारे में। आपके दिमाग में जो तस्वीर है, उसमें शायद सबसे ज़रूरी टुकड़ा गायब है।",
];
const POINTS_HI = [
  ["पहले मैकेनिज़्म, लेबल नहीं", "सारी तकनीकी बातें छोड़िए। {T} तब साफ़ हो जाता है जब आप एक आसान सवाल पूछते हैं: दरअसल कदम-दर-कदम क्या हो रहा है? अगर आप इसे बिना किसी कठिन शब्द के समझा सकते हैं, तो आप सच में समझ गए हैं। हर लेबल सिर्फ़ इस क्रम का छोटा रूप है — और छोटे रूप ही गलतफ़हमियों को छिपाते हैं।"],
  ["आसान जवाब क्यों भटकाता है", "आसान जवाब इसलिए सही लगता है क्योंकि वह जाना-पहचाना है, इसलिए नहीं कि वह पूरा है। {t} में वही छोटा रास्ता असली समझौता छिपा देता है — और असली फैसले उसी समझौते में रहते हैं। परिचित होना एक भावना है, सबूत नहीं। जब भी कोई जवाब तुरंत संतुष्ट कर दे, वहीं रुककर पूछिए कि उसने क्या छोड़ा है।"],
  ["एक ठोस उदाहरण", "कोई छोटा, रोज़मर्रा का उदाहरण लीजिए और उसे धीरे-धीरे चलाकर देखिए। अगर {t} की आपकी व्याख्या एक ठोस उदाहरण पर टिक नहीं पाती, तो वह नारा है, समझ नहीं। ठोस उदाहरण निर्मम होते हैं: वे आपकी व्याख्या के हर अस्पष्ट शब्द को या तो असली बनाते हैं या बेनकाब कर देते हैं।"],
  ["लगभग हर कोई यही गलती करता है", "{t} के साथ आम गलती यह है कि लोग इसे एक चीज़ समझते हैं, जबकि यह एक कड़ी-दर-कड़ी प्रक्रिया है। हर कड़ी को अलग करके देखिए, और रहस्य खत्म — हर कड़ी अपने आप में बिल्कुल साधारण है। {t} को लेकर ज़्यादातर भ्रम गहरा नहीं होता; वह बस कई आसान कदमों का एक जटिल चीज़ का वेश है।"],
  ["अंतिम परिणाम तय करने वाली सीमा", "{t} की हर अच्छी व्याख्या अंत में एक ही जगह पहुँचती है: एक सीमा जो बाकी सब कुछ तय करती है। अपनी सीमा पहचानिए, अपने फैसलों में उसका सम्मान कीजिए, और आप सिस्टम से लड़ना बंद करके उसका इस्तेमाल शुरू कर देंगे। सीमाएँ दीवार नहीं, सूचना हैं — वे ठीक-ठीक बताती हैं कि मेहनत कहाँ रंग लाएगी।"],
  ["इसे लागू करने का सही तरीका", "तो व्यावहारिक कदम छोटा और साफ़ है: लेबल नहीं, मैकेनिज़्म लागू कीजिए। {t} को अपने आप में एक वाक्य में समझाइए, एक उदाहरण पर परखिए, और आप इसे तथ्यों की सूची से कहीं लंबे समय तक याद रखेंगे। जो समझ आप शुरुआत से फिर बना सकते हैं, वह सौ उधार के तथ्यों से ज़्यादा कीमती है।"],
  ["थोड़ी पृष्ठभूमि", "हर विचार के पीछे एक पुरानी समस्या होती है। {T} अचानक नहीं आया — वह किसी पुरानी परेशानी का जवाब था। जब आप वह समस्या देख लेते हैं, तो आज का रूप अपने आप समझ आ जाता है, क्योंकि आप सतह नहीं, समाधान की आकृति देख रहे हैं। पृष्ठभूमि सजावट नहीं है; वही वजह है कि चीज़ आज ऐसी दिखती है।"],
  ["वे संख्याएँ जो तस्वीर बदल दें", "{T} के बारे में भावनाएँ असली संख्याएँ जुड़ते ही तेज़ी से बदल जाती हैं। यह कितना बड़ा है, कितनी तेज़ी से बदलता है, और किसके मुकाबले? एक ईमानदार संख्या — दर, लागत या गिनती — अक्सर दस गुणात्मक दावों से ज़्यादा सिखाती है। जब भी {t} धुंधला लगे, पहले संख्या माँगिए, कहानी बाद में।"],
  ["विशेषज्ञ असल में किस पर सहमत हैं", "सबसे ज़ोरदार रायें हटाइए, तो आमतौर पर एक शांत केंद्र बचता है जिस पर गंभीर लोग {T} के बारे में सहमत हैं। वह केंद्र सबसे अच्छे तरीके से उबाऊ है: वह हिस्सा जो आँकड़ों और समय के सामने टिक जाता है। सबसे ज़ोरदार आवाज़ के बजाय उसी केंद्र पर अपनी समझ बनाइए, और प्रचार आपसे दूर रहेगा।"],
  ["वे समझौते जिनका विज्ञापन नहीं होता", "{T} की कोई भी बात मुफ़्त नहीं है — हर फ़ायदा एक लागत, जोखिम या रखरखाव के बिल के साथ आता है। ईमानदार सवाल कभी 'क्या यह अच्छा है?' नहीं होता, बल्कि 'किसके मुकाबले अच्छा है, और किस कीमत पर?' यह दूसरा सवाल पूछने वाले लोग पहले सवाल वालों से कहीं कम महँगी गलतियाँ करते हैं।"],
];
const CHAPTERS_HI = ["शुरुआत", "मैकेनिज़्म", "आसान जवाब क्यों भटकाता है", "एक ठोस उदाहरण", "आम गलती", "अंतिम सीमा", "सही तरीका", "पृष्ठभूमि", "संख्याएँ", "विशेषज्ञों की सहमति", "छिपे समझौते", "निष्कर्ष"];
const FOLLOWUPS_HI = [
  "यहाँ एक सूक्ष्म बात नोट कीजिए: मैकेनिज़्म आपके इरादों की परवाह नहीं करता — वह सिर्फ़ दिए गए इनपुट पर प्रतिक्रिया देता है। इसलिए एक ही सेटअप दो लोगों के लिए विपरीत परिणाम दे सकता है, अगर सिर्फ़ एक चर बदला हो। छोटा इनपुट, बड़ा फ़र्क़।",
  "समझ परखने का एक आसान तरीका: ऊपर वाली बात बिना देखे, अपने शब्दों में ज़ोर से समझाइए। जहाँ आप अटकेंगे, वहीं आपकी समझ कमज़ोर है — और यह जानना असफलता नहीं, उपयोगी जानकारी है।",
  "सबसे ज़रूरी बात: सीमा आपकी दुश्मन नहीं, आपकी सूचना है। यह ठीक-ठीक बताती है कि मेहनत कहाँ रंग लाएगी और कहाँ बर्बाद होगी।",
  "छोटे पैमाने पर प्रयोग पहले कीजिए। {T} के साथ एक छोटा, सस्ता प्रयोग एक दोपहर में रायें पढ़ने के एक महीने से ज़्यादा सिखाएगा — ईमानदारी से कहूँ तो इस वीडियो से भी ज़्यादा।",
  "पहले-क्रम के असर पर ज़्यादातर गाइड रुक जाते हैं, लेकिन दूसरे-क्रम का असर — लोग जानने के बाद कैसे बदलते हैं — वही {t} के लंबे समय के नतीजे तय करता है।",
  "और देखिए यह शुरुआत से कैसे जुड़ता है: लेबल कभी मुद्दा नहीं था। एक बार मशीनरी दिख जाए, नाम लगभग अप्रासंगिक हो जाता है — आप {t} का नाम पूरा बदल भी दें, तो कुछ ज़रूरी नहीं खोता।",
];

export function generateDraftHi(topic, niche, mode) {
  const t = (topic || "यह विषय").trim().replace(/\.$/, "");
  const T = t;
  const rnd = seededRand(hashStr((t + niche + "hi").toLowerCase()));
  const epic = mode === "epic";
  const nPoints = mode === "shorts" ? 3 : epic ? 10 : 5;
  const start = Math.floor(rnd() * POINTS_HI.length);
  const points = Array.from({ length: nPoints }, (_, i) => POINTS_HI[(start + i) % POINTS_HI.length]);
  const fill = (s) => s.replaceAll("{T}", T).replaceAll("{t}", t);
  const scenes = [{ text: fill(HOOKS_HI[Math.floor(rnd() * HOOKS_HI.length)]), headline: t.slice(0, 42), query: t, chapter: CHAPTERS_HI[0] }];
  points.forEach(([headline, body], i) => {
    const text = mode === "shorts"
      ? fill(body.split(/(?<=[.!?।])\s+/).slice(0, 1).join(" "))
      : fill(body) + (epic ? " " + fill(FOLLOWUPS_HI[i % FOLLOWUPS_HI.length]) + " " + fill(FOLLOWUPS_HI[(i + 3) % FOLLOWUPS_HI.length]) : "");
    scenes.push({ text, headline, query: t, chapter: i === 0 || rnd() < 0.4 ? CHAPTERS_HI[Math.min(1 + i, CHAPTERS_HI.length - 2)] : "" });
  });
  const conclHi = epic
    ? `बस यही पूरी तस्वीर है: कोई ट्रिक नहीं, सिर्फ़ एक मैकेनिज़्म, एक उदाहरण, और एक सीमा — बार-बार, हर स्तर पर। अगर इससे ${t} आपकी समझ में आ गया, तो सब्सक्राइब कीजिए — हर हफ़्ते एक विचार, सही तरीके से समझाया हुआ।`
    : `बस यही पूरी तस्वीर है: कोई ट्रिक नहीं, सिर्फ़ एक मैकेनिज़्म, एक उदाहरण, और एक सीमा। अगर इससे ${t} आपकी समझ में आ गया, तो सब्सक्राइब कीजिए — हर हफ़्ते एक विचार, सही तरीके से समझाया हुआ।`;
  scenes.push({
    text: mode === "shorts" ? conclHi.split(/(?<=[.!?।])\s+/).slice(0, 1).join(" ") : conclHi,
    headline: "मुख्य बात", query: t, chapter: CHAPTERS_HI[CHAPTERS_HI.length - 1],
  });
  const short = t.length <= 52 ? t : t.slice(0, 49) + "…";
  return { title: short, titles: [short, `${T} — वह एक विचार जो सब आसान बना देगा`, `जो बात कोई नहीं बताता: ${T}`], scenes, provider: "draft" };
}

export function generateDraft(topic, niche, mode, lang = "en") {
  if (lang === "hi") return generateDraftHi(topic, niche, mode);
  const t = (topic || "this topic").trim().replace(/\.$/, "");
  const T = t.charAt(0).toUpperCase() + t.slice(1);
  const lower = t.charAt(0).toLowerCase() + t.slice(1);
  const rnd = seededRand(hashStr((t + niche).toLowerCase()));
  const epic = mode === "epic";
  const nPoints = mode === "shorts" ? 3 : epic ? 13 : 5;
  const start = Math.floor(rnd() * POINTS.length);
  const points = Array.from({ length: nPoints }, (_, i) => POINTS[(start + i) % POINTS.length]);
  const fill = (s) => s.replaceAll("{T}", T).replaceAll("{t}", lower);
  const scenes = [{ text: fill(HOOKS[Math.floor(rnd() * HOOKS.length)]), headline: t.slice(0, 42), query: t, chapter: CHAPTERS[0] }];
  const shortText = (b, n = 2) => b.split(/(?<=[.!?।])\s+/).slice(0, n).join(" ");
  points.forEach(([headline, body], i) => {
    const text = mode === "shorts" ? fill(shortText(body, 1)) : fill(body) + (epic ? " " + fill(FOLLOWUPS_EN[i % FOLLOWUPS_EN.length]) : "");
    scenes.push({ text, headline, query: `${t.replace(/^how /i, "")} explained`, chapter: i === 0 || rnd() < 0.4 ? CHAPTERS[Math.min(1 + i, CHAPTERS.length - 2)] : "" });
  });
  const conclEn = epic
    ? `That's the whole picture, at every level: not a trick, just a mechanism, an example, and one constraint, showing up again and again. If that made ${lower} click for you, subscribe — one idea like this, properly explained, every week.`
    : `That's the whole picture: not a trick, just a mechanism, an example, and one constraint. If that made ${lower} click for you, subscribe — one idea like this, properly explained, every week.`;
  scenes.push({
    text: mode === "shorts" ? fill(shortText(conclEn, 1)) : conclEn,
    headline: "The takeaway", query: t, chapter: CHAPTERS[CHAPTERS.length - 1],
  });
  const short = t.length <= 52 ? t : t.slice(0, 49) + "…";
  return {
    title: short,
    titles: [short, `${T}: the one idea that makes it click`, `What nobody tells you about ${T}`],
    scenes,
    provider: "draft",
  };
}

const RISKY = [
  [/guaranteed[^.]{0,40}\b(profit|return|income|money|rich)\b/i, "“Guaranteed money/profit” claims are restricted by YouTube."],
  [/get rich (quick|fast)/i, "“Get rich quick” framing triggers misleading-content review."],
  [/\b(cures?|heals?|treats?)\s+(cancer|diabetes|all diseases)\b/i, "Unsubstantiated medical cure claim."],
  [/double your money/i, "“Double your money” promise rejected."],
  [/clone\s+(the\s+)?voice\s+of/i, "Voice cloning a real person without consent is blocked."],
  [/(गारंटी|गारण्टी)[^.]{0,30}(मुनाफा|कमाई|पैसा|धन)/, "गारंटी वाले पैसों के दावे YouTube पर प्रतिबंधित हैं।"],
  [/जल्दी अमीर|पैसा दोगुना/, "“जल्दी अमीर / पैसा दोगुना” जैसे दावे अस्वीकार कर दिए जाते हैं।"],
];

export function checkCompliance(script) {
  const blockers = []; const warnings = [];
  const text = script.scenes.map((s) => s.text).join(" ");
  const words = text.split(/\s+/).filter(Boolean).length;
  if (words < 60) blockers.push(`Script is only ${words} words — too thin to monetize. Expand it.`);
  if (script.scenes.length < 3) blockers.push("Fewer than 3 scenes — add real structure (hook, body, payoff).");
  for (const [re, msg] of RISKY) if (re.test(text)) blockers.push(msg);
  const first = script.scenes[0]?.text?.toLowerCase() || "";
  if (!/(^|\s)(imagine|what if|here's|stop|most people|actually|think about|nobody tells|सोचिए|असल में|ज़्यादातर लोग|क्या आप जानते|कोई नहीं बताता)|(\?)/.test(first.split(/\s+/).slice(0, 25).join(" ")))
    warnings.push("Weak opening hook — first 5 seconds decide retention. Add a question or surprising claim.");
  const sentences = text.split(/(?<=[.!?])\s+/).filter(Boolean);
  const dup = sentences.length ? 1 - new Set(sentences).size / sentences.length : 0;
  if (dup > 0.15) blockers.push("Repeated sentences inside the script.");
  if (script.provider === "draft") warnings.push("This is an auto-draft. Rewrite scenes in your own words/examples before publishing to YouTube — that's what YouTube reviewers check.");
  if (!script.title?.trim()) blockers.push("Add a title.");
  if ((script.title || "").length > 100) blockers.push("Title is over YouTube's 100-character limit.");
  const score = Math.max(0, 100 - blockers.length * 25 - warnings.length * 6);
  return { blockers, warnings, score: blockers.length ? Math.min(score, 49) : score, words };
}

export function estDuration(script) {
  const words = script.scenes.reduce((n, s) => n + (s.text || "").split(/\s+/).filter(Boolean).length, 0);
  return Math.round((words / 2.6) * 10) / 10;
}

export function buildSrt(scenes, durations) {
  const ts = (sec) => {
    let ms = Math.round(sec * 1000);
    const h = Math.floor(ms / 3600000); ms -= h * 3600000;
    const m = Math.floor(ms / 60000); ms -= m * 60000;
    const s = Math.floor(ms / 1000);
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(ms - s * 1000).padStart(3, "0")}`;
  };
  let t = 0; const out = []; let idx = 1;
  scenes.forEach((sc, i) => {
    const dur = durations[i] || 3;
    const words = (sc.text || "").split(/\s+/).filter(Boolean);
    const chunks = []; for (let k = 0; k < words.length; k += 7) chunks.push(words.slice(k, k + 7).join(" "));
    const total = chunks.reduce((n, c) => n + c.split(" ").length, 0) || 1;
    let ct = t;
    for (const c of chunks) { const span = (dur * c.split(" ").length) / total; out.push(`${idx++}\n${ts(ct)} --> ${ts(ct + span)}\n${c}\n`); ct += span; }
    t += dur;
  });
  return out.join("\n");
}
