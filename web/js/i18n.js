// Interface language and direction. English is the source language; Arabic is a dictionary keyed by
// the English text. Instead of touching every file, the interface is translated as it appears: an
// observer swaps known English text (and titles/placeholders) for Arabic, and puts the English back
// when you switch again. Conversation content — your messages, the model's replies, code, file
// paths — is never translated; it gets its own per-paragraph direction instead.

const AR = {
  // sidebar, top bar, composer
  "New thread": "محادثة جديدة", "New thread (Ctrl+N)": "محادثة جديدة (Ctrl+N)", "Search threads": "ابحث في المحادثات", "Settings": "الإعدادات",
  "Chat": "المحادثة", "Apps": "التطبيقات", "Routines": "المهام", "Talk to it": "تحدّث معه",
  "Its browser, live: watch it work or take control": "متصفحه مباشرةً: شاهده وهو يعمل أو تحكّم فيه أنت", "The apps it can use for you": "التطبيقات التي يستخدمها من أجلك",
  "What it does on its own, and when": "ما يفعله من تلقاء نفسه، ومتى", "You are driving its browser": "أنت تتحكم في متصفحه", "Waiting for you": "في انتظارك",
  "Today": "اليوم", "Yesterday": "أمس", "This week": "هذا الأسبوع", "No threads yet": "لا توجد محادثات بعد", "No matching threads": "لا توجد محادثات مطابقة",
  "Choose a project folder": "اختر مجلد مشروع", "Open a folder to start.": "افتح مجلدًا للبدء.", "Open folder": "افتح مجلدًا", "Open folder…": "افتح مجلدًا…",
  "Open a folder": "افتح مجلدًا", "Projects": "المشاريع",
  "Project memory": "ذاكرة المشروع",
  "AFH account — from anywhere": "حساب AFH — من أي مكان",
  "Sign in and this PC appears in the AFH app on your Android phone or iPhone. Watch and steer your threads while you're away; nothing to open on your router.": "سجّل الدخول ليظهر هذا الجهاز في تطبيق AFH على هاتفك أندرويد أو آيفون. تابع محادثاتك ووجّهها وأنت بعيد؛ دون فتح أي منفذ في الراوتر.",
  "Open the AFH app on your phone and sign in with the same account to reach this PC.": "افتح تطبيق AFH على هاتفك وسجّل الدخول بالحساب نفسه للوصول إلى هذا الجهاز.",
  "Reachable from your phone": "متاح من هاتفك",
  "Connected — open the AFH app on your phone": "متصل — افتح تطبيق AFH على هاتفك",
  "Off — your phone can't reach this PC": "متوقف — لا يستطيع هاتفك الوصول إلى هذا الجهاز",
  "Connecting…": "جارٍ الاتصال…",
  "Reconnecting…": "جارٍ إعادة الاتصال…",
  "Create an account": "إنشاء حساب",
  "Sign in with your browser": "سجّل الدخول عبر المتصفح",
  "Use AFH from your phone": "استخدم AFH من هاتفك",
  "Not signed in": "لم تسجّل الدخول",
  "Signed in": "تم تسجيل الدخول",
  "Sign in and this PC appears in the AFH app on your Android phone or iPhone. Nothing to open on your router.": "سجّل الدخول ليظهر هذا الجهاز في تطبيق AFH على هاتفك أندرويد أو آيفون. دون فتح أي منفذ في الراوتر.",
  "Finish in your browser…": "أكمل في المتصفح…",
  "Phone access off": "الوصول من الهاتف متوقف",
  "Reach this PC from the AFH app on your phone — follow threads, approve steps and send tasks from anywhere.": "صِل إلى هذا الجهاز من تطبيق AFH على هاتفك — تابع المحادثات ووافق على الخطوات وأرسل المهام من أي مكان.",
  "AFH account — reach this PC from your phone": "حساب AFH — صِل إلى هذا الجهاز من هاتفك",
  "Open AFH from a phone, tablet or another computer on your own network: same threads, same approvals, live. To reach this PC from anywhere with the AFH phone app, use the account button at the bottom of the sidebar.": "افتح AFH من هاتف أو جهاز لوحي أو حاسوب آخر على شبكتك: المحادثات نفسها والموافقات نفسها، مباشرة. للوصول إلى هذا الجهاز من أي مكان بتطبيق AFH على الهاتف، استخدم زر الحساب أسفل الشريط الجانبي.",
  "Open the page again": "افتح الصفحة مرة أخرى",
  "Waiting for you in your browser…": "بانتظارك في المتصفح…",
  "Sign in or create your account there and approve this PC. The page shows the code ": "سجّل الدخول أو أنشئ حسابك هناك ووافق على هذا الجهاز. تعرض الصفحة الرمز ",
  "You sign in or create the account on agentflowharness.com — AFH never sees your password. The account is only for remote access.": "تسجّل الدخول أو تنشئ الحساب على agentflowharness.com — لا يرى AFH كلمة مرورك أبدًا. الحساب للوصول عن بُعد فقط.",
  "Manage account": "إدارة الحساب",
  "Create account": "إنشاء الحساب",
  "Sign in": "تسجيل الدخول",
  "Sign out": "تسجيل الخروج",
  "Account": "الحساب",
  "On your own network": "على شبكتك المحلية",
  "Your computers": "أجهزتك",
  "This PC is now in your AFH account": "أصبح هذا الجهاز ضمن حساب AFH",
  "Signed out — this PC was removed from your account": "تم تسجيل الخروج — أُزيل هذا الجهاز من حسابك",
  "Anyone signed in to this account can use AFH here like you — including running commands. Traffic goes over HTTPS through agentflowharness.com, which passes it on without keeping it.": "يستطيع أي شخص مسجّل الدخول بهذا الحساب استخدام AFH هنا مثلك — بما في ذلك تشغيل الأوامر. تمرّ البيانات عبر HTTPS من خلال agentflowharness.com الذي ينقلها دون الاحتفاظ بها.",
  "Private to this computer and kept out of git — tokens and logins are fine here. It's sent only to your model provider, as part of the prompt.": "خاصة بهذا الجهاز ومستبعدة من git — لا بأس بحفظ الرموز وبيانات الدخول هنا. لا تُرسل إلا إلى مزوّد النموذج ضمن التعليمات.",
  "This file was committed to git before, so git still tracks it. Run ": "سبق أن أُضيف هذا الملف إلى git، فما زال git يتتبّعه. شغّل ",
  " in the project before saving credentials here.": " في المشروع قبل حفظ بيانات الدخول هنا.", "Memory": "الذاكرة", "Memory: what the agent knows about this project": "الذاكرة: ما يعرفه الوكيل عن هذا المشروع",
  "Edit as text": "تحرير كنص", "Back to list": "العودة إلى القائمة", "Forget": "انسَ", "Updated": "تم التحديث", "Forgotten": "تم النسيان",
  "Already in memory": "موجود في الذاكرة بالفعل", "Your notes": "ملاحظاتك",
  "Something the agent should always know here… e.g. “Run the tests with pnpm test”": "شيء يجب أن يعرفه الوكيل دائمًا هنا… مثل «شغّل الاختبارات بـ pnpm test»",
  "Add something above, or tell the agent “remember …” in any thread — it also saves what it learns on its own.": "أضف شيئًا في الأعلى، أو قل للوكيل «تذكّر …» في أي محادثة — وهو أيضًا يحفظ ما يتعلّمه بنفسه.",
  "Lines starting with “- ” are facts; anything else is a note the agent reads too.": "الأسطر التي تبدأ بـ «- » حقائق؛ وأي شيء آخر ملاحظة يقرؤها الوكيل أيضًا.",
  "Saved — the agent sees it from its next step": "تم الحفظ — سيراه الوكيل من خطوته التالية", "Checked memory": "راجع الذاكرة", "Checking memory": "يراجع الذاكرة",
  "The agent just changed the memory; save or go back to the list to see it": "غيّر الوكيل الذاكرة للتو؛ احفظ أو ارجع إلى القائمة لتراها", "Project memory: what the agent remembers about this project": "ذاكرة المشروع: ما يتذكره الوكيل عن هذا المشروع",
  "What the agent has learned about this project — how to run it, conventions, your preferences. Every thread here reads it before starting. Fix anything that is wrong; one fact per line, starting with “- ”.": "ما تعلّمه الوكيل عن هذا المشروع — كيف يُشغَّل، الأعراف المتبعة، تفضيلاتك. كل محادثة هنا تقرأه قبل أن تبدأ. صحّح أي خطأ؛ حقيقة واحدة في كل سطر يبدأ بـ «- ».",
  "Nothing remembered yet.": "لا شيء محفوظ بعد.", "The agent just changed the project memory; close and reopen to see it": "غيّر الوكيل ذاكرة المشروع للتو؛ أغلق النافذة وافتحها من جديد لتراه",
  "Remembered": "تذكّر", "Remembering": "يتذكّر", "Forgot": "نسي", "Forgetting": "ينسى", "Corrected memory": "صحّح الذاكرة", "Correcting memory": "يصحّح الذاكرة",
  "Updated project memory": "حدّث ذاكرة المشروع", "Updating project memory": "يحدّث ذاكرة المشروع", "Remove from list": "أزل من القائمة", "Import thread…": "استورد محادثة…",
  "From an export file, OpenCode or Zadloop": "من ملف تصدير أو OpenCode أو Zadloop", "Hide sidebar (Ctrl+B)": "إخفاء الشريط الجانبي (Ctrl+B)", "Show sidebar (Ctrl+B)": "إظهار الشريط الجانبي (Ctrl+B)",
  "Engine connection": "اتصال المحرك", "Switch dark / light": "التبديل بين الداكن والفاتح", "Switch to dark": "التبديل إلى الداكن", "Switch to light": "التبديل إلى الفاتح",
  "Goal": "الهدف", "Live": "مباشر", "Context": "السياق", "Prompt": "التعليمات", "Changes": "التغييرات", "Thread actions": "إجراءات المحادثة",
  "Agents": "الوكلاء", "Workbench": "منضدة العمل", "Search threads (Ctrl+K)": "ابحث في المحادثات (Ctrl+K)", "Drag to resize · double-click to reset": "اسحب لتغيير الحجم · انقر مرتين للإعادة",
  "Open a thread to use the workbench.": "افتح محادثة لاستخدام منضدة العمل.", "Open in a dialog": "افتح في نافذة",
  "Watch files being written or edited": "شاهد الملفات أثناء كتابتها أو تعديلها", "See and edit everything the model sees": "اعرض وعدّل كل ما يراه النموذج",
  "See what the model is told": "اعرض ما يُقال للنموذج", "Changed files": "الملفات المعدّلة", "Double-click to rename": "انقر مرتين لإعادة التسمية",
  "Ask anything…": "اسأل عن أي شيء…", "Attach files": "إرفاق ملفات", "Send (Enter)": "إرسال (Enter)", "Send (Ctrl+Enter)": "إرسال (Ctrl+Enter)", "Stop (Esc)": "إيقاف (Esc)",
  "Context used": "السياق المستخدم", "Choose model": "اختر نموذجًا", "Ask first": "اسأل أولًا", "Full access": "وصول كامل", "Bypass permissions": "تخطّي الأذونات", "Never asks you about anything": "ما بيسألكش عن أي حاجة", "Never be asked?": "ما تتسألش خالص؟",
  "Full access still stops for three things: a command that names an address only a web page gave, reading a secrets file (.env), and a vault item of another project. Bypass permissions stops for none of them. A vault item you marked “ask me first” still asks.": "الوصول الكامل لسه بيقف عند تلات حاجات: أمر فيه عنوان جاي من صفحة ويب بس، قراءة ملف أسرار (.env)، وعنصر في الخزنة تبع مشروع تاني. تخطّي الأذونات ما بيقفش عند أي واحدة فيهم. العنصر اللي انت علّمته «اسألني الأول» في الخزنة هيفضل يسأل.", "Read only": "قراءة فقط",
  "Approve file edits and commands": "وافق على تعديلات الملفات والأوامر", "Edit files and run commands freely": "عدّل الملفات وشغّل الأوامر بحرية",
  "Can read and search, never edit or run": "يقرأ ويبحث فقط، لا يعدّل ولا يشغّل", "· type / for commands": "· اكتب / للأوامر",
  "Working… press Esc to stop, or type to queue a follow-up": "يعمل… اضغط Esc للإيقاف، أو اكتب رسالة لتُرسل بعده",
  "Set a goal for the new thread": "حدّد هدفًا للمحادثة الجديدة", "Work in a separate git worktree (own branch and folder)": "اعمل في نسخة git منفصلة (فرع ومجلد خاصان)",
  "Worktree": "نسخة عمل", "Goal set": "تم تحديد الهدف", "Set a goal: the agent keeps working until it is achieved": "حدّد هدفًا: يواصل الوكيل العمل حتى يتحقق",
  "This thread works in its own git worktree": "هذه المحادثة تعمل في نسخة git خاصة بها", "Drag to make the chat wider or narrower · double-click to reset": "اسحب لتوسيع المحادثة أو تضييقها · انقر مرتين للإعادة",
  "Your messages": "رسائلك", "Chat width reset": "تمت إعادة عرض المحادثة",
  // browser panel
  "Browser": "المتصفح", "Browser: browse the web and watch the agent use it": "المتصفح: تصفّح الويب وشاهد الوكيل وهو يستخدمه",
  "Search or type a URL": "ابحث أو اكتب عنوانًا", "Browse the web": "تصفّح الويب", "New tab": "علامة تبويب جديدة", "Close tab": "أغلق علامة التبويب",
  "Type a URL or a search above. The agent opens its own tab here when it uses the browser, and you can watch or take over.": "اكتب عنوانًا أو بحثًا في الأعلى. يفتح الوكيل علامة تبويب خاصة به هنا عندما يستخدم المتصفح، ويمكنك المشاهدة أو تولّي التحكم.",
  "Close the browser": "أغلق المتصفح", "Back": "رجوع", "Forward": "تقدّم", "Reload": "إعادة تحميل", "Stop loading": "أوقف التحميل",
  "Open in your browser": "افتح في متصفحك", "Drag to resize": "اسحب لتغيير الحجم", "AFH is using this tab": "AFH يستخدم علامة التبويب هذه",
  "Take over": "تولَّ التحكم", "You're in control": "أنت المتحكم", "Hand back": "أعِده للوكيل", "Stop the agent's run": "أوقف تشغيل الوكيل",
  "Use this tab yourself; the agent stops using it": "استخدم علامة التبويب بنفسك؛ يتوقف الوكيل عن استخدامها", "Click to take over from the agent": "انقر لتتولى التحكم بدلًا من الوكيل",
  "You have the tab. The agent stops using it until you hand it back or send a message.": "علامة التبويب لك الآن. يتوقف الوكيل عن استخدامها حتى تعيدها أو ترسل رسالة.",
  "Where it browses": "أين يتصفح", "Side panel in AFH (recommended)": "اللوحة الجانبية في AFH (موصى به)", "Separate Chrome or Edge": "Chrome أو Edge منفصل",
  "Show the Chrome/Edge window": "أظهر نافذة Chrome/Edge",
  // home
  "Good morning": "صباح الخير", "Good afternoon": "مساء الخير", "Good evening": "مساء الخير", "Recent threads": "المحادثات الأخيرة", "Suggested tasks": "مهام مقترحة",
  "New": "جديد", "Click to rename": "انقر لإعادة التسمية",
  "What are we building?": "ماذا سنبني؟", "Working in": "نعمل في", "Welcome to Agent Flow Harness": "مرحبًا بك في Agent Flow Harness",
  "Open a project folder and AFH will read, edit and run code there with any model you choose.": "افتح مجلد مشروع وسيقرأ AFH الكود ويعدّله ويشغّله فيه بأي نموذج تختاره.",
  "Explain this codebase": "اشرح هذا المشروع", "Give me a tour of the architecture and the main entry points.": "خذني في جولة على بنية المشروع ونقاط الدخول الرئيسية.",
  "Find and fix a bug": "اعثر على خطأ وأصلحه", "Run the tests, find what's failing, and fix it.": "شغّل الاختبارات، واعرف ما يفشل، وأصلحه.",
  "Write tests": "اكتب اختبارات", "Add tests for the parts of this project that have none.": "أضف اختبارات للأجزاء التي لا تملك اختبارات.",
  "Review my changes": "راجع تغييراتي", "Review the uncommitted changes and point out problems.": "راجع التغييرات غير المحفوظة في git وأشر إلى المشكلات.",
  "Starting the engine…": "جارٍ تشغيل المحرك…", "AFH couldn't start": "تعذّر تشغيل AFH", "Technical details": "تفاصيل تقنية", "Retry": "أعد المحاولة",
  // conversation
  "Thinking": "يفكّر", "Thoughts": "الأفكار", "Working": "يعمل", "Stopped": "توقف", "You": "أنت", "Assistant": "المساعد", "Copy": "نسخ", "Copied": "تم النسخ",
  "Rewind or undo from here": "تراجع أو أرجِع من هنا", "Rewind chat and files": "أرجِع المحادثة والملفات", "Back to just before this message": "إلى ما قبل هذه الرسالة مباشرة", "Rewind the chat only": "أرجِع المحادثة فقط", "Your files stay as they are now": "ملفاتك تبقى كما هي الآن", "Undo file changes only": "تراجع عن تغييرات الملفات فقط", "The chat stays as it is": "المحادثة تبقى كما هي", "No file was changed after that message": "لم يتغير أي ملف بعد تلك الرسالة",
  "Fork thread from here": "انسخ المحادثة من هنا", "Undo to here — rewind the thread and the files to just before this message": "تراجع إلى هنا — أرجع المحادثة والملفات إلى ما قبل هذه الرسالة",
  "Sending your message": "جارٍ إرسال رسالتك", "The run failed": "فشل التشغيل", "Change model": "غيّر النموذج", "Raw response": "الاستجابة الخام",
  "Couldn't reach the provider": "تعذّر الوصول إلى المزوّد", "The provider rejected the credentials": "رفض المزوّد بيانات الاعتماد", "Rate limited": "تم تجاوز حد الطلبات", "Add Google accounts": "أضف حسابات جوجل", "Google wants you to verify this account": "يريد جوجل أن تتحقق من هذا الحساب", "Google paused this account until it passes a quick check. Open it, sign in with the same Google account and finish the steps, then come back and press Retry.": "أوقف جوجل هذا الحساب مؤقتًا حتى يجتاز فحصًا سريعًا. افتحه، وسجّل الدخول بحساب جوجل نفسه وأكمل الخطوات، ثم ارجع واضغط «إعادة المحاولة».", "Verify your account": "تحقّق من حسابك", "Learn more": "اعرف المزيد", "Sign in the ticked ones": "سجّل الدخول بالمحدَّدة", "added": "مُضاف",
  "Plan or credit limit": "حد الخطة أو الرصيد", "The provider timed out": "انتهت مهلة المزوّد", "The conversation is too long for this model": "المحادثة أطول من قدرة هذا النموذج",
  "The provider had a problem": "حدثت مشكلة لدى المزوّد", "That's on their side. Retry in a bit or switch models.": "المشكلة من جهتهم. أعد المحاولة بعد قليل أو بدّل النموذج.",
  "Allow file changes?": "السماح بتغيير الملفات؟", "Run this command?": "تشغيل هذا الأمر؟", "Approve": "موافقة", "Always allow": "اسمح دائمًا", "Reject": "رفض",
  "Don't ask again for this in this thread": "لا تسأل مجددًا عن هذا في هذه المحادثة", "Tell the agent what to do instead (optional)": "أخبر الوكيل بما يفعله بدلًا من ذلك (اختياري)",
  "Command": "الأمر", "Input": "المدخلات", "Output": "المخرجات", "preparing": "يحضّر", "running": "يعمل", "failed": "فشل", "checked": "تم الفحص",
  "Wrote": "كتب", "Writing": "يكتب", "Edited": "عدّل", "Editing": "يعدّل", "Patched": "رقّع", "Patching": "يرقّع", "Ran": "شغّل", "Running": "يشغّل", "Read": "قرأ", "Reading": "يقرأ",
  "Found files": "عثر على ملفات", "Finding files": "يبحث عن ملفات", "Searched": "بحث", "Searching": "يبحث", "Listed": "سرد", "Listing": "يسرد", "Fetched": "جلب", "Fetching": "يجلب",
  "Searched the web": "بحث في الويب", "Searching the web": "يبحث في الويب", "Loaded skill": "حمّل مهارة", "Loading skill": "يحمّل مهارة", "Asked": "سأل", "Asking": "يسأل",
  "Started in background": "بدأ في الخلفية", "Starting in background": "يبدأ في الخلفية", "Stopped job": "أوقف المهمة", "Stopping job": "يوقف المهمة",
  "Listed jobs": "سرد المهام", "Listing jobs": "يسرد المهام", "Read job output": "قرأ مخرجات المهمة", "Waiting for job output": "ينتظر مخرجات المهمة",
  "Planning": "يخطط", "Checked the to-do list": "راجع قائمة المهام", "Updated the to-do list": "حدّث قائمة المهام", "blocked by hook": "حجبه خطاف",
  "Goal achieved": "تحقق الهدف", "Goal blocked — needs you": "الهدف متوقف — يحتاجك", "How it was verified": "كيف تم التحقق", "Milestone:": "إنجاز:", "Goal set:": "تم تحديد الهدف:",
  "what the agent was told": "ما قيل للوكيل", "Goal not achieved yet — continuing": "لم يتحقق الهدف بعد — يتابع", "A stop hook failed — continuing": "فشل خطاف الإيقاف — يتابع",
  "To-do items still open — checking": "ما زالت هناك مهام مفتوحة — يتحقق", "AFH restarted — picking up where it left off": "أُعيد تشغيل AFH — يتابع من حيث توقف",
  "Earlier context was compacted — summary": "تم ضغط السياق السابق — الملخص", "No summary was kept for this compaction.": "لم يُحفظ ملخص لهذا الضغط.",
  "Summarising older messages to free up context…": "جارٍ تلخيص الرسائل القديمة لتوفير مساحة في السياق…",
  // delegation / subagents
  "Subagents": "الوكلاء الفرعيون", "Subagent": "وكيل فرعي", "Subagent task": "مهمة وكيل فرعي", "Watch": "شاهد", "Brief": "المهمة", "Full report": "التقرير الكامل", "Starting": "يبدأ", "Done": "تم", "Failed": "فشل", "Preparing": "يحضّر",
  "Needs approval": "يحتاج موافقة", "What the lead asked": "ما طلبه القائد", "What it reported": "ما أبلغ به", "What it replied": "ما ردّ به", "Working on it…": "يعمل عليه…",
  "No subagents in this thread yet.": "لا يوجد وكلاء فرعيون في هذه المحادثة بعد.", "Open the subagent's thread beside this one": "افتح محادثة الوكيل الفرعي بجانب هذه",
  "Open as its own thread": "افتحها كمحادثة مستقلة", "Nothing to watch.": "لا شيء للمشاهدة.", "Delegation failed": "فشل التفويض", "continued": "متابعة", "background": "في الخلفية", "worktree": "نسخة عمل",
  "Helper": "المساعد", "thread model": "نموذج المحادثة",
  // dock: goal, to-do, jobs
  "Current goal": "الهدف الحالي", "Set a new goal": "حدّد هدفًا جديدًا", "Achieved goals": "الأهداف المُحقَّقة", "Completed lists": "القوائم المكتملة", "No achieved goals in this thread yet.": "لا توجد أهداف مُحقَّقة في هذه المحادثة بعد.", "No completed to-do lists yet.": "لا توجد قوائم مهام مكتملة بعد.", "To-do list": "قائمة المهام",
  "To-do": "المهام", "empty": "فارغة", "All done": "اكتمل كل شيء", "Add a step… (Enter)": "أضف خطوة… (Enter)", "Collapse": "طيّ", "Expand": "توسيع",
  "Mark done": "علّمها منجزة", "Mark not done": "علّمها غير منجزة", "Mark in progress": "علّمها قيد التنفيذ", "Not in progress": "ليست قيد التنفيذ", "Remove": "إزالة",
  "Double-click to edit": "انقر مرتين للتعديل", "Goal achieved · set by the agent": "تحقق الهدف · حدده الوكيل", "Goal · set by the agent": "الهدف · حدده الوكيل",
  "Goal · from your request": "الهدف · من طلبك", "Goal blocked": "الهدف متوقف", "Goal paused": "الهدف متوقف مؤقتًا", "Autopilot off": "الطيار الآلي متوقف", "Autopilot on": "الطيار الآلي يعمل",
  "Autopilot paused": "الطيار الآلي متوقف مؤقتًا", "Edit goal": "عدّل الهدف", "Goal actions": "إجراءات الهدف", "Mark achieved": "علّمه متحققًا", "Reopen goal": "أعد فتح الهدف",
  "Back to active, fresh autopilot budget": "عودة إلى النشاط، بميزانية طيار آلي جديدة", "Pause goal": "أوقف الهدف مؤقتًا", "The agent stops working toward it": "يتوقف الوكيل عن العمل عليه",
  "Edit…": "تعديل…", "Remove goal": "أزل الهدف", "Remove the goal?": "إزالة الهدف؟", "Goal marked achieved": "عُلّم الهدف متحققًا", "Goal reopened": "أُعيد فتح الهدف", "Goal paused.": "أوقف الهدف مؤقتًا.",
  "Set a goal": "حدّد هدفًا", "Edit the goal": "عدّل الهدف", "Done when": "يكتمل عندما", "Autopilot": "الطيار الآلي", "Continuations": "مرات المتابعة",
  "Keep working until the goal is achieved, without stopping to ask": "واصل العمل حتى يتحقق الهدف دون التوقف للسؤال",
  "How many times autopilot may send it back to work per message": "كم مرة يمكن للطيار الآلي إعادته للعمل في كل رسالة",
  "Tell the agent what done looks like. It plans the steps in its to-do list, works through them, verifies the result, and reports the goal achieved — or blocked, if it needs you.":
    "أخبر الوكيل كيف يبدو الإنجاز. سيخطط الخطوات في قائمة مهامه، وينفّذها، ويتحقق من النتيجة، ثم يبلغ عن تحقق الهدف — أو توقفه إن احتاجك.",
  "Cancel": "إلغاء", "Save": "حفظ", "Set goal": "حدّد الهدف", "Start now": "ابدأ الآن", "Save & start": "احفظ وابدأ", "Goal saved": "تم حفظ الهدف", "Goal set — working on it": "تم تحديد الهدف — يعمل عليه",
  "Describe the goal first.": "صِف الهدف أولًا.", "Background jobs": "مهام الخلفية", "No background jobs in this thread.": "لا توجد مهام خلفية في هذه المحادثة.",
  "Dismiss": "تجاهل", "Stop": "إيقاف", "stopped": "متوقفة", "Background jobs (finished)": "مهام الخلفية (منتهية)",
  // commands menu
  "Commands": "الأوامر", "↑↓ choose · Enter run · Esc close": "↑↓ للاختيار · Enter للتشغيل · Esc للإغلاق", "built-in": "مدمج", "project": "المشروع", "global": "عام", "yours": "أوامرك",
  "Start a thread first": "ابدأ محادثة أولًا", "Compacting…": "جارٍ الضغط…", "Older messages summarised": "تم تلخيص الرسائل القديمة", "Nothing to compact yet": "لا يوجد ما يُضغط بعد",
  // context popover & drawer
  "In the window now": "في النافذة الآن", "Model": "النموذج", "Mode": "الوضع", "Messages": "الرسائل", "Tokens this thread": "رموز هذه المحادثة", "From the prompt cache": "من ذاكرة التعليمات المؤقتة",
  "Cost": "التكلفة", "plan (no per-token cost)": "خطة (بلا تكلفة لكل رمز)", "price not set": "السعر غير محدد", "Compact now": "اضغط الآن", "Context editor": "محرر السياق",
  "Summarise older messages now to free up context": "لخّص الرسائل القديمة الآن لتوفير مساحة في السياق",
  "Set this model's price in Settings → Usage & cost to track spending.": "حدّد سعر هذا النموذج في الإعدادات ← الاستخدام والتكلفة لتتبع الإنفاق.",
  "No file changes in this thread yet.": "لا توجد تغييرات على الملفات في هذه المحادثة بعد.", "What the model is told": "ما يُقال للنموذج", "Close": "إغلاق",
  "When the model writes or edits a file, or runs a command, it appears here as it happens.": "عندما يكتب النموذج ملفًا أو يعدّله أو يشغّل أمرًا يظهر هنا لحظة بلحظة.", "Running a command": "يشغّل أمرًا", "Ran a command": "شغّل أمرًا", "Waiting for the first output…": "بانتظار أول مخرجات…", "(no output)": "(لا مخرجات)", "follow": "متابعة",
  "Loading the file…": "جارٍ تحميل الملف…", "Waiting for the file path…": "بانتظار مسار الملف…", "Waiting for the text to replace…": "بانتظار النص المراد استبداله…",
  "Locating the text to replace…": "جارٍ تحديد النص المراد استبداله…", "Preparing the file…": "جارٍ تحضير الملف…", "done": "تم", "live": "مباشر",
  "The text to replace isn't in this copy of the file (it may have changed).": "النص المراد استبداله غير موجود في هذه النسخة من الملف (ربما تغيّر).",
  // thread menu, dialogs, toasts
  "Rename": "إعادة تسمية", "Fork thread": "انسخ المحادثة", "Edit context…": "عدّل السياق…", "Change or remove anything the model sees": "غيّر أو احذف أي شيء يراه النموذج",
  "His desk": "مكتبه", "He sees": "شايف", "On his desk": "على مكتبه", "Nothing, free": "فاضي", "No other computer": "مفيش كمبيوتر تاني", "A session": "جلسة",
  "Out working": "خرج يشتغل", "Open it": "افتحها", "Moving…": "جارٍ النقل…", "Open the session": "افتح الجلسة",
  "Moved: its files, chat and context go on there": "تم النقل: الملفات والمحادثة والسياق تكمل هناك",
  "Continue on…": "أكمل على…", "Its files, chat and context go to another of your computers": "تنتقل ملفاتها ومحادثتها وسياقها إلى جهاز آخر من أجهزتك",
  "Bring it here": "أعِدها إلى هنا", "No other computer of yours is online. Open AFH there, signed in to the same account.": "لا يوجد جهاز آخر لك متصل الآن. افتح AFH عليه بالحساب نفسه.",
  "Export thread…": "صدّر المحادثة…", "Save as .afh-session.json to share or move": "احفظ كملف ‎.afh-session.json‎ للمشاركة أو النقل", "Copy as Markdown": "انسخ بتنسيق Markdown",
  "Archive": "أرشفة", "Delete": "حذف", "Delete thread": "حذف المحادثة", "Delete thread?": "حذف المحادثة؟", "Rename thread": "إعادة تسمية المحادثة", "Thread archived": "تمت أرشفة المحادثة",
  "Thread copied": "تم نسخ المحادثة", "Forked into a new thread": "نُسخت إلى محادثة جديدة", "Confirm": "تأكيد", "Keep": "إبقاء", "Put it back": "أرجعها", "Undone": "تم التراجع", "Rewound.": "تم الإرجاع.",
  "Import a thread": "استيراد محادثة", "From a file": "من ملف", "From Zadloop": "من Zadloop", "Choose a file…": "اختر ملفًا…", "or paste JSON:": "أو الصق JSON:", "Import pasted JSON": "استورد JSON الملصق",
  "Import this thread": "استورد هذه المحادثة", "Import": "استيراد", "Reading…": "جارٍ القراءة…", "Open a project folder first.": "افتح مجلد مشروع أولًا.",
  "Merge": "دمج", "Copy folder path": "انسخ مسار المجلد", "Open the folder": "افتح المجلد", "Remove worktree…": "أزل نسخة العمل…", "Branch": "الفرع", "Made from": "مأخوذ من",
  "Merge this thread's branch?": "دمج فرع هذه المحادثة؟", "Remove the worktree?": "إزالة نسخة العمل؟", "Worktree removed": "أُزيلت نسخة العمل", "Path copied": "تم نسخ المسار",
  "Creating a worktree…": "جارٍ إنشاء نسخة عمل…", "Approval needed": "مطلوبة موافقة", "Run failed": "فشل التشغيل", "The thread finished": "انتهت المحادثة",
  "Applying changes…": "جارٍ تطبيق التغييرات…", "Use the paperclip to attach files": "استخدم مشبك الورق لإرفاق الملفات", "Add a provider and pick a model first": "أضف مزوّدًا واختر نموذجًا أولًا",
  // settings: navigation and common
  "General": "عام", "Appearance": "المظهر", "Personalization": "التخصيص", "Agent": "الوكيل", "Delegation": "التفويض", "Models & providers": "النماذج والمزوّدون",
  "Usage & cost": "الاستخدام والتكلفة", "Skills": "المهارات", "MCP servers": "خوادم MCP", "Prompts & agents": "التعليمات والوكلاء", "Hooks": "الخطافات",
  "Remote control": "التحكم عن بُعد", "About": "حول", "Changes save automatically unless a Save button is shown.": "تُحفظ التغييرات تلقائيًا ما لم يظهر زر حفظ.", "Close (Esc)": "إغلاق (Esc)",
  "Saved": "تم الحفظ", "Removed": "تمت الإزالة", "Deleted": "تم الحذف", "Add": "إضافة", "Edit": "تعديل", "Reset": "إعادة تعيين", "Use": "استخدم", "Test": "اختبار",
  "Restart": "إعادة تشغيل", "Name": "الاسم", "Description": "الوصف", "When": "متى", "Type": "النوع", "Off": "إيقاف", "On": "تشغيل", "Templates": "القوالب",
  // general
  "How Agent Flow Harness behaves. Looks are in Appearance.": "كيف يتصرف Agent Flow Harness. الشكل في قسم المظهر.", "New threads": "المحادثات الجديدة", "Default mode": "الوضع الافتراضي",
  "Build, Plan, Delegate or one of your agents": "بناء، أو تخطيط، أو تفويض، أو أحد وكلائك", "Default approval mode": "وضع الموافقة الافتراضي",
  "Ask first shows every edit and command before it runs": "«اسأل أولًا» يعرض كل تعديل وأمر قبل تنفيذه", "Reopen the last thread on start": "افتح آخر محادثة عند البدء",
  "Conversation": "المحادثة", "Show thinking": "إظهار التفكير", "Display the model's reasoning when it shares it": "اعرض تفكير النموذج عندما يشاركه",
  "Show model, tokens and time under replies": "اعرض النموذج والرموز والوقت أسفل الردود", "Otherwise only on hover": "وإلا فعند المرور فقط", "Send with": "الإرسال بـ",
  "Ask before deleting a thread": "اسأل قبل حذف محادثة", "Live file view": "عرض الملفات المباشر", "Open a side pane and show files being written or edited as it happens": "افتح لوحة جانبية واعرض الملفات أثناء كتابتها أو تعديلها",
  "Notifications": "الإشعارات", "When you're in another window": "عندما تكون في نافذة أخرى", "Sounds": "الأصوات", "A short tone when a run finishes or needs your approval": "نغمة قصيرة عندما ينتهي التشغيل أو يحتاج موافقتك",
  "Desktop notifications": "إشعارات سطح المكتب", "System notification when a thread finishes or needs approval": "إشعار نظام عندما تنتهي محادثة أو تحتاج موافقة", "Keyboard": "لوحة المفاتيح",
  "Language & direction": "اللغة والاتجاه", "Interface language": "لغة الواجهة", "Layout direction": "اتجاه التخطيط", "Automatic": "تلقائي", "Left to right": "من اليسار لليمين", "Right to left": "من اليمين لليسار",
  "The conversation always follows the text: Arabic paragraphs read right to left, English left to right.": "المحادثة تتبع النص دائمًا: الفقرات العربية من اليمين لليسار والإنجليزية من اليسار لليمين.",
  // appearance
  "Make it yours: theme, colors, type, shape and motion. Changes apply instantly.": "اجعله لك: السمة والألوان والخط والشكل والحركة. تُطبّق التغييرات فورًا.",
  "Theme": "السمة", "Follow system": "اتبع النظام", "Dark": "داكن", "Light": "فاتح", "Dark themes": "السمات الداكنة", "Light themes": "السمات الفاتحة", "dark": "داكنة", "light": "فاتحة",
  "Custom": "مخصصة", "your colors": "ألوانك", "Background": "الخلفية", "Text": "النص", "Accent": "لون التمييز", "Buttons, focus rings, the active thread, the delegation cards": "الأزرار وحلقات التركيز والمحادثة النشطة وبطاقات التفويض",
  "Font": "الخط", "Text size": "حجم النص", "Shape & layout": "الشكل والتخطيط", "Corner roundness": "استدارة الزوايا", "Density": "الكثافة", "Comfortable": "مريح", "Compact": "مضغوط",
  "type / for commands": "اكتب / للأوامر", "Build": "بناء", "Plan": "تخطيط", "Delegate": "تفويض", "The default mode. Reads, edits and runs code in the project.": "الوضع الافتراضي. يقرأ الكود ويعدّله ويشغّله في المشروع.",
  "Investigates and proposes a plan without changing anything.": "يدرس ويقترح خطة دون تغيير أي شيء.", "Leads the work and delegates tasks to your delegate models.": "يقود العمل ويفوّض المهام إلى نماذجك المفوَّضة.",
  "Red Team": "الفريق الأحمر",
  "Security audit of your own project: finds exploitable weaknesses (auth/OTP, access control, injection, secrets) and reports fixes. Does not change code.": "تدقيق أمني لمشروعك: يجد الثغرات القابلة للاستغلال (المصادقة/رمز OTP، التحكم في الصلاحيات، الحقن، الأسرار) ويقترح الإصلاحات. لا يغيّر الكود.",
  "Create or edit agents…": "أنشئ وكلاء أو عدّلهم…", "Effort ": "الجهد ", "Type a command, thread, model or theme…": "اكتب أمرًا أو محادثة أو نموذجًا أو سمة…", "Actions": "إجراءات", "Thread": "المحادثة",
  "Threads": "المحادثات", "Models": "النماذج", "Themes": "السمات", "English interface": "الواجهة الإنجليزية", "Compact now ": "اضغط الآن ", "Summarise older messages": "لخّص الرسائل القديمة", "Bubbles on the right, or flat with an accent bar": "فقاعات على الجانب، أو مسطحة بشريط ملوّن", "Bubbles": "فقاعات", "Flat": "مسطحة",
  "Glass effect": "تأثير زجاجي", "Translucent composer, sidebar and menus": "صندوق كتابة وشريط جانبي وقوائم شبه شفافة", "Motion": "الحركة", "Animations": "الحركات",
  "Messages, panels, menus": "الرسائل واللوحات والقوائم", "Animation speed": "سرعة الحركة", "Logo flows while a model works": "الشعار يتحرك أثناء عمل النموذج", "Preview": "معاينة",
  "Custom CSS": "CSS مخصص", "For power users: anything here is injected into the app": "للمستخدمين المتقدمين: أي شيء هنا يُضاف إلى التطبيق", "Apply": "تطبيق", "Applied": "تم التطبيق",
  // personalization
  "Tell the agent about you and how you like to work. This becomes an instructions file every thread reads.": "عرّف الوكيل بنفسك وبطريقة عملك. يصبح هذا ملف تعليمات تقرؤه كل محادثة.",
  "Use personalization": "استخدم التخصيص", "Turn off to send none of this to the model": "أوقفه كي لا يُرسل شيء من هذا للنموذج", "About you": "عنك",
  "What should it call you?": "بماذا يناديك؟", "What do you do?": "ماذا تعمل؟", "Anything else it should know?": "هل هناك شيء آخر يجب أن يعرفه؟", "How it responds": "كيف يرد",
  "Response length": "طول الرد", "Concise": "موجز", "Balanced": "متوازن", "Detailed": "مفصّل", "Tone": "النبرة", "Custom instructions": "تعليمات مخصصة",
  "Plain text or Markdown. Added to every thread's instructions.": "نص عادي أو Markdown. يُضاف إلى تعليمات كل محادثة.", "Personalization saved — applies to the next message": "حُفظ التخصيص — يُطبّق من الرسالة التالية",
  // agent tab
  "How the agent works through a task: its step budget, the to-do list, goals with autopilot, and the error checks it gets after every edit.": "كيف ينجز الوكيل المهمة: عدد خطواته، وقائمة المهام، والأهداف مع الطيار الآلي، وفحوص الأخطاء بعد كل تعديل.",
  "Work loop": "حلقة العمل", "Steps per run": "الخطوات لكل تشغيل", "The most model calls one message may trigger before AFH stops and waits for you": "أقصى عدد من استدعاءات النموذج لرسالة واحدة قبل أن يتوقف AFH وينتظرك",
  "Check the to-do list before finishing": "راجع قائمة المهام قبل الإنهاء", "If the agent ends its turn with open to-do items, it is asked once to finish them or update the list": "إذا أنهى الوكيل دوره والمهام مفتوحة يُطلب منه مرة واحدة إكمالها أو تحديث القائمة",
  "Goals": "الأهداف", "Goals for every multi-step task": "هدف لكل مهمة متعددة الخطوات", "Off: the agent sets a goal only when you ask for one. On: when it plans 3 or more steps, your request becomes the thread's goal": "إيقاف: لا يحدّد الوكيل هدفًا إلا إذا طلبتَ ذلك. تشغيل: عندما يخطط لثلاث خطوات أو أكثر، يصبح طلبك هدف المحادثة",
  "Autopilot by default": "الطيار الآلي افتراضيًا", "New goals keep the agent working until it reports them achieved or blocked": "الأهداف الجديدة تُبقي الوكيل يعمل حتى يبلغ عن تحققها أو توقفها",
  "Fallback model": "النموذج الاحتياطي",
  "When the thread's model fails for good (its provider is down, a limit, a refusal), the rest of that run goes to this model. The thread's own choice is not changed": "إذا تعطّل نموذج المحادثة نهائيًا (المزوّد متوقف، حدّ الاستخدام، رفض)، ينتقل باقي التشغيل إلى هذا النموذج. اختيار المحادثة نفسه لا يتغيّر",
  "Ask about addresses from outside": "السؤال عن العناوين القادمة من الخارج",
  "A command that names an address you never gave, one that came from a web page or a connected app the thread read, is put to you even in a thread that runs commands without asking. Once per address per thread": "أي أمر يذكر عنوانًا لم تعطه أنت، بل جاء من صفحة ويب أو تطبيق متصل قرأته المحادثة، يُعرض عليك حتى في محادثة تنفّذ الأوامر دون سؤال. مرة واحدة لكل عنوان في كل محادثة",
  "Connected apps' tools on demand": "أدوات التطبيقات المتصلة عند الحاجة",
  "With many connected apps, only the tools a thread has used are described to the model in each request; it finds the others by what they do. Smaller, cheaper requests and better tool choices": "مع كثرة التطبيقات المتصلة، لا يوصف للنموذج في كل طلب إلا الأدوات التي استخدمتها المحادثة، ويجد الباقي بحسب وظيفته. طلبات أصغر وأرخص واختيار أدق للأدوات",
  "Wait when the connection drops": "الانتظار عند انقطاع الاتصال",
  "If the provider cannot be reached at all (no Wi-Fi, the laptop was asleep), the run waits up to 30 minutes for the connection and carries on by itself instead of failing": "إذا تعذّر الوصول إلى المزوّد تمامًا (لا يوجد واي فاي، أو كان الحاسوب نائمًا)، ينتظر العمل حتى 30 دقيقة لعودة الاتصال ثم يكمل وحده بدل أن يفشل",
  "Prepare the summary ahead of time": "تجهيز الملخّص مسبقًا",
  "When the window is nearly full the summary is written in the background, so the run does not stop to wait for it when the limit is reached": "عند اقتراب امتلاء النافذة يُكتب الملخّص في الخلفية، فلا يتوقف العمل لانتظاره عند بلوغ الحد",
  "Model that writes the summary": "النموذج الذي يكتب الملخّص",
  "A cheaper or faster model can write it. If that model fails, the thread's own model does": "يمكن أن يكتبه نموذج أرخص أو أسرع. إن فشل، يكتبه نموذج المحادثة نفسه",
  "The thread's own model": "نموذج المحادثة نفسه",
  "Undo what commands change": "تراجع عمّا تغيّره الأوامر",
  "Before a command that may write, AFH photographs the project folder into its own store, so Undo also puts back files a formatter, a generator or a git command changed. Very large folders are skipped": "قبل أي أمر قد يكتب، يلتقط AFH صورة لمجلد المشروع في مخزن خاص به، فيعيد التراجع أيضًا الملفات التي غيّرها منسِّق أو مولِّد أو أمر git. المجلدات الضخمة جدًا تُتخطّى",
  "Check goals independently": "تحقّق مستقل من الأهداف", "Tell the agent when a background job ends": "أبلِغ الوكيل عند انتهاء مهمة في الخلفية", "Not confirmed": "غير مؤكَّد",
  "A second, fresh model call decides whether a goal is really reached, from what was actually run in the thread and not from the agent's own word. One short extra call each time the agent stops or reports a goal done": "طلب ثانٍ مستقل للنموذج يحكم هل تحقق الهدف فعلًا، من الأوامر التي نُفّذت في المحادثة وليس من كلام الوكيل عن نفسه. طلب قصير إضافي كلما توقف الوكيل أو أعلن تحقق الهدف",
  "A build or server it started in the background that ends on its own is reported to it, and wakes the thread if it was waiting (three times at most until you write again)": "أي بناء أو خادم شغّله في الخلفية وانتهى من نفسه يُبلَّغ به، وتستيقظ المحادثة إن كانت تنتظره (ثلاث مرات على الأكثر حتى تكتب من جديد)",
  "Continuations per message": "مرات المتابعة لكل رسالة", "How often autopilot may send the agent back to work before it waits for you": "كم مرة يعيد الطيار الآلي الوكيل للعمل قبل أن ينتظرك",
  "Pick up after a restart": "المتابعة بعد إعادة التشغيل", "If AFH closes while a thread is working (an update, a crash), it continues that thread when it opens again": "إذا أُغلق AFH أثناء عمل محادثة (تحديث أو عطل) يتابعها عند فتحه مجددًا",
  "Error checks after edits": "فحص الأخطاء بعد التعديل", "When a step changes files, AFH checks them and gives the problems straight back to the model": "عندما تغيّر خطوة ملفات يفحصها AFH ويعيد المشكلات للنموذج مباشرة",
  "TypeScript type check": "فحص أنواع TypeScript", "ruff for Python": "ruff لبايثون", "Your own checks": "فحوصك الخاصة", "Add check": "أضف فحصًا", "Check added": "أُضيف الفحص",
  "No custom checks. The built-in ones run without setup.": "لا توجد فحوص مخصصة. الفحوص المدمجة تعمل دون إعداد.", "Files": "الملفات", "Comma-separated patterns": "أنماط مفصولة بفواصل",
  // hooks, commands, usage
  "Your hooks": "خطافاتك", "Add hook": "أضف خطافًا", "Hook added": "أُضيف الخطاف", "Hook saved": "حُفظ الخطاف", "No hooks yet. Start from a template below or add your own.": "لا توجد خطافات بعد. ابدأ من قالب أدناه أو أضف خطافك.",
  "Before a tool runs": "قبل تشغيل أداة", "After a tool succeeds": "بعد نجاح أداة", "When the agent finishes": "عندما ينتهي الوكيل", "One click fills the form; review the command before saving": "نقرة واحدة تملأ النموذج؛ راجع الأمر قبل الحفظ",
  "Run the tests before finishing": "شغّل الاختبارات قبل الإنهاء", "Format Python files after edits": "نسّق ملفات بايثون بعد التعديل", "Prettier after edits": "Prettier بعد التعديل",
  "Block dangerous commands": "احجب الأوامر الخطرة", "Log every command": "سجّل كل أمر", "Hooks run with your permissions.": "تعمل الخطافات بصلاحياتك.", "Only add commands you understand.": "أضف فقط الأوامر التي تفهمها.",
  "Your commands": "أوامرك", "New command": "أمر جديد", "Add command": "أضف أمرًا", "No saved commands.": "لا توجد أوامر محفوظة.", "From files": "من الملفات", "Built in": "مدمجة",
  "Stored in AFH's settings, available in every project": "محفوظة في إعدادات AFH ومتاحة في كل مشروع",
  "Last 30 days": "آخر 30 يومًا", "Spent": "المُنفق", "Tokens": "الرموز", "From cache": "من الذاكرة المؤقتة", "By model": "حسب النموذج", "Steps": "الخطوات", "In": "داخل", "Out": "خارج",
  "Price / 1M": "السعر / مليون", "Spending limits": "حدود الإنفاق", "Per thread": "لكل محادثة", "Per day": "يوميًا", "USD a single thread may spend": "ما يمكن أن تنفقه محادثة واحدة بالدولار",
  "USD across all threads today": "إجمالي اليوم لكل المحادثات بالدولار", "Limit saved": "حُفظ الحد", "Spending per day": "الإنفاق اليومي", "Tokens per day (no priced model used yet)": "الرموز يوميًا (لم يُستخدم نموذج مسعّر بعد)",
  "No model calls in the last 30 days.": "لا توجد استدعاءات للنماذج في آخر 30 يومًا.", "flat-rate plan": "خطة بسعر ثابت",
  // models
  "Paste an API key for the providers you use, or add any compatible endpoint. Then keep only the models you actually use in the picker.": "الصق مفتاح API للمزوّدين الذين تستخدمهم أو أضف أي نقطة اتصال متوافقة، ثم أبقِ فقط النماذج التي تستخدمها فعلًا.",
  "Default model": "النموذج الافتراضي", "Default model saved": "حُفظ النموذج الافتراضي", "Your providers": "مزوّدوك", "Toggle which models appear in the model picker": "اختر النماذج التي تظهر في قائمة النماذج",
  "Refresh models": "حدّث النماذج", "Model lists refreshed": "تم تحديث قوائم النماذج", "Models refreshed": "تم تحديث النماذج", "Filter models…": "صفِّ النماذج…", "Show all": "أظهر الكل", "Hide all": "أخفِ الكل",
  "Models on this computer": "النماذج على هذا الجهاز", "Scan": "فحص", "Scan again": "افحص مجددًا", "Scanning…": "جارٍ الفحص…", "Add a provider": "أضف مزوّدًا", "Custom endpoint": "نقطة اتصال مخصصة",
  "Connect": "اتصال", "API key": "مفتاح API", "Base URL": "العنوان الأساسي", "Model ids": "معرّفات النماذج", "Picker updated": "تم تحديث القائمة", "Discard": "تجاهل",
  "Model visibility changed.": "تغيّرت النماذج الظاهرة.", "Search all models…": "ابحث في كل النماذج…", "Providers": "المزوّدون", "Add or manage providers…": "أضف المزوّدين أو أدرهم…",
  "Effort": "الجهد", "Effort levels": "مستويات الجهد", "Context window (tokens)": "نافذة السياق (رموز)", "Max output (tokens)": "أقصى مخرجات (رموز)", "Takes in besides text": "يقبل غير النص",
  "Reads images": "يقرأ الصور", "Understands video": "يفهم الفيديو", "Understands audio": "يفهم الصوت", "Reads PDFs": "يقرأ ملفات PDF", "reasoning": "تفكير", "no tools": "بلا أدوات", "edited": "معدّل",
  "Correct this model's context, effort levels or inputs": "صحّح سياق هذا النموذج أو مستويات جهده أو مدخلاته", "Back to the catalog's facts": "عاد إلى بيانات الكتالوج",
  // about
  "Version": "الإصدار", "Share": "مشاركة", "Paste": "لصق", "Share code": "رمز المشاركة", "From another AFH": "من AFH آخر", "Add a shared provider": "أضف مزوّدًا تمت مشاركته", "Paste the code someone copied with Share. AFH adds the provider with their settings, and their accounts if they included them.": "الصق الرمز الذي نسخه أحدهم بزر المشاركة. يضيف AFH المزوّد بإعداداته، وحساباته إن كان قد ضمّنها.", "Someone shared a provider with you from their AFH: its address, models, effort levels and, if they chose, its accounts. Paste their code.": "شارك أحدهم معك مزوّدًا من AFH الخاص به: عنوانه ونماذجه ومستويات الجهد، وحساباته إن اختار ذلك. الصق رمزه.", "Copy share code": "انسخ رمز المشاركة", "Copy again": "انسخ مجددًا", "Include keys and sign-ins": "ضمّن المفاتيح وتسجيلات الدخول", "Off shares only the settings.": "عند الإيقاف تُشارَك الإعدادات فقط.", "Password": "كلمة المرور", "Optional. They type it when they paste the code.": "اختيارية. يكتبها الطرف الآخر عند لصق الرمز.", "No password": "بلا كلمة مرور", "One code that adds this provider to another AFH exactly as you have it: the logo, the address, the models, the effort levels and every setting.": "رمز واحد يضيف هذا المزوّد إلى AFH آخر كما هو عندك تمامًا: الشعار والعنوان والنماذج ومستويات الجهد وكل الإعدادات.", "Anyone with this code can use these accounts as you do, until you remove the key or sign out. Send it only to people you trust, and lock it with a password when it goes through a chat app.": "أي شخص لديه هذا الرمز يستطيع استخدام هذه الحسابات مثلك، حتى تحذف المفتاح أو تسجّل الخروج. أرسله فقط لمن تثق به، واقفله بكلمة مرور إذا أرسلته عبر تطبيق محادثة.", "This code is locked": "هذا الرمز مقفل", "Reading the code…": "جارٍ قراءة الرمز…", "Replace mine": "استبدل الذي عندي", "Add only its accounts": "أضف حساباته فقط", "Keep both": "احتفظ بالاثنين", "Add as a second provider": "أضفه كمزوّد ثانٍ", "Ask the person who shared it for the password.": "اطلب كلمة المرور ممن شاركه.", "That password doesn't open it.": "كلمة المرور هذه لا تفتحه.", "Your settings and accounts for it are replaced with the shared ones.": "تُستبدل إعداداتك وحساباتك له بالتي تمت مشاركتها.", "Your settings stay. Its accounts join yours; ones you already have aren't added twice.": "تبقى إعداداتك. تنضم حساباته إلى حساباتك، ولا يُضاف ما لديك مرتين.", "Add your own key or sign in after it's added.": "أضف مفتاحك أو سجّل الدخول بعد إضافته.", "Settings only": "الإعدادات فقط", "No account": "لا يوجد حساب", "Add a provider someone shared with you": "أضف مزوّدًا شاركه أحدهم معك", "Copy one code that adds this provider, with its settings and accounts, to another AFH": "انسخ رمزًا واحدًا يضيف هذا المزوّد بإعداداته وحساباته إلى AFH آخر", "Sign-ins are shared as they are. Some services end the older copy when the other one renews its sign-in, so one of you may have to sign in again.": "تُشارَك تسجيلات الدخول كما هي. بعض الخدمات تُنهي النسخة الأقدم عندما تجدّد الأخرى تسجيل دخولها، فقد يحتاج أحدكما إلى تسجيل الدخول مجددًا.", "Made by Mostafa Adel": "من صنع مصطفى عادل", "The creator and developer of AFH. Say hi, ask a question or report a problem.": "صانع AFH ومطوّره. سلّم عليه، اسأله، أو بلّغه عن مشكلة.", "Engine": "المحرك", "Models available": "النماذج المتاحة", "Reload engine": "أعد تحميل المحرك", "Where things live": "أين تُحفظ الأشياء", "Open source": "مفتوح المصدر",
  "Everything stays on this computer.": "كل شيء يبقى على هذا الجهاز.",
  // 1.7: schedules, developer, bug report, updates, browser, voice, images
  "Schedules": "الجدولة", "Developer": "المطوّر", "Report a bug": "الإبلاغ عن مشكلة", "Jobs": "المهام", "New job": "مهمة جديدة", "Repeat": "التكرار", "Every": "كل",
  "At minute": "عند الدقيقة", "Day": "اليوم", "Time": "الوقت", "Project": "المشروع", "Permissions": "الصلاحيات",
  "Run now": "شغّل الآن", "Other…": "أخرى…", "API keys": "مفاتيح API", "Create key": "أنشئ مفتاحًا", "Where the API is": "مكان الواجهة البرمجية", "Address right now": "العنوان الحالي",
  "Discovery file": "ملف الاكتشاف", "Fixed port": "منفذ ثابت", "Interactive reference": "المرجع التفاعلي", "Quick start": "بداية سريعة", "Open": "فتح",
  "What went wrong": "ما الذي حدث", "Include the backend log": "أرفق سجل الخادم", "Create report": "أنشئ التقرير", "What goes in the zip": "محتويات الملف المضغوط", "Bug report saved": "تم حفظ تقرير المشكلة",
  "Updates": "التحديثات", "Status": "الحالة", "Check now": "تحقق الآن", "Download": "تنزيل", "Restart to update": "أعد التشغيل للتحديث", "Restart now": "أعد التشغيل الآن", "Restart when they finish": "أعد التشغيل عندما تنتهي",
  "A thread is still working": "ما زالت محادثة تعمل",
  "Restarting now stops their work halfway. AFH can wait and restart by itself the moment they finish.": "إعادة التشغيل الآن توقف عملها في منتصفه. يمكن لـ AFH أن ينتظر ويعيد التشغيل وحده لحظة انتهائها.",
  "AFH will restart to update when the running threads finish": "سيعيد AFH التشغيل للتحديث عندما تنتهي المحادثات الجارية",
  "The model was repeating the same step. AFH told it to try something else.": "كان النموذج يكرر الخطوة نفسها. طلب منه AFH أن يجرب طريقة أخرى.",
  "Stopped: the model kept repeating the same step. Send a message to continue.": "توقف: ظل النموذج يكرر الخطوة نفسها. أرسل رسالة للمتابعة.",
"Download updates automatically": "نزّل التحديثات تلقائيًا",
  "Update address": "عنوان التحديثات", "Checking for a new version…": "جارٍ البحث عن إصدار جديد…", "Set the update address below to get updates": "اضبط عنوان التحديثات أدناه لتصلك التحديثات",
  "Browser": "المتصفح", "Let the agent use a browser": "اسمح للوكيل باستخدام متصفح", "Show the browser window": "أظهر نافذة المتصفح", "Browser program": "برنامج المتصفح",
  "Voice": "الصوت", "Speech-to-text provider": "مزوّد تحويل الكلام إلى نص", "Language": "اللغة", "Compact the conversation at": "اضغط المحادثة عند",
  "Speak — your words are typed here": "تحدّث — تُكتب كلماتك هنا", "Stop and transcribe": "أوقف وحوّل إلى نص", "Stop and write it down": "أوقف واكتب كلامي", "AFH's own look, the same on Windows, the phone and the website: glass cards, a white key for the main action, your accent only where something needs you, and the logo's three colours as a thin line on whatever is working. It stands on Onyx's layout.": "شكل AFH نفسه، واحد على ويندوز والموبايل والموقع: كروت زجاجية، مفتاح أبيض للفعل الأساسي، لونك فقط حيث يحتاجك شيء، وألوان الشعار الثلاثة كخط رفيع على ما يعمل الآن. مبني على تخطيط Onyx.", "ChatGPT only for dictation": "ChatGPT للإملاء فقط", "Claude writes voice notes": "Claude يكتب الرسائل الصوتية", "The same live dictation as the mic on claude.ai, with your own Claude account: the words appear while you speak, in Arabic or English. It runs on claude.ai's website through your sign-in (not an official API), so claude.ai can change or stop it; if it fails, the dictation below is used": "نفس الإملاء المباشر الذي في مايك claude.ai، بحساب Claude الخاص بك: الكلمات تظهر وأنت تتكلم، بالعربي أو الإنجليزي. يعمل عبر موقع claude.ai بتسجيل دخولك (وليس API رسميًا)، فقد يغيّره claude.ai أو يوقفه؛ وإن فشل يُستخدم الإملاء الذي بالأسفل", "Signed in to claude.ai — your voice notes are written by Claude, live as you talk": "مسجّل الدخول إلى claude.ai — Claude يكتب رسائلك الصوتية مباشرة وأنت تتكلم", "Use Claude for voice notes": "استخدم Claude للرسائل الصوتية", "Off: the mic uses the dictation below even when Claude is signed in": "عند الإيقاف: يستخدم المايك الإملاء الذي بالأسفل حتى لو كان Claude مسجّلًا", "In the AFH desktop app: sign in to claude.ai there and the mic writes with Claude's live dictation": "في تطبيق AFH على الكمبيوتر: سجّل الدخول إلى claude.ai هناك، فيكتب المايك بإملاء Claude المباشر", "The mic button in the message box (yours and Rafiq's): speak, click again, and your words are typed in for you to check and send. Claude writes them when it is signed in here; otherwise ChatGPT's own dictation (ChatGPT (chat) signed in) or a speech-to-text (Whisper) endpoint of a provider you added. Rafiq's voice calls use ChatGPT's live voice.": "زر المايك في مربع الرسالة (عندك وعند رفيق): تكلّم، ثم اضغط مرة أخرى، فتُكتب كلماتك لتراجعها وترسلها. يكتبها Claude إذا كان مسجّلًا هنا؛ وإلا فإملاء ChatGPT نفسه (مع تسجيل ChatGPT (chat)) أو خدمة تحويل كلام (Whisper) من مزوّد أضفته. مكالمات رفيق الصوتية تستخدم صوت ChatGPT المباشر.", "ChatGPT only for calls": "ChatGPT للمكالمات فقط", "Keep the ChatGPT (chat) sign-in for Rafiq's voice calls (and dictation only when Claude isn't signed in): its models leave every model picker": "تسجيل دخول ChatGPT (chat) لمكالمات رفيق الصوتية فقط (وللإملاء فقط إن لم يكن Claude مسجّلًا)، ونماذجه تختفي من كل قوائم النماذج", "When Claude isn't used. Automatic uses your ChatGPT (chat) sign-in, then Groq, then OpenAI. ChatGPT keeps each recording in your account for 30 days": "عندما لا يُستخدم Claude. التلقائي يستخدم تسجيل دخول ChatGPT (chat)، ثم Groq، ثم OpenAI. ChatGPT يحتفظ بكل تسجيل في حسابك لمدة ٣٠ يومًا", "A code like ar or en. Empty: the app's language (Arabic or English)": "رمز مثل ar أو en. فارغ: لغة التطبيق (عربي أو إنجليزي)", "Sign in to claude.ai in the window that opens. Your password goes only to claude.ai": "سجّل الدخول إلى claude.ai في النافذة التي ستفتح. كلمة سرّك تذهب إلى claude.ai فقط", "Claude now writes your voice notes": "Claude يكتب رسائلك الصوتية الآن", "Stop — Claude is writing it down": "أوقف — Claude يكتب كلامك", "Keep the ChatGPT (chat) sign-in just to write down what you say: its models leave every model picker": "تسجيل دخول ChatGPT (chat) يكتب ما تقوله فقط، ونماذجه تختفي من كل قوائم النماذج", "Automatic uses your ChatGPT (chat) sign-in, then Groq, then OpenAI. ChatGPT keeps each recording in your account for 30 days": "التلقائي يستخدم تسجيل دخول ChatGPT (chat)، ثم Groq، ثم OpenAI. ChatGPT يحتفظ بكل تسجيل في حسابك لمدة ٣٠ يومًا",
  "The mic button in the message box: speak, click again, and your words are typed in for you to check and send. With ChatGPT (chat) signed in, even on a free account, ChatGPT's own dictation writes them down, in any language. Without it, a speech-to-text (Whisper) endpoint of a provider you added.": "زر الميكروفون في صندوق الرسالة: تكلّم، ثم اضغط مرة أخرى، وتُكتب كلماتك لتراجعها وترسلها. مع تسجيل الدخول إلى ChatGPT (chat)، حتى بحساب مجاني، إملاء ChatGPT نفسه يكتبها بأي لغة. بدونه، خدمة تحويل كلام إلى نص (Whisper) من مزوّد أضفته.", "Didn't catch any words — try again": "لم تُلتقط أي كلمات — حاول مجددًا",
  "Scheduled job started": "بدأت مهمة مجدولة",
  // 1.16: design first
  // 1.18: ChatGPT normal-chat lane
  "ChatGPT (Codex)": "ChatGPT (Codex)", "ChatGPT (chat)": "ChatGPT (محادثة)",
  "Use your Plus, Pro or Team plan — no API key": "استخدم خطة Plus أو Pro أو Team — بدون مفتاح API",
  "The real GPT-6 family (Astra, Sol, Terra…) from your browser login — uses your ChatGPT plan, not your Codex credits": "عائلة GPT-6 الحقيقية (Astra وSol وTerra…) من تسجيل دخول متصفحك — تستخدم خطة ChatGPT لديك، وليس رصيد Codex",
  "Gemini (web)": "Gemini (ويب)", "Connect Gemini (web)": "ربط Gemini (ويب)", "Connect Gemini (web)?": "ربط Gemini (ويب)؟", "I understand, connect": "فهمت، اربط",
  "Gemini's own chat models from your browser login (gemini.google.com); Gemini's sandbox is cut off, every step runs in AFH": "نماذج محادثة Gemini نفسها من تسجيل دخولك في المتصفح (gemini.google.com)؛ بيئة Gemini المعزولة مقطوعة وكل خطوة تعمل داخل AFH",
  "This uses your Google login from the browser the way the Gemini website does, which Google's terms don't allow for other apps. Google could stop it working, or limit or ban the Google account, without warning. AFH keeps it to temporary chats (nothing in your Gemini history) and turns Gemini's own sandbox off so every step runs on your computer. Use an account you can afford to lose, if you accept that risk.": "هذا يستخدم تسجيل دخولك إلى جوجل من المتصفح كما يفعل موقع Gemini، وشروط جوجل لا تسمح بذلك للتطبيقات الأخرى. قد يوقف جوجل عمله، أو يقيّد حساب جوجل أو يحظره، دون تحذير. يستخدم AFH محادثات مؤقتة فقط (لا شيء في سجل Gemini) ويوقف بيئة Gemini المعزولة لتعمل كل خطوة على جهازك. استخدم حسابًا يمكنك تحمّل خسارته، إن قبلت هذه المخاطرة.",
  "Uses the Google login in your browser for Gemini's chat models. Every chat is temporary, and Gemini's own sandbox is cut off: what it does runs in AFH.": "يستخدم تسجيل دخول جوجل في متصفحك لنماذج محادثة Gemini. كل محادثة مؤقتة، وبيئة Gemini المعزولة مقطوعة: ما يفعله يعمل داخل AFH.",
  "Paste the gemini.google.com cookies: __Secure-1PSID and __Secure-1PSIDTS (a whole Cookie line works too)": "الصق ملفات تعريف الارتباط من gemini.google.com: ‏__Secure-1PSID و‎__Secure-1PSIDTS (سطر Cookie كامل يعمل أيضًا)",
  "Connect ChatGPT (chat)": "ربط ChatGPT (محادثة)", "Connect": "ربط", "Try the browser again": "جرّب المتصفح مجددًا",
  "Uses your existing ChatGPT login from your browser for the normal chat models. These don't use your Codex/work credits.": "يستخدم تسجيل دخولك الحالي إلى ChatGPT من متصفحك لنماذج المحادثة العادية. هذه لا تستهلك رصيد Codex أو العمل.",
  "Paste the chatgpt.com cookies, or the session token (both parts if it has .0 and .1)": "الصق ملفات تعريف الارتباط من chatgpt.com، أو رمز الجلسة (الجزأين معًا إن كان فيه ‎.0 و‎.1)",
  "Choose a design": "اختر تصميمًا", "Compare": "قارن", "Skip": "تخطَّ", "New options": "خيارات جديدة", "Full size": "الحجم الكامل", "View all": "عرض الكل",
  "Open in browser": "افتح في المتصفح", "Open full size": "افتح بالحجم الكامل", "Design": "التصميم", "Design options — skipped": "خيارات التصميم — تم التخطي",
  "Asked for new design options": "طُلبت خيارات تصميم جديدة", "Showed design options": "عرض خيارات التصميم", "Preparing design options": "جارٍ تجهيز خيارات التصميم",
  "Phone": "هاتف", "Tablet": "جهاز لوحي", "Desktop": "سطح المكتب", "Laptop": "حاسوب محمول", "App window": "نافذة تطبيق", "Smart watch": "ساعة ذكية", "TV": "تلفاز",
  "This mockup file is gone": "ملف هذا النموذج لم يعد موجودًا", "Close (Esc)": "إغلاق (Esc)",
  "Close without choosing; the agent goes with the option it thinks fits best": "أغلق دون اختيار؛ يختار الوكيل الخيار الأنسب برأيه",
  "None of these: the agent makes new options (say what to change in the notes)": "لا شيء منها: يصنع الوكيل خيارات جديدة (اكتب ما تريد تغييره في الملاحظات)",
  "The same screen in every option, side by side": "الشاشة نفسها في كل خيار، جنبًا إلى جنب", "Open this mockup in the browser panel": "افتح هذا النموذج في لوحة المتصفح",
  "Notes or a mix, e.g. \"A's colours with B's layout, bigger buttons\"": "ملاحظات أو مزيج، مثل \"ألوان A مع تخطيط B، وأزرار أكبر\"",
  // provider sign-in dialog (settings-models.js signIn)
  "Finish signing in in your browser. AFH continues on its own when you are done.": "أكمل تسجيل الدخول في المتصفح. سيتابع AFH وحده عندما تنتهي.",
  "Open the sign-in page again": "افتح صفحة تسجيل الدخول مرة أخرى", "Waiting for the browser…": "بانتظار المتصفح…", "Starting…": "جارٍ البدء…",
  "Use a code instead": "استخدم رمزًا بدلًا من ذلك", "I understand, sign in": "فهمت، سجّل الدخول",
  // sign-in failures the user fixes on their own computer (engine/providers/sse.py tls_advice)
  "Sign-in failed": "فشل تسجيل الدخول",
  "This computer's date, time or time zone is wrong, so secure connections fail.": "تاريخ هذا الجهاز أو وقته أو منطقته الزمنية غير صحيح، لذلك تفشل الاتصالات الآمنة.",
  "In Windows open Settings → Time & language → Date & time, turn on “Set time automatically” and “Set time zone automatically”, then press Sync now.": "في ويندوز افتح الإعدادات ← الوقت واللغة ← التاريخ والوقت، وفعّل «تعيين الوقت تلقائيًا» و«تعيين المنطقة الزمنية تلقائيًا»، ثم اضغط «المزامنة الآن».",
  "Open System Settings → General → Date & Time and turn on “Set time and date automatically”.": "افتح إعدادات النظام ← عام ← التاريخ والوقت وفعّل «تعيين الوقت والتاريخ تلقائيًا».",
  "Turn on automatic time in your system settings (or run: sudo timedatectl set-ntp true).": "فعّل ضبط الوقت تلقائيًا من إعدادات النظام (أو شغّل: sudo timedatectl set-ntp true).",
  "Then try again.": "ثم حاول مرة أخرى.",
  "Something on this computer or network is intercepting secure connections.": "شيء ما على هذا الجهاز أو الشبكة يعترض الاتصالات الآمنة.",
  "Usually that's an antivirus with “HTTPS scanning” turned on, a work proxy or a VPN. Turn that scanning off or try another network, then try again.": "غالبًا يكون برنامج مكافحة فيروسات مفعّلًا فيه «فحص HTTPS»، أو بروكسي العمل، أو VPN. أوقف هذا الفحص أو جرّب شبكة أخرى، ثم حاول مرة أخرى.",
  // your own browser (the chrome tool)
  "Your Chrome": "متصفحك Chrome",
  "Accounts": "الحسابات",
  "Several accounts": "عدة حسابات",
  "Switch automatically": "التبديل تلقائيًا",
  "Add account": "إضافة حساب",
  "Add key": "إضافة مفتاح",
  "In use": "قيد الاستخدام",
  "Ready": "جاهز",
  "Switch at": "التبديل عند",
  "Order": "الترتيب",
  "One after another": "واحدًا تلو الآخر",
  "Least used first": "الأقل استخدامًا أولًا",
  "When every account is used up": "عند نفاد كل الحسابات",
  "Wait, then continue": "الانتظار ثم المتابعة",
  "Stop the task": "إيقاف المهمة",
  "Only when refused": "فقط عند الرفض",
  "Rename account": "إعادة تسمية الحساب",
  "Account removed": "حُذف الحساب",
  "Key added": "أضيف المفتاح",
  "AFH uses one at a time and moves to the next when it nears its limit, between steps, without stopping the task.": "يستخدم AFH حسابًا واحدًا في كل مرة وينتقل إلى التالي عندما يقترب من حده، بين الخطوات ومن دون إيقاف المهمة.",
  "Add another key or sign-in and AFH switches to it when this one nears its limit.": "أضف مفتاحًا أو تسجيل دخول آخر وسينتقل إليه AFH عندما يقترب هذا الحساب من حده.",
  "Lets the agent use your own browser (Chrome, Edge or Brave) with your sign-ins and your open tabs, for things only your browser can do. Your browser asks you to click Allow each time AFH connects, and AFH asks you about each new site.": "يتيح للوكيل استخدام متصفحك أنت (Chrome أو Edge أو Brave) بحساباتك المسجّلة وعلامات تبويبك المفتوحة، للأشياء التي لا يستطيعها إلا متصفحك. يطلب منك متصفحك الضغط على «السماح» في كل مرة يتصل بها AFH، ويسألك AFH عن كل موقع جديد.",
  "Let the agent use your browser": "اسمح للوكيل باستخدام متصفحك",
  "Adds the chrome tool. Nothing connects until you turn on remote debugging in your browser and click Allow": "يضيف أداة chrome. لا يتصل شيء حتى تفعّل التصحيح عن بُعد في متصفحك وتضغط «السماح»",
  "Which browser": "أي متصفح",
  "The one AFH connects to": "المتصفح الذي يتصل به AFH",
  "The first one that is ready": "أول متصفح جاهز",
  "Open its tabs in the background": "افتح علامات تبويبه في الخلفية",
  "AFH's own tabs open behind the tab you are on, not in front of it": "تُفتح علامات تبويب AFH خلف علامة التبويب التي أنت عليها، لا أمامها",
  "Always-allowed sites": "المواقع المسموح بها دائمًا",
  "Sites the agent can use in your browser without asking again.": "مواقع يستطيع الوكيل استخدامها في متصفحك دون أن يسأل مجددًا.",
  "Blocked sites": "المواقع المحظورة",
  "The agent never uses these in your browser, in any thread. Separate them with commas; their subdomains are included": "لا يستخدم الوكيل هذه المواقع في متصفحك أبدًا، في أي محادثة. افصل بينها بفواصل؛ وتشمل نطاقاتها الفرعية",
  "Disconnect": "قطع الاتصال",
  "Copy the address": "انسخ العنوان",
  "Open it for me": "افتحها لي",
  "Check again": "تحقق مجددًا",
  "Open ": "افتح ",
  "Tick “Allow remote debugging for this browser instance”.": "فعّل خيار “Allow remote debugging for this browser instance”.",
  "No Chrome, Edge or Brave was found on this computer.": "لم يُعثر على Chrome أو Edge أو Brave على هذا الجهاز.",
  "No sites yet. When the agent first needs a site, AFH asks you, and “Always allow” adds it here.": "لا توجد مواقع بعد. عندما يحتاج الوكيل موقعًا لأول مرة يسألك AFH، و«اسمح دائمًا» يضيفه هنا.",
  "Couldn't check your browser.": "تعذّر فحص متصفحك.",
  "Your browser": "متصفحك",
  "Opened in your browser": "فُتح في متصفحك",
  "Opening in your browser": "يفتح في متصفحك",
  "Listed your tabs": "عرض علامات تبويبك",
  "Listing your tabs": "يعرض علامات تبويبك",
  "Switched to your tab": "انتقل إلى علامة تبويبك",
  "Switching to your tab": "ينتقل إلى علامة تبويبك",
  "Left the tab": "ترك علامة التبويب",
  "Leaving the tab": "يترك علامة التبويب",
  "Used your browser": "استخدم متصفحك",
  "Using your browser": "يستخدم متصفحك",
  "Checked the network": "فحص الشبكة",
  "Checking the network": "يفحص الشبكة",
  "Read the page's files": "قرأ ملفات الصفحة",
  "Reading the page's files": "يقرأ ملفات الصفحة",
  "Don't ask again for this site": "لا تسأل مجددًا عن هذا الموقع",
  "Allow": "السماح",
  "Don't allow": "عدم السماح",
  // 1.32: Studio 2 (picker, sidebar, file icons)
  "Choose the effort": "اختر مستوى الجهد",
  "Back to models": "رجوع إلى النماذج",
  "Choose its effort next": "اختر جهده بعد ذلك",
  "The provider's default": "الافتراضي لدى المزوّد",
  "None": "بلا",
  "Answers straight away": "يجيب مباشرة",
  "Minimal": "أدنى",
  "Barely thinks, fastest": "تفكير قليل جدًا، الأسرع",
  "Low": "منخفض",
  "Quick, light thinking": "سريع، تفكير خفيف",
  "Medium": "متوسط",
  "Balanced speed and depth": "توازن بين السرعة والعمق",
  "High": "مرتفع",
  "Thinks longer on hard tasks": "يفكّر أطول في المهام الصعبة",
  "Extra high": "مرتفع جدًا",
  "Very thorough, slower": "دقيق جدًا، أبطأ",
  "Max": "الأقصى",
  "Most thorough, slowest": "الأدق، الأبطأ",
  "Add provider": "إضافة مزوّد",
  "Try a shorter name.": "جرّب اسمًا أقصر.",
  "Worked": "انتهى العمل", "Pick up where you left off": "تابع من حيث توقفت", "waiting for you": "بانتظارك", "Asks to run": "يطلب تشغيل", "Your phone is viewing this screen": "هاتفك يعرض هذه الشاشة", "Asked to run": "طلب تشغيل", "you said no": "رفضتَ", "Asks to change": "يطلب تعديل",
  "Review": "مراجعة",
  "Terminal": "الطرفية",
  "No output": "لا مخرجات",
  "timed out": "انتهت المهلة",
  "Copy the command": "انسخ الأمر",
  "All": "الكل",
  "Auto": "تلقائي",
  "Working…": "يعمل…",
  "Working now": "يعمل الآن",
  "Brain": "العقل",
  "Abilities": "القدرات",
  "People": "الأشخاص",
  "Vault": "الخزنة",
  "Triggers": "المنبّهات",
  "Tasks": "الأعمال الجارية",
  "Look": "الشكل",
  "Awake": "مستيقظ",
  "Pick a model": "اختر نموذجًا",
  "Desk": "المكتب",
  "Call": "اتصال",
  "Nothing right now": "لا شيء الآن",
  "The model he thinks with": "النموذج الذي يفكّر به",
  "He needs one to think": "يحتاج نموذجًا ليفكّر",
  "Connected, his to use": "متصلة، وله أن يستخدمها",
  "Gmail, Drive, GitHub and more: one sign-in each": "Gmail وDrive وGitHub وغيرها: تسجيل دخول واحد لكلٍّ منها",
  "What he may do on his own": "ما يُسمح له بفعله وحده",
  "Things he remembers": "أشياء يتذكّرها",
  "People, and their agents": "أشخاص، ومساعدوهم",
  "Accounts locked away": "حسابات محفوظة بقفل",
  "Routines switched on": "مهام مجدولة مفعّلة",
  "Things he watches for": "أشياء يراقبها",
  "Running right now": "تعمل الآن",
  "Nothing running": "لا شيء يعمل",
  "His face, colours and voice": "وجهه وألوانه وصوته",
  "Who he is, and how he works": "من هو، وكيف يعمل",
  "Choose “Advanced”.": "اختر «إعدادات متقدمة».",
  "Then “Go to AFH”, and approve what you want to share.": "ثم «الانتقال إلى AFH»، ووافق على ما تريد مشاركته.",
  "Google shows a warning first": "جوجل يعرض تحذيرًا أولًا",
  "Google has not reviewed AFH yet, so its page says “Google hasn’t verified this app”. That is expected.": "جوجل لم يراجع AFH بعد، لذلك تظهر صفحته برسالة «لم تتحقق Google من هذا التطبيق». هذا متوقع.",
  "AFH gets only what you approve there, and you can take it back any time in your Google account under Security → Third-party access.": "AFH يحصل فقط على ما توافق عليه هناك، ويمكنك سحبه في أي وقت من حساب جوجل: الأمان ← وصول الجهات الخارجية.",
  "One set on all your devices": "مجموعة واحدة على كل أجهزتك",
  "Checking…": "جارٍ الفحص…",
  "Sign in to your AFH account, and the providers, models and model choices you set here are on your phone and your other computers by themselves. No codes.": "سجّل الدخول إلى حساب AFH، وما تضبطه هنا من مزوّدين ونماذج واختيارات يظهر تلقائيًا على هاتفك وأجهزتك الأخرى. بلا أكواد.",
  "Sync is off for your account": "المزامنة متوقفة في حسابك",
  "Each device keeps its own providers. Turn Sync on in the AFH account (on your phone: You → Account) to make them one set.": "كل جهاز يحتفظ بمزوّديه. شغّل المزامنة من حساب AFH (على الهاتف: أنت ← الحساب) لتصبح مجموعة واحدة.",
  "Waiting for one of your devices": "في انتظار أحد أجهزتك",
  "This computer joined your account's set. It is locked with a key only your devices hold: open AFH on a device that already has it once, and everything arrives here.": "انضم هذا الجهاز إلى مجموعة حسابك. المجموعة مقفلة بمفتاح لا يملكه غير أجهزتك: افتح AFH مرة واحدة على جهاز يملكه، ويصل كل شيء هنا.",
  "Couldn't sync just now": "تعذّرت المزامنة الآن",
  "AFH tries again by itself in a minute.": "سيحاول AFH مجددًا خلال دقيقة.",
  "Ready for your other devices": "جاهز لأجهزتك الأخرى",
  "Add, remove, switch off or sign in anywhere: every device follows in seconds. Keys travel locked; the AFH server never sees them.": "أضف أو احذف أو عطّل أو سجّل الدخول من أي جهاز: كل الأجهزة تتبع خلال ثوانٍ. المفاتيح تنتقل مقفلة ولا يراها خادم AFH.",
  "Sign in to the same AFH account on your phone or another computer: these providers and models are there by themselves.": "سجّل الدخول بنفس حساب AFH على هاتفك أو جهاز آخر: تجد هذه المزوّدات والنماذج هناك تلقائيًا.",
  "Sync now": "زامِن الآن",
  "Look now": "افحص الآن",
  "In sync": "متزامن",
  "Waiting for the key": "ينتظر المفتاح",
  "Needs your answer": "ينتظر ردك",
  "Shell": "الطرفية",
  "File": "ملف",
  "Config": "إعدادات",
  "chat only": "محادثة فقط",
  "No models yet": "لا نماذج بعد",
  "Connect a provider in Settings to get models.": "اربط مزوّدًا من الإعدادات لتظهر النماذج.",
  "Try a shorter name, or another provider.": "جرّب اسمًا أقصر، أو مزوّدًا آخر.",
  "Sees images": "يرى الصور",
  "Thinks before answering": "يفكّر قبل الإجابة",
  "Can't use tools, so it can only chat": "لا يستخدم الأدوات، فيمكنه المحادثة فقط",
  "Lock file": "ملف قفل",
  "Image": "صورة",
  // 1.31: settings redesign (search, models & accounts, connect, model picker)
  "Computer control": "التحكم في الكمبيوتر",
  "One provider has more than one account. AFH moves a running task to the next account, between steps, before the one in use runs out.": "لدى مزوّد واحد أكثر من حساب. ينقل AFH المهمة الجارية إلى الحساب التالي، بين الخطوات، قبل أن ينفد الحساب المستخدم.",
  "Give a provider a second key or sign-in and AFH moves to it before the first one runs out, between steps, without stopping the task.": "أضف لمزوّد مفتاحًا أو تسجيل دخول ثانيًا وسينتقل AFH إليه قبل أن ينفد الأول، بين الخطوات، دون إيقاف المهمة.",
  "Lowercase letters and dashes": "أحرف صغيرة وشرطات",
  "Comma-separated, exactly as the endpoint names them. Empty uses the list the endpoint reports.": "مفصولة بفواصل، تمامًا كما يسمّيها الخادم. اتركها فارغة لاستخدام القائمة التي يعلنها الخادم.",
  "Search settings": "ابحث في الإعدادات",
  "Basics": "الأساسيات",
  "How the agent works": "كيف يعمل الوكيل",
  "Help": "المساعدة",
  "Models & accounts": "النماذج والحسابات",
  "Changes save on their own unless a page shows a Save button.": "تُحفظ التغييرات تلقائيًا ما لم تعرض الصفحة زر حفظ.",
  "Nothing matches. Try other words, like “dark”, “key” or “phone”.": "لا نتائج. جرّب كلمات أخرى مثل «داكن» أو «مفتاح» أو «هاتف».",
  "Clear": "مسح",
  "More": "المزيد",
  "The services AFH talks to, the accounts it uses for each, and which models show in the picker.": "الخدمات التي يتصل بها AFH، والحسابات التي يستخدمها لكل منها، والنماذج التي تظهر في القائمة.",
  "Connect one model provider to start. Sign in with a plan you already pay for, paste an API key, or use a model running on this computer — those need no key at all.": "اربط مزوّد نماذج واحدًا للبدء. سجّل الدخول باشتراك تدفع له بالفعل، أو الصق مفتاح API، أو استخدم نموذجًا يعمل على هذا الجهاز دون أي مفتاح.",
  "Change": "تغيير",
  "None chosen": "لم يُختر بعد",
  "Pick the model new threads start with": "اختر النموذج الذي تبدأ به المحادثات الجديدة",
  "Connect a provider": "ربط مزوّد",
  "Sign in, paste a key, or find models on this computer": "سجّل الدخول، أو الصق مفتاحًا، أو ابحث عن نماذج على هذا الجهاز",
  "Connected": "متصل",
  "Needs attention": "يحتاج إلى انتباه",
  "On this computer": "على هذا الجهاز",
  "No key yet": "لا مفتاح بعد",
  "Key from your environment": "مفتاح من متغيرات البيئة",
  "Switch": "التبديل",
  "When the account in use reaches this share of its 5-hour, weekly or other plan limit. A refused request switches at once.": "عندما يبلغ الحساب المستخدم هذه النسبة من حد الخمس ساعات أو الحد الأسبوعي أو غيره. الطلب المرفوض يبدّل فورًا.",
  "One after another uses each account fully and keeps the prompt cache warm.": "«واحدًا تلو الآخر» يستهلك كل حساب كاملًا ويُبقي ذاكرة التخزين المؤقت للتعليمات فعّالة.",
  "Google, OpenAI and xAI don't allow getting around their limits, and Kimi and Z.ai don't allow sharing accounts. Use accounts that are yours, at your own risk.": "لا تسمح Google وOpenAI وxAI بالالتفاف على حدودها، ولا تسمح Kimi وZ.ai بمشاركة الحسابات. استخدم حساباتك أنت، على مسؤوليتك.",
  "Connection": "الاتصال",
  "Testing…": "جارٍ الاختبار…",
  "Turn on": "تشغيل",
  "Turn off": "إيقاف",
  "Show its models in the picker again": "أظهر نماذجه في القائمة مجددًا",
  "Keep it, but hide its models": "أبقِه مع إخفاء نماذجه",
  "Ask the provider for its list again": "اطلب القائمة من المزوّد مجددًا",
  "Remove provider": "إزالة المزوّد",
  "Sign out and remove": "تسجيل الخروج والإزالة",
  "Sign in another": "سجّل دخول حساب آخر",
  "Move up": "تحريك لأعلى",
  "Move down": "تحريك لأسفل",
  "AFH may use it again": "يمكن لـ AFH استخدامه مجددًا",
  "AFH skips it until you turn it on": "يتخطاه AFH حتى تشغّله",
  "AFH uses one at a time, top first. Use, rename, reorder or turn off any of them.": "يستخدم AFH حسابًا واحدًا في كل مرة، بدءًا من الأعلى. يمكنك استخدام أي منها أو إعادة تسميته أو ترتيبه أو إيقافه.",
  "Add a second key or sign-in and AFH switches to it when this one nears its limit.": "أضف مفتاحًا أو تسجيل دخول ثانيًا وسيبدّل AFH إليه عندما يقترب هذا من حدّه.",
  "Move to the next account before the one in use runs out. The rules are on the Models & accounts page.": "انتقل إلى الحساب التالي قبل أن ينفد الحساب المستخدم. القواعد في صفحة النماذج والحسابات.",
  "No key or sign-in yet. Add one above.": "لا مفتاح ولا تسجيل دخول بعد. أضف واحدًا من الأعلى.",
  "Paste another API key": "الصق مفتاح API آخر",
  "Name (optional)": "الاسم (اختياري)",
  "Use a key from a different account or project. Keys from the same account share one limit, so switching between them gains nothing.": "استخدم مفتاحًا من حساب أو مشروع مختلف. مفاتيح الحساب نفسه تتشارك حدًا واحدًا، فلا فائدة من التبديل بينها.",
  "Saving…": "جارٍ الحفظ…",
  "No model matches.": "لا يوجد نموذج مطابق.",
  "Sign-in": "تسجيل الدخول",
  "Sign in again": "سجّل الدخول مجددًا",
  "If the sign-in stopped working or expired.": "إذا توقف تسجيل الدخول أو انتهت صلاحيته.",
  "Address": "العنوان",
  "Turned on": "مُشغَّل",
  "Turned off": "متوقف",
  "Turn off to hide its models without removing it.": "أوقفه لإخفاء نماذجه دون إزالته.",
  "Its models are hidden from the picker.": "نماذجه مخفية من القائمة.",
  "Remove this provider": "إزالة هذا المزوّد",
  "Its keys, sign-ins and settings are deleted from AFH. Threads keep their history.": "تُحذف مفاتيحه وتسجيلات دخوله وإعداداته من AFH. تحتفظ المحادثات بسجلها.",
  "Change the key, address or model list.": "غيّر المفتاح أو العنوان أو قائمة النماذج.",
  "Save changes": "حفظ التغييرات",
  "API key of the account in use": "مفتاح API للحساب المستخدم",
  "Get a key": "احصل على مفتاح",
  "Have an account with a plan?": "لديك حساب باشتراك؟",
  "Sign in instead": "سجّل الدخول بدلًا من ذلك",
  "API format": "صيغة API",
  "Advanced: address and model ids": "متقدم: العنوان ومعرّفات النماذج",
  "Only change this for a proxy or a regional address.": "غيّر هذا فقط لوكيل أو عنوان إقليمي.",
  "Any server that speaks the OpenAI, Anthropic or Gemini API.": "أي خادم يتحدث واجهة OpenAI أو Anthropic أو Gemini.",
  "Pick how you want to connect. You can add more accounts to it afterwards.": "اختر طريقة الربط. يمكنك إضافة حسابات أخرى لاحقًا.",
  "Search providers: OpenAI, Gemini, Kimi, Ollama…": "ابحث عن مزوّد: OpenAI أو Gemini أو Kimi أو Ollama…",
  "With a plan you pay for": "باشتراك تدفع له",
  "This computer": "هذا الجهاز",
  "Free and private": "مجاني وخاص",
  "Connect one model provider to start. Sign in with a plan you already pay for, start with free models (no account, no key), paste an API key, or use a model running on this computer.": "اربط مزوّد نماذج واحدًا للبدء. سجّل الدخول باشتراك تدفع له بالفعل، أو ابدأ بالنماذج المجانية (بلا حساب ولا مفتاح)، أو الصق مفتاح API، أو استخدم نموذجًا يعمل على هذا الجهاز.",
  "Free models": "نماذج مجانية",
  "Free, no account and no key": "مجاني، بلا حساب ولا مفتاح",
  "free models · one click": "نماذج مجانية · بضغطة واحدة",
  "Use its free models": "استخدم نماذجه المجانية",
  "free": "مجاني",
  "Free models, no key": "نماذج مجانية، بلا مفتاح",
  "Its free models need no key. Add one only to open its paid models too.": "نماذجه المجانية لا تحتاج مفتاحًا. أضف مفتاحًا فقط لتفتح نماذجه المدفوعة أيضًا.",
  "No account, no key": "بلا حساب ولا مفتاح",
  "Models you can use right now without an account, a plan or a key. Good for trying AFH and for everyday work that isn't private.": "نماذج تستخدمها الآن بلا حساب ولا اشتراك ولا مفتاح. مناسبة لتجربة AFH وللعمل اليومي غير الخاص.",
  "Asking what is free right now…": "نسأل عمّا هو مجاني الآن…",
  "Connect, no key": "اتصل، بلا مفتاح",
  "Connected without a key": "متصل بلا مفتاح",
  "Free models, straight from its gateway": "نماذج مجانية، مباشرةً من بوابته",
  "No key": "بلا مفتاح",
  "About 200 requests an hour": "نحو 200 طلب في الساعة",
  "May be logged": "قد يُسجَّل ما ترسله",
  "Free right now": "المجاني الآن",
  "Nothing is free there at the moment.": "لا شيء مجاني هناك في الوقت الحالي.",
  "Have a key for it? Connect, then add the key on its page to open its paid models too.": "عندك مفتاح له؟ اتصل، ثم أضف المفتاح في صفحته لتفتح نماذجه المدفوعة أيضًا.",
  "Free models · no account, no key": "نماذج مجانية · بلا حساب ولا مفتاح",
  "Free models, no account and no key. The companies that run them may log what you send and train on it, so keep private things out. About 200 requests an hour, and the list changes as models come and go.": "نماذج مجانية، بلا حساب ولا مفتاح. الشركات التي تشغّلها قد تسجّل ما ترسله وتدرّب نماذجها عليه، فلا ترسل شيئًا خاصًا. نحو 200 طلب في الساعة، والقائمة تتغيّر مع ظهور نماذج واختفاء أخرى.",
  "Free models work with no key. Paste a Kilo key only if you want its paid models too.": "النماذج المجانية تعمل بلا مفتاح. الصق مفتاح Kilo فقط إن أردت نماذجه المدفوعة أيضًا.",
  "Any compatible server": "أي خادم متوافق",
  "Use a plan you already pay for, no API key. Anthropic doesn't allow Claude Pro or Max in other apps: use an API key for Claude, or Claude through Copilot.": "استخدم اشتراكًا تدفع له بالفعل، دون مفتاح API. لا تسمح Anthropic باستخدام Claude Pro أو Max في تطبيقات أخرى: استخدم مفتاح API لـ Claude، أو Claude عبر Copilot.",
  "Paste a key from the provider's website. Keys stay on this computer.": "الصق مفتاحًا من موقع المزوّد. تبقى المفاتيح على هذا الجهاز.",
  "Models running on this computer: free, private, no key.": "نماذج تعمل على هذا الجهاز: مجانية وخاصة ودون مفتاح.",
  "Nothing running right now": "لا شيء يعمل الآن",
  "Start Ollama, LM Studio, vLLM, llama.cpp or Jan, then look again.": "شغّل Ollama أو LM Studio أو vLLM أو llama.cpp أو Jan ثم ابحث مجددًا.",
  "Look again": "ابحث مجددًا",
  "No provider by that name": "لا يوجد مزوّد بهذا الاسم",
  "read first": "اقرأ أولًا",
  "or sign in": "أو سجّل الدخول",
  "Add it as a custom endpoint if it speaks the OpenAI, Anthropic or Gemini API.": "أضفه كنقطة اتصال مخصصة إن كان يتحدث واجهة OpenAI أو Anthropic أو Gemini.",
  "Search models": "ابحث في النماذج",
  "All models": "كل النماذج",
  "Recent": "الأخيرة",
  "Manage models": "إدارة النماذج",
  "Search for the default model": "ابحث عن النموذج الافتراضي",
  "thinks": "يفكّر",
  "No models yet.": "لا نماذج بعد.",
  // Rafiq 1.55: lines, Sync, rules, manners, memory, health, start over
  "Run commands": "تشغيل الأوامر", "Commands on its computer": "الأوامر على جهازه", "Change files": "تغيير الملفات", "Write, edit and move files": "كتابة الملفات وتعديلها ونقلها", "Open pages, search, use its browser": "فتح الصفحات والبحث واستخدام متصفحه", "Use your apps": "استخدام تطبيقاتك", "Read and work in the apps you connected": "القراءة والعمل في التطبيقات التي وصلتها", "Send for you": "الإرسال نيابةً عنك", "Mail, messages, posts, comments, invites, shares": "البريد والرسائل والمنشورات والتعليقات والدعوات والمشاركات", "Delete things": "حذف الأشياء", "Mail, files, events, anything in your apps": "البريد والملفات والمواعيد وأي شيء في تطبيقاتك", "Spend money": "إنفاق المال", "Buy, pay, order, subscribe": "الشراء والدفع والطلب والاشتراك", "Use your other computers": "استخدام أجهزتك الأخرى", "Hand work to another AFH of yours": "تسليم العمل إلى AFH آخر لديك", "Take back": "تراجع", "Note": "ملاحظة", "· not sure yet": "· غير متأكد بعد", "That's right: keep it": "صحيح: احتفظ به", "Right": "صحيح", "Forget this server here (Rafiq stays on it)": "انسَ هذا السيرفر هنا (رفيق يبقى عليه)", "Put it on a server": "ضعه على سيرفر", "Connect to one already on a server": "اتصل بواحد موجود على سيرفر", "No account needed: AFH reaches a server over SSH with this computer's own key.": "لا حاجة لحساب: يصل AFH إلى السيرفر عبر SSH بمفتاح هذا الكمبيوتر.", "Sync": "المزامنة", "One Rafiq on your phone and your computers": "رفيق واحد على هاتفك وأجهزة الكمبيوتر", "On: the phone talks to this Rafiq, and they share their model sign-ins.": "تشغيل: الهاتف يتحدث مع رفيق هذا، ويتشاركان تسجيلات دخول النماذج.", "Off: each keeps its own Rafiq. Nothing of this one reaches your phone, even on the same account.": "إيقاف: كلٌّ يحتفظ برفيقه. لا يصل شيء من هذا إلى هاتفك، حتى على الحساب نفسه.", "Sync is on: your phone sees this Rafiq": "المزامنة مفعّلة: هاتفك يرى رفيق هذا", "Sync is off: this Rafiq stays here": "المزامنة متوقفة: رفيق هذا يبقى هنا", "Sign in to sync": "سجّل الدخول للمزامنة", "Only for Sync: Rafiq works without an account": "للمزامنة فقط: رفيق يعمل بدون حساب", "Rules": "القواعد", "Ask": "يسأل", "Never": "أبدًا", "When it writes first": "عندما يبدأ هو بالكلام", "Quiet hours": "ساعات الهدوء", "What it would tell you on its own waits until they end": "ما كان سيخبرك به من نفسه ينتظر حتى تنتهي", "From": "من", "At most": "بحد أقصى", "Check-ins and nudges a day. Your routines and triggers always run.": "مرات السؤال عنك والتذكير في اليوم. مهامك ومحفّزاتك تعمل دائمًا.", "Any": "بلا حد", "Morning brief": "ملخص الصباح", "Your day, what waits, what came in overnight, one thing it can take off your hands": "يومك، وما ينتظرك، وما وصل أثناء الليل، وشيء واحد يمكنه أن يتولاه عنك", "At": "الساعة", "Its memory of the chat": "ذاكرته للمحادثة", "Keeps word for word": "يحتفظ حرفيًا بـ", "About 32k tokens: quickest and cheapest": "نحو 32 ألف توكن: الأسرع والأرخص", "About 64k tokens": "نحو 64 ألف توكن", "About 128k tokens: remembers more, costs more": "نحو 128 ألف توكن: يتذكر أكثر، ويكلّف أكثر", "Short": "قصيرة", "Long": "طويلة", "Folding older messages…": "يطوي الرسائل القديمة…", "Folded into its notes": "طُويت في ملاحظاته", "Fold older messages now": "اطوِ الرسائل القديمة الآن", "Learns about you": "يتعلّم عنك", "From your own words only. What it learns by itself stays “not sure” until you say it's right.": "من كلامك أنت فقط. ما يستنتجه بنفسه يبقى «غير متأكد» حتى تقول إنه صحيح.", "Quick replies": "ردود سريعة", "Buttons under its message when you'd likely answer with a few words": "أزرار تحت رسالته عندما يكون ردّك على الأغلب كلمات قليلة", "Health of its computer": "صحة الجهاز الذي يعمل عليه", "Tell me when something is wrong": "أخبرني عندما تكون هناك مشكلة", "A full disk, memory running out, a busy processor, a model that keeps failing: once, in the chat and on Telegram": "قرص ممتلئ، أو ذاكرة توشك أن تنفد، أو معالج مشغول، أو نموذج يستمر في الفشل: مرة واحدة، في المحادثة وعلى تيليجرام", "Start over": "البدء من جديد", "Looking…": "يفحص…", "All good": "كل شيء بخير", "Worth a look": "يستحق نظرة", "Needs you": "يحتاجك", "Disk": "القرص", "Processor": "المعالج", "closed until it needs it": "مغلق حتى يحتاجه", "Reset its browser": "إعادة ضبط متصفحه", "Its browser is new: signed out everywhere": "متصفحه جديد الآن: خرج من كل المواقع", "Reset the browser": "إعادة ضبط المتصفح", "Reset…": "إعادة ضبط…", "Everything it knows goes: the conversation, its memory, name and look, model choice, rules and settings, routines, triggers, Telegram, vault and its browser. What it runs on stays (the server, AFH, your model sign-ins), so it is there at once, as on its first day.": "يُمحى كل ما يعرفه: المحادثة، وذاكرته، واسمه وشكله، واختيار النموذج، والقواعد والإعدادات، والمهام، والمحفّزات، وتيليجرام، والخزنة، ومتصفحه. أما ما يعمل عليه فيبقى (السيرفر، وAFH، وتسجيلات دخول النماذج)، لذلك يكون هناك فورًا، كما في يومه الأول.", "Also sign it out of its apps": "أخرجه أيضًا من تطبيقاته", "(on this computer, AFH's threads use the same apps)": "(على هذا الكمبيوتر، محادثات AFH تستخدم نفس التطبيقات)", "Yes, start over": "نعم، ابدأ من جديد", "Connected to your agent": "تم الاتصال بوكيلك", "Your agent is on the server": "وكيلك على السيرفر", "Couldn't connect": "تعذّر الاتصال", "The install stopped": "توقف التثبيت", "Checking the server…": "يفحص السيرفر…", "Sign in and connect": "سجّل الدخول واتصل", "Update it": "حدّثه", "Sign in and install": "سجّل الدخول وثبّت", "Install": "تثبيت", "Connect to your agent on a server": "اتصل بوكيلك على سيرفر", "Put your agent on a server": "ضع وكيلك على سيرفر", "Rafiq is on that server already (put there from your phone, or another computer). AFH signs in, asks it for a key of this computer's own, and talks to it down its own line.": "رفيق موجود بالفعل على هذا السيرفر (وُضع من هاتفك أو من كمبيوتر آخر). يسجّل AFH الدخول، ويطلب منه مفتاحًا خاصًا بهذا الكمبيوتر، ويتحدث معه عبر خطه الخاص.", "Give AFH the server's address. It signs in, installs everything and brings your agent online by itself: on day and night, with its own browser.": "أعطِ AFH عنوان السيرفر. سيسجّل الدخول ويثبّت كل شيء ويشغّل وكيلك بنفسه: يعمل ليلًا ونهارًا، بمتصفحه الخاص.", "It joins your AFH account too, so your phone reaches it with Sync on.": "وينضم إلى حساب AFH أيضًا، فيصل إليه هاتفك عندما تكون المزامنة مفعّلة.", "No account needed: this computer reaches it over SSH, down its own line.": "لا حاجة لحساب: يصل إليه هذا الكمبيوتر عبر SSH، من خلال خطه الخاص.", "Your servers": "سيرفراتك",
  // ChatGPT plan (official sign-in), the Antigravity guard
  "ChatGPT plan (official)": "خطة ChatGPT (الرسمية)", "OpenAI's own sign-in for apps like AFH: your Go, Plus, Pro or Business plan pays. Best for Rafiq": "تسجيل الدخول الرسمي من OpenAI للتطبيقات مثل AFH: خطة Go أو Plus أو Pro أو Business تدفع. الأفضل لرفيق", "Google's terms allow Antigravity only inside Antigravity itself, and Google turns Antigravity off for accounts that use it from other apps (OpenCode, OpenClaw, AFH), sometimes after a few messages; a second time can be permanent. Your other Google services were not reported affected. Rafiq can use it too if you choose it for Rafiq, and an agent that works all day makes this likelier. AFH stops at once if Google turns the account off. Use an account you can afford to lose Antigravity on, or the ChatGPT plan (official) instead.": "شروط جوجل تسمح باستخدام Antigravity داخل Antigravity نفسه فقط، وجوجل يوقف Antigravity للحسابات التي تستخدمه من تطبيقات أخرى (OpenCode وOpenClaw وAFH) أحيانًا بعد رسائل قليلة؛ والمرة الثانية قد تكون نهائية. لم تُذكر تأثيرات على خدمات جوجل الأخرى. يمكن لرفيق استخدامه أيضًا إذا اخترته له، والوكيل الذي يعمل طوال اليوم يجعل ذلك أرجح. ويتوقف AFH فورًا إذا أوقف جوجل الحساب. استخدم حسابًا يمكنك تحمّل خسارة Antigravity عليه، أو استخدم خطة ChatGPT (الرسمية) بدلًا منه.", "Sign in to ChatGPT plan (official)?": "تسجيل الدخول إلى خطة ChatGPT (الرسمية)؟",
  "Give it one: your ChatGPT plan (OpenAI's official sign-in), or a free model.": "أعطه نموذجًا: خطة ChatGPT (تسجيل الدخول الرسمي من OpenAI) أو نموذجًا مجانيًا.", " has no model to think with yet, so it can't answer.": " لا يملك نموذجًا يفكّر به بعد، لذلك لا يستطيع الرد.",
  "Choose a model": "اختر نموذجًا",
  "Accounts, passwords and keys the agent may work with. They are encrypted on this computer, the agent uses them by name, and no model ever sees one.": "الحسابات وكلمات السر والمفاتيح اللي الوكيل يقدر يشتغل بيها. متشفّرة على الجهاز ده، الوكيل بيستخدمها بالاسم، ومفيش نموذج بيشوف واحدة منها.",
  "In the chat": "في المحادثة", "You can simply write an account in a message. AFH takes the password out and puts it here before the model reads anything.": "ممكن تكتب الحساب في الرسالة عادي. AFH بيشيل كلمة السر ويحطها هنا قبل ما النموذج يقرا أي حاجة.",
  "Keep what I type out of the model's sight": "خلّي اللي بكتبه بعيد عن عين النموذج", "A password or key in your message goes into the vault first, and the message keeps only its name. The model works with the account and never reads it.": "كلمة السر أو المفتاح اللي في رسالتك بيروح الخزنة الأول، والرسالة بيفضل فيها اسمه بس. النموذج بيشتغل بالحساب ومابيقراهوش.",
  "Your secrets": "أسرارك", "Write its name in a message to hand it to a thread, or press the lock under the message box.": "اكتب اسمه في رسالة عشان تديه لمحادثة، أو دوس على القفل اللي تحت خانة الكتابة.",
  "Add a secret": "أضف سرًّا", "Nothing here yet. Add an account, or just write one in a message.": "مفيش حاجة هنا لسه. أضف حساب، أو اكتبه في رسالة وخلاص.",
  "Copy its name for a message": "انسخ اسمه عشان تحطه في رسالة", "Copied. Paste it in a message": "اتنسخ. الصقه في رسالة", "It is in the vault": "بقى في الخزنة",
  "The agent can no longer use it. This cannot be undone.": "الوكيل مش هيقدر يستخدمه تاني. ومفيش رجوع في ده.",
  "Hand it a secret": "اديله سر", "An account, a password or a key for this task. It goes into your vault, the message gets only its name, and the model works with it without ever reading it.": "حساب أو كلمة سر أو مفتاح للمهمة دي. بيروح خزنتك، والرسالة بياخد اسمه بس، والنموذج بيشتغل بيه من غير ما يقراه أبدًا.",
  "This project's": "بتوع المشروع ده", "Your other secrets (you are asked once in this thread)": "أسرارك التانية (هتتسأل مرة واحدة في المحادثة دي)", "A new secret": "سر جديد",
  "What is it": "ده إيه", "Key or token": "مفتاح أو توكن", "Card": "بطاقة", "Site or service": "الموقع أو الخدمة", "User name": "اسم المستخدم", "The secret": "السر", "The text": "النص",
  "Two-step key": "مفتاح التحقق بخطوتين", "The key the site showed when two-step sign-in was set up, or its otpauth:// link. The agent then gets the code of the moment.": "المفتاح اللي الموقع عرضه وقت تفعيل التحقق بخطوتين، أو رابط otpauth:// بتاعه. الوكيل بعدها بياخد كود اللحظة.",
  "Encrypted on this computer. No model ever reads it, and no page shows it again.": "متشفّر على الجهاز ده. مفيش نموذج بيقراه، ومفيش صفحة بتعرضه تاني.",
  "Ask me before each use": "اسألني قبل كل استخدام", "Otherwise this project's threads use it without asking": "غير كده محادثات المشروع ده بتستخدمه من غير ما تسأل",
  "Put it in the vault": "حطه في الخزنة", "Give it a name": "اديله اسم", "The secret itself is empty": "السر نفسه فاضي",
  "My shop account": "حساب المتجر بتاعي", "E-mail or user name": "الإيميل أو اسم المستخدم", "Password or key": "كلمة السر أو المفتاح", "Only if the account has one": "لو الحساب عليه واحد بس", "Saved. Type to change it": "محفوظ. اكتب عشان تغيّره",
  "Kept in your vault. The model works with it and never reads it.": "اتحفظ في خزنتك. النموذج بيشتغل بيه ومابيقراهوش.", "In your vault. The model works with it and never sees it.": "في خزنتك. النموذج بيشتغل بيه ومابيشوفوش.",
  "Vault: hand it an account, a password or a key. The model uses it and never sees it": "الخزنة: اديله حساب أو كلمة سر أو مفتاح. النموذج بيستخدمه ومابيشوفوش",
  "Accounts, passwords and keys for the agent. Encrypted on this computer; the model works with them by name and never reads one.": "حسابات وكلمات سر ومفاتيح للوكيل. متشفّرة على الجهاز ده؛ النموذج بيشتغل بيها بالاسم ومابيقراش واحدة منها.",
  "Nothing here yet. Add an account, or just write one in your message.": "مفيش حاجة هنا لسه. أضف حساب، أو اكتبه في رسالتك وخلاص.",
  "A password or key you write in a message goes in here first, and the message keeps only its name.": "كلمة السر أو المفتاح اللي تكتبه في رسالة بيدخل هنا الأول، والرسالة بيفضل فيها اسمه بس.",
  "Write its name into your message": "اكتب اسمه في رسالتك", "Encrypted on this computer. No model ever reads it, and nothing shows it again.": "متشفّر على الجهاز ده. مفيش نموذج بيقراه، ومفيش حاجة بتعرضه تاني.",
  "Open the vault: accounts, passwords and keys the agent works with without seeing them": "افتح الخزنة: حسابات وكلمات سر ومفاتيح الوكيل بيشتغل بيها من غير ما يشوفها",
  "Threads of this project use it without asking": "محادثات المشروع ده بتستخدمه من غير ما تسأل", "A thread asks you before it uses it": "المحادثة بتسألك قبل ما تستخدمه", "any project, asks first": "أي مشروع، بيسأل الأول", "asks every time": "بيسأل كل مرة",
  // Rafiq's own page: the chat, Tasks, Made and the drawer (1.72)
  "Reading a file": "يقرأ ملفًا", "Writing a file": "يكتب ملفًا", "Editing a file": "يعدّل ملفًا", "Editing files": "يعدّل ملفات", "Searching files": "يبحث في الملفات", "Looking for files": "يبحث عن ملفات", "Looking in a folder": "ينظر في مجلد", "Reading a page": "يقرأ صفحة", "Using its browser": "يستخدم متصفحه", "Using your Chrome": "يستخدم كروم عندك", "Using the screen": "يستخدم الشاشة", "Asking you": "يسألك", "Setting a routine": "يضبط روتينًا", "Setting a trigger": "يضبط محفّزًا", "Handing off a task": "يسلّم مهمة", "Using a skill": "يستخدم مهارة", "Becoming someone new": "يغيّر شخصيته",
  "Always allow this": "اسمح دائمًا بمثل هذا", "Watch its screen": "شاهد شاشته", "Not reachable": "لا يمكن الوصول إليه", "Asleep": "نائم", "Typing…": "يكتب…", "Hold it after this step, stop it, or watch its screen": "أوقفه بعد هذه الخطوة، أو أنهِ عمله، أو شاهد شاشته", "Tap it on its screen and it carries on by itself.": "اضغط عليه في شاشته وسيكمل وحده.",
  "Made": "المصنوعات", "Task": "المهمة", "Its pages": "صفحاته", "Back to AFH": "رجوع إلى AFH", "Back to AFH (Esc)": "رجوع إلى AFH (Esc)", "Hide its computer": "أخفِ جهازه", "Hide it": "أخفِه", "Where it lives": "أين يعيش",
  "Its home · always on": "بيته · يعمل دائمًا", "Its home · stays awake": "بيته · يبقى مستيقظًا", "Its home · while AFH is open": "بيته · ما دام AFH مفتوحًا", "It needs a model to think": "يحتاج نموذجًا ليفكر",
  "Gmail, Drive, GitHub and more": "Gmail وDrive وGitHub وغيرها", "What it may do on its own": "ما يُسمح له أن يفعله وحده", "Accounts it uses without seeing them": "حسابات يستخدمها دون أن يراها",
  "What it does on its own, on time": "ما يفعله وحده، في موعده", "What wakes it up": "ما يوقظه", "Its face, colours and voice": "وجهه وألوانه وصوته", "Its name, how it talks and where it lives": "اسمه وطريقة كلامه ومكان عيشه",
  "Add a task…": "أضف مهمة…", "What are we doing today?": "ماذا نفعل اليوم؟", "Hide the steps": "أخفِ الخطوات", "Show every step": "اعرض كل الخطوات", "See this task": "افتح هذه المهمة", "The whole report": "التقرير كاملًا",
  "Undo": "تراجع", "No": "لا", "Answered": "تم الرد", "Send answers": "أرسل الإجابات", "Answer in my own words": "أجيب بكلماتي", "Allow once": "اسمح مرة", "Allowed once": "سُمح مرة", "Always": "دائمًا",
  "Always allowed": "مسموح دائمًا", "Refused": "رُفض", "See the task": "افتح المهمة", "Open its screen": "افتح شاشته", "Yes, keep it": "نعم، احتفظ به", "Kept": "تم الحفظ", "Forget it": "انسَه", "A question for you": "سؤال لك",
  "Needs your yes": "يحتاج موافقتك", "A session stopped to ask": "جلسة توقفت لتسأل", "A robot check": "تحقق من أنك إنسان", "Not sure it should keep this": "غير متأكد أن يحتفظ بهذا", "Run a command": "تشغيل أمر",
  "Write a file": "كتابة ملف", "Edit a file": "تعديل ملف", "Edit files": "تعديل ملفات", "Open a page": "فتح صفحة", "Search the web": "بحث في الويب", "Use its browser": "استخدام متصفحه", "Use your Chrome": "استخدام متصفحك Chrome",
  "Use the screen": "استخدام الشاشة", "Hand off a task": "تسليم مهمة", "Take a step": "تنفيذ خطوة", "Use an account from the vault": "استخدام حساب من الخزنة", "Something it noted about you": "شيء دوّنه عنك",
  "Use this from the vault?": "هل يستخدم هذا من الخزنة؟", "Allow this step?": "هل تسمح بهذه الخطوة؟", "Paused": "متوقف مؤقتًا", "Waiting for your answer": "في انتظار ردك", "Watch its screen, live": "شاهد شاشته مباشرةً",
  "Let it go on": "دعه يكمل", "Pause after this step": "توقف بعد هذه الخطوة", "Scheduled": "مجدول", "Ready to read": "جاهز للقراءة", "Ended": "انتهى", "Tomorrow": "غدًا", "Search its tasks": "ابحث في مهامه",
  "Nothing by that name.": "لا شيء بهذا الاسم.", "This task is no longer in its list.": "هذه المهمة لم تعد في قائمته.", "It stopped to ask you something": "توقف ليسألك شيئًا", "Its report": "تقريره", "The brief": "التكليف",
  "The report is longer: open the session to read all of it.": "التقرير أطول: افتح الجلسة لتقرأه كله.", "A brief every morning": "ملخص كل صباح",
  "At 9: what is on today, the mail that matters and the weather": "الساعة 9: مواعيد اليوم، والبريد المهم، والطقس",
  "Every morning at 9, send me a short brief: what is on today, the mail that matters and the weather.": "كل صباح الساعة 9، ابعتلي ملخص قصير: مواعيد النهارده، والبريد المهم، والطقس.", "Watch a page for me": "راقب صفحة لي",
  "A price, a result, a date: it tells you the moment it changes": "سعر أو نتيجة أو موعد: يخبرك لحظة أن يتغير", "Watch this page and tell me when it changes: ": "راقب الصفحة دي وقولّي لما تتغير: ", "Tidy a folder": "رتّب مجلدًا",
  "Sorts it by kind and says what it moved": "يرتبه حسب النوع ويخبرك بما نقله", "Tidy my Downloads folder: sort it by kind and tell me what you moved.": "رتّب مجلد التنزيلات: صنّفه حسب النوع وقولّي نقلت إيه.",
  "Check that my site is up": "تأكد أن موقعي يعمل", "Every hour, and a word only when something is wrong": "كل ساعة، ولا يكلمك إلا إذا كان هناك خطأ",
  "Every hour, check that my site loads and tell me only if something is wrong: ": "كل ساعة، اتأكد إن موقعي بيفتح وقولّي بس لو في حاجة غلط: ", "Look something up properly": "ابحث عن شيء بعناية",
  "Reads several sources and comes back with one answer": "يقرأ عدة مصادر ويعود بإجابة واحدة", "Look this up properly and come back with one clear answer: ": "ابحث في الموضوع ده كويس وارجعلي بإجابة واحدة واضحة: ",
  "What should I make?": "ماذا أصنع لك؟", "Web page": "صفحة ويب", "Report": "تقرير", "Sheet": "جدول", "Script": "سكربت", "Make me a web page: ": "اعملّي صفحة ويب: ", "Write me a report on ": "اكتبلي تقرير عن ",
  "Make me a sheet of ": "اعملّي جدول فيه ", "Write me a plan for ": "اكتبلي خطة لـ ", "Write me a script that ": "اكتبلي سكربت ", "Good places to start": "بدايات جيدة", "A page for my business": "صفحة لنشاطي",
  "One page with what you do, your hours and how to reach you": "صفحة واحدة بما تقدمه ومواعيدك وطريقة الوصول إليك",
  "Make me a one-page site for my business. Ask me what it does, then build it.": "اعملّي موقع من صفحة واحدة لنشاطي. اسألني بيعمل إيه، وبعدين ابنيه.", "This week, in one report": "هذا الأسبوع في تقرير واحد",
  "What got done on this computer, by project": "ما أُنجز على هذا الجهاز، حسب المشروع",
  "Write me a report of what was done on this computer this week, by project.": "اكتبلي تقرير باللي اتعمل على الجهاز ده الأسبوع ده، حسب المشروع.", "A trip, planned": "رحلة مخططة",
  "Days, places, prices and what to book first": "الأيام والأماكن والأسعار وما تحجزه أولًا", "Plan me a trip. Ask me where and when, then write the plan as a file.": "خططلي رحلة. اسألني فين وإمتى، وبعدين اكتب الخطة في ملف.",
  "Compare before I buy": "قارن قبل أن أشتري", "A sheet of the options, side by side, with a pick": "جدول بالخيارات جنبًا إلى جنب، مع ترشيح",
  "Compare these for me in a sheet, side by side, and say which you would pick: ": "قارنلي دول في جدول جنب بعض، وقولّي تختار أنهي: ", "All types": "كل الأنواع", "Reports": "تقارير", "By name": "بالاسم",
  "Show it in its folder": "اعرضه في مجلده", "Copy its path": "انسخ مساره", "Show as a list": "اعرض كقائمة", "Show as a grid": "اعرض كشبكة", "Nothing of that kind yet.": "لا شيء من هذا النوع بعد.", "Its steps": "خطواته",
  "Only while it works": "أثناء عمله فقط", "Kept over its replies": "تبقى فوق ردوده", "Soft cards": "بطاقات ناعمة",
};

