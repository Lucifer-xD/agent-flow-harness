# Phone app 3.0: the inventory

Made from the code (not from memory) before the redesign: every screen, every piece in it and every word it can show.
Nothing here may be lost. Tick a line when the new design has it; a phase is done when its section is all ticked.
Made by `python app/tool/inventory.py app` (run it again only before any line is ticked: it writes the file afresh).

## Phase 4. Shell and Home

### `lib/screens/shell.dart` (343 lines)

The frame: four places in a floating dock with Rafiq's door in the middle, and one button for something new.

**Pieces**
- [ ] `Shell`
- [ ] `_Tab`: A tab that stays alive; the one on top fades in and settles.
- [ ] `_Dock`
- [ ] `_RafiqDoor`: Rafiq's door: his face in the middle of the dock, alive. It opens his place over everything.

**Every word it shows (8)**: each is a button, a label, a state or a message the new screen must still have
- [ ] New chat
- [ ] New thread
- [ ] Talk
- [ ] Home
- [ ] Chats
- [ ] Threads
- [ ] You
- [ ] New

### `lib/screens/home.dart` (359 lines)

Home: what needs you, what's running, where you were.

**Pieces**
- [ ] `HomeTab`
- [ ] `_Ask`: The box that isn't a box yet: tap it to write, or go straight to a photo or to talking.
- [ ] `_Setup`
- [ ] `ComputerCard`
- [ ] `RafiqCard`: Rafiq on Home: how he is, and the last thing he said. Opens his place.

**Every word it shows (29)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Up late?
- [ ] Good morning
- [ ] Good afternoon
- [ ] Good evening
- [ ] One thing needs you.
- [ ] {} things need you.
- [ ] One thread is working.
- [ ] {} threads are working.
- [ ] All quiet.
- [ ] Search
- [ ] Needs you
- [ ] Working now
- [ ] Computers
- [ ] Recent
- [ ] Couldn\'t open that. Check the app\'s permissions.
- [ ] Ask, or start some work
- [ ] Photos
- [ ] Camera
- [ ] Talk
- [ ] Connect a model
- [ ] ChatGPT, Gemini, Claude or any key, to chat on the phone
- [ ] Connect your computer
- [ ] Start work there and follow it from here
- [ ] Offline
- [ ] Last online {}
- [ ] 1 thread working
- [ ] {} threads working
- [ ] Ready
- [ ] Connecting

### `lib/screens/compose.dart` (426 lines)

Something new: a chat on the phone, or work on one of your computers.

**Pieces**
- [ ] `ComposeScreen`
- [ ] `_Idea`

**Every word it shows (28)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Close
- [ ] Chat
- [ ] Computer
- [ ] What should it do?
- [ ] Ask anything
- [ ] What can I help with?
- [ ] Photos, files, voice, the web: it can use them all.
- [ ] Find out something
- [ ] Search the web for 
- [ ] Write with me
- [ ] Help me write 
- [ ] Solve a bug
- [ ] Why does this code fail? 
- [ ] Choose a model
- [ ] Your computer, in your pocket
- [ ] Sign in with your AFH account to start work on your own computers and follow it here.
- [ ] Sign in
- [ ] No computer is online
- [ ] Open AFH on a computer in your account. It shows up here by itself.
- [ ] Look again
- [ ] Online
- [ ] Choose a project
- [ ] Agent
- [ ] Build
- [ ] What it may do
- [ ] Work in its own copy
- [ ] A separate git worktree you can merge or throw away
- [ ] Model

### `lib/screens/search.dart` (111 lines)

Search everything: chats (what was said in them) and threads.

**Pieces**
- [ ] `SearchScreen`

**Every word it shows (6)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Search chats and threads
- [ ] Nothing found
- [ ] Try other words.
- [ ] Threads
- [ ] Chats
- [ ] Everything said in your chats, and the threads on your computers.

### `lib/screens/lists.dart` (193 lines)

The Chats and Threads tabs.

**Pieces**
- [ ] `ChatsTab`
- [ ] `ArchiveScreen`
- [ ] `ThreadsTab`

**Every word it shows (25)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Chats
- [ ] Archive
- [ ] Search
- [ ] Make an assistant
- [ ] Assistants
- [ ] Temporary chat
- [ ] No chats yet
- [ ] Ask anything. Send a photo, a file or your voice.
- [ ] New chat
- [ ] Pinned
- [ ] Put away, still searchable.
- [ ] Nothing archived
- [ ] Working now
- [ ] Threads
- [ ] AFH account
- [ ] Your computer, in your pocket
- [ ] Follow every thread live, answer what it asks, see what it changed, and start new work. Sign in with your AFH account.
- [ ] Sign in
- [ ] All
- [ ] Working
- [ ] Couldn\'t reach your account
- [ ] Try again
- [ ] No threads yet
- [ ] Start some work on {}.
- [ ] New thread

## Phase 5. Rafiq's place

### `lib/screens/rafiq.dart` (1953 lines)

Rafiq's place on the phone: a stage it stands on, a dock of its pages, and its one conversation.

**Pieces**
- [ ] `_RafiqRoute`
- [ ] `_Hole`
- [ ] `RafiqScreen`
- [ ] `_Stage`
- [ ] `_ModelChip`: The model it thinks with: a small chip that opens its picker.
- [ ] `_PageDock`: Its pages: a row of small doors; the open one grows to say its name.
- [ ] `_LiveDot`
- [ ] `_Away`: No computer is holding it right now.
- [ ] `_Chat`
- [ ] `_Hello`: Nothing said yet: a few things to open with.
- [ ] `_Mine`
- [ ] `_Pop`: Lands with a small bounce, once.
- [ ] `_NoteLine`
- [ ] `_FoldLine`: Where it folded older messages into its notes: tap to read the notes.
- [ ] `_Theirs`
- [ ] `_Steps`: What it did on the way to its answer: a cable with a tick on every step.
- [ ] `_Tick`
- [ ] `_Typing`: It is on it: three dots that take turns, and what it is doing in a few words.
- [ ] `_Island`: Where you write to it: an island with its colour around the edge.
- [ ] `_NowBar`: Under its face while it works: pause / resume, and "it needs you" when a "not a robot" check stopped it.
- [ ] `Stamped`: A message with its time (and ticks) tucked in its bottom corner, like a chat app: under the words, at the end.

**Every word it shows (58)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Typing…
- [ ] Busy
- [ ] Working
- [ ] Waiting for you
- [ ] Asleep
- [ ] Not set up
- [ ] Awake
- [ ] Ten files at a time
- [ ] Updating to AFH {}…
- [ ] Busy · {}
- [ ] Reading…
- [ ] Chat
- [ ] Browser
- [ ] Apps
- [ ] Routines
- [ ] Memory
- [ ] Settings
- [ ] Say anything to {}…
- [ ] {} is asleep
- [ ] on {}
- [ ] Back
- [ ] Meet {}
- [ ] Your own agent: it chats, remembers, uses a browser and your apps, and works while you are away. It lives on your server, always on: put it there from this phone, no computer and no account needed.
- [ ] Your server isn't answering. Is it on? {} wakes up with it.
- [ ] The computer it lives on is off or offline. Open AFH there, or move it to a server that is always on (AFH on your computer → {} → Lives on).
- [ ] Put it on my server
- [ ] Connect to one already on a server
- [ ] Reach the one on my computer
- [ ] Look again
- [ ] Out working · {}
- [ ] Back · {}
- [ ] {} has no model to think with yet, so it can\'t answer. Give it one: your ChatGPT plan, or a free model.
- [ ] Choose a model
- [ ] What can you do for me?
- [ ] Open your browser and find me today\'s top tech news
- [ ] Every morning at 8, tell me what is on my plate
- [ ] Hi, I\'m {}.
- [ ] Yours, always on. Ask me for anything.
- [ ] Seen
- [ ] Seen {}
- [ ] Delivered
- [ ] Sending
- [ ] Daily check-in
- [ ] Morning brief
- [ ] Folded older messages into its notes
- [ ] +{} to memory
- [ ] Copy
- [ ] Verify your account
- [ ] Stopped
- [ ] Connect {}
- [ ] {} steps
- [ ] Add a photo or a file
- [ ] Stop
- [ ] Call {}
- [ ] Send
- [ ] {} needs you: {} on {}. Tap here, then pass it on its screen.
- [ ] Resume
- [ ] Pause after this step

### `lib/screens/rafiq_office.dart` (616 lines)

Rafiq's chat, design A "The Office": he works like a person you employ. When he hands work to an AFH session he says one line and goes out to do it: a strip under his face says where he went and for how long, the chat marks when he left and when he came back, and his report carries the session itself, to open it or carry it on at your other computer. Every piece moves in: the strip drops down with a light running along it, the marks draw their lines out from the middle, the card rises with its buttons one after the other, and a move fills its button.

