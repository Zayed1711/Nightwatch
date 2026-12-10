# Night Watch: Evaluator Guide (বাংলা + English)

আসসালামু আলাইকুম / Hello! এই guide টা আপনাদের জন্য, যেন কম সময়ে আমাদের project টা বুঝে ও পরীক্ষা করে দেখতে পারেন।

**Live:** https://nightwatch.antonymstudios.com

---

## ১. এক লাইনে project টা কী?

Night Watch হলো ব্যাংকের একটা রাতের পাহারাদার। প্রতিটা transaction টাকা যাওয়ার **আগে** check করে বলে দেয়: `APPROVE`, `HOLD` নাকি `DECLINE`।

সবচেয়ে গুরুত্বপূর্ণ কথা: **AI সিদ্ধান্ত নেয় না।** AI শুধু ইংরেজিতে লেখা rule কে JSON এ translate করে। Decision নেয় আমাদের plain Python code। তাই same input দিলে same output আসে, এবং কেন আসলো সেটা explain করা যায়।

## ২. হাতে সময় কম? (১ মিনিট)

```
python quick_check.py
```

শুধু Python লাগবে, কিছু install করতে হবে না। Live service এর উপর health check, English rule, hold, event আগে পরে আসা, duplicate, analyst verdict আর ভুল input সব একবারে পরীক্ষা করে। প্রতিটা line এ `OK` আসবে, শেষে `all checks passed`।

Browser থেকে শুধু বেঁচে আছে কিনা দেখতে: https://nightwatch.antonymstudios.com/health

## ৩. চোখে দেখে বুঝতে চাইলে: Demo page

https://nightwatch.antonymstudios.com খুলে **Pick a story** থেকে যেকোনো একটা button চাপুন। প্রতিটা গল্প নতুন করে শুরু হয়।

| Button | গল্পটা কী | কী দেখবেন |
|---|---|---|
| Stolen account | ভুল password, SIM swap, তারপর অচেনা লোককে টাকা | আগে HOLD, বড় amount এ DECLINE + account freeze |
| Phone scam | বয়স্ক customer অচেনা কাউকে বড় টাকা পাঠাচ্ছেন | HOLD |
| Stolen card | চোর ছোট ছোট payment দিয়ে card test করছে | তিনটা যাবে, চতুর্থটা DECLINE |
| Money mule | অনেকে একই account এ টাকা পাঠাচ্ছে | চতুর্থ payment HOLD |
| Sleeping account | ২০০ দিন বন্ধ account থেকে হঠাৎ টাকা | HOLD |

- যে button চাপলেন সেটা হলুদ হয়ে থাকে।
- নিচে **Rules in use** এ দেখবেন কোন rule টা কাজ করলো, কতবার করলো।
- **Write your own rule** এ নিজের rule লিখে **Test my rule** চাপুন। একই rule এ বারবার চাপলে একই রাতে একটার পর একটা payment যায়।
- **More** খুললে সব ধরনের event আলাদা আলাদা পাঠানো যায়, officer এর verdict সহ।

Demo page শুধু বোঝানোর জন্য। Grader সরাসরি API ব্যবহার করে, আর API এর response এ page এর কোনো প্রভাব নেই।

## ৪. নিজে rule লিখলে যা মাথায় রাখবেন

- Exact number দিন: `3 or more`, `10 minutes`। "short time" বা "small amount" মাপা যায় না।
- `approve it`, `hold it` অথবা `decline it` বলতেই হবে।
- শেষে `keep checking the rest` অথবা `don't check any further rules`।
- শুধু নির্দিষ্ট কিছু time window আছে (`features.py` দেখুন)।

চেষ্টা করার জন্য একটা rule:

> If this account sent 3 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, and the amount is 500 Taka or less, decline it as card testing, freeze the account, and don't check any further rules.

Amount `49` দিয়ে চারবার **Test my rule** চাপুন। প্রথম তিনটা যাবে, চতুর্থটা আটকাবে।

