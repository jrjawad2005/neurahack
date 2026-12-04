/* Whole-interface Bangla. Every text node and the placeholder / title / aria-label / data-tip / label attributes are
   translated in place when বাংলা is chosen, and new text is translated the moment it appears (MutationObserver), so
   live updates, charts, tooltips, toasts, drawers and dialogs all stay in Bangla. Numbers become Bangla digits.
   Matching: the text is reduced to a template (numbers -> {0}, {1}...), looked up, and if there is no whole match it is
   split at " · ", ". ", "; ", ", ", ": ", " → ", " (" and the parts are translated. IDs, people's names and raw data
   values stay as they are. Switching back to English restores every original string. */
"use strict";
const I18N = (() => {
  const D = {
    // navigation & frame
    "Leak Priority Desk": "লিক অগ্রাধিকার ডেস্ক", "NRW command": "এনআরডব্লিউ কমান্ড", "Dhaka": "ঢাকা", "UTC": "ইউটিসি",
    "Monitor": "পর্যবেক্ষণ", "Operate": "পরিচালনা", "Audit": "নিরীক্ষা", "Navigation": "নেভিগেশন", "Main sections": "প্রধান অংশ",
    "Overview": "সারসংক্ষেপ", "Priority desk": "অগ্রাধিকার ডেস্ক", "Data history": "ডেটার ইতিহাস", "Cases": "কেস",
    "Crews & staff": "দল ও কর্মী", "Crews and staff": "দল ও কর্মী", "Activity log": "কার্যকলাপের লগ", "Network overview": "নেটওয়ার্কের সারসংক্ষেপ",
    "People decide": "সিদ্ধান্ত নেয় মানুষ", "Nothing is dispatched automatically. Every step is recorded": "কিছুই নিজে থেকে পাঠানো হয় না। প্রতিটি ধাপ লিখে রাখা হয়",
    "Open the log": "লগ খুলুন", "Dark mode": "ডার্ক মোড", "Dark mode on": "ডার্ক মোড চালু", "Switch between light and dark mode": "লাইট ও ডার্ক মোড বদলান",
    "Skip to the content": "মূল অংশে যান",
    "The whole network at a glance: what is happening, what it means, what comes next": "এক নজরে পুরো নেটওয়ার্ক: কী ঘটছে, এর অর্থ কী, এরপর কী",
    "Pick an area, read the summary, decide. People decide; nothing is dispatched automatically": "একটি এলাকা বাছুন, সারাংশ পড়ুন, সিদ্ধান্ত নিন। সিদ্ধান্ত মানুষের; কিছুই নিজে থেকে পাঠানো হয় না",
    "Every stored reading, complaint and pressure event, real and generated, with its label": "সংরক্ষিত প্রতিটি রিডিং, অভিযোগ ও চাপের ঘটনা, আসল ও তৈরি করা, লেবেলসহ",
    "Every follow-up case, who does it and how close it is to its deadline": "প্রতিটি কেস, কে করছে এবং সময়সীমা কত কাছে",
    "Who is on shift, who is free, and which case each crew is on": "কে শিফটে, কে খালি, এবং কোন দল কোন কেসে",
    "Every click, change, save and read, stored in the database": "প্রতিটি ক্লিক, পরিবর্তন, সংরক্ষণ ও পড়া, ডেটাবেসে সংরক্ষিত",
    "Helps the control room decide where to look first. People decide; nothing is dispatched automatically": "কন্ট্রোল রুমকে আগে কোথায় দেখতে হবে তা ঠিক করতে সাহায্য করে। সিদ্ধান্ত মানুষের; কিছুই নিজে থেকে পাঠানো হয় না",
    // top bar & status
    "All systems normal": "সব ব্যবস্থা স্বাভাবিক", "Checking": "যাচাই হচ্ছে", "Live": "লাইভ", "updated just now": "এইমাত্র হালনাগাদ",
    "updated {0} s ago": "{0} সেকেন্ড আগে হালনাগাদ", "Connecting": "সংযোগ হচ্ছে", "Reconnecting": "আবার সংযোগ হচ্ছে", "Offline": "অফলাইন", "retrying": "আবার চেষ্টা চলছে",
    "Data time": "ডেটার সময়", "Demo controls": "ডেমো নিয়ন্ত্রণ", "Help": "সাহায্য", "Demo controls ({0} problem on": "ডেমো নিয়ন্ত্রণ ({0}টি সমস্যা চালু",
    "Demo controls ({0} problems on": "ডেমো নিয়ন্ত্রণ ({0}টি সমস্যা চালু", "Language of the alert text": "বার্তার ভাষা",
    "Click to see the technical details": "কারিগরি বিস্তারিত দেখতে ক্লিক করুন", "Technical details": "কারিগরি বিস্তারিত",
    "Live updates: the screen changes by itself the moment something happens": "লাইভ হালনাগাদ: কিছু ঘটলেই স্ক্রিন নিজে থেকে বদলায়",
    "The platform replays recorded data. This is the moment it is looking at": "প্ল্যাটফর্মটি রেকর্ড করা ডেটা চালায়। এটি সেই মুহূর্ত যা এখন দেখা হচ্ছে",
    "Database offline: read-only": "ডেটাবেস অফলাইন: শুধু দেখা যাবে", "Backup ranking in use": "বিকল্প র‍্যাঙ্কিং চলছে",
    "Reconnecting to intelligence": "ইন্টেলিজেন্স সার্ভিসে আবার সংযোগ হচ্ছে", "Some analysis switched off": "কিছু বিশ্লেষণ বন্ধ",
    "Some data is out of date": "কিছু ডেটা পুরনো", "Cannot reach the platform": "প্ল্যাটফর্মে পৌঁছানো যাচ্ছে না",
    "Ranking source": "র‍্যাঙ্কিংয়ের উৎস", "intelligence service": "ইন্টেলিজেন্স সার্ভিস", "backup ranker": "বিকল্প র‍্যাঙ্কার", "Circuit breaker": "সার্কিট ব্রেকার",
    "closed": "বন্ধ", "open": "খোলা", "half_open": "আধা খোলা", "Database": "ডেটাবেস", "ok": "ঠিক আছে", "offline": "অফলাইন", "on": "চালু", "off": "বন্ধ", "partly stale": "আংশিক পুরনো",
    "Stops calling a failing service for a while, then tries again": "ব্যর্থ সার্ভিসকে কিছুক্ষণ ডাকা বন্ধ রাখে, তারপর আবার চেষ্টা করে",
    "Policy": "নীতি", "model": "মডেল", "Run": "রান", "Run {0}": "রান {0}",
    // banners
    "Database offline": "ডেটাবেস অফলাইন", "Intelligence service offline": "ইন্টেলিজেন্স সার্ভিস অফলাইন",
    "Showing the last good ranking (from {0}-{1}-{2} {3} Dhaka). Nothing can be saved until it is back": "সর্বশেষ ঠিক র‍্যাঙ্কিং দেখানো হচ্ছে ({0}-{1}-{2} {3} ঢাকা)। ফিরে না আসা পর্যন্ত কিছু সংরক্ষণ করা যাবে না",
    "A simple backup ranking is shown, so every area needs a human check. This is a simulated failure": "একটি সাধারণ বিকল্প র‍্যাঙ্কিং দেখানো হচ্ছে, তাই প্রতিটি এলাকা মানুষকে যাচাই করতে হবে। এটি একটি সিমুলেটেড ত্রুটি",
    "A simple backup ranking is shown, so every area needs a human check. The screen will switch back by itself as soon as the service answers": "একটি সাধারণ বিকল্প র‍্যাঙ্কিং দেখানো হচ্ছে, তাই প্রতিটি এলাকা মানুষকে যাচাই করতে হবে। সার্ভিস সাড়া দিলেই স্ক্রিন নিজে থেকে ফিরে যাবে",
    "next try in": "পরবর্তী চেষ্টা", "Some analysis is switched off": "কিছু বিশ্লেষণ বন্ধ আছে",
    "Rankings use the remaining sources and every area needs a check": "বাকি উৎস দিয়ে র‍্যাঙ্কিং হচ্ছে এবং প্রতিটি এলাকা যাচাই করতে হবে",
    "Some sensor data is out of date": "কিছু সেন্সরের ডেটা পুরনো", "in {0} areas. Those areas are marked and their evidence is capped": "{0}টি এলাকায়। ওই এলাকাগুলো চিহ্নিত এবং তাদের প্রমাণের ওজন সীমিত",
    "in {0} area. Those areas are marked and their evidence is capped": "{0}টি এলাকায়। ওই এলাকা চিহ্নিত এবং তার প্রমাণের ওজন সীমিত",
    "in some areas. Those areas are marked and their evidence is capped": "কিছু এলাকায়। ওই এলাকাগুলো চিহ্নিত এবং তাদের প্রমাণের ওজন সীমিত",
    "Stop the simulation": "সিমুলেশন বন্ধ করুন", "Turn it back on": "আবার চালু করুন",
    "The screen cannot reach the platform": "স্ক্রিন প্ল্যাটফর্মে পৌঁছাতে পারছে না", "It will reconnect and refresh by itself": "এটি নিজে থেকে আবার সংযোগ করে হালনাগাদ হবে",
    // help
    "Quick guide": "দ্রুত নির্দেশিকা", "Pick an area": "একটি এলাকা বাছুন", "Read the summary": "সারাংশ পড়ুন", "Follow it up": "পরবর্তী কাজ করুন",
    "Areas by risk” lists each water-supply area, most urgent first": "ঝুঁকি অনুযায়ী এলাকা” তালিকায় প্রতিটি পানি সরবরাহ এলাকা আছে, সবচেয়ে জরুরিটি প্রথমে",
    "It says what is going on, in plain words, and what you need to decide": "সহজ ভাষায় বলে কী ঘটছে এবং আপনাকে কী সিদ্ধান্ত নিতে হবে",
    "Open the case, choose a crew or team, write a note and move it step by step": "কেসটি খুলুন, একটি দল বা টিম বাছুন, নোট লিখুন এবং ধাপে ধাপে এগিয়ে নিন",
    "lists every case": "সব কেসের তালিকা দেখায়", "shows who is free": "কে খালি আছে দেখায়", "Want to try it": "চেষ্টা করে দেখতে চান", "Open": "খুলুন",
    "and load scenario": "এবং দৃশ্যকল্প লোড করুন", "or": "অথবা", "Everything updates live": "সবকিছু সরাসরি হালনাগাদ হয়", "Got it": "বুঝেছি",
    // overview
    "Level {0}: the whole network at a glance. Every number and chart is read from the database and redraws the moment something changes": "স্তর {0}: এক নজরে পুরো নেটওয়ার্ক। প্রতিটি সংখ্যা ও চার্ট ডেটাবেস থেকে পড়া হয় এবং কিছু বদলালেই সঙ্গে সঙ্গে নতুন করে আঁকা হয়",
    "{0} days": "{0} দিন", "Trend period": "প্রবণতার সময়কাল", "Open the priority desk": "অগ্রাধিকার ডেস্ক খুলুন",
    "areas need attention (of {0}": "মনোযোগ দরকার এমন এলাকা ({0}টির মধ্যে", "likely leaks": "সম্ভাব্য লিক", "unbilled today (normal {0}%": "আজ বিল হয়নি (স্বাভাবিক {0}%",
    "open cases": "খোলা কেস", "{0} without owner": "{0}টির দায়িত্বে কেউ নেই", "overdue cases": "সময় পেরোনো কেস", "crews free (of {0}": "খালি দল ({0}টির মধ্যে",
    "complaints, last {0} h": "অভিযোগ, গত {0} ঘণ্টা", "Most urgent area": "সবচেয়ে জরুরি এলাকা", "rank {0} of {1}": "{1}টির মধ্যে {0} নম্বর",
    "Open the most urgent area": "সবচেয়ে জরুরি এলাকা খুলুন", "Extra water lost": "অতিরিক্ত পানি নষ্ট", "estimate": "আনুমানিক", "kL / day": "কিলোলিটার / দিন",
    "From {0} areas with a likely leak": "সম্ভাব্য লিকসহ {0}টি এলাকা থেকে", "From {0} area with a likely leak": "সম্ভাব্য লিকসহ {0}টি এলাকা থেকে",
    "about {0}–{1} kL a month if nothing is done": "কিছু না করলে মাসে প্রায় {0}–{1} কিলোলিটার", "No area shows a likely leak right now": "এই মুহূর্তে কোনো এলাকায় সম্ভাব্য লিক নেই",
    "Network gap today": "আজ নেটওয়ার্কের ঘাটতি", "{0} kL": "{0} কিলোলিটার", "kL": "কিলোলিটার",
    "Unbilled water today": "আজকের বিলবিহীন পানি", "Water into the network minus water billed, whole network": "নেটওয়ার্কে দেওয়া পানি বিয়োগ বিল করা পানি, পুরো নেটওয়ার্ক",
    "normal {0}%": "স্বাভাবিক {0}%", "More than double the normal level": "স্বাভাবিকের দ্বিগুণের বেশি", "{0} kL went in, {1} kL were billed": "{0} কিলোলিটার দেওয়া হয়েছে, {1} কিলোলিটার বিল হয়েছে",
    "Normal ({0}-day average": "স্বাভাবিক ({0} দিনের গড়", "No readings yet": "এখনও কোনো রিডিং নেই",
    "Network water balance": "নেটওয়ার্কের পানির হিসাব", "Water in vs water billed per day; the gap is water that is not billed (leaks, meter errors, theft": "প্রতিদিন দেওয়া পানি বনাম বিল করা পানি; ব্যবধান হলো বিলবিহীন পানি (লিক, মিটারের ত্রুটি, চুরি",
    "Water in vs billed": "দেওয়া বনাম বিল", "Unbilled %": "বিলবিহীন %", "Night use": "রাতের ব্যবহার", "What to show": "কী দেখাবে",
    "Water in": "দেওয়া পানি", "Water billed": "বিল করা পানি", "Not billed": "বিল হয়নি", "Water in (kL": "দেওয়া পানি (কিলোলিটার", "Water billed (kL": "বিল করা পানি (কিলোলিটার",
    "Unbilled": "বিলবিহীন", "Night use, all areas (kL/h": "রাতের ব্যবহার, সব এলাকা (কিলোলিটার/ঘণ্টা", "normal {0}": "স্বাভাবিক {0}", "From": "উৎস",
    "metric (daily readings, all {0} areas). Latest day shown last": "metric (প্রতিদিনের রিডিং, সব {0}টি এলাকা)। সর্বশেষ দিন শেষে দেখানো",
    "Water into the network and water billed per day": "প্রতিদিন নেটওয়ার্কে দেওয়া ও বিল করা পানি", "Unbilled water percent per day": "প্রতিদিন বিলবিহীন পানির শতাংশ",
    "Night-time use per day, all areas": "প্রতিদিন রাতের ব্যবহার, সব এলাকা",
    "Network risk map": "নেটওয়ার্ক ঝুঁকির মানচিত্র", "Each dot is an area; size = priority, colour = verdict. Click one to open it": "প্রতিটি বিন্দু একটি এলাকা; আকার = অগ্রাধিকার, রং = সিদ্ধান্ত। খুলতে ক্লিক করুন",
    "likely leak": "সম্ভাব্য লিক", "check first": "আগে যাচাই", "billing issue": "বিলিং সমস্যা", "normal": "স্বাভাবিক", "complaint": "অভিযোগ",
    "Click to open": "খুলতে ক্লিক করুন", "Priority {0} / {1}": "অগ্রাধিকার {0} / {1}", "Map loading": "মানচিত্র লোড হচ্ছে",
    "Map of the areas coloured by status. The list of areas has the same information": "অবস্থা অনুযায়ী রঙ করা এলাকার মানচিত্র। এলাকার তালিকাতেও একই তথ্য আছে",
    "Priority by area": "এলাকাভিত্তিক অগ্রাধিকার", "{0}–{1}: how soon to look. Click a bar to open the area": "{0}–{1}: কত দ্রুত দেখতে হবে। এলাকা খুলতে বারে ক্লিক করুন",
    "backup ranking": "বিকল্প র‍্যাঙ্কিং", "Cases by step": "ধাপ অনুযায়ী কেস", "Every case in the database. Click a slice to filter": "ডেটাবেসের প্রতিটি কেস। ফিল্টার করতে একটি অংশে ক্লিক করুন",
    "cases": "কেস", "{0} open": "{0}টি খোলা", "case_projection (rebuilt from the case event log": "case_projection (কেস ইভেন্ট লগ থেকে পুনর্গঠিত",
    "What the data says": "ডেটা কী বলছে", "Written from the data by fixed rules (no AI, no guessing": "নির্দিষ্ট নিয়মে ডেটা থেকে লেখা (কোনো এআই নয়, কোনো অনুমান নয়",
    "What is happening": "কী ঘটছে", "What it means": "এর অর্থ কী", "Whole network": "পুরো নেটওয়ার্ক", "What comes next": "এরপর কী", "Data health": "ডেটার অবস্থা",
    "{0} of {1} areas need attention. Most urgent": "{1}টির মধ্যে {0}টি এলাকায় মনোযোগ দরকার। সবচেয়ে জরুরি", "priority {0}": "অগ্রাধিকার {0}",
    "Nothing unusual in any area right now": "এই মুহূর্তে কোনো এলাকায় অস্বাভাবিক কিছু নেই", "Night-time use in": "রাতের ব্যবহার —",
    "is {0}% above its usual level. Use at night should be low, so a rise like this is the classic sign of a hidden leak": "এর স্বাভাবিক মাত্রার চেয়ে {0}% বেশি। রাতে ব্যবহার কম থাকার কথা, তাই এমন বৃদ্ধি লুকানো লিকের সাধারণ লক্ষণ",
    "{0}% of the water put in on {1} Dec was not billed, against a normal {2}%": "{1} ডিসেম্বর দেওয়া পানির {0}% বিল হয়নি, যেখানে স্বাভাবিক {2}%",
    "{0}% of the water put in on {1} Nov was not billed, against a normal {2}%": "{1} নভেম্বর দেওয়া পানির {0}% বিল হয়নি, যেখানে স্বাভাবিক {2}%",
    "{0} of {1} crews are free": "{1}টি দলের মধ্যে {0}টি খালি", "{0} areas are waiting for a suitable crew": "{0}টি এলাকা উপযুক্ত দলের অপেক্ষায়",
    "{0} area is waiting for a suitable crew": "{0}টি এলাকা উপযুক্ত দলের অপেক্ষায়", "{0} open cases have no owner yet": "{0}টি খোলা কেসের এখনও দায়িত্বপ্রাপ্ত নেই",
    "{0} open case has no owner yet": "{0}টি খোলা কেসের এখনও দায়িত্বপ্রাপ্ত নেই", "see them": "দেখুন", "{0} overdue": "{0}টি সময় পেরিয়েছে",
    "The database is offline. Everything shown is the last good snapshot and nothing can be saved": "ডেটাবেস অফলাইন। যা দেখানো হচ্ছে তা সর্বশেষ ঠিক অবস্থা, কিছু সংরক্ষণ করা যাবে না",
    "The intelligence service is offline, so a simple backup ranking is shown. Check every area by hand": "ইন্টেলিজেন্স সার্ভিস অফলাইন, তাই একটি সাধারণ বিকল্প র‍্যাঙ্কিং দেখানো হচ্ছে। প্রতিটি এলাকা হাতে যাচাই করুন",
    "What makes up each priority": "প্রতিটি অগ্রাধিকার কী দিয়ে তৈরি", "The four factors added together for every area that needs attention": "মনোযোগ দরকার এমন প্রতিটি এলাকার জন্য চারটি বিষয় যোগ করা হয়েছে",
    "Priority factors": "অগ্রাধিকারের বিষয়", "Chance of a leak": "লিকের সম্ভাবনা", "Water that may be lost": "যে পানি নষ্ট হতে পারে", "Who is affected": "কারা প্রভাবিত", "How urgent": "কতটা জরুরি",
    "How strongly the evidence points to a leak": "প্রমাণ কতটা জোরালোভাবে লিক নির্দেশ করে", "Estimated extra loss, from the meter data": "মিটারের ডেটা থেকে আনুমানিক অতিরিক্ত ক্ষতি",
    "Hospitals, clinics, schools and population in the area": "এলাকার হাসপাতাল, ক্লিনিক, স্কুল ও জনসংখ্যা", "Work-order deadlines and how long the problem has been open": "কাজের আদেশের সময়সীমা এবং সমস্যাটি কতদিন ধরে খোলা",
    "Priority over recent ranking runs": "সাম্প্রতিক র‍্যাঙ্কিং রানে অগ্রাধিকার", "How the top areas moved across the last ranking runs": "শেষ র‍্যাঙ্কিং রানগুলোতে শীর্ষ এলাকাগুলো কীভাবে বদলেছে",
    "{0} runs in total": "মোট {0}টি রান", "last {0} shown": "শেষ {0}টি দেখানো", "{0}% by the intelligence service": "{0}% ইন্টেলিজেন্স সার্ভিস দিয়ে", "avg {0} ms": "গড় {0} মি.সে.",
    "No runs yet": "এখনও কোনো রান নেই", "startup": "চালু", "faults changed": "ত্রুটি বদলেছে", "manual re-rank": "হাতে র‍্যাঙ্কিং", "crew change": "দলে পরিবর্তন", "reset": "রিসেট",
    "auto-recovery": "স্বয়ংক্রিয় পুনরুদ্ধার", "intelligence service is back": "ইন্টেলিজেন্স সার্ভিস ফিরেছে",
    "replay A": "রিপ্লে A", "replay B": "রিপ্লে B", "replay C": "রিপ্লে C", "replay D": "রিপ্লে D", "replay E": "রিপ্লে E", "replay H": "রিপ্লে H", "replay INVALID": "রিপ্লে INVALID",
    "Citizen complaints per day": "প্রতিদিনের নাগরিক অভিযোগ", "By channel, last {0} days (before duplicates are merged": "চ্যানেল অনুযায়ী, গত {0} দিন (ডুপ্লিকেট একত্র করার আগে",
    "app": "অ্যাপ", "call center": "কল সেন্টার", "social": "সামাজিক মাধ্যম", "ward booth": "ওয়ার্ড বুথ", "Complaints per day": "প্রতিদিনের অভিযোগ",
    "{0} complaints": "{0}টি অভিযোগ", "{0} complaint": "{0}টি অভিযোগ", "Crews right now": "এই মুহূর্তে দলগুলো",
    "Live crew state from the roster. Click to manage crews": "তালিকা থেকে দলগুলোর সরাসরি অবস্থা। দল পরিচালনা করতে ক্লিক করুন",
    "Free": "খালি", "On a job": "কাজে আছে", "At job limit": "কাজের সীমায়", "Busy elsewhere": "অন্য কাজে ব্যস্ত", "Busy with other work": "অন্য কাজে ব্যস্ত",
    "Off shift": "শিফটের বাইরে", "Nobody on duty": "কেউ দায়িত্বে নেই", "crews free": "খালি দল",
    "{0} of {1} staff on duty": "{1} জনের মধ্যে {0} জন দায়িত্বে", "{0} active jobs": "{0}টি চলমান কাজ", "{0} active job": "{0}টি চলমান কাজ",
    "Operator activity, last {0} minutes": "অপারেটরের কার্যকলাপ, গত {0} মিনিট", "Clicks, changes and saves recorded per minute": "প্রতি মিনিটে ক্লিক, পরিবর্তন ও সংরক্ষণ",
    "Clicks": "ক্লিক", "Changes": "পরিবর্তন", "Saves": "সংরক্ষণ", "Reads": "পড়া", "All time": "সব সময়", "Activity per minute": "প্রতি মিনিটের কার্যকলাপ",
    "{0} click": "{0} ক্লিক", "{0} change": "{0} পরিবর্তন", "{0} read": "{0} পড়া", "{0} saved": "{0} সংরক্ষণ",
    "Complaints": "অভিযোগ", "separate incidents": "আলাদা ঘটনা", "{0}% merged": "{0}% একত্রিত", "Rows received": "গৃহীত সারি", "rejected": "বাতিল",
    "{0} rejected in {1} files": "{1}টি ফাইলে {0}টি বাতিল", "Ranking runs": "র‍্যাঙ্কিং রান", "Staff on duty": "দায়িত্বে কর্মী", "of {0}": "মোট {0}",
    // desk
    "Need attention": "মনোযোগ দরকার", "Most urgent": "সবচেয়ে জরুরি", "Open cases": "খোলা কেস", "Crews free": "খালি দল", "What to do now": "এখন কী করবেন",
    "Show only the areas that need attention": "শুধু মনোযোগ দরকার এমন এলাকা দেখান", "Show all open cases": "সব খোলা কেস দেখান", "Show the crews and who is free": "দলগুলো এবং কে খালি দেখান",
    "of {0} areas": "{0}টি এলাকার মধ্যে", "areas": "এলাকা", "{0} without an owner": "{0}টির দায়িত্বে কেউ নেই", "all have an owner": "সবগুলোর দায়িত্বপ্রাপ্ত আছে",
    "{0} with a crew": "{0}টিতে দল আছে", "of {0} crews": "{0}টি দলের মধ্যে", "{0} on a job": "{0}টি কাজে", "{0} off shift": "{0}টি শিফটের বাইরে",
    "Start with": "শুরু করুন", "{0} areas need a human check": "{0}টি এলাকা মানুষকে যাচাই করতে হবে", "Nothing unusual right now. Keep monitoring": "এখন অস্বাভাবিক কিছু নেই। নজর রাখুন",
    "The database is offline. Use the list as it was; changes cannot be saved yet": "ডেটাবেস অফলাইন। তালিকা আগের মতো ব্যবহার করুন; এখন পরিবর্তন সংরক্ষণ করা যাবে না",
    "The intelligence service is offline. Prioritise by hand from work orders and deadlines; every area needs a check": "ইন্টেলিজেন্স সার্ভিস অফলাইন। কাজের আদেশ ও সময়সীমা দেখে হাতে অগ্রাধিকার দিন; প্রতিটি এলাকা যাচাই করতে হবে",
    "Areas by risk": "ঝুঁকি অনুযায়ী এলাকা", "Areas ranked by risk": "ঝুঁকি অনুযায়ী সাজানো এলাকা", "All": "সব", "Which areas to show": "কোন এলাকা দেখাবে",
    "Search area name or code": "এলাকার নাম বা কোড খুঁজুন", "Search areas": "এলাকা খুঁজুন", "Loading": "লোড হচ্ছে",
    "High priority": "উচ্চ অগ্রাধিকার", "Medium priority": "মাঝারি অগ্রাধিকার", "Low priority": "নিম্ন অগ্রাধিকার", "Next": "পরবর্তী", "night use, {0} days": "রাতের ব্যবহার, {0} দিন",
    "Needs a human check": "মানুষের যাচাই দরকার", "needs a human check": "মানুষের যাচাই দরকার", "Strong evidence": "জোরালো প্রমাণ", "Moderate evidence": "মাঝারি প্রমাণ", "Weak evidence": "দুর্বল প্রমাণ",
    "Not assessed evidence": "প্রমাণ যাচাই হয়নি", "Crew suggested": "প্রস্তাবিত দল", "Crew": "দল", "waiting": "অপেক্ষায়", "Crew on site": "ঘটনাস্থলে দল", "Case": "কেস",
    "Pressure sensor offline": "চাপ সেন্সর অফলাইন", "Pressure sensor stale": "চাপ সেন্সরের ডেটা পুরনো", "{0} incident": "{0}টি ঘটনা", "{0} incidents": "{0}টি ঘটনা",
    "Priority from {0} to {1}. Higher means look sooner": "অগ্রাধিকার {0} থেকে {1}। বেশি মানে আগে দেখতে হবে", "What the priority score is made of": "অগ্রাধিকার স্কোর কী দিয়ে তৈরি",
    "How strong the evidence is (separate from how urgent": "প্রমাণ কতটা জোরালো (জরুরি হওয়া থেকে আলাদা", "A person still has to assign it": "একজন মানুষকে এখনও দায়িত্ব দিতে হবে",
    "updated {0}": "হালনাগাদ {0}", "{0} areas": "{0}টি এলাকা", "Rank {0}": "র‍্যাঙ্ক {0}", "Rank {0} of {1}": "{1}টির মধ্যে র‍্যাঙ্ক {0}",
    "Select an area": "একটি এলাকা বাছুন", "Pick an area on the left": "বাঁ দিক থেকে একটি এলাকা বাছুন", "Area details": "এলাকার বিস্তারিত",
    "Summary": "সারাংশ", "Why this rank": "কেন এই র‍্যাঙ্ক", "Readings": "রিডিং", "Map": "মানচিত্র",
    "Priority": "অগ্রাধিকার", "Evidence": "প্রমাণ", "High": "উচ্চ", "Medium": "মাঝারি", "Low": "নিম্ন", "Strong": "জোরালো", "Moderate": "মাঝারি", "Weak": "দুর্বল", "Not assessed": "যাচাই হয়নি",
    "based on all sources together": "সব উৎস মিলিয়ে", "suggested; a person must assign it": "প্রস্তাবিত; একজন মানুষকে দায়িত্ব দিতে হবে", "Waiting": "অপেক্ষায়", "Not needed": "দরকার নেই",
    "no crew job proposed": "কোনো দলের কাজ প্রস্তাবিত নয়", "no eligible crew in shift": "শিফটে উপযুক্ত দল নেই", "eligible crew at capacity": "উপযুক্ত দল পূর্ণ",
    "0 to 100: how soon to look at it": "০ থেকে ১০০: কত দ্রুত দেখতে হবে", "{0} to {1}: how soon to look at it": "{0} থেকে {1}: কত দ্রুত দেখতে হবে",
    "How strong the evidence is. Separate from priority": "প্রমাণ কতটা জোরালো। অগ্রাধিকার থেকে আলাদা", "Crew availability is shown separately from risk": "দলের প্রাপ্যতা ঝুঁকি থেকে আলাদা দেখানো হয়",
    "What you need to decide": "আপনাকে যা সিদ্ধান্ত নিতে হবে", "Suggested next step": "প্রস্তাবিত পরবর্তী ধাপ", "Go to the case": "কেসে যান", "Open a case": "কেস খুলুন",
    "Message for the control room": "কন্ট্রোল রুমের জন্য বার্তা", "Copy": "কপি", "Technical version (for audit and engineers": "কারিগরি সংস্করণ (নিরীক্ষা ও প্রকৌশলীদের জন্য",
    "Message copied": "বার্তা কপি হয়েছে", "Copy is not allowed here; select the text instead": "এখানে কপি করা যাচ্ছে না; লেখাটি সিলেক্ট করুন",
    // verdicts, actions, decisions
    "Likely leak: several sources agree": "সম্ভাব্য লিক: একাধিক উৎস একমত", "Possible leak": "সম্ভাব্য লিক", "Possible leak, but some sensor data is out of date": "সম্ভাব্য লিক, তবে কিছু সেন্সরের ডেটা পুরনো",
    "Likely leak, plus unusually high demand": "সম্ভাব্য লিক, সঙ্গে অস্বাভাবিক বেশি চাহিদা", "Many complaints, but meters look normal: check on site first": "অনেক অভিযোগ, কিন্তু মিটার স্বাভাবিক: আগে ঘটনাস্থলে যাচাই করুন",
    "Probably a billing or meter error, not a leak": "সম্ভবত বিলিং বা মিটারের ত্রুটি, লিক নয়", "Something unusual, but only one sign so far": "কিছু অস্বাভাবিক, তবে এখন পর্যন্ত একটিই লক্ষণ",
    "Not enough data to tell: needs a look": "বলার মতো যথেষ্ট ডেটা নেই: দেখা দরকার", "Normal: nothing unusual right now": "স্বাভাবিক: এখন অস্বাভাবিক কিছু নেই",
    "Not assessed: backup ranking in use": "যাচাই হয়নি: বিকল্প র‍্যাঙ্কিং চলছে",
    "Send a crew with listening equipment to find the leak": "লিক খুঁজতে শ্রবণ যন্ত্রসহ একটি দল পাঠান",
    "Send a crew with listening equipment to find the leak, but first rule out higher water use": "লিক খুঁজতে শ্রবণ যন্ত্রসহ একটি দল পাঠান, তবে আগে নিশ্চিত হন এটা শুধু বেশি পানি ব্যবহার নয়",
    "Fix or hand-read the pressure sensor, then send a crew with listening equipment": "চাপ সেন্সর ঠিক করুন বা হাতে পড়ুন, তারপর শ্রবণ যন্ত্রসহ দল পাঠান",
    "Check the meter data and keep watching night-time use before sending a crew": "দল পাঠানোর আগে মিটারের ডেটা যাচাই করুন এবং রাতের ব্যবহারে নজর রাখুন",
    "Check on site first: test the pressure and call back the people who complained": "আগে ঘটনাস্থলে যাচাই করুন: চাপ পরীক্ষা করুন এবং অভিযোগকারীদের ফোন করুন",
    "Ask the billing team to check the meters (no leak crew needed": "বিলিং টিমকে মিটার যাচাই করতে বলুন (লিক দলের দরকার নেই",
    "Nothing to do now; keep watching": "এখন কিছু করার নেই; নজর রাখুন", "A person needs to look at this area": "একজন মানুষকে এই এলাকাটি দেখতে হবে",
    "Approve an acoustic check by the proposed crew. Dig only after the leak is pinpointed": "প্রস্তাবিত দলকে দিয়ে শব্দ-পরীক্ষা অনুমোদন করুন। লিকের সঠিক জায়গা পাওয়ার পরেই খনন করুন",
    "Send an acoustic check now, or wait for pressure or complaint data to back it up": "এখনই শব্দ-পরীক্ষা পাঠাবেন, নাকি চাপ বা অভিযোগের ডেটার সমর্থনের অপেক্ষা করবেন",
    "Pressure data is out of date. Act on the last known readings, or get the sensor working first": "চাপের ডেটা পুরনো। শেষ জানা রিডিং দেখে কাজ করবেন, নাকি আগে সেন্সর চালু করবেন",
    "Demand is also high. Make sure the leak signal is not just demand before any digging": "চাহিদাও বেশি। খননের আগে নিশ্চিত হন লিকের সংকেতটি শুধু চাহিদা নয়",
    "Meters and pressure do not back up the complaints. Is a field check worth it, and do the complaints describe one place": "মিটার ও চাপ অভিযোগগুলোকে সমর্থন করে না। মাঠে যাচাই কি দরকার, আর অভিযোগগুলো কি একই জায়গার কথা বলছে",
    "Confirm the billing batch with the billing team. No field crew is needed": "বিলিং টিমের সঙ্গে বিলিং ব্যাচটি নিশ্চিত করুন। মাঠের দলের দরকার নেই",
    "Only one measure looks odd. Check the meter data before sending anyone": "শুধু একটি পরিমাপ অস্বাভাবিক। কাউকে পাঠানোর আগে মিটারের ডেটা যাচাই করুন",
    "Data is missing or contradictory. Review it by hand; do not assume it is fine": "ডেটা নেই বা পরস্পরবিরোধী। হাতে যাচাই করুন; ঠিক আছে ধরে নেবেন না",
    "Nothing to decide. Keep monitoring": "সিদ্ধান্তের কিছু নেই। নজর রাখুন",
    "The intelligence service is offline. Prioritise by hand using work orders, deadlines and critical sites": "ইন্টেলিজেন্স সার্ভিস অফলাইন। কাজের আদেশ, সময়সীমা ও গুরুত্বপূর্ণ স্থাপনা দেখে হাতে অগ্রাধিকার দিন",
    "Review this area": "এই এলাকাটি পর্যালোচনা করুন",
    // evidence tab
    "What points which way": "কোন প্রমাণ কোন দিকে", "Supports": "সমর্থন করে", "Goes against": "বিপক্ষে", "Unknown": "অজানা", "nothing": "কিছু নেই",
    "How sure are we that it is a leak": "এটি লিক বলে আমরা কতটা নিশ্চিত", "Solid: firm evidence. Striped: not ruled out yet": "গাঢ়: নিশ্চিত প্রমাণ। ডোরাকাটা: এখনও বাদ দেওয়া যায়নি",
    "Solid part: firm evidence ({0}). Striped part: not ruled out yet (up to {1}). The sources agree": "গাঢ় অংশ: নিশ্চিত প্রমাণ ({0})। ডোরাকাটা অংশ: এখনও বাদ দেওয়া যায়নি ({1} পর্যন্ত)। উৎসগুলো একমত",
    "Solid part: firm evidence ({0}). Striped part: not ruled out yet (up to {1}). The sources partly disagree": "গাঢ় অংশ: নিশ্চিত প্রমাণ ({0})। ডোরাকাটা অংশ: এখনও বাদ দেওয়া যায়নি ({1} পর্যন্ত)। উৎসগুলো আংশিক দ্বিমত",
    "Solid part: firm evidence ({0}). Striped part: not ruled out yet (up to {1}). The sources disagree strongly": "গাঢ় অংশ: নিশ্চিত প্রমাণ ({0})। ডোরাকাটা অংশ: এখনও বাদ দেওয়া যায়নি ({1} পর্যন্ত)। উৎসগুলো জোরালোভাবে দ্বিমত",
    "Missing sources": "অনুপস্থিত উৎস", "What makes up the priority score ({0}": "অগ্রাধিকার স্কোর কী দিয়ে তৈরি ({0}", "Details from each source": "প্রতিটি উৎসের বিস্তারিত",
    "Meter data (flow and billing": "মিটার ডেটা (প্রবাহ ও বিলিং", "Pressure and work orders": "চাপ ও কাজের আদেশ", "Citizen complaints": "নাগরিক অভিযোগ",
    "working": "চালু", "partly out of date": "আংশিক পুরনো", "not enough data": "যথেষ্ট ডেটা নেই", "No information from this source": "এই উৎস থেকে কোনো তথ্য নেই",
    "Technical terms": "কারিগরি শব্দ", "Belief (Bel": "বিশ্বাস (Bel", "Plausibility (Pl": "সম্ভাব্যতা (Pl", "Conflict K": "দ্বন্দ্ব K", "Trust α": "আস্থা α",
    "Evidence that directly supports a leak: the solid part of the bar": "যে প্রমাণ সরাসরি লিক সমর্থন করে: বারের গাঢ় অংশ",
    "What has not been ruled out. The striped part is the unknown": "যা এখনও বাদ দেওয়া যায়নি। ডোরাকাটা অংশটি অজানা",
    "A single decision value used for ranking. Not a calibrated probability": "র‍্যাঙ্কিংয়ে ব্যবহৃত একটি সিদ্ধান্ত-মান। এটি মাপা সম্ভাবনা নয়",
    "How much the three sources disagree (now {0}": "তিনটি উৎস কতটা দ্বিমত করে (এখন {0}",
    "How much each source is trusted, {0} to {1}, based on how fresh and complete its data is": "প্রতিটি উৎসকে কতটা বিশ্বাস করা হয়, {0} থেকে {1}, ডেটা কতটা নতুন ও সম্পূর্ণ তার ভিত্তিতে",
    "{0} marked duplicates": "{0}টি চিহ্নিত ডুপ্লিকেট", "{0} look-alike texts": "{0}টি একই রকম লেখা", "{0} separate incidents": "{0}টি আলাদা ঘটনা", "{0} separate incident": "{0}টি আলাদা ঘটনা",
    "Limitation": "সীমাবদ্ধতা", "Estimated extra loss: {0}–{1} kL/day. An estimate, not a measured leak volume": "আনুমানিক অতিরিক্ত ক্ষতি: {0}–{1} কিলোলিটার/দিন। এটি অনুমান, মাপা লিকের পরিমাণ নয়",
    // readings & map
    "Readings compared with normal": "স্বাভাবিকের সঙ্গে রিডিংয়ের তুলনা", "Night-time use": "রাতের ব্যবহার", "kL an hour; leaks show up most at night": "কিলোলিটার প্রতি ঘণ্টা; লিক রাতে সবচেয়ে বেশি ধরা পড়ে",
    "Water in minus water billed": "দেওয়া পানি বিয়োগ বিল করা পানি", "kL a day": "কিলোলিটার প্রতিদিন",
    "Last {0} days, hover for each day. Dashed line: this area's normal level. {1} of the days are real readings; the rest is generated history": "গত {0} দিন, প্রতিটি দিনের জন্য মাউস রাখুন। ড্যাশ লাইন: এই এলাকার স্বাভাবিক মাত্রা। {1} দিন আসল রিডিং; বাকিটা তৈরি করা ইতিহাস",
    "Night use (kL/h": "রাতের ব্যবহার (কিলোলিটার/ঘণ্টা", "Not billed (kL/day": "বিল হয়নি (কিলোলিটার/দিন", "real reading": "আসল রিডিং", "generated history": "তৈরি করা ইতিহাস",
    "normal ≈ {0}": "স্বাভাবিক ≈ {0}", "Night-time water use per day": "প্রতিদিন রাতের পানি ব্যবহার", "Water into the area that was not billed, per day": "এলাকায় দেওয়া যে পানি বিল হয়নি, প্রতিদিন",
    "Data-quality warnings": "ডেটার মান সংক্রান্ত সতর্কতা", "Pressure sensor": "চাপ সেন্সর", "Sensor": "সেন্সর", "Status": "অবস্থা", "Last live": "সর্বশেষ সক্রিয়",
    "Work orders": "কাজের আদেশ", "Critical sites": "গুরুত্বপূর্ণ স্থাপনা", "No readings": "কোনো রিডিং নেই",
    "Show all areas": "সব এলাকা দেখান", "Zoom to this area": "এই এলাকায় জুম করুন", "Showing all areas": "সব এলাকা দেখানো হচ্ছে", "Zoomed to": "জুম করা হয়েছে:",
    "Likely leak": "সম্ভাব্য লিক", "Check first": "আগে যাচাই", "Meter/billing issue": "মিটার/বিলিং সমস্যা", "Normal": "স্বাভাবিক",
    "Hospital / clinic / school": "হাসপাতাল / ক্লিনিক / স্কুল", "Citizen report": "নাগরিক অভিযোগ",
    "Offline map (no map tiles). Two areas have outlines; the others are shown as a dot": "অফলাইন মানচিত্র (টাইল নেই)। দুটি এলাকার সীমানা আছে; বাকিগুলো বিন্দু হিসেবে",
    "Map tiles © OpenStreetMap (plain background if tiles cannot load": "মানচিত্র টাইল © OpenStreetMap (টাইল না এলে সাধারণ পটভূমি",
    "hospital": "হাসপাতাল", "clinic": "ক্লিনিক", "school": "স্কুল", "site type": "স্থাপনার ধরন",
    // follow-up / cases
    "Follow-up": "পরবর্তী কাজ", "Follow-up and activity": "পরবর্তী কাজ ও কার্যকলাপ", "who owns the next step": "পরের ধাপ কার দায়িত্বে", "Crews": "দল",
    "{0} free": "{0}টি খালি", "see all crews": "সব দল দেখুন", "No open case for this area": "এই এলাকার কোনো খোলা কেস নেই",
    "A case records who does the follow-up and every decision. Opening one does not send anyone": "কেসে লেখা থাকে কে পরবর্তী কাজ করবে এবং প্রতিটি সিদ্ধান্ত। কেস খুললে কাউকে পাঠানো হয় না",
    "work order": "কাজের আদেশ", "Case summary": "কেসের সারাংশ", "Who does it": "কে করবে", "Next step": "পরবর্তী ধাপ", "Deadline": "সময়সীমা", "nobody yet": "এখনও কেউ নয়",
    "none": "নেই", "{0} h left": "{0} ঘণ্টা বাকি", "{0} h overdue": "{0} ঘণ্টা পেরিয়েছে", "case closed": "কেস বন্ধ", "Who does it (crew or team": "কে করবে (দল বা টিম",
    "choose": "বাছুন", "Field crews (go to the area": "মাঠের দল (এলাকায় যায়", "Teams and people": "টিম ও ব্যক্তি",
    "Night Acoustic Crew {0}": "রাতের অ্যাকুস্টিক দল {0}", "Night Repair Crew {0}": "রাতের মেরামত দল {0}", "Day Acoustic Crew {0}": "দিনের অ্যাকুস্টিক দল {0}",
    "Mirpur Pressure Survey Team": "মিরপুর চাপ জরিপ দল", "Meter Audit Team": "মিটার নিরীক্ষা দল", "free": "খালি", "off shift": "শিফটের বাইরে",
    "busy with other work": "অন্য কাজে ব্যস্ত", "on this case": "এই কেসে", "on a job ({0} of {1}": "কাজে ({1}টির মধ্যে {0}", "at job limit": "কাজের সীমায়", "nobody on duty": "কেউ দায়িত্বে নেই",
    "Night crew lead": "রাতের দলনেতা", "Day crew lead": "দিনের দলনেতা", "Zone engineer (Mirpur": "জোন প্রকৌশলী (মিরপুর", "Meter audit team": "মিটার নিরীক্ষা টিম",
    "NRW analyst": "এনআরডব্লিউ বিশ্লেষক", "Billing team": "বিলিং টিম", "Suggested crew": "প্রস্তাবিত দল", "free and the right type": "খালি এবং সঠিক ধরনের",
    "Note": "নোট", "required": "আবশ্যক", "What happened or why? Saved in the history": "কী ঘটেছে বা কেন? ইতিহাসে সংরক্ষিত হবে",
    "Assign": "দায়িত্ব দিন", "Mark as seen": "দেখা হয়েছে চিহ্নিত করুন", "Start work": "কাজ শুরু করুন", "Mark fixed": "ঠিক হয়েছে চিহ্নিত করুন", "Close case": "কেস বন্ধ করুন",
    "Escalate": "ঊর্ধ্বতনে পাঠান", "Reopen / undo": "আবার খুলুন / ফেরত নিন",
    "Give the case to the owner chosen above": "উপরে বাছাই করা দায়িত্বপ্রাপ্তকে কেসটি দিন", "The owner confirms they have the case": "দায়িত্বপ্রাপ্ত নিশ্চিত করেন যে কেসটি তাঁর কাছে আছে",
    "Work on the ground has begun": "মাঠে কাজ শুরু হয়েছে", "The fix is done": "মেরামত শেষ", "Nothing more to do": "আর কিছু করার নেই",
    "Send it to the person chosen above for a higher-level decision": "উচ্চতর সিদ্ধান্তের জন্য উপরে বাছাই করা ব্যক্তিকে পাঠান", "Put the case back to New": "কেসটি আবার নতুনে ফেরান",
    "Write a short note first. Every step is saved in the history": "আগে একটি ছোট নোট লিখুন। প্রতিটি ধাপ ইতিহাসে সংরক্ষিত হয়",
    "Choose a crew or team to assign or escalate": "দায়িত্ব দিতে বা ঊর্ধ্বতনে পাঠাতে একটি দল বা টিম বাছুন",
    "Ready. Assigning sends this crew: it will show as busy until the case is fixed or closed": "প্রস্তুত। দায়িত্ব দিলে এই দল যাবে: কেস ঠিক বা বন্ধ না হওয়া পর্যন্ত এটি ব্যস্ত দেখাবে",
    "Ready: pick what has happened": "প্রস্তুত: কী ঘটেছে বাছুন", "History": "ইতিহাস", "Case opened": "কেস খোলা হয়েছে", "Created from a work order": "কাজের আদেশ থেকে তৈরি",
    "Corrected": "সংশোধিত", "Work order updated": "কাজের আদেশ হালনাগাদ", "Reopened": "আবার খোলা", "No history yet": "এখনও কোনো ইতিহাস নেই",
    "Closed. Use “Reopen” in the case summary if it needs more work": "বন্ধ। আরও কাজ লাগলে কেসের সারাংশে “আবার খুলুন” ব্যবহার করুন",
    "New": "নতুন", "Assigned": "দায়িত্ব দেওয়া", "Seen": "দেখা হয়েছে", "Working": "কাজ চলছে", "Fixed": "ঠিক হয়েছে", "Closed": "বন্ধ", "Escalated": "ঊর্ধ্বতনে পাঠানো",
    "Case progress": "কেসের অগ্রগতি", "Step": "ধাপ", "Area right now": "এলাকা এখন", "Work order": "কাজের আদেশ", "Changes recorded": "লিখিত পরিবর্তন", "last": "সর্বশেষ", "by": "করেছেন",
    "Show the area": "এলাকা দেখান", "Show on the map": "মানচিত্রে দেখান", "Update this case": "এই কেস হালনাগাদ করুন", "Crews on this case": "এই কেসের দল",
    "No crew has been sent yet": "এখনও কোনো দল পাঠানো হয়নি", "Sent": "পাঠানো", "Freed": "মুক্ত", "Why freed": "কেন মুক্ত", "still on it": "এখনও কাজে", "Full history": "পূর্ণ ইতিহাস",
    "No deadline": "সময়সীমা নেই", "Nobody yet": "এখনও কেউ নয়", "None": "নেই", "opened from the desk": "ডেস্ক থেকে খোলা", "from work order": "কাজের আদেশ থেকে",
    "Close the case summary": "কেসের সারাংশ বন্ধ করুন", "Loading case": "কেস লোড হচ্ছে", "Could not load the case": "কেস লোড করা যায়নি",
    "resolved": "ঠিক হয়েছে", "proposed": "নতুন", "assigned": "দায়িত্ব দেওয়া", "acknowledged": "দেখা হয়েছে", "in progress": "কাজ চলছে", "escalated": "ঊর্ধ্বতনে পাঠানো",
    "owner corrected": "দায়িত্বপ্রাপ্ত সংশোধিত", "a note is required": "একটি নোট আবশ্যক",
    "Live activity": "সরাসরি কার্যকলাপ", "Waiting for activity": "কার্যকলাপের অপেক্ষায়",
    "Nothing has happened yet. Changes appear here the moment they happen": "এখনও কিছু ঘটেনি। পরিবর্তন ঘটলেই এখানে দেখা যাবে",
    "Ranking updated": "র‍্যাঙ্কিং হালনাগাদ", "top area": "শীর্ষ এলাকা", "Intelligence service is not answering": "ইন্টেলিজেন্স সার্ভিস সাড়া দিচ্ছে না",
    "Intelligence service is answering again": "ইন্টেলিজেন্স সার্ভিস আবার সাড়া দিচ্ছে", "Intelligence service is back": "ইন্টেলিজেন্স সার্ভিস ফিরেছে", "full ranking restored": "পূর্ণ র‍্যাঙ্কিং ফিরেছে",
    "Intelligence service unavailable": "ইন্টেলিজেন্স সার্ভিস পাওয়া যাচ্ছে না", "switched to the backup ranking. Every area needs a human check": "বিকল্প র‍্যাঙ্কিংয়ে চলে গেছে। প্রতিটি এলাকা মানুষকে যাচাই করতে হবে",
    "Demo reset": "ডেমো রিসেট", "starting data reloaded, all simulated problems cleared": "শুরুর ডেটা আবার লোড হয়েছে, সব সিমুলেটেড সমস্যা মুছে ফেলা হয়েছে", "starting data reloaded": "শুরুর ডেটা আবার লোড হয়েছে",
    "All simulated problems cleared": "সব সিমুলেটেড সমস্যা মুছে ফেলা হয়েছে", "Simulated problems now active": "এখন চালু সিমুলেটেড সমস্যা",
    "intel down": "ইন্টেলিজেন্স বন্ধ", "db down": "ডেটাবেস বন্ধ", "citizen nlp off": "অভিযোগ বিশ্লেষণ বন্ধ", "temporal nrw off": "মিটার বিশ্লেষণ বন্ধ", "hydraulic ops off": "চাপ বিশ্লেষণ বন্ধ",
    "Scenario A loaded": "দৃশ্যকল্প A লোড হয়েছে", "Scenario B loaded": "দৃশ্যকল্প B লোড হয়েছে", "Scenario C loaded": "দৃশ্যকল্প C লোড হয়েছে", "Scenario D loaded": "দৃশ্যকল্প D লোড হয়েছে",
    "Scenario E loaded": "দৃশ্যকল্প E লোড হয়েছে", "Scenario H loaded": "দৃশ্যকল্প H লোড হয়েছে", "Scenario INVALID loaded": "ভুল ডেটা ফাইল লোড হয়েছে",
    "Billing-cycle consumption spike": "বিলিং চক্রে ব্যবহার বৃদ্ধি", "Report flood, stable metrics": "অভিযোগের বন্যা, মিটার স্থির", "Stale / offline pressure feed": "পুরনো / অফলাইন চাপের ফিড",
    "Heat demand + real leak": "গরমের চাহিদা + আসল লিক", "Work order closed, metrics normalise": "কাজের আদেশ বন্ধ, মিটার স্বাভাবিক",
    "is free again": "আবার খালি", "sent to": "পাঠানো হয়েছে", "for": "এর জন্য", "is now": "এখন", "opened for": "খোলা হয়েছে:", "corrected": "সংশোধিত",
    "Data log (files received, rejected rows, ranking runs": "ডেটা লগ (গৃহীত ফাইল, বাতিল সারি, র‍্যাঙ্কিং রান", "Data log view": "ডেটা লগের দৃশ্য",
    "Rejected rows": "বাতিল সারি", "Files received": "গৃহীত ফাইল", "file": "ফাইল", "row": "সারি", "why it was rejected": "কেন বাতিল", "type": "ধরন", "status": "অবস্থা",
    "time": "সময়", "why": "কারণ", "source": "উৎস", "ms": "মি.সে.", "intelligence": "ইন্টেলিজেন্স", "backup": "বিকল্প", "No rejected rows. Load": "কোনো বাতিল সারি নেই। লোড করুন",
    "Bad data file": "ভুল ডেটা ফাইল", "in Demo controls to see one": "ডেমো নিয়ন্ত্রণে, একটি দেখতে", "No files received yet": "এখনও কোনো ফাইল আসেনি", "No ranking runs yet": "এখনও কোনো র‍্যাঙ্কিং রান নেই",
    "complete": "সম্পূর্ণ", "partial": "আংশিক", "duplicate batch": "একই ফাইল আবার",
    // demo drawer & dialogs
    "Load a scenario": "একটি দৃশ্যকল্প লোড করুন", "Billing spike": "বিলিং বৃদ্ধি", "Looks like a leak, but it is a billing error": "দেখতে লিকের মতো, কিন্তু আসলে বিলিং ত্রুটি",
    "Flood of complaints": "অভিযোগের বন্যা", "Many citizen reports, but meters look normal": "অনেক নাগরিক অভিযোগ, কিন্তু মিটার স্বাভাবিক",
    "Sensor goes stale": "সেন্সরের ডেটা পুরনো হয়ে যায়", "Pressure data stops arriving in some areas": "কিছু এলাকায় চাপের ডেটা আসা বন্ধ",
    "Heat + real leak": "গরম + আসল লিক", "High demand and a leak at the same time": "একই সময়ে বেশি চাহিদা ও লিক", "Repair finished": "মেরামত শেষ",
    "The work order is closed; readings return to normal": "কাজের আদেশ বন্ধ; রিডিং স্বাভাবিকে ফিরেছে", "Holdout test": "গোপন পরীক্ষা",
    "A hidden test injection, to check detection": "শনাক্তকরণ যাচাইয়ের জন্য একটি গোপন পরীক্ষা", "Shows invalid rows being rejected with reasons": "ভুল সারিগুলো কারণসহ বাতিল হতে দেখায়",
    "Simulate a problem": "একটি সমস্যা সিমুলেট করুন", "The platform falls back to a simple backup ranking": "প্ল্যাটফর্ম একটি সাধারণ বিকল্প র‍্যাঙ্কিংয়ে চলে যায়",
    "The screen keeps the last good ranking, read-only": "স্ক্রিনে সর্বশেষ ঠিক র‍্যাঙ্কিং থাকে, শুধু দেখার জন্য", "Turn off meter analysis": "মিটার বিশ্লেষণ বন্ধ করুন",
    "Role {0}": "ভূমিকা {0}", "flow and billing statistics": "প্রবাহ ও বিলিং পরিসংখ্যান", "Turn off pressure analysis": "চাপ বিশ্লেষণ বন্ধ করুন",
    "pressure events and work orders": "চাপের ঘটনা ও কাজের আদেশ", "Turn off complaint analysis": "অভিযোগ বিশ্লেষণ বন্ধ করুন", "citizen reports": "নাগরিক অভিযোগ",
    "Clear all problems": "সব সমস্যা মুছুন", "Tools": "সরঞ্জাম", "Re-rank now": "এখনই আবার র‍্যাঙ্ক করুন", "Reset demo": "ডেমো রিসেট", "Download audit log (CSV": "নিরীক্ষা লগ ডাউনলোড (CSV",
    "Health check": "স্বাস্থ্য পরীক্ষা", "Metrics": "মেট্রিক্স", "For testing and demos. Every change shows up on the main screen straight away": "পরীক্ষা ও ডেমোর জন্য। প্রতিটি পরিবর্তন সঙ্গে সঙ্গে মূল স্ক্রিনে দেখা যায়",
    "Close demo controls": "ডেমো নিয়ন্ত্রণ বন্ধ করুন", "Reset the demo": "ডেমো রিসেট করবেন",
    "This reloads the starting data and switches off every simulated problem. Scenarios and cases you added will be cleared": "এটি শুরুর ডেটা আবার লোড করবে এবং সব সিমুলেটেড সমস্যা বন্ধ করবে। আপনার যোগ করা দৃশ্যকল্প ও কেস মুছে যাবে",
    "Reset": "রিসেট", "Cancel": "বাতিল", "OK": "ঠিক আছে", "Save": "সংরক্ষণ", "Simulation stopped": "সিমুলেশন বন্ধ", "That did not work": "কাজ হয়নি",
    "Ranking refreshed": "র‍্যাঙ্কিং হালনাগাদ হয়েছে", "Simulated problem switched on": "সিমুলেটেড সমস্যা চালু", "Simulated problem switched off": "সিমুলেটেড সমস্যা বন্ধ",
    "Analysis switched off": "বিশ্লেষণ বন্ধ", "All analysis switched on": "সব বিশ্লেষণ চালু", "already loaded: nothing new": "আগেই লোড হয়েছে: নতুন কিছু নেই",
    "This area already has an open case": "এই এলাকার আগেই একটি খোলা কেস আছে",
    // data history
    "Every stored row, real and generated, straight from the database. The organisers gave {0}–{1} days per area; we generated labelled history back to {2} Oct {3} so each area has a {4}-day normal level": "সংরক্ষিত প্রতিটি সারি, আসল ও তৈরি করা, সরাসরি ডেটাবেস থেকে। আয়োজকরা প্রতি এলাকায় {0}–{1} দিনের ডেটা দিয়েছিলেন; আমরা {3} সালের {2} অক্টোবর পর্যন্ত লেবেলসহ ইতিহাস তৈরি করেছি, যাতে প্রতিটি এলাকার {4} দিনের স্বাভাবিক মাত্রা থাকে",
    "Search date, area, text, flag": "তারিখ, এলাকা, লেখা, ফ্ল্যাগ খুঁজুন", "Search the data": "ডেটা খুঁজুন", "Download (CSV": "ডাউনলোড (CSV", "Which data": "কোন ডেটা",
    "Meter readings": "মিটার রিডিং", "Pressure events": "চাপের ঘটনা", "Area": "এলাকা", "All areas": "সব এলাকা", "Real or generated": "আসল না তৈরি করা", "All rows": "সব সারি",
    "Real (organisers": "আসল (আয়োজকদের", "Generated history": "তৈরি করা ইতিহাস", "rows stored in total": "মোট সংরক্ষিত সারি", "real rows (organisers' files": "আসল সারি (আয়োজকদের ফাইল",
    "generated rows (labelled": "তৈরি করা সারি (লেবেলসহ", "days covered": "যত দিনের ডেটা", "rows shown ({0} generated": "দেখানো সারি ({0}টি তৈরি করা",
    "Rows per day: real vs generated": "প্রতিদিনের সারি: আসল বনাম তৈরি করা", "The whole stored history for the current selection": "বর্তমান বাছাইয়ের পুরো সংরক্ষিত ইতিহাস",
    "Generated": "তৈরি করা", "Real": "আসল", "Rows per day": "প্রতিদিনের সারি", "Day": "দিন", "Billed (kL": "বিল করা (কিলোলিটার", "Not billed (kL": "বিল হয়নি (কিলোলিটার",
    "Flags": "ফ্ল্যাগ", "Test label": "পরীক্ষার লেবেল", "Source": "উৎস", "File / batch": "ফাইল / ব্যাচ", "Time": "সময়", "Report": "অভিযোগ", "Channel": "চ্যানেল", "Lang": "ভাষা",
    "Text": "লেখা", "Landmark": "চিহ্নিত স্থান", "Duplicate of": "যার ডুপ্লিকেট", "Start": "শুরু", "End": "শেষ", "Event": "ঘটনা", "Severity": "তীব্রতা", "kPa": "কিলোপাস্কাল", "Feed": "ফিড",
    "No rows match": "কোনো সারি মেলেনি", "Showing the newest {0} of {1}. Download the CSV for all of them": "{1}টির মধ্যে নতুনতম {0}টি দেখানো হচ্ছে। সবগুলোর জন্য CSV ডাউনলোড করুন",
    "Generated history {0}": "তৈরি করা ইতিহাস {0}", "billing_batch": "বিলিং ব্যাচ", "Could not load the data": "ডেটা লোড করা যায়নি",
    "low": "নিম্ন", "medium": "মাঝারি", "high": "উচ্চ", "live": "সক্রিয়", "stale": "পুরনো",
    // cases view
    "All cases": "সব কেস", "Search case, area, owner, crew, work order": "কেস, এলাকা, দায়িত্বপ্রাপ্ত, দল, কাজের আদেশ খুঁজুন", "Search cases": "কেস খুঁজুন",
    "Sort by": "সাজান", "Area priority": "এলাকার অগ্রাধিকার", "Last change": "সর্বশেষ পরিবর্তন", "Newest": "নতুনতম", "Case history (CSV": "কেসের ইতিহাস (CSV",
    "Open cases by step": "ধাপ অনুযায়ী খোলা কেস", "Click a slice to filter the table": "টেবিল ফিল্টার করতে একটি অংশে ক্লিক করুন", "Deadlines": "সময়সীমা",
    "Open cases by time left before the deadline": "সময়সীমার আগে কত সময় বাকি অনুযায়ী খোলা কেস", "Who is doing them": "কে করছে", "Field crew, team or nobody yet": "মাঠের দল, টিম, নাকি এখনও কেউ নয়",
    "Show cases": "কেস দেখান", "No owner yet": "এখনও দায়িত্বপ্রাপ্ত নেই", "Being worked on": "কাজ চলছে", "Fixed, not closed": "ঠিক হয়েছে, বন্ধ হয়নি", "Overdue": "সময় পেরিয়েছে",
    "Field crew": "মাঠের দল", "Team or person": "টিম বা ব্যক্তি", "Open cases by deadline": "সময়সীমা অনুযায়ী খোলা কেস", "Who is doing the cases": "কে কেসগুলো করছে",
    "< {0} h": "< {0} ঘণ্টা", "{0}–{1} days": "{0}–{1} দিন", "> {0} days": "> {0} দিন", "value": "মান", "{0} change": "{0} পরিবর্তন", "{0} changes": "{0}টি পরিবর্তন",
    "Every case in the database. Click a row to see its summary and update it": "ডেটাবেসের প্রতিটি কেস। সারাংশ দেখতে ও হালনাগাদ করতে একটি সারিতে ক্লিক করুন",
    "Could not load the cases": "কেস লোড করা যায়নি", "Open case": "কেস খুলুন",
    "No open cases": "কোনো খোলা কেস নেই", "No closed cases": "কোনো বন্ধ কেস নেই", "No all cases": "কোনো কেস নেই", "No overdue cases": "সময় পেরোনো কোনো কেস নেই",
    "No no owner yet cases": "দায়িত্বপ্রাপ্তহীন কোনো কেস নেই", "No crew on site cases": "দলসহ কোনো কেস নেই", "No new cases": "কোনো নতুন কেস নেই",
    // crews view
    "Who is on shift, who is free, and which case each crew is on. Assign crews from a case": "কে শিফটে, কে খালি, এবং কোন দল কোন কেসে। কেস থেকে দল নিয়োগ করুন",
    "Add staff member": "কর্মী যোগ করুন", "Free now": "এখন খালি", "crews": "দল", "crew": "দল", "of {0} people": "{0} জনের মধ্যে", "Active jobs": "চলমান কাজ", "cases with a crew": "দলসহ কেস",
    "Crew load this shift": "এই শিফটে দলের কাজের চাপ", "Jobs taken out of each crew's limit": "প্রতিটি দলের সীমার মধ্যে নেওয়া কাজ", "Staff duty status": "কর্মীদের দায়িত্বের অবস্থা",
    "Everyone on the roster": "তালিকার সবাই", "Crew load": "দলের কাজের চাপ", "Jobs": "কাজ", "Free slots": "খালি জায়গা", "on duty": "দায়িত্বে",
    "New staff member": "নতুন কর্মী", "Full name": "পুরো নাম", "Role": "পদ", "Duty status": "দায়িত্বের অবস্থা", "Phone ext. (optional": "ফোন এক্সটেনশন (ঐচ্ছিক",
    "On duty": "দায়িত্বে", "Off duty": "দায়িত্বের বাইরে", "On leave": "ছুটিতে", "Sick": "অসুস্থ",
    "Acoustic (listening) survey": "অ্যাকুস্টিক (শ্রবণ) জরিপ", "Dig and repair": "খনন ও মেরামত", "Pressure survey": "চাপ জরিপ", "Meter audit": "মিটার নিরীক্ষা",
    "night shift {0}–{1} Dhaka": "রাতের শিফট {0}–{1} ঢাকা", "day shift {0}–{1} Dhaka": "দিনের শিফট {0}–{1} ঢাকা", "extra shift {0}–{1} Dhaka": "অতিরিক্ত শিফট {0}–{1} ঢাকা",
    "base": "ঘাঁটি", "lead": "দলনেতা", "{0} of {1} jobs this shift": "এই শিফটে {1}টির মধ্যে {0}টি কাজ", "{0} of {1} job this shift": "এই শিফটে {1}টির মধ্যে {0}টি কাজ",
    "{0} of {1} jobs": "{1}টির মধ্যে {0}টি কাজ", "Outside its shift hours right now": "এখন এর শিফটের সময়ের বাইরে", "Call in for an extra shift ({0} h": "অতিরিক্ত শিফটে ডাকুন ({0} ঘণ্টা",
    "Mark available": "খালি চিহ্নিত করুন", "Mark busy elsewhere": "অন্য কাজে ব্যস্ত চিহ্নিত করুন", "Mark off shift": "শিফটের বাইরে চিহ্নিত করুন",
    "sent {0}-{1}-{2} {3} Dhaka by coordinator": "{0}-{1}-{2} {3} ঢাকা সময়ে সমন্বয়কারী পাঠিয়েছেন", "No staff recorded": "কোনো কর্মী নেই",
    "Nothing recorded yet": "এখনও কিছু লেখা হয়নি", "crew lead": "দলনেতা", "acoustic technician": "অ্যাকুস্টিক টেকনিশিয়ান", "pipe fitter": "পাইপ ফিটার",
    "excavator operator": "খননযন্ত্র চালক", "engineer": "প্রকৌশলী", "pressure technician": "চাপ টেকনিশিয়ান", "meter auditor": "মিটার নিরীক্ষক", "data clerk": "ডেটা ক্লার্ক", "driver": "চালক",
    "ext {0}": "এক্সটেনশন {0}", "assigned": "নিয়োগ", "released": "মুক্ত", "status changed": "অবস্থা বদলেছে", "called in": "ডাকা হয়েছে", "added": "যোগ করা হয়েছে", "updated": "হালনাগাদ",
    "The crew can be sent to cases again": "দলটিকে আবার কেসে পাঠানো যাবে",
    "The crew will not be offered for new cases until it is marked available": "খালি চিহ্নিত না করা পর্যন্ত দলটিকে নতুন কেসে দেওয়া হবে না",
    "The crew starts an extra 8-hour shift now (data time) and can be sent to cases. Remember to set its staff to On duty": "দলটি এখন (ডেটার সময়) ৮ ঘণ্টার অতিরিক্ত শিফট শুরু করবে এবং কেসে পাঠানো যাবে। এর কর্মীদের দায়িত্বে চিহ্নিত করতে ভুলবেন না",
    "Note (saved in the history": "নোট (ইতিহাসে সংরক্ষিত", "Call in": "ডাকুন", "called in for an extra shift": "অতিরিক্ত শিফটে ডাকা হয়েছে",
    // activity log
    "Everything recorded in the database: screen clicks, changes, data received and data read. Kept even after a demo reset": "ডেটাবেসে লেখা সবকিছু: স্ক্রিনের ক্লিক, পরিবর্তন, গৃহীত ও পড়া ডেটা। ডেমো রিসেটের পরেও থাকে",
    "Search case, area, crew, action": "কেস, এলাকা, দল, কাজ খুঁজুন", "Search the activity log": "কার্যকলাপের লগ খুঁজুন",
    "Activity per minute, last {0} minutes": "প্রতি মিনিটের কার্যকলাপ, গত {0} মিনিট", "Clicks, changes, saves and reads, as stored in the database": "ক্লিক, পরিবর্তন, সংরক্ষণ ও পড়া, ডেটাবেসে যেমন আছে",
    "Show": "দেখান", "Everything": "সবকিছু", "Screen clicks": "স্ক্রিনের ক্লিক", "Data saved": "সংরক্ষিত ডেটা", "Data read": "পড়া ডেটা",
    "Time (Dhaka": "সময় (ঢাকা", "Kind": "ধরন", "What": "কী", "Case / area / crew": "কেস / এলাকা / দল", "Who": "কে", "Result": "ফলাফল",
    "Click": "ক্লিক", "Change": "পরিবর্তন", "Saved": "সংরক্ষিত", "Read": "পড়া", "Load older": "পুরনো আরও দেখান",
    "click": "ক্লিক", "tab": "ট্যাব", "select": "বাছাই", "toggle": "খোলা/বন্ধ", "change": "পরিবর্তন", "search": "অনুসন্ধান",
    "waiting to be saved (database offline": "সংরক্ষণের অপেক্ষায় (ডেটাবেস অফলাইন", "Could not load the log": "লগ লোড করা যায়নি",
    // areas & months
    "Mirpur-{0} Block A": "মিরপুর-{0} ব্লক এ", "Mirpur-{0} Pallabi": "মিরপুর-{0} পল্লবী", "Mohammadpur Beribadh": "মোহাম্মদপুর বেড়িবাঁধ", "Jatrabari Kadamtali": "যাত্রাবাড়ী কদমতলী",
    "Dhanmondi Rd {0} West": "ধানমন্ডি রোড {0} পশ্চিম", "Johnson Road": "জনসন রোড", "Uttara Sector {0}": "উত্তরা সেক্টর {0}", "Motijheel Commercial": "মতিঝিল বাণিজ্যিক এলাকা",
    "{0} Oct": "{0} অক্টোবর", "{0} Nov": "{0} নভেম্বর", "{0} Dec": "{0} ডিসেম্বর", "{0} Oct {1}": "{0} অক্টোবর {1}", "{0} Nov {1}": "{0} নভেম্বর {1}", "{0} Dec {1}": "{0} ডিসেম্বর {1}",
    "{0}-{1}-{2} {3} Dhaka": "{0}-{1}-{2} {3} ঢাকা", "At a glance": "এক নজরে", "desk": "ডেস্ক", "overview": "সারসংক্ষেপ", "data": "ডেটা", "log": "লগ",
    "Night flow +{0}% vs {1}-day baseline (z={2}": "রাতের প্রবাহ {1} দিনের স্বাভাবিকের চেয়ে +{0}% (z={2}", "Night flow -{0}% vs {1}-day baseline (z=-{2}": "রাতের প্রবাহ {1} দিনের স্বাভাবিকের চেয়ে -{0}% (z=-{2}",
    "Apparent daily balance (inflow - metered) {0} kL vs baseline {1} (z={2}": "দৈনিক ব্যবধান (দেওয়া − বিল) {0} কিলোলিটার, স্বাভাবিক {1} (z={2}",
    "Apparent daily balance (inflow - metered) {0} kL vs baseline {1} (z=-{2}": "দৈনিক ব্যবধান (দেওয়া − বিল) {0} কিলোলিটার, স্বাভাবিক {1} (z=-{2}",
    "Apparent daily balance (inflow - metered) -{0} kL vs baseline {1} (z=-{2}": "দৈনিক ব্যবধান (দেওয়া − বিল) -{0} কিলোলিটার, স্বাভাবিক {1} (z=-{2}",
    "Metered consumption z={0}": "বিল করা ব্যবহার z={0}", "Metered consumption z=-{0}": "বিল করা ব্যবহার z=-{0}",
    "Live pressure feed, no pressure event in {0} h": "চাপের ফিড সক্রিয়, {0} ঘণ্টায় কোনো চাপের ঘটনা নেই",
    "Row flagged billing_batch: metered consumption up, inflow unchanged": "সারিতে বিলিং ব্যাচ চিহ্ন: বিল করা ব্যবহার বেশি, দেওয়া পানি অপরিবর্তিত",
    "pressure evidence frozen at that time": "চাপের প্রমাণ সেই সময়ে আটকে রাখা হয়েছে", "Pressure feed offline": "চাপের ফিড অফলাইন", "Pressure feed stale": "চাপের ফিড পুরনো",
    "Acoustic verification before excavation": "খননের আগে শব্দ-পরীক্ষা", "Meter / billing data review": "মিটার / বিলিং ডেটা পর্যালোচনা", "Review": "পর্যালোচনা",
    "Field review (category only, not a finding": "মাঠে পর্যালোচনা (শুধু শ্রেণি, কোনো সিদ্ধান্ত নয়", "None: closed": "নেই: বন্ধ",
    "suspected leak": "সন্দেহজনক লিক", "pressure survey": "চাপ জরিপ", "meter audit": "মিটার নিরীক্ষা", "illegal connection review": "অবৈধ সংযোগ পর্যালোচনা",
    "coordinator": "সমন্বয়কারী", "estimated": "আনুমানিক", "interpolated": "আনুমানিক পূরণ", "{0}-{1}-{2} {3} UTC": "{0}-{1}-{2} {3} ইউটিসি", "{0} h": "{0} ঘণ্টা", "{0} min": "{0} মিনিট",
  };
  const LOWER = {}; for (const k of Object.keys(D)) { const l = k.toLowerCase(); if (!(l in D)) LOWER[l] = D[k]; }
  Object.assign(D, LOWER);
  const PREFIX = [["Duty status of ", "দায়িত্বের অবস্থা: "], ["Open case ", "কেস খুলুন "], ["Ranking ", "র‍্যাঙ্কিং "], ["Policy ", "নীতি "], ["model ", "মডেল "], ["Incident ", "ঘটনা "], ["work order ", "কাজের আদেশ "], ["Zoomed to ", "জুম করা হয়েছে: "], ["top area ", "শীর্ষ এলাকা "], ["to ", "→ "], ["Case ", "কেস "], ["Run ", "রান "], ["Crew ", "দল "], ["since ", "যখন থেকে: "], ["Next: ", "পরবর্তী: "]];
  // phrases that contain a separator are replaced first, so splitting never cuts them in half
  const PHRASES = Object.keys(D).filter((k) => !k.includes("{") && /, |: |\. |; | · /.test(k)).sort((a, b) => b.length - a.length);
  const BN = "০১২৩৪৫৬৭৮৯";
  const bnd = (s) => String(s).replace(/[0-9]/g, (d) => BN[d]);
  const NUM = /\d+(?:[.,:]\d+)*/g;
  const SEPS = [" · ", ". ", "; ", ", ", ": ", " → ", " — ", " (", " / "];
  function look(core) {
    const nums = [];
    const t = core.replace(NUM, (m) => { nums.push(m); return `{${nums.length - 1}}`; });
    const hit = D[t];
    return hit === undefined ? null : hit.replace(/\{(\d+)\}/g, (_, i) => bnd(nums[+i] ?? ""));
  }
  function tr(s, depth = 0) {
    if (!s || !/[A-Za-z0-9]/.test(s)) return s;
    const pre = s.match(/^[^\p{L}\p{N}]*/u)[0], rest = s.slice(pre.length), suf = rest.match(/[^\p{L}\p{N}]*$/u)[0], core = rest.slice(0, rest.length - suf.length);
    if (!core) return s;
    if (!/[A-Za-z]/.test(core)) return pre + bnd(core) + suf;           // numbers, dates, times
    let out = look(core);
    if (out === null) {                                                   // keys may keep a leading "<" or a trailing "%" / ")"
      outer: for (let j = 0; j <= Math.min(2, pre.length); j++) for (let k = 0; k <= Math.min(3, suf.length); k++) {
        if (!j && !k) continue;
        const o = look(pre.slice(pre.length - j) + core + suf.slice(0, k));
        if (o !== null) return pre.slice(0, pre.length - j) + o + suf.slice(k).replace(/^\./, "।");
      }
    }
    if (out === null) {
      let c2 = core;
      for (const ph of PHRASES) if (c2.includes(ph)) c2 = c2.split(ph).join(D[ph]);
      if (c2 !== core) { const t2 = /[A-Za-z]/.test(c2) ? tr(c2, depth + 1) : c2.replace(/[0-9]/g, (d) => BN[d]); return pre + t2 + suf; }
    }
    if (out === null && depth < 5) {
      for (const [en, bn] of PREFIX) if (core.startsWith(en)) { const r = tr(core.slice(en.length), depth + 1); out = bn + r; break; }
    }
    if (out === null && depth < 5) {
      for (const sep of SEPS) {
        if (!core.includes(sep)) continue;
        const parts = core.split(sep), tp = parts.map((p) => tr(p, depth + 1));
        if (tp.some((x, i) => x !== parts[i])) { out = tp.join(sep === ". " ? "। " : sep); break; }
      }
    }
    if (out === null && depth < 5) {
      const m = core.match(/^(\d+) (.+)$/);                              // "#3 Jatrabari Kadamtali"
      if (m) { const r = tr(m[2], depth + 1); if (r !== m[2]) out = bnd(m[1]) + " " + r; }
    }
    return out === null ? s : pre + out + suf.replace(/^\./, "।");
  }
  // ---- applying to the page ----
  const SKIP = '[translate="no"], script, style, textarea, .msg, .tech-msg, code, .tech, .leaflet-control-attribution';
  const ATTRS = ["placeholder", "title", "aria-label", "data-tip", "label"];
  let lang = "en", busy = false;
  const orig = new WeakMap(), wrote = new WeakMap(), origA = new WeakMap(), wroteA = new WeakMap();
  function doText(n) {
    const p = n.parentElement; if (!p || p.closest(SKIP)) return;
    const cur = n.data; if (wrote.get(n) === cur) return;
    const out = tr(cur);
    orig.set(n, cur);
    if (out !== cur) { wrote.set(n, out); n.data = out; } else wrote.set(n, cur);
  }
  const SKIP_EL = SKIP.replace("textarea, ", "");                         // a note box's placeholder is translated, its text never
  function doEl(el) {
    if (el.closest(SKIP_EL)) return;
    let o = origA.get(el), w = wroteA.get(el);
    for (const a of ATTRS) {
      if (!el.hasAttribute(a)) continue;
      const cur = el.getAttribute(a);
      if (w && w[a] === cur) continue;
      const out = a === "data-tip" ? cur.split("\n").map((x) => tr(x)).join("\n") : tr(cur);
      if (!o) { o = {}; origA.set(el, o); } if (!w) { w = {}; wroteA.set(el, w); }
      o[a] = cur; w[a] = out;
      if (out !== cur) el.setAttribute(a, out);
    }
  }
  function walk(root) {
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1) return;
    if (root.matches?.(SKIP)) return;
    doEl(root);
    const it = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let n; while ((n = it.nextNode())) { if (n.nodeType === 3) doText(n); else doEl(n); }
  }
  const obs = new MutationObserver((muts) => {
    if (lang !== "bn" || busy) return;
    busy = true;
    try {
      for (const m of muts) {
        if (m.type === "characterData") doText(m.target);
        else if (m.type === "attributes") doEl(m.target);
        else m.addedNodes.forEach(walk);
      }
    } finally { busy = false; }
  });
  function restore() {                                                   // walk what is on the page now; removed nodes do not matter
    const it = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let n;
    while ((n = it.nextNode())) {
      if (n.nodeType === 3) { if (orig.has(n) && wrote.get(n) === n.data) n.data = orig.get(n); orig.delete(n); wrote.delete(n); }
      else { const o = origA.get(n), w = wroteA.get(n); if (o && w) for (const a of Object.keys(o)) if (n.getAttribute(a) === w[a]) n.setAttribute(a, o[a]); origA.delete(n); wroteA.delete(n); }
    }
  }
  function set(l) {
    lang = l === "bn" ? "bn" : "en";
    document.documentElement.lang = lang;
    if (lang === "bn") {
      busy = true; try { walk(document.body); } finally { busy = false; }
      obs.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    } else { obs.disconnect(); restore(); }
  }
  return { set, tr, get lang() { return lang; }, dict: D };
})();