**Pieces**
- [ ] `WorkStrip`: Under his face while he is out at work: what on, where, and for how long. Tap it to watch the session.
- [ ] `_Strip`
- [ ] `GapLine`: In the chat: when he left to work on something, and when he came back. The lines draw out from the words.
- [ ] `JobCard`: Under his report: the session he worked in. Open it, or carry it on at another of your computers with its files and its chat (Continue on…).
- [ ] `_CardBtn`
- [ ] `StatusPlate`: What he is doing, on a small plate under his name: green at his desk, his colour while he types or works, amber while he is out on a session, grey asleep. A change slides the old words up and out and the plate's light blinks once (nothing moves while nothing changes).
- [ ] `OfficeBoard`: His desk, always in view under the bar: where his desk is, which of your computers he can see from it, and what is on it now. Three small tiles that come in one after the other; a light blinks when what it shows changes.
- [ ] `_Tile`

**Every word it shows (24)**: each is a button, a label, a state or a message the new screen must still have
- [ ] its server
- [ ] Open it from that computer
- [ ] Out working
- [ ] on {}
- [ ] On {} now
- [ ] AFH session · on {}
- [ ] Open it
- [ ] It continues on {}
- [ ] Moving…
- [ ] Continue on…
- [ ] His desk
- [ ] Nowhere yet
- [ ] He sees
- [ ] No other computer
- [ ] Sign in to AFH
- [ ] {} asleep
- [ ] {} computers
- [ ] On his desk
- [ ] Nothing, free
- [ ] A session
- [ ] What {} sees
- [ ] Online
- [ ] Asleep
- [ ] He can send work to these and move sessions between them.

### `lib/screens/rafiq_pages.dart` (2245 lines)

Rafiq's other pages: the apps it can use, its routines, what it remembers, and who it is.

**Pieces**
- [ ] `AppMark`: An app's mark: its logo on its own colour, or its initials.
- [ ] `RafiqAppsPage`
- [ ] `_Plugged`
- [ ] `_AppCard`
- [ ] `_AppSheet`: One app, opened: what it gives Rafiq, and the one button that plugs it in.
- [ ] `_ConnectBtn`
- [ ] `RafiqRoutinesPage`
- [ ] `_Radar`: The lookout's radar: a ring per distance, a beam that goes round while something is on watch, a dot per trigger.
- [ ] `_RadarPaint`
- [ ] `_TriggersList`
- [ ] `_TrigForm`: A new trigger of one kind: a page, a folder or a link. Pops with what to send, or nothing.
- [ ] `_TelegramSheet`
- [ ] `_RoutinesList`
- [ ] `RafiqMemoryPage`
- [ ] `RafiqSettingsPage`
- [ ] `_RafiqExtras`: Above Rafiq's list: its own ChatGPT plan sign-in and the free models, while it has neither.
- [ ] `_DeskList`: Its work on the user's computers (desk.py): each one that reaches it down its line, and the tasks it gave them.