// Text with numbers or names in it.
const AR_PATTERNS = [
  [/^The same on (\d+) of your devices$/, "واحدة على $1 من أجهزتك"],
  [/^(\d+) asleep$/, "$1 نايمين"], [/^(\d+) computers$/, "$1 أجهزة"], [/^(.+) · online$/, "$1 · شغّال"], [/^(.+) · asleep$/, "$1 · نايم"],
  [/^Out working · (.+)$/, "خرج يشتغل · $1"], [/^Back · (.+)$/, "رجع · $1"], [/^Busy · (.+)$/, "مشغول · $1"], [/^AFH session · on (.+)$/, "جلسة AFH · على $1"],
  [/^On (.+) now$/, "بقت على $1"], [/^on (.+) · \+(\d+)$/, "على $1 · +$2"],
  [/^Continues on (.+)$/, "تستمر على $1"], [/^Moving to (.+): its files, chat and context…$/, "جارٍ النقل إلى $1: الملفات والمحادثة والسياق…"],
  [/^It continues on (.+), in (.+)$/, "تستمر على $1، في $2"], [/^(.+) lives here$/, "$1 يعيش هنا"],
  [/^Worked for (.+)$/, "عمل لمدة $1"], [/^for (\d[\dhms. ]*)$/, "لمدة $1"], [/^(\d+) subagents?: (.+)$/, "$1 وكيل فرعي: $2"], [/^(\d+) failed$/, "$1 فشل"], [/^Edited (\d+) files?$/, "عدّل $1 ملف"], [/^Ran (\d+) commands?$/, "شغّل $1 أمر"],
  [/^Read (\d+) files?$/, "قرأ $1 ملف"], [/^Searched (\d+) times?$/, "بحث $1 مرة"], [/^Browsed (\d+) pages?$/, "تصفّح $1 صفحة"],
  [/^(\d+) other steps?$/, "$1 خطوة أخرى"], [/^(\d+) steps?$/, "$1 خطوة"], [/^(\d+) files? changed$/, "تغيّر $1 ملف"], [/^exit (\d+)$/, "خرج بالرمز $1"],
  [/^Nothing matches “(.+)”$/, "لا شيء يطابق «$1»"], [/^Search every provider \((\d+)\)$/, "ابحث في كل المزوّدين ($1)"],
  [/^(\d+) providers have more than one account\. AFH moves a running task to the next account, between steps, before the one in use runs out\.$/, "لدى $1 مزوّدين أكثر من حساب. ينقل AFH المهمة الجارية إلى الحساب التالي، بين الخطوات، قبل أن ينفد الحساب المستخدم."],
  [/^(\d+) accounts?$/, "$1 حساب"], [/^(\d+) keys?$/, "$1 مفتاح"], [/^(\d+) providers? · open one to manage its accounts and models$/, "$1 مزوّد · افتح أحدها لإدارة حساباته ونماذجه"],
  [/^(\d+) of (\d+) models$/, "$1 من $2 نموذج"], [/^(\d+) of (\d+) in the picker$/, "$1 من $2 في القائمة"], [/^(\d+) in the picker$/, "$1 في القائمة"], [/^(\d+) models?$/, "$1 نموذج"],
  [/^At (\d+)% of a limit$/, "عند $1٪ من الحد"], [/^Filter (\d+) models$/, "صفِّ $1 نموذجًا"], [/^Add a key to (.+)$/, "أضف مفتاحًا إلى $1"], [/^Connect (.+)$/, "اربط $1"],
  [/^Signed in as (.+)$/, "مسجّل الدخول باسم $1"], [/^(\d+) providers$/, "$1 مزوّد"],
  [/^(.+) reached its limit\. Now using (.+)\.$/, "$1 وصل لحدّه. الآن يُستخدم $2."],
  [/^(.+) is not available right now\. Now using (.+)\.$/, "$1 غير متاح الآن. الآن يُستخدم $2."],
  [/^Account switched: (.+), from (.+) to (.+?)\. (.*)$/, "تم تبديل الحساب: $1، من $2 إلى $3. $4"],
  [/^The conversation was too long for (.+) \(about (.+) tokens; it takes about (.+)\)\. Compacting and trying again$/, "المحادثة أطول مما يقبله $1 (حوالي $2 توكن، ويقبل حوالي $3). جارٍ ضغطها والمحاولة مرة أخرى"],
  [/^All (\d+) (.+) accounts are used up\. Waiting until (.+), then continuing\.$/, "نفدت كل حسابات $2 ($1). الانتظار حتى $3 ثم المتابعة."],
  [/^Resting until (.+)$/, "في استراحة حتى $1"], [/^Now using (.+)$/, "يستخدم الآن $1"], [/^(\d+)% of a limit$/, "$1٪ من الحد"],
  [/^Good morning, (.+)$/, "صباح الخير يا $1"], [/^Good afternoon, (.+)$/, "مساء الخير يا $1"], [/^Good evening, (.+)$/, "مساء الخير يا $1"],
  [/^Thought for (.+)$/, "فكّر لمدة $1"], [/^completed in (.+)$/, "اكتمل في $1"], [/^(\d+) running$/, "$1 قيد التشغيل"], [/^(\d+) working$/, "$1 يعمل"],
  [/^(\d+) subagents?$/, "$1 وكيل فرعي"], [/^(\d+) jobs?$/, "$1 مهمة"], [/^(\d+)\/(\d+) done$/, "$1/$2 منجز"], [/^Autopilot (\d+)\/(\d+)$/, "الطيار الآلي $1/$2"],
  [/^Compacted (\d+) earlier messages? — summary$/, "ضُغطت $1 رسالة سابقة — الملخص"], [/^(.+) is working$/, "$1 يعمل"], [/^Delivered · waiting for (.+)$/, "تم الإرسال · بانتظار $1"],
  [/^([\d.]+[kM]?) tokens$/, "$1 رمز"], [/^(\d+) problems?$/, "$1 مشكلة"], [/^(\d+) hooks?$/, "$1 خطاف"], [/^(\d+) tool calls?$/, "$1 استدعاء أداة"], [/^(\d+) files?$/, "$1 ملف"],
  [/^Done when: (.+)$/, "يكتمل عندما: $1"], [/^(\d+) in this thread$/, "$1 في هذه المحادثة"], [/^(\d+) working · (\d+) in this thread$/, "$1 يعمل · $2 في هذه المحادثة"],
  [/^Merge into (.+)$/, "ادمج في $1"], [/^Merged into (.+)$/, "دُمج في $1"], [/^(\d+) configured$/, "$1 مُعدّ"], [/^Edit (.+)$/, "تعديل $1"],
  [/^Choose ([A-D])$/, "اختر $1"], [/^Choose ([A-D]) with notes$/, "اختر $1 مع الملاحظات"], [/^Option ([A-D])$/, "الخيار $1"],
  [/^Design ([A-D]) chosen: (.+)$/, "اختير التصميم $1: $2"], [/^(.+) — click a screen to see it full size and try it$/, "$1 — انقر على شاشة لتراها بالحجم الكامل وتجرّبها"],
  [/^Summarising (\d+) older messages in (\d+) parts… (\d+)\/(\d+)$/, "جارٍ تلخيص $1 رسالة قديمة على $2 أجزاء… $3/$4"], [/^#(\d+)$/, "#$1"],
  [/^The computer's clock says (.+)\.$/, "ساعة الجهاز تقول ‎$1‎."], [/^Sign in to ([A-Z][\w .()-]*)(\??)$/, "تسجيل الدخول إلى $1$2"],
  [/^Enter this code on (.+) to connect your plan\. You can do it on any device\.$/, "أدخل هذا الرمز على $1 لربط اشتراكك. يمكنك فعل ذلك من أي جهاز."],
  [/^Copy code & open (.+)$/, "انسخ الرمز وافتح $1"], [/^Waiting for ([A-Z][\w .()-]*)…$/, "بانتظار $1…"],
  [/^Connected to (.+)$/, "متصل بـ $1"], [/^(.+) is ready\. Connect now, or give the agent a task and click Allow when (.+) asks\.$/, "$1 جاهز. اتصل الآن، أو أعطِ الوكيل مهمة واضغط «السماح» عندما يسألك $2."],
  [/^Turn it on in (.+) \(once\)$/, "فعّله في $1 (مرة واحدة)"], [/^ in (.+)\. $/, " في $1. "],
  [/^Come back here and press Check again, then Connect\. (.+) will ask you to click Allow\.$/, "عُد إلى هنا واضغط «تحقق مجددًا» ثم «اتصال». سيطلب منك $1 الضغط على «السماح»."],
  [/^Needs (.+) 144 or newer, and (.+) must be open\.$/, "يتطلب $1 144 أو أحدث، ويجب أن يكون $2 مفتوحًا."], [/^Switch to (.+) and click Allow$/, "انتقل إلى $1 واضغط «السماح»"],
  [/^Let AFH use (.+) in your (.+)\?$/, "هل تسمح لـ AFH باستخدام $1 في متصفحك $2؟"],
  [/^AFH will see (.+) the way you do, signed in as you, and can click and type there\.$/, "سيرى AFH الموقع $1 كما تراه أنت، مسجّلًا باسمك، ويستطيع النقر والكتابة فيه."],
  [/^Your (Chrome|Edge|Brave|Chromium|browser)$/, "متصفحك $1"], [/^Waiting for you to click Allow in (.+)$/, "بانتظار ضغطك على «السماح» في $1"],
  // Rafiq's own page (1.72)
  [/^(.+) asks you$/, "\u200F$1 يسألك"],
  [/^(.+) needs your yes$/, "\u200F$1 يحتاج موافقتك"],
  [/^A session stopped to ask · on (.+)$/, "جلسة توقفت لتسأل · على $1"],
  [/^Message (.+)$/, "اكتب إلى $1"],
  [/^Ask (.+) to make something…$/, "اطلب من $1 أن يصنع شيئًا…"],
  [/^Call (.+): talk to it out loud$/, "اتصل بـ$1: كلّمه بصوتك"],
  [/^(.+)'s computer$/, "جهاز $1"],
  [/^(.+)'s computer: what it is doing, its browser, its activity$/, "جهاز $1: ما يفعله الآن، ومتصفحه، ونشاطه"],
  [/^(.+)'s apps$/, "تطبيقات $1"],
  [/^(.+) can get things wrong\. Check what matters\.$/, "$1 قد يخطئ. راجع ما يهمك."],
  [/^1 step$/, "خطوة واحدة"],
  [/^(\d+) steps$/, "$1 خطوات"],
  [/^step (\d+)$/, "الخطوة $1"],
  [/^step (\d+) · (.+)$/, "الخطوة $1 · $2"],
  [/^started (\d.*)$/, "بدأ $1"],
  [/^came back (\d.*)$/, "عاد $1"],
  [/^failed (\d.*)$/, "فشل $1"],
  [/^stopped (\d.*)$/, "توقف $1"],
  [/^Things to hand (.+)$/, "أشياء تسلّمها لـ$1"],
  [/^AFH session on (.+)$/, "جلسة AFH على $1"],
  [/^Ask (.+) about it$/, "اسأل $1 عنه"],
  [/^Nothing yet\. Whatever you hand (.+) is listed here\.$/, "لا شيء بعد. كل ما تسلّمه لـ$1 يظهر هنا."],
  [/^Nothing in hand today\. (.+) is free\.$/, "لا شيء في يده اليوم. $1 متفرغ."],
  [/^(.+) runs an older AFH, so (.+)'s tasks can't be read from here yet\. Update AFH there; the chat works as always\.$/, "$1 يعمل بنسخة أقدم من AFH، فلا يمكن قراءة مهام $2 من هنا بعد. حدّث AFH هناك؛ والمحادثة تعمل كما هي."],
  [/^A page, a report, a sheet, a plan\. I write it on (.+) and it lands here\.$/, "صفحة، تقرير، جدول، خطة. أكتبه على $1 ويظهر هنا."],
  [/^Nothing yet\. Ask (.+) to write something and it lands here\.$/, "لا شيء بعد. اطلب من $1 أن يكتب شيئًا وسيظهر هنا."],
  [/^Report · (.+)$/, "تقرير · $1"],
  [/^(\d+) things? it remembers$/, "يتذكر $1"],
  [/^(\d+) (?:person|people)$/, "$1 أشخاص"],
  [/^(\d+) locked away$/, "$1 في الخزنة"],
  [/^(\d+) switched on$/, "$1 مفعّل"],
  [/^(\d+) it watches for$/, "يراقب $1"],
];

const EXCLUDE = ".md, .bubble, pre, code, textarea, input, .think-text, .compact-text, .rail-text, .th-title, .tb-title h1, .todo-text, .plan-item, .goal-text, .goal-sub, .goal-card-text, .deleg-sub, .deleg-brief-text, .sub-desc, .sub-text, .job-cmd, .job-tail, .job-full, .live-code, .live-head .path, .diff, .h-pre, .tool-pre, .tool-target, .deleg-last, .err-msg, .slash-desc, .slash-name, .cmd-chip, .file-chip, .tb-path, .wt-path, .li-sub, .pi-sub, .deleg-model, .model, .bw-name, .bw-msg small, .d-name, .d-chip, .d-summary, .d-recap-note, .d-recap-sub, .dv-url, .dview-cap, .d-shot figcaption b, .d-col figcaption b";
const ATTRS = ["title", "placeholder", "aria-label"];

const originals = new WeakMap(); // text node -> English text it replaced
const attrOriginals = new WeakMap(); // element -> {attr: English}
let lang = "en";
let observer = null;

function translateText(s) {
  const t = s.trim();
  if (!t) return null;
  let out = AR[t];
  if (out == null) {
    for (const [re, rep] of AR_PATTERNS) {
      if (re.test(t)) { out = t.replace(re, rep); break; }
    }
  }
  if (out == null) return null;
  const lead = s.match(/^\s*/)[0], trail = s.match(/\s*$/)[0];
  return lead + out + trail;
}

function skip(el) {
  return !el || el.closest?.(EXCLUDE);
}

function skipAttrs(el) {
  return !el || (el.closest?.(EXCLUDE) && !el.matches?.("input, textarea"));
}

function translateTree(root) {
  if (root.nodeType === 3) return translateNode(root);
  if (root.nodeType !== 1 || skip(root)) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
    acceptNode: (n) => {
      if (n.nodeType !== 1 || !n.matches(EXCLUDE)) return NodeFilter.FILTER_ACCEPT;
      if (n.matches("input, textarea")) translateAttrs(n); // their placeholder is interface text, their value is not
      return NodeFilter.FILTER_REJECT;
    },
  });
  translateAttrs(root);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (n.nodeType === 3) translateNode(n);
    else translateAttrs(n);
  }
}

function translateNode(n) {
  if (skip(n.parentElement)) return;
  const done = originals.get(n);
  if (done != null && n.nodeValue !== done && translateText(done) === n.nodeValue) return; // already Arabic
  const ar = translateText(n.nodeValue);
  if (ar != null && ar !== n.nodeValue) {
    originals.set(n, n.nodeValue);
    n.nodeValue = ar;
  }
}

function translateAttrs(el) {
  for (const a of ATTRS) {
    const v = el.getAttribute?.(a);
    if (!v) continue;
    const ar = translateText(v);
    if (ar != null && ar !== v) {
      const o = attrOriginals.get(el) || {};
      o[a] = v;
      attrOriginals.set(el, o);
      el.setAttribute(a, ar);
    }
  }
}

function restoreTree(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = walker.currentNode; n; n = walker.nextNode()) {
    if (n.nodeType === 3) {
      const o = originals.get(n);
      if (o != null) { n.nodeValue = o; originals.delete(n); }
    } else {
      const o = attrOriginals.get(n);
      if (o) { for (const [a, v] of Object.entries(o)) n.setAttribute(a, v); attrOriginals.delete(n); }
    }
  }
}

let queue = new Set();
let scheduled = false;
function flush() {
  scheduled = false;
  const nodes = queue;
  queue = new Set();
  for (const n of nodes) if (n.isConnected) translateTree(n);
}

function startObserver() {
  if (observer) return;
  observer = new MutationObserver((records) => {
    for (const r of records) {
      const target = r.target.nodeType === 3 ? r.target.parentElement : r.target;
      if (r.type === "attributes") { if (!skipAttrs(target)) translateAttrs(target); continue; }
      if (skip(target)) continue; // streaming text in the conversation: nothing to do, and cheap to leave
      if (r.type === "characterData") queue.add(r.target);
      else for (const n of r.addedNodes) queue.add(n);
    }
    if (queue.size && !scheduled) { scheduled = true; queueMicrotask(flush); }
  });
  observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}

function stopObserver() {
  observer?.disconnect();
  observer = null;
}

/** Apply a language ("en" | "ar") and a direction setting ("auto" | "ltr" | "rtl"), live. */
export function applyLanguage(language = "en", direction = "auto") {
  const root = document.documentElement;
  const dir = direction === "ltr" || direction === "rtl" ? direction : language === "ar" ? "rtl" : "ltr";
  root.lang = language === "ar" ? "ar" : "en";
  root.dir = dir;
  if (language === lang) return;
  lang = language;
  if (lang === "ar") {
    translateTree(document.body);
    startObserver();
  } else {
    stopObserver();
    restoreTree(document.body);
  }
}

export const currentLanguage = () => lang;

/** The Arabic for an English label (or null), for searching what is on screen. */
export const arabicFor = (text) => (lang === "ar" ? translateText(text || "")?.trim() || null : null);
