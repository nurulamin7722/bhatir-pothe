# ভাটির পথে — Cloudflare Workers-এ deploy

- **Worker:** `public/index.html` (গেম) দেখায় Workers Static Assets দিয়ে।
- **Durable Object:** `/ws` WebSocket যায় একটা Durable Object-এ (`GameRoom`), সেটাই লবি আর সব রুম চালায়।
- **Hibernation:** WebSocket Hibernation ব্যবহার হয়। ফলে কেউ নড়াচড়া না করলে Durable Object ঘুমিয়ে থাকে আর খরচ কম হয়।
- **Free plan:** এতে SQLite-ভিত্তিক Durable Object আছে, তাই free plan-এও চলে।

## প্রথমবার
```bash
cd cloudflare
npm install
npx wrangler login        # ব্রাউজারে Cloudflare অ্যাকাউন্টে ঢোকো
```

## নিজের কম্পিউটারে চালিয়ে দেখা
```bash
npm run dev               # http://127.0.0.1:8787
```

## Deploy
```bash
npm run deploy
```
`npm run build` ধাপটা `../index.html` কপি করে `public/index.html`-এ রাখে। তাই গেমে কিছু বদলালে শুধু ওপরের ফোল্ডারের `index.html` বদলাও, তারপর আবার `npm run deploy` চালাও।

Deploy শেষে একটা ঠিকানা পাবে, যেমন `https://bhatir-pothe.<তোমার-subdomain>.workers.dev`। নিজের ডোমেইন লাগাতে Cloudflare ড্যাশবোর্ডে যাও: Workers & Pages → bhatir-pothe → Settings → Domains & Routes।

## রুম
- পাতা খুললেই সবাই একটা সাধারণ লবিতে থাকে। "অনলাইনে N জন" এই লবির হিসাব।
- "বন্ধুদের রুম বানাও" চাপলে লিঙ্ক তৈরি হয়, যেমন `https://…workers.dev/#room-k3v6q2`। এই লিঙ্ক খুললে সরাসরি ওই রুমে ঢোকা যায়।
- কিছুই সংরক্ষণ হয় না। সবাই বেরিয়ে গেলে রুমটা আর থাকে না।

## সীমা
- একটাই Durable Object সবাইকে চালায়। বন্ধুদের নিয়ে খেলা বা কয়েকশো খেলোয়াড় পর্যন্ত এটা যথেষ্ট।
- এর চেয়ে অনেক বেশি খেলোয়াড় হলে প্রতিটা রুমকে আলাদা Durable Object-এ ভাগ করতে হবে।
- প্রতিটা খেলোয়াড়ের অবস্থার তথ্য সর্বোচ্চ ৯০০ বাইট, আর প্রতিটা সংযোগ সেকেন্ডে সর্বোচ্চ ৬০টা বার্তা পাঠাতে পারে।