**Every word it shows (254)**: each is a button, a label, a state or a message the new screen must still have
- [ ] {} is connected.
- [ ] Add an app by its address
- [ ] Connect
- [ ] This app wants an access token
- [ ] Paste the token from the app
- [ ] Connected.
- [ ] Couldn\'t open it
- [ ] Try again
- [ ] {} can use
- [ ] Search {} apps…
- [ ] All
- [ ] An app at this address
- [ ] {} connects to it and finds out how it signs in.
- [ ] Nothing by that name
- [ ] {} can still reach it through its browser, or through a hub like Zapier.
- [ ] Through a hub
- [ ] These come with Zapier, Make, Pipedream or IFTTT: connect one of them and {} reaches these too.
- [ ] Connected
- [ ] Switched off
- [ ] Waiting for your sign-in
- [ ] Connecting…
- [ ] Sign in again
- [ ] Something is wrong
- [ ] Google apps are connected on the computer for now: open AFH on {} → {} → Apps.
- [ ] Access token
- [ ] Add to {}
- [ ] {} opens its sign-in page here. Approve it and you are done: the sign-in is kept on {}, where {} lives.
- [ ] The token is kept on {}, where {} lives.
- [ ] No sign-in needed.
- [ ] Waiting for you to approve on {}\'s page…
- [ ] Cancel
- [ ] {} new tools for {}
- [ ] Its tools show up as soon as it lists them
- [ ] {} may use it
- [ ] Disconnect
- [ ] Disconnect {}?
- [ ] {} forgets its sign-in. You can connect it again any time.
- [ ] On time
- [ ] When it happens
- [ ] Your computers
- [ ] something new shows up in {}
- [ ] {} changes
- [ ] “{}” shows up on {}
- [ ] a file lands in {}
- [ ] its link is opened
- [ ] When…
- [ ] When a mail from Sara arrives, tell me what she wants
- [ ] Ask {}
- [ ] Set up a trigger: {}
- [ ] The link is ready: tap the card to copy it
- [ ] {} is watching
- [ ] Can\'t look: {}
- [ ] Woke it {}
- [ ] Nobody opened it yet
- [ ] Nothing new yet
- [ ] Update AFH on {}\'s computer
- [ ] Then it can watch things for you and wake up when they happen.
- [ ] Nothing on watch yet
- [ ] {} is watching one thing
- [ ] {} is watching {} things
- [ ] Woken {} times so far.
- [ ] It looks on its own and wakes up only when something happens.
- [ ] Reaches you on Telegram
- [ ] Hear it with AFH closed: connect Telegram
- [ ] Wake me when
- [ ] On watch
- [ ] Look now
- [ ] Copy its link
- [ ] Copied
- [ ] Remove
- [ ] Trigger
- [ ] When {}
- [ ] No link yet: its computer is not signed in to an AFH account
- [ ] Or just say it in the chat: "when a mail from Sara arrives, tell me".
- [ ] Give the page\'s address
- [ ] Give the folder
- [ ] Say what to do when it happens
- [ ] Link
- [ ] The page
- [ ] Only when it says (optional)
- [ ] In stock
- [ ] A folder on {}\'s computer
- [ ] A name for it
- [ ] Shop orders
- [ ] Then {} should…
- [ ] Tell me the price and whether it is worth it
- [ ] Tell me what it is
- [ ] Add the order to my sheet and tell me the total
- [ ] 5 min
- [ ] 15 min
- [ ] Hourly
- [ ] How often it looks
- [ ] You get a private link. Whatever opens it (a shop\'s webhook, a script, an iPhone Shortcut) wakes it at once with what was sent.
- [ ] Make the link
- [ ] Start watching
- [ ] {} on Telegram
- [ ] Connected. What {} says on its own reaches you on @{}, and you can write to it there.
- [ ] One tap left: open @{} in Telegram and press Start, so it knows it is you.
- [ ] Write to {} from Telegram, and hear from it there when a routine or a trigger has something for you, with AFH closed.
- [ ] In Telegram, open @BotFather and send /newbot.
- [ ] Give the bot a name, then copy the token it gives you.
- [ ] Paste it here.
- [ ] Open @BotFather
- [ ] Paste the bot\'s token
- [ ] The bot is yours alone. Its token stays on the computer {} lives on.
- [ ] Open @{}
- [ ] Send a test
- [ ] Sent: look at Telegram
- [ ] A new routine
- [ ] Every weekday at 8, check my inbox and tell me what matters
- [ ] Set up a routine: {}
- [ ] Daily check-in
- [ ] Every day at {}. Tap to change.
- [ ] Once a day it looks at what it knows and tells you if something is worth your time.
- [ ] Routines
- [ ] Nothing on a schedule yet
- [ ] Tell {} what to do and when, in plain words. It runs even when your phone is off.
- [ ] Run it now
- [ ] Routine
- [ ] New routine
- [ ] {} remembers what matters as you talk: who you are, what you like, what it learned. Nothing yet.
- [ ] What {} keeps in mind about you. Tap one to fix it or make it forget.
- [ ] Try telling it
- [ ] Call me …
- [ ] I live in …
- [ ] Keep your answers short
- [ ] I work as …
- [ ] Remember this
- [ ] Remember
- [ ] Fix it
- [ ] Save
- [ ] Forget this
- [ ] Not sure yet
- [ ] Right
- [ ] Tell it something to remember
- [ ] I take my coffee without sugar
- [ ] Name
- [ ] Its name
- [ ] Thinks with
- [ ] Instructions
- [ ] How you want it to work for you, always
- [ ] Always answer me in Egyptian Arabic. Keep it short.
- [ ] Personality
- [ ] Funny
- [ ] Warm
- [ ] Calm
- [ ] Pro
- [ ] Characters
- [ ] Look
- [ ] It drew this face itself.
- [ ] Its first body
- [ ] Body
- [ ] Box
- [ ] Ball
- [ ] Egg
- [ ] Pear
- [ ] Ghost
- [ ] Cloud
- [ ] Robot
- [ ] Mushroom
- [ ] Shape
- [ ] Pebble
- [ ] Round
- [ ] Square
- [ ] Tall
- [ ] Wide
- [ ] Eyes
- [ ] Dots
- [ ] Happy
- [ ] On top
- [ ] Tuft
- [ ] Antenna
- [ ] Halo
- [ ] Cat ears
- [ ] Bunny ears
- [ ] Bear ears
- [ ] Horns
- [ ] None
- [ ] Wears
- [ ] Nothing
- [ ] Glasses
- [ ] Shades
- [ ] Cap
- [ ] Headphones
- [ ] Bow tie
- [ ] Crown
- [ ] Party hat
- [ ] Flower
- [ ] Its colour
- [ ] Face
- [ ] Visor
- [ ] Bare
- [ ] Moves
- [ ] Cheerful
- [ ] Lazy
- [ ] Shy
- [ ] Mischief
- [ ] Kind
- [ ] Jelly
- [ ] Floaty
- [ ] Dreamy
- [ ] Curious
- [ ] Wise
- [ ] Groove
- [ ] Proud
- [ ] Hype
- [ ] Sweet
- [ ] Sporty
- [ ] Reach you anywhere
- [ ] What {} says on its own (a routine, a trigger, a check-in) also reaches you there, with AFH closed. You can write to it from there too.
- [ ] Telegram
- [ ] Connected · @{}
- [ ] One tap left: open the bot and press Start
- [ ] Not connected
- [ ] On this phone
- [ ] {} reaches this phone with AFH closed too: what it says while you are away comes as a notification. You can switch that off, or hide the words, in its settings on the computer it lives on.
- [ ] With "Stay in touch", Android keeps a small notification so {} can reach you while AFH is in the background. If you close AFH completely, messages wait until you open it.
- [ ] The iPhone lets AFH listen for a short while after you leave it. After that, messages wait until you open it: connect {}\'s Telegram bot (Triggers) to hear from it with AFH closed.
- [ ] Tell me when it answers
- [ ] And when it needs you
- [ ] Calls go on outside the app
- [ ] A call stays on when you leave the app: in the Dynamic Island and on the lock screen
- [ ] A call stays on when you leave the app, with a notification to go back to it
- [ ] Stay in touch
- [ ] Routines and check-ins reach you while AFH is in the background
- [ ] {} model
- [ ] Use Google Antigravity for {}?
- [ ] Google's terms allow Antigravity only inside Antigravity itself, and Google turns accounts off for it, sometimes after a few messages; a second time can be permanent. {} works all day (check-ins, routines, triggers), which makes it likelier. AFH stops at once if Google turns the account off.
- [ ] I understand, use it
- [ ] {} can use your ChatGPT plan now
- [ ] Waiting for OpenAI\'s page…
- [ ] Use my ChatGPT plan
- [ ] OpenAI\'s own sign-in for apps, made for {}\'s machine itself. Go, Plus, Pro or Business.
- [ ] Adding free models…
- [ ] Use a free model
- [ ] Free models, no account and no key. The companies that run them may log what you send and train on it, so keep private things out.
- [ ] No computer of yours takes work from {} yet. On your PC: AFH → the account button → turn on “Take tasks from my other computers”, and “…and work in my projects” for coding work.
- [ ] Each task is a thread on that computer: open it there, or from this app.
- [ ] Not in touch
- [ ] {} projects
- [ ] Task folder only
- [ ] Ask it to work on my PC
- [ ] On my PC, run the tests in my project and fix what fails.
- [ ] Task
- [ ] Paused
- [ ] Done
- [ ] Failed
- [ ] Stopped
- [ ] Waiting to start
- [ ] Waiting for a yes
- [ ] Working
- [ ] Resume
- [ ] Pause
- [ ] Stop

### `lib/screens/rafiq_device.dart` (1102 lines)

Rafiq's browser, live: watch it work with its pointer on screen, or take the wheel and drive it yourself.

**Pieces**
- [ ] `RafiqBrowserPage`: The page in the stage: the live picture, what it is doing there, and the way in to driving it.
- [ ] `_Big`
- [ ] `_LivePill`
- [ ] `_Closed`
- [ ] `DeviceView`: The picture of its browser with its pointer on top. Fills the box it is given (the box has the page's shape).
- [ ] `_Pointer`: Its pointer: glides to where it acts, and rings when it clicks.
- [ ] `_RingPainter`
- [ ] `_ArrowPainter`
- [ ] `RafiqDeviceScreen`: Full screen, hands on: taps click, drags scroll (or drag, with the hand switched on), two fingers zoom, and the keyboard types into the page.
- [ ] `_Tool`
- [ ] `_TouchRing`
- [ ] `_TeachSheet`: Stop recording: name the task and say if it comes back. Pops {save, name, every, time, weekday}.

**Every word it shows (52)**: each is a button, a label, a state or a message the new screen must still have
- [ ] {} is asleep
- [ ] Its browser comes back when its computer does.
- [ ] New tab
- [ ] Closed
- [ ] You are driving. {} waits.
- [ ] {} is working in it
- [ ] {} is not using it right now
- [ ] Keep driving
- [ ] Take control
- [ ] Hand back
- [ ] This is the browser on {}, the one {} works in. Take control to sign in somewhere for it, fix a page, or show it what you mean. It waits while you drive and carries on when you hand back.
- [ ] YOU
- [ ] LIVE
- [ ] OFF
- [ ] Its browser is closed
- [ ] It opens when {} needs it, or when you take control.
- [ ] Go to
- [ ] Go
- [ ] Recording. Do the task once, the way you want {} to do it.
- [ ] Teach {} this task
- [ ] {} learned it.
- [ ] Close
- [ ] Back
- [ ] Forward
- [ ] Reload
- [ ] Keys
- [ ] Drag
- [ ] Turn
- [ ] Show {} once
- [ ] Stop recording
- [ ] Hand back to {}
- [ ] {} has the wheel again
- [ ] You are watching
- [ ] Tap to click
- [ ] Hold for right click
- [ ] Drag to scroll
- [ ] Pinch to zoom
- [ ] {} on {}: take control and pass it yourself. {} carries on by itself.
- [ ] Recording · {} steps. Sign in before you start: what you type is written down.
- [ ] Type into the page…
- [ ] {} steps recorded. {} gets them in your chat and remembers how to do it.
- [ ] What is this task called?
- [ ] It comes back
- [ ] Only when I ask
- [ ] Every day
- [ ] Every weekday
- [ ] Every week
- [ ] Every hour
- [ ] At {}
- [ ] Discard
- [ ] Save
- [ ] Give the task a name

### `lib/screens/rafiq_call.dart` (1231 lines)

A call with Rafiq: you ring it, it picks up, you talk and it talks back. What is said lands in its one conversation like any other message, so the call leaves a record.  With a ChatGPT (chat) sign-in on the phone the call is carried by a real speech-to-speech model (ChatGPT's live voice, core/livevoice.dart) that speaks as Rafiq, hears you as you talk and can be cut in on; what needs Rafiq's own hands (the browser, your apps, files) it hands over with "On it", and the result goes back into the call. Without that sign-in, or when the live voice can't be reached, the phone's own listening and speaking carry the call as before.

**Pieces**
- [ ] `_CallRoute`
- [ ] `_Round`
- [ ] `RafiqCallScreen`
- [ ] `_LivePill`: The sign of the real voice under its name: bars that move with whoever is speaking. A tap opens the voices.
- [ ] `_Side`: A round button beside the red one, with its word under it.
- [ ] `_Rings`: What moves around it: rings going out while it rings and while it speaks, a soft shape that swells with your voice while it listens, three lights going round while it thinks.

**Every word it shows (44)**: each is a button, a label, a state or a message the new screen must still have
- [ ] No computer of yours has {} yet.
- [ ] {} can\'t pick up: {} is off.
- [ ] No live voice this time: {}
- [ ] For a live voice, sign in to ChatGPT (chat) in You → Models.
- [ ] Hello! I\'m here.
- [ ] {} reached its limit. Now using {}.
- [ ] ChatGPT didn\'t answer in time.
- [ ] {} needs your answer in the chat.
- [ ] {} didn\'t answer. Say it again.
- [ ] ChatGPT\'s live voice is used up for now.
- [ ] {} goes on with the phone\'s own voice.
- [ ] {} {} goes on with the phone\'s own voice.
- [ ] ChatGPT listed no voices for this account.
- [ ] The voices of your ChatGPT account. The call connects again with the one you pick.
- [ ] {}\'s voice
- [ ] The microphone stopped. Tap it to go on.
- [ ] Still there? Tap the microphone to go on.
- [ ] Stopped.
- [ ] Call ended · {}
- [ ] Reconnecting…
- [ ] Calling…
- [ ] No answer
- [ ] Listening
- [ ] Thinking
- [ ] Speaking
- [ ] Waiting for you
- [ ] Muted
- [ ] {} is on it…
- [ ] Say anything and {} tells you
- [ ] Say something…
- [ ] Just talk to cut in
- [ ] Tap {} to cut in
- [ ] You
- [ ] {} · result
- [ ] Unmute
- [ ] Mute
- [ ] End the call
- [ ] Stop
- [ ] Speaker
- [ ] Earpiece
- [ ] Send
- [ ] Skip
- [ ] Chat
- [ ] Live voice

### `lib/screens/rafiq_more.dart` (510 lines)

Rafiq with no computer at all (its own line from this phone to the user's server), Sync, and how it lives with the user (AFH 1.55): rules, quiet hours, the morning brief, its chat memory, the health of its computer, starting over.

**Pieces**
- [ ] `_ServerSheet`
- [ ] `_HealthCard`

**Every word it shows (106)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Connect to {} on a server
- [ ] Put {} on your server
- [ ] Write it as user@address, like root@203.0.113.7
- [ ] {} lives on {} now
- [ ] {} is already on that server (put there from AFH on a computer, or from another phone). This phone gets a line of its own to it.
- [ ] {} lives on your server, always on, and this phone talks to it straight over SSH. No computer and no AFH account needed.
- [ ] Server
- [ ] Port
- [ ] Its name here
- [ ] My server
- [ ] Password
- [ ] Only if the server asks for one
- [ ] The password is used once, to let this phone in with its own key. It is not kept anywhere. Root, or a user with passwordless sudo. Ubuntu or Debian, 1 GB of memory or more.
- [ ] Connect
- [ ] Put it there
- [ ] Forget {}?
- [ ] {} stays on the server. This phone stops talking to it until you connect again.
- [ ] Forget
- [ ] Lives on
- [ ] This phone talks to it straight over SSH: no computer, no AFH account.
- [ ] Nowhere yet
- [ ] Put it on a server, or open AFH on a computer
- [ ] A computer of yours
- [ ] Online
- [ ] Offline
- [ ] Talk to the one there instead
- [ ] Talk to the one here instead
- [ ] Put it on a server
- [ ] From this phone: your server\'s address and password
- [ ] Connect to one already on a server
- [ ] Sync
- [ ] On: your phone and your computers share {} and your model sign-ins, as one account.
- [ ] Off: a computer\'s {} stays on that computer, and nothing between you and the one on this phone shows there, even on the same account.
- [ ] {} works without an account. Sign in only to sync it with your computers.
- [ ] Sync with my computers
- [ ] Sign in to sync
- [ ] Optional
- [ ] Rules
- [ ] What {} may do on its own. "Ask" puts a card in the chat and waits for your yes; "Never" stops it.
- [ ] Allow
- [ ] Ask
- [ ] Never
- [ ] When it writes first
- [ ] Quiet hours
- [ ] What it would tell you on its own waits until they end
- [ ] From
- [ ] To
- [ ] At most
- [ ] Check-ins and nudges a day. Your routines and triggers always run.
- [ ] Any
- [ ] {} a day
- [ ] Morning brief
- [ ] Your day, what waits, what came in overnight, one thing it can take off your hands
- [ ] At
- [ ] Its memory of the chat
- [ ] {} keeps one conversation forever. When it grows past this size, the oldest part is folded into its own notes (promises, what waits, who is who) and what it learned about you goes to Memory. Nothing is deleted: you still see every message, and the notes open from the line in the chat.
- [ ] Short
- [ ] Balanced
- [ ] Long
- [ ] Keeps about {} tokens word for word
- [ ] Fold older messages now
- [ ] Folded into its notes
- [ ] Learns about you
- [ ] From your own words only. What it learns by itself stays "not sure" until you say it\'s right.
- [ ] Quick replies
- [ ] Buttons under its message when you\'d likely answer with a few words
- [ ] Health of its computer
- [ ] Tell me when something is wrong
- [ ] A full disk, no memory left, its model failing
- [ ] Its browser
- [ ] Normal
- [ ] DevTools
- [ ] Faster, and it can read a page\'s code, network and storage. Sites can tell the browser is automated, and some refuse it (Google\'s sign-in, Cloudflare\'s checks).
- [ ] A plain Chrome it uses with the mouse and keyboard, like a person. Sites see an ordinary browser. Slower: it works from what it sees.
- [ ] Its browser here is driven over DevTools. The normal browser, which sites see as an ordinary Chrome, runs when {} lives on a server.
- [ ] Start over
- [ ] Reset its browser
- [ ] Signs {}\'s browser out of every site and clears its cookies and history.
- [ ] Reset its browser?
- [ ] {} is signed out of every site in its browser. Your own browser is not touched.
- [ ] Reset
- [ ] Its browser is new: signed out everywhere
- [ ] Reset {}
- [ ] Everything it knows goes: the conversation, its memory, name and look, model choice, rules and settings, routines, triggers, Telegram, vault and its browser. What it runs on stays.
- [ ] Start {} over?
- [ ] It will be there at once, as on its first day. This can\'t be undone.
- [ ] Sign it out of its apps too?
- [ ] Gmail, Drive and the other apps it was connected to.
- [ ] Sign out
- [ ] {} starts over
- [ ] The disk is {}% full.
- [ ] Memory is {}% used.
- [ ] The processor is busy ({} per core).
- [ ] Its model keeps failing: {}
- [ ] Looking…
- [ ] Needs you
- [ ] Keep an eye on it
- [ ] All good
- [ ] Look again
- [ ] Disk
- [ ] {} GB free
- [ ] Memory
- [ ] {} GB
- [ ] Its browser: {}
- [ ] open
- [ ] closed until it needs it

## Phase 6. Conversations

### `lib/screens/chat.dart` (648 lines)

A chat on the phone.

**Pieces**
- [ ] `ChatScreen`
- [ ] `_Bar`: The bar over a conversation: it fades the text under it instead of drawing a line.
- [ ] `ConvoBar`
- [ ] `_Hello`
- [ ] `_Reply`

**Every word it shows (48)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Photo
- [ ] This is a copy of the chat up to here
- [ ] Copy
- [ ] Edit and send again
- [ ] Select text
- [ ] Branch from here
- [ ] Delete from here
- [ ] Share
- [ ] Try again with another model
- [ ] Rename
- [ ] Unpin
- [ ] Pin
- [ ] Assistant
- [ ] Share the chat
- [ ] Save as Markdown
- [ ] Move out of the archive
- [ ] Archive
- [ ] Delete
- [ ] Delete this chat?
- [ ] It is removed from this phone for good.
- [ ] Temporary chat
- [ ] New chat
- [ ] More
- [ ] Ask anything
- [ ] Message {}
- [ ] Editing. The messages after it will be replaced.
- [ ] Cancel
- [ ] Choose a model
- [ ] Find out something
- [ ] Search the web for 
- [ ] Write with me
- [ ] Help me write 
- [ ] Explain a photo
- [ ] Explain what is in this photo: 
- [ ] Solve a bug
- [ ] Why does this code fail? 
- [ ] Nothing here is kept.
- [ ] What can I help with?
- [ ] This chat is gone when you leave it. It never touches the phone\'s storage.
- [ ] Photos, files, voice, the web: it can use them all.
- [ ] Thoughts
- [ ] Thought for {}
- [ ] {} steps
- [ ] Thinking
- [ ] Try again
- [ ] Verify your account
- [ ] Read aloud
- [ ] What it did

### `lib/screens/talk.dart` (265 lines)

Talking: it listens, thinks, answers out loud, and listens again.

**Pieces**
- [ ] `TalkScreen`
- [ ] `_Strands`: The three strands: flat when idle, moving with your voice, braiding while it thinks and speaks.

**Every word it shows (7)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Add a model first: You → Models.
- [ ] Nothing heard.
- [ ] The microphone stopped. Try again.
- [ ] Tap to talk
- [ ] Listening
- [ ] Thinking
- [ ] Tap to interrupt

## Phase 7. Computers and work

### `lib/screens/computer.dart` (952 lines)

One computer: its projects, what it's doing, its screen, its automations and what it has used.

**Pieces**
- [ ] `ComputerScreen`
- [ ] `ProjectScreen`
- [ ] `ScreenPeek`
- [ ] `AutomationsScreen`
- [ ] `AutomationScreen`
- [ ] `UsageScreen`

**Every word it shows (82)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Online · AFH {}
- [ ] Offline
- [ ] Last online {}
- [ ] More
- [ ] Restart AFH there
- [ ] Restart AFH on {}?
- [ ] Threads that are running stop and can be continued.
- [ ] Restart
- [ ] Restarting
- [ ] Remove from my account
- [ ] Remove {}?
- [ ] You can link it again from AFH on that computer.
- [ ] Remove
- [ ] AFH isn\'t running on it, or it has no internet. Open AFH there and it shows up by itself.
- [ ] Screen
- [ ] Automations
- [ ] Usage
- [ ] Working now
- [ ] Projects
- [ ] Add a folder
- [ ] Threads
- [ ] Take it off the list
- [ ] The folder itself stays where it is
- [ ] New thread here
- [ ] Files
- [ ] What it remembers here
- [ ] Every thread in this project reads these.
- [ ] Forget
- [ ] Edit
- [ ] Add something to remember
- [ ] Remember
- [ ] The tests run with npm test -- --ci
- [ ] Update AFH on {} to 1.36 to see its screen.
- [ ] Live, a picture every second or two
- [ ] Paused
- [ ] Next display
- [ ] Turn
- [ ] Pause
- [ ] Pinch to zoom. AFH on that computer shows that its screen is being viewed.
- [ ] Every {} minutes
- [ ] Every hour
- [ ] Every day at {}
- [ ] Weekdays at {}
- [ ] {} at {}
- [ ] Threads {} starts by itself.
- [ ] New automation
- [ ] Couldn\'t open it
- [ ] Try again
- [ ] Nothing runs by itself yet
- [ ] Have the tests run every morning, or the inbox sorted every hour.
- [ ] ${j[
- [ ] Run it now
- [ ] Started
- [ ] Say what it should do.
- [ ] Automation
- [ ] Save
- [ ] What it should do
- [ ] Run the tests and fix what fails.
- [ ] Name
- [ ] Morning tests
- [ ] When
- [ ] Minutes
- [ ] Hourly
- [ ] Daily
- [ ] Weekdays
- [ ] Weekly
- [ ] At {}
- [ ] How
- [ ] Project
- [ ] Choose
- [ ] Model
- [ ] Default
- [ ] What it may do
- [ ] Delete
- [ ] Delete this automation?
- [ ] Threads it already started stay.
- [ ] 7 days
- [ ] 30 days
- [ ] 90 days
- [ ] Tokens
- [ ] By model
- [ ] Plan limits

### `lib/screens/files.dart` (261 lines)

A project's files on a computer: look through them, read them, share them.

**Pieces**
- [ ] `FilesScreen`
- [ ] `FileScreen`

**Every word it shows (13)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Update AFH on {} to 1.36 to look through its files.
- [ ] Find a file
- [ ] Couldn\'t open it
- [ ] Try again
- [ ] Nothing found
- [ ] An empty folder
- [ ] Nothing is in here yet.
- [ ] That file isn\'t there any more.
- [ ] Show as text
- [ ] Copy
- [ ] Share
- [ ] Not a text file
- [ ] It can\'t be shown here.

### `lib/screens/thread.dart` (655 lines)

A thread on a computer: the conversation, the work behind it, and what it changed.

**Pieces**
- [ ] `ThreadScreen`
- [ ] `LiveStrip`: What it's doing this second, over the composer.
- [ ] `_Bones`
- [ ] `ChangesPage`: What changed in this thread.

**Every word it shows (63)**: each is a button, a label, a state or a message the new screen must still have
- [ ] No other computer of yours is online. Open AFH there, signed in to the same account.
- [ ] Continue on…
- [ ] Moving to {}: its files, chat and context…
- [ ] It continues on {}, in {}
- [ ] Rename
- [ ] Rewound the chat and the files
- [ ] Rewound the chat
- [ ] Put the files back
- [ ] Copy
- [ ] Select text
- [ ] Fork from here
- [ ] A new thread with everything before this message
- [ ] Rewind chat and files
- [ ] Back to just before this message
- [ ] Rewind the chat only
- [ ] Your files stay as they are
- [ ] Undo file changes only
- [ ] The chat stays as it is
- [ ] Goal for this thread
- [ ] It keeps working until this is done.
- [ ] Start
- [ ] It is working toward the goal
- [ ] Model
- [ ] What it may do
- [ ] Agent
- [ ] Set a goal
- [ ] Files in the project
- [ ] Fork
- [ ] Its files, chat and context go to another of your computers
- [ ] Share the conversation
- [ ] Compact the context
- [ ] Compacted
- [ ] Sums up the older part so there is room again
- [ ] Archive
- [ ] Delete
- [ ] Delete this thread?
- [ ] It is removed from {} for good. The files it changed stay as they are.
- [ ] {} is offline
- [ ] Connecting to {}
- [ ] Couldn\'t open it
- [ ] Try again
- [ ] Nothing here yet
- [ ] Say what you want done in {}.
- [ ] Sending…
- [ ] Sending {} files…
- [ ] Starting
- [ ] It continues on {}: its files, chat and context went there.
- [ ] Bring it here
- [ ] Continue.
- [ ] More
- [ ] Conversation
- [ ] Work
- [ ] Changes
- [ ] Hide
- [ ] Put it back
- [ ] Keep
- [ ] Paused · add a note, then Resume
- [ ] Add a note while it works
- [ ] What should it do next?
- [ ] No changes
- [ ] Files this thread edits show up here, line by line.
- [ ] 1 file changed
- [ ] {} files changed

### `lib/screens/turn.dart` (551 lines)

One reply of a thread: words as words, and the steps between them as one quiet line each.

**Pieces**
- [ ] `Turn`
- [ ] `_FilesCard`
- [ ] `_RunLine`: A run of steps between two pieces of text.
- [ ] `_Step`
- [ ] `OtherMsg`: Messages that aren't a reply: yours, a command you ran, a summary.

**Every word it shows (23)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Thought for {}
- [ ] Thoughts
- [ ] Updated the plan
- [ ] Thinking
- [ ] Copy
- [ ] Read aloud
- [ ] Select text
- [ ] Share
- [ ] Fork the thread
- [ ] More
- [ ] and {} more
- [ ] What it did
- [ ] Thought
- [ ] Still running…
- [ ] Nothing came back.
- [ ] Open its thread
- [ ] It reads this at its next step
- [ ] Earlier messages were summed up
- [ ] Summary
- [ ] Kept going toward the goal
- [ ] Checked what is left on its list
- [ ] A check failed, so it went on
- [ ] Note

### `lib/screens/work.dart` (460 lines)

The work behind a thread: its plan, goal, subagents, background jobs, worktree and what it has used.

**Pieces**
- [ ] `WorkPage`
- [ ] `Bar`
- [ ] `_Todo`
- [ ] `_JobView`

**Every word it shows (33)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Plan
- [ ] Subagents
- [ ] Subagent
- [ ] In the background
- [ ] Working
- [ ] Stopped
- [ ] Ended with {}
- [ ] Set a goal
- [ ] It keeps working until the goal is done.
- [ ] Goal done
- [ ] Goal is blocked
- [ ] Goal is paused
- [ ] Goal
- [ ] {} of {} turns
- [ ] Pause
- [ ] Change
- [ ] Remove
- [ ] Its own copy of the project
- [ ] Merged
- [ ] {} files changed, {} commits ahead
- [ ] Merge into {}
- [ ] Remove this copy?
- [ ] The branch and anything not merged are deleted.
- [ ] Removed
- [ ] Used
- [ ] Context
- [ ] In
- [ ] Out
- [ ] From cache
- [ ] Worth {} at API prices; your plan covers it
- [ ] Cost so far: {}
- [ ] Job
- [ ] Stop it

### `lib/screens/asks.dart` (631 lines)

What a thread needs from you: permission for a step, an answer, or a choice between designs.

**Pieces**
- [ ] `AskCard`
- [ ] `_DesignThumb`
- [ ] `DesignView`: One screen of a design, drawn at its own size and fitted to the space.
- [ ] `DesignScreen`

**Every word it shows (31)**: each is a button, a label, a state or a message the new screen must still have
- [ ] A question for you
- [ ] Choose a design
- [ ] Run a command
- [ ] Change {} files
- [ ] Change {}
- [ ] Read {}
- [ ] Open {}
- [ ] a page
- [ ] Use {} in Chrome
- [ ] Use the computer
- [ ] Use {}
- [ ] Use the skill {}
- [ ] Start a subagent
- [ ] Read another thread
- [ ] Deny
- [ ] Allow
- [ ] More
- [ ] Allow for the rest of this thread
- [ ] Never asks for this kind of step again here
- [ ] Deny and say why
- [ ] What should it do instead?
- [ ] Something else…
- [ ] Skip
- [ ] Next
- [ ] Answer
- [ ] Look closer
- [ ] What should change?
- [ ] Anything to change in {}?
- [ ] Optional
- [ ] Make new options
- [ ] New options

### `lib/screens/rows.dart` (349 lines)

Rows and cards for chats and threads, wherever they're listed.

**Pieces**
- [ ] `WorkingCard`: A thread that's running: what it's doing this second, how far its plan is, stop.
- [ ] `ThreadTile`
- [ ] `ThreadGroup`: Threads in one card, with lines between.
- [ ] `ChatTile`
- [ ] `ChatGroup`: Chats in one card: swipe to pin or delete.

**Every word it shows (21)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Stop
- [ ] New thread
- [ ] Waiting for you
- [ ] Rename
- [ ] Continue on…
- [ ] Its files, chat and context go to another of your computers
- [ ] Archive
- [ ] Delete
- [ ] Delete this thread?
- [ ] It is removed from {} for good. The files it changed stay as they are.
- [ ] Archived
- [ ] Undo
- [ ] New chat
- [ ] Writing
- [ ] Unpin
- [ ] Pin
- [ ] Save as Markdown
- [ ] Move out of the archive
- [ ] Delete this chat?
- [ ] It is removed from this phone for good.
- [ ] Chat deleted

## Phase 8. Models and providers

### `lib/screens/pick.dart` (484 lines)

Choosing things: a model (the phone's or a computer's), its effort, a project, how much an agent may do.

**Pieces**
- [ ] `_Both`: AFH's model and Rafiq's on one page, a switch between them.
- [ ] `_Models`

**Every word it shows (33)**: each is a button, a label, a state or a message the new screen must still have
- [ ] {} context
- [ ] thinks
- [ ] Default
- [ ] Extra high
- [ ] Lightest
- [ ] Models
- [ ] Model
- [ ] AFH model
- [ ] Favorite
- [ ] Favorites
- [ ] Recent
- [ ] Search models
- [ ] All
- [ ] Effort for {}
- [ ] Couldn\'t open it
- [ ] Try again
- [ ] No models yet
- [ ] Sign in to a provider or paste its key, and its models show up here.
- [ ] Add a provider in AFH on that computer.
- [ ] Add a provider
- [ ] Nothing found
- [ ] No model matches "{}".
- [ ] Providers and models
- [ ] What it may do
- [ ] Agent
- [ ] Project on {}
- [ ] No projects yet
- [ ] Open a folder in AFH on {}, or add one by its path.
- [ ] Add a folder by its path
- [ ] Folder on {}
- [ ] Add
- [ ] Computer
- [ ] {} projects

### `lib/screens/providers.dart` (1317 lines)

Model providers for chats on the phone: sign in, paste a key, or bring a provider that is already set up (from one of your computers in one tap, or from a share code). The models it can use are fetched at once. Keys stay in the phone's secure storage and chats go straight to the provider.

**Pieces**
- [ ] `ProvidersScreen`
- [ ] `_SharedSheet`
- [ ] `_BringSheet`
- [ ] `_ShareSheet`
- [ ] `ProviderScreen`

**Every word it shows (160)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Free models, one tap
- [ ] Free
- [ ] Sign in
- [ ] Models
- [ ] Sign in or paste a key. Keys stay on this phone and chats go straight to the provider.
- [ ] Search providers
- [ ] Nothing found
- [ ] Any server that speaks the OpenAI API works as a Custom server.
- [ ] From my computer
- [ ] Paste a code
- [ ] Connected
- [ ] Free, no account and no key
- [ ] Popular
- [ ] More
- [ ] Show every provider
- [ ] 1 model
- [ ] {} models
- [ ] Paste a share code
- [ ] Continue
- [ ] Add this provider?
- [ ] Wrong password. Try again
- [ ] This code is locked with a password
- [ ] Password
- [ ] Open
- [ ] {} is connected
- [ ] Sign-in
- [ ] API key
- [ ] {} can\'t run on the phone yet.
- [ ] {} is already set up on this phone. Adding this adds its keys and sign-ins to yours.
- [ ] Its address is on the computer it came from. After adding, change it to that computer\'s address on your network.
- [ ] This code has no key or sign-in in it. You add your own after.
- [ ] Add to this phone
- [ ] Sign in to AFH first
- [ ] Sign in with the AFH account you use on your computers. Then every provider on them comes here in one tap.
- [ ] No computer is online
- [ ] Open AFH on a computer that is signed in to your account, then try again.
- [ ] Try again
- [ ] Which computer?
- [ ] Nothing set up there yet
- [ ] Add a provider in AFH on {} first.
- [ ] On {}
- [ ] Change
- [ ] already on this phone
- [ ] Keys and sign-ins travel locked between that computer and this phone. The AFH server in between can\'t open them.
- [ ] Type the password to lock the code with.
- [ ] Code copied
- [ ] {} for AFH
- [ ] {} is on {} now
- [ ] Send to a computer
- [ ] Sent
- [ ] One tap. Its key or sign-in goes locked.
- [ ] Or as a code
- [ ] One code holds this provider with its key or sign-in, its models and their effort levels. It opens in AFH on Windows, Mac and other phones.
- [ ] Lock with a password
- [ ] Only someone who knows it can open the code
- [ ] Copy the code
- [ ] Send…
- [ ] Whoever has the code can use your account. Send it only to people you trust.
- [ ] Enter the server address, starting with http:// or https://
- [ ] Paste your API key first.
- [ ] {} h
- [ ] {} min
- [ ] Switched off
- [ ] In use
- [ ] Resting, back in {}
- [ ] Ready
- [ ] Accounts
- [ ] When the account in use reaches its limit, AFH moves to the next one by itself and carries on. Tap one to use it now, switch one off to keep it out, or remove it.
- [ ] Keep at least one account switched on.
- [ ] Remove
- [ ] Remove this account?
- [ ] {} is removed from this phone.
- [ ] Add another account
- [ ] {} of {} are on. Switch off the ones you don\'t want in the model picker.
- [ ] Less
- [ ] All {}
- [ ] Find a model
- [ ] All on
- [ ] All off but one
- [ ] Keep at least one model switched on.
- [ ] No model matches.
- [ ] Sign in to {}
- [ ] In {}'s browser
- [ ] Sign in on the website yourself, with any account (Google too). No computer needed.
- [ ] On this phone
- [ ] chatgpt.com inside the app: e-mail, Apple or Microsoft. Google doesn't work here.
- [ ] Paste the cookies
- [ ] From a computer's browser.
- [ ] Sign in to Google Antigravity?
- [ ] Google\'s terms allow Antigravity only inside Antigravity itself, and Google turns Antigravity off for accounts that use it from other apps (AFH too), sometimes after a few messages; a second time can be permanent. Rafiq can use it too if you choose it for Rafiq, and an agent that works all day makes this likelier. AFH stops at once if Google turns the account off. Use an account you can afford to lose Antigravity on, or the ChatGPT plan (official) instead.
- [ ] I understand, sign in
- [ ] Connect Gemini (web)?
- [ ] This uses your Google login from a browser the way the Gemini website does, which Google\'s terms don\'t allow for other apps. Google could stop it working, or limit or ban the Google account, without warning. AFH keeps it to temporary chats and turns Gemini\'s own sandbox off. Use an account you can afford to lose.
- [ ] I understand, connect
- [ ] I'm signed in
- [ ] The sign-in didn't work. Try again.
- [ ] Paste the gemini.google.com cookies
- [ ] __Secure-1PSID=…; __Secure-1PSIDTS=… (from DevTools → Application → Cookies on a computer, or share Gemini (web) from AFH on your computer)
- [ ] Connect
- [ ] Connect Muse (web)?
- [ ] This uses your muse.ai login the way the muse.ai website does, which Meta's terms may not allow for other apps. Meta could stop it working or limit the account without warning. AFH always talks to Muse in a side chat of its own (never your main chat) and keeps Muse's own browser and tools off, so the work happens through AFH.
- [ ] Paste the muse.ai cookies
- [ ] hatch_sess=… (from DevTools → Application → Cookies on muse.ai on a computer, or share Muse (web) from AFH on your computer)
- [ ] Which Google accounts?
- [ ] This browser is signed in to {} Google accounts that open Gemini.
- [ ] Account {}
- [ ] Sign in all {}
- [ ] Sign in the ticked ones
- [ ] It is removed from this phone. Your chats stay.
- [ ] Its key is removed from this phone. Your chats stay.
- [ ] Disconnect {}?
- [ ] Disconnect
- [ ] Enter this code on {}
- [ ] Copy code and open {}
- [ ] Waiting for you to approve AFH on {}…
- [ ] Asking {} for a code…
- [ ] Finish signing in in the browser, then come back here.
- [ ] Cancel
- [ ] OpenAI\'s own sign-in for apps like AFH: approve AFH on OpenAI\'s page and your Go, Plus, Pro or Business plan pays. You can cap what AFH uses in ChatGPT\'s settings. The safe choice for Rafiq.
- [ ] Chat on your ChatGPT plan. No API key and no extra cost.
- [ ] The normal ChatGPT chat with your own account, the one on chatgpt.com. Not Codex.
- [ ] The Gemini chat with your own Google account, the one on gemini.google.com. Paste its cookies, or share it from AFH on your computer.
- [ ] Muse Spark on your own muse.ai account, with its free limits. AFH always uses a side chat, never your main Muse chat.
- [ ] Sign in with the GitHub account that has Copilot, and chat on that plan.
- [ ] Sign in with Google and use Gemini and Claude on your Antigravity plan. No API key.
- [ ] Sign in with your SuperGrok or X Premium+ plan, or paste an API key below.
- [ ] Sign in with your MiniMax Token Plan, or paste an API key below.
- [ ] Sign in and {} makes a key for AFH by itself.
- [ ] Continue with ChatGPT
- [ ] Sign in with ChatGPT
- [ ] Sign in to ChatGPT
- [ ] Paste the Gemini login
- [ ] Sign in to Muse
- [ ] Sign in with GitHub
- [ ] Sign in with Google
- [ ] Sign in with xAI
- [ ] Sign in with MiniMax
- [ ] Sign in with {}
- [ ] Signed in
- [ ] Already signed in on your computer? Bring it from there
- [ ] Connect, no key
- [ ] Or use your own key
- [ ] Or paste an API key
- [ ] Server address
- [ ] Any server that speaks the OpenAI chat API: Ollama, LM Studio, vLLM, LiteLLM…
- [ ] The address this provider answers at.
- [ ] Use the address of the computer running it on your network, not localhost.
- [ ] API key (optional)
- [ ] Paste
- [ ] Show
- [ ] {} docs
- [ ] Get a key from {}
- [ ] Save anyway
- [ ] Add account
- [ ] Save and check again
- [ ] Connect with this key
- [ ] Check the models again
- [ ] Share
- [ ] Share {}
- [ ] Sign out

### `lib/screens/chatgpt_signin.dart` (176 lines)

Signing in to the normal ChatGPT chat inside the app. The user signs in on chatgpt.com itself, in a web view; once the page has a session, the app keeps that session as this phone's sign-in. The password is typed into chatgpt.com and nothing else: AFH never sees it.

**Pieces**
- [ ] `ChatgptSignInScreen`: Pops with the account's name once signed in, or null when closed.

**Every word it shows (4)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Sign in to ChatGPT
- [ ] This page has its own sign-in. Already signed in to ChatGPT in Safari? Use the ChatGPT plan (official) instead: it opens Safari, so you are already in.
- [ ] You sign in on chatgpt.com itself. AFH never sees your password.
- [ ] Signed in. Getting your models…

### `lib/screens/assistants.dart` (207 lines)

Assistants: your own instructions under a name, with their own model if you like.

**Pieces**
- [ ] `AssistantsScreen`
- [ ] `AssistantScreen`

**Every word it shows (22)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Assistant
- [ ] None
- [ ] Make an assistant
- [ ] Assistants
- [ ] Your own instructions under a name, ready for any chat.
- [ ] Edit
- [ ] Ideas
- [ ] Give it a name.
- [ ] Edit assistant
- [ ] New assistant
- [ ] Save
- [ ] Name
- [ ] Translator
- [ ] Instructions
- [ ] How it should answer, what it should know, what to avoid…
- [ ] Icon
- [ ] Model
- [ ] The one used last
- [ ] Use the one used last
- [ ] Delete
- [ ] Delete {}?
- [ ] Chats made with it stay.

## Phase 9. You and the first minute

### `lib/screens/you.dart` (600 lines)

You: the account, the models, how the assistant behaves, how the app looks and what it may do.

**Pieces**
- [ ] `YouTab`
- [ ] `LookScreen`
- [ ] `NotifyScreen`
- [ ] `VoiceScreen`
- [ ] `PrivacyScreen`
- [ ] `MemoryScreen`
- [ ] `ToolsScreen`
- [ ] `ProviderRow`: A row for a connected provider, used where models are listed.

**Every word it shows (86)**: each is a button, a label, a state or a message the new screen must still have
- [ ] You
- [ ] Sign in to AFH
- [ ] No computers yet
- [ ] {} of {} computers online
- [ ] Reach AFH on your computers
- [ ] Chats on this phone
- [ ] Models
- [ ] Connect one to start chatting
- [ ] Assistants
- [ ] Instructions
- [ ] How you like to be answered
- [ ] Answer briefly. I\'m a web developer in Cairo.
- [ ] Memory
- [ ] Tools
- [ ] On
- [ ] Off
- [ ] App
- [ ] Appearance
- [ ] Dark
- [ ] Light
- [ ] System
- [ ] Notifications
- [ ] Voice
- [ ] Privacy
- [ ] Locked
- [ ] Language
- [ ] About
- [ ] Creator and developer of AFH
- [ ] Get AFH for your computer
- [ ] What\'s new
- [ ] Source code
- [ ] Licences
- [ ] Keys and chats stay on this phone. No tracking.
- [ ] Is the new build ready?
- [ ] Ran the tests
- [ ] Yes. All **48 tests** pass, and the page now loads in `0.4s`.
- [ ] Colour
- [ ] Text size
- [ ] More
- [ ] Pure black
- [ ] In dark mode, for OLED screens
- [ ] Haptics
- [ ] Small taps you can feel
- [ ] Calm
- [ ] Fewer animations
- [ ] Allow notifications for AFH in the phone\'s settings.
- [ ] When a thread needs you
- [ ] Allow or deny from the notification itself
- [ ] When work is done
- [ ] Threads that finish, replies you left the app for
- [ ] While a thread works, a quiet notification keeps the line to your computer open. It goes away when the work is done.
- [ ] Stay connected while working
- [ ] iPhone closes the connection to your computer soon after you leave the app, so threads can only notify you while AFH is open or just left.
- [ ] Speech isn\'t available on this phone. Check the microphone permission.
- [ ] Language I speak
- [ ] The phone\'s language
- [ ] For the microphone, reading aloud and talking hands-free.
- [ ] Reading speed
- [ ] Stop
- [ ] Try it
- [ ] This is how replies sound when they are read aloud.
- [ ] Set a screen lock on the phone first.
- [ ] Unlock AFH
- [ ] Lock the app
- [ ] Face, fingerprint or the phone\'s passcode to open AFH
- [ ] Save all chats
- [ ] One Markdown file
- [ ] Delete all chats
- [ ] 1 chat
- [ ] {} chats
- [ ] Delete all chats?
- [ ] They are removed from this phone for good.
- [ ] Delete
- [ ] Deleted
- [ ] Keys sit in the phone\'s own keystore and go only to the provider they belong to. What you ask a computer goes through the AFH relay to that computer, and isn\'t kept on the way.
- [ ] Remember
- [ ] I\'m vegetarian and I live in Cairo.
- [ ] What every chat on this phone knows about you.
- [ ] Add
- [ ] Nothing remembered yet
- [ ] Say "remember that…" in a chat, or add something here.
- [ ] Forget
- [ ] Edit
- [ ] What models may use while they answer. Anything that leaves the chat is asked first.
- [ ] Use tools
- [ ] Off: models only talk

### `lib/screens/account.dart` (226 lines)

The AFH account: signing in, the computers in it, how to add one.

**Pieces**
- [ ] `SignInScreen`
- [ ] `AddComputer`: How to bring a computer into the account.
- [ ] `AccountScreen`

**Every word it shows (30)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Enter your email and password.
- [ ] Use at least 8 characters for the password.
- [ ] Create your AFH account
- [ ] Sign in to AFH
- [ ] It\'s how this phone finds AFH on your computers. Chats on the phone work without it.
- [ ] Email
- [ ] Password
- [ ] Create account
- [ ] Sign in
- [ ] I already have an account
- [ ] Create an account
- [ ] Add a computer
- [ ] Open AFH on your computer
- [ ] Get it at agentflowharness.com if it isn\'t there yet.
- [ ] Click Sign in
- [ ] The account button at the bottom of its sidebar.
- [ ] Approve it in the browser
- [ ] Sign in as {} and the computer appears here.
- [ ] Get AFH for your computer
- [ ] AFH account
- [ ] Try again
- [ ] Computers
- [ ] Online
- [ ] Offline
- [ ] Account
- [ ] Manage account
- [ ] Password, sign-ins, deleting the account
- [ ] Sign out
- [ ] Sign out?
- [ ] Your computers stay in your account. Chats on this phone stay too.

### `lib/screens/welcome.dart` (268 lines)

The first minute: what AFH is here, and the two things worth connecting.

**Pieces**
- [ ] `Welcome`
- [ ] `_Text`
- [ ] `_Hello`
- [ ] `_Work`
- [ ] `_Connect`

**Every word it shows (18)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Continue
- [ ] Start
- [ ] Look around first
- [ ] AFH,\nin your pocket
- [ ] Every model you use in one place, with photos, files and your voice. And your computer, wherever you are.
- [ ] Fix the checkout total
- [ ] Read {}
- [ ] Edited {}
- [ ] Wants to run the tests
- [ ] Deny
- [ ] Allow
- [ ] Work goes on\nwithout the desk
- [ ] Start agents on your own computer, watch each step, answer what they ask, and see exactly what changed.
- [ ] Connect\nwhat you use
- [ ] Models
- [ ] Sign in with ChatGPT, use a key from Google, Anthropic, OpenAI and the rest, or start with free models: no account, no key.
- [ ] Your computers
- [ ] Sign in with the AFH account you use on them.

## Phases 2, 3 and 6: the building blocks (`lib/ui`)

### `lib/ui/look.dart` (272 lines)

The look: colours, type and shape. Neutral surfaces with hairlines, one accent the user picks, and the three strand colours only where something is alive.

### `lib/ui/motion.dart` (399 lines)

How things move: one press feel, one way to arrive, and the strand line that shows work is alive. Nothing here moves on its own unless something is really happening.

**Pieces**
- [ ] `Press`: Sinks a little under the finger and springs back.
- [ ] `Rise`: Arrives once: rises a little and fades in, each one a beat after the one before.
- [ ] `Fold`: Opens and closes with its content clipped, the height easing.
- [ ] `Swap`: Swaps one thing for another: the old one sinks out, the new one rises in.
- [ ] `StrandLine`: The sign of life: the three strands running along a thin line. Only shown while work runs.
- [ ] `_LinePainter`
- [ ] `Pulse`: Three small strands, breathing one after another: "thinking", next to a word.
- [ ] `_PulsePainter`
- [ ] `Shine`: Words with a light passing over them, while something is in progress.
- [ ] `Bone`: A soft placeholder while something loads.
- [ ] `Ring`: A ring that fills as steps of a plan get done.
- [ ] `_RingPainter`

### `lib/ui/kit.dart` (1100 lines)

The building blocks every screen is made of.

**Pieces**
- [ ] `Ic`: A round icon button.
- [ ] `Count`
- [ ] `Btn`
- [ ] `Pill`: A small pill: a choice, a filter, or a fact.
- [ ] `Panel`
- [ ] `Group`: Rows in one card, with a small heading and a note under it.
- [ ] `Head`
- [ ] `Tile`: One row: icon, words, something at the end.
- [ ] `Toggle`
- [ ] `ToggleTile`: A row that switches something on and off.
- [ ] `Seg`: Two to four choices side by side; the thumb slides to the chosen one.
- [ ] `Field`
- [ ] `Empty`
- [ ] `Note`: A note in the flow of a page: something to know, or something wrong.
- [ ] `AppPage`: A page with a large title that shrinks into the bar as you scroll.
- [ ] `BackBtn`
- [ ] `_Toast`
- [ ] `Glass`: Frosted glass.
- [ ] `Dot`: A dot that says how a computer is doing.
- [ ] `Square`: A square with an icon in it, for lists.
- [ ] `SwipeRow`: Swipe a row for its actions: start side keeps, end side removes.

**Every word it shows (4)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Back
- [ ] Cancel
- [ ] Save
- [ ] Copied

### `lib/ui/composer.dart` (395 lines)

The box you write in: text, photos, files, voice; "/" commands and "@" files where they mean something.

**Pieces**
- [ ] `Composer`
- [ ] `MicBtn`
- [ ] `CChip`: A chip inside the composer.

**Every word it shows (7)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Listening…
- [ ] Add photos and files
- [ ] Talk
- [ ] Stop
- [ ] Send
- [ ] Stop dictating
- [ ] Dictate

### `lib/ui/convo.dart` (348 lines)

The parts of a conversation, shared by chats on the phone and threads on a computer.

**Pieces**
- [ ] `ConvoScroll`: A conversation: starts at the top, sticks to the end, and older messages come in as you scroll up.
- [ ] `ToEnd`: "Back to the end", shown when you've scrolled away from it.
- [ ] `FlowText`: Text that flows in at an even pace however unevenly it arrives.
- [ ] `Mine`: What you wrote.
- [ ] `QuietLine`: One quiet line that stands for something to open: thinking, or a run of steps.
- [ ] `ReplyBtn`: A small action under a reply.

**Every word it shows (3)**: each is a button, a label, a state or a message the new screen must still have
- [ ] To the end
- [ ] Thinking
- [ ] Select text

### `lib/ui/md.dart` (307 lines)

Replies as text: markdown, code with colours, tables that scroll. While a reply streams, only its last block is laid out again; finished blocks keep their widgets.

**Pieces**
- [ ] `Md`
- [ ] `_Live`: The block being written fades in as it arrives.
- [ ] `CodeBox`: Code in a box: language, copy, and colours.

**Every word it shows (1)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Code copied

### `lib/ui/media.dart` (447 lines)

Photos and files: picking them, showing them, and looking at them full screen.

**Pieces**
- [ ] `AttStrip`: Photos and files added to a message that hasn't been sent.
- [ ] `_AttChip`
- [ ] `FileLine`
- [ ] `SentFiles`: Photos and files inside a sent message.
- [ ] `_Viewer`
- [ ] `ZoomBox`: Pinch and double-tap to zoom.

**Every word it shows (7)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Remove
- [ ] Add
- [ ] Photos
- [ ] Camera
- [ ] Files
- [ ] Paste the copied picture
- [ ] Couldn\'t open that. Check the app\'s permissions.

### `lib/ui/diff.dart` (237 lines)

What changed in a file, line by line.

**Pieces**
- [ ] `Plus`
- [ ] `DiffView`: The lines, numbered and coloured, scrolling sideways as one.
- [ ] `DiffFile`: One changed file: its name, how much changed, and the lines when opened.

**Every word it shows (5)**: each is a button, a label, a state or a message the new screen must still have
- [ ] Nothing to show: an empty or binary file.
- [ ] {} more lines
- [ ] New file
- [ ] Deleted
- [ ] Project folder

### `lib/ui/badge.dart` (82 lines)

Who a model comes from: the provider's own logo, or its initial.

**Pieces**
- [ ] `Logo`: A model family's logo first ("openrouter" showing Claude's for Claude), else the provider's.
- [ ] `LogoBox`: The logo in a soft square, for lists.

### `lib/ui/keys.dart` (77 lines)

Putting the keyboard away. Return writes a new line in the message box and an iPhone has no back key, so a tap anywhere outside a text box closes the keyboard, and so does swiping down.

**Pieces**
- [ ] `KeyboardAway`: Wraps the whole app. What sits in a [TextFieldTapRegion] (a text box, its menu, the composer's buttons) keeps the keyboard up.

### `lib/ui/mark.dart` (122 lines)

The AFH mark, drawn from the same three strands as the app icon. It can draw itself in, and while `working` light runs along the strands.

**Pieces**
- [ ] `AfhLogo`
- [ ] `_MarkPainter`

### `lib/ui/rafiq_face.dart` (1044 lines)

Rafiq's body: a soft, glossy little character drawn by hand, alive. It breathes, blinks, follows a finger, hops when it has something to say, looks around while it works and sleeps when its computer is off. It can be one of eight bodies with things to wear; it feels with its whole body (a laugh jumps, love pulses, sad shrinks), moves the way its personality does when idle, and leans in to read along while you type.

**Pieces**
- [ ] `RafiqFace`
- [ ] `_Badge`
- [ ] `_Zzz`
- [ ] `_BodyPainter`: The character, on a 120 × 120 sheet (the same sheet the desktop draws its flat face on).
- [ ] `OutlineName`: Its name, drawn as an outline behind it on the stage.

### `lib/ui/rafiq_cast.dart` (149 lines)

Rafiq's cast: the characters it can be picked as, the personality each one has (how it moves when idle, the reactions it likes), and what an emoji makes its whole body do. The same lists as the desktop's (web/js/agent.js, web/js/rafiq3d.js).

## States every screen has (checked per screen in phase 10)

- [ ] Empty (nothing yet)
- [ ] Loading
- [ ] Error with a way out
- [ ] Offline / the computer is asleep
- [ ] First time
- [ ] Arabic (right to left) and English
- [ ] Dark and light, every accent
- [ ] Small phone, large text
- [ ] Reduced motion