## ৫. API

| Endpoint | কাজ |
|---|---|
| `GET /health` | `{"status":"ok"}` |
| `POST /decide` | একটা event পাঠান, একটা decision পান |

একটা রাত শুরু হয় `SESSION_START` দিয়ে (`seq` = 1): এতে account এর balance, rules আর config থাকে। তারপর `seq` অনুযায়ী বাকি events।

Error গুলো:

| Error | মানে |
|---|---|
| `MALFORMED_JSON` | JSON ই ঠিক নেই |
| `MISSING_FIELD` / `INVALID_FIELD` | field নেই, বা value ভুল |
| `UNKNOWN_TYPE` / `UNKNOWN_SESSION` / `UNKNOWN_ACCOUNT` | অচেনা type, রাত বা account |
| `PAYLOAD_MISMATCH` (409) | একই `seq`, কিন্তু ভেতরের data আলাদা |
| `STALE_SEQ` (409) | যে `seq` এর সময় পার হয়ে গেছে |
| `COMPILATION_FAILED` (422) | rule টা translate করা যায়নি, আগের rule বহাল থাকে |

## ৬. কিছু সিদ্ধান্ত যেগুলো জানা দরকার

- **একাধিক rule মিললে:** সবচেয়ে কড়া decision জেতে (`DECLINE` > `HOLD` > `APPROVE`)। `reason_codes` এ শুধু সেই winning decision এর rule গুলোর reason থাকে (organiser দের clarification অনুযায়ী)।
- **Duplicate:** `received_at` আলাদা হলেও একই event ধরা হয়, আগের উত্তরই ফেরত যায়। টাকা দুইবার কাটে না।
- **Event আগে চলে এলে:** হারানো event এর জন্য `gap_timeout_ms` পর্যন্ত অপেক্ষা করে, তারপর এগিয়ে যায়।
- **AI ভুল করলে:** rule এর number, quoted word আর "or more / less than" এর মতো কথাগুলো code দিয়ে JSON এর সাথে মিলিয়ে দেখা হয়। সন্দেহ হলে আবার চেষ্টা করে।

## ৭. Code কোথায় কী

| File | কাজ |
|---|---|
| `main.py` | দুইটা endpoint |
| `validate.py` | ভুল input ধরা |
| `sequencer.py` | order, duplicate, হারানো event |
| `bank.py` | balance, hold, capacity, freeze, verdict |
| `features.py` | rule যে তথ্যগুলো পড়তে পারে |
| `rules.py` | rule evaluate করা |
| `compiler.py`, `prompt.txt` | English থেকে JSON (Gemini) |
| `backup_parser.py` | Gemini না থাকলে সহজ বাক্যের জন্য |

## ৮. Test চালাতে

```
pip install -r requirements.txt
python test_edge.py
python test_hidden.py
python test_features.py
```

Translation test গুলো (`test_translate.py accuracy`, `test_translate_features.py`) এর জন্য `.env` এ নিজের `GEMINI_API_KEY` লাগবে।

## ৯. সৎভাবে বলে রাখি: Limitations

- সব state memory তে থাকে, service restart হলে মুছে যায়। আসল ব্যাংকে database লাগবে।
- নতুন rule translate করতে Gemini লাগে। Free key busy থাকলে নতুন rule এ `422` আসতে পারে। আগে দেখা rule গুলো save করা থাকে।
- Gemini তে শুধু rule এর বাক্য যায়, customer এর কোনো data যায় না।

## ১০. ভবিষ্যতে

ব্যাংকের নিজের server এ একটা ছোট local language model চালাতে চাই, যেন rule ও বাইরে না যায়। Code এর check গুলো একই থাকবে।

ধন্যবাদ আমাদের কাজটা দেখার জন্য! 🙏

*Team AntOnyms. AI tools ব্যবহার করা হয়েছে: Claude Code (code লেখা ও test) এবং Google Gemini (rule translation)। বিস্তারিত `README.md` তে।*
