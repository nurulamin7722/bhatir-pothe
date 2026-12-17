# ভাটির পথে — নিজের সার্ভারে চালানো

গেমটা একটা ছোট Node.js সার্ভারে চলে। সার্ভারটা `index.html` দেখায় আর WebSocket (`/ws`) দিয়ে মাল্টিপ্লেয়ার রুম চালায়।

## যা লাগবে
- Node.js 18 বা নতুন
- সার্ভারে এই তিনটে ফাইল: `index.html`, `server.js`, `package.json`

## চালানো
```bash
npm install
PORT=3000 npm start
```
এরপর ব্রাউজারে `http://সার্ভারের-ঠিকানা:3000` খোলো।

সার্ভার সবসময় চালু রাখতে pm2 ব্যবহার করতে পারো:
```bash
npm install -g pm2
PORT=3000 pm2 start server.js --name bhatir-pothe
pm2 save && pm2 startup
```

## nginx আর HTTPS (ডোমেইন থাকলে)
nginx দিয়ে চালালে WebSocket-এর জন্য `Upgrade` header পাঠাতেই হবে, না পাঠালে রুম কাজ করবে না:
```nginx
server {
    server_name game.example.com;
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 3600s;
    }
}
```
HTTPS-এর জন্য `certbot --nginx` চালাও। পাতা `https://` দিয়ে খুললে গেম নিজেই `wss://` ব্যবহার করবে।

## ম্যাপ
- দুটো ম্যাপ আছে: "বাদাবনের বাঁধ" আর "হাওরের গ্রাম"। হোম স্ক্রিন থেকে বাছা যায়, ম্যাপ বদলালে পাতা একবার রিলোড হয়।
- রুমের কোডেই ম্যাপ লেখা থাকে (হাওরের কোড `1` দিয়ে শুরু), তাই লিঙ্ক খুললে বন্ধুরা ঠিক ম্যাপেই ঢোকে।
- ম্যাপের রং, ঢেউয়ের জোর, প্রাণী আর লেখা `index.html`-এর `MAPS` তালিকায় বদলানো যায়।

## রুম কীভাবে কাজ করে
- পাতা খুললেই সবাই একটা সাধারণ লবিতে থাকে। "অনলাইনে N জন" এই লবির হিসাব।
- "বন্ধুদের রুম বানাও" চাপলে একটা কোড তৈরি হয়, আর লিঙ্কটা হয় `https://তোমার-ডোমেইন/#room-কোড`। বন্ধুরা এই লিঙ্ক খুললে সরাসরি ওই রুমে ঢোকে।
- রুমে "সবাইকে নিয়ে রেস শুরু" চাপলে সবার পর্দায় একসাথে কাউন্টডাউন হয়।
- কোনো ডেটা সংরক্ষণ হয় না। সবাই বেরিয়ে গেলে রুমটা নিজে থেকেই মুছে যায়। সেরা স্কোর থাকে শুধু প্রত্যেকের নিজের ব্রাউজারে।
- WebSocket-এ সংযোগ না হলে গেম একা খেলার মোডে চলে, তখন মাল্টিপ্লেয়ার অংশটা দেখায় না।

## সীমা
- প্রতিটা সংযোগ সেকেন্ডে সর্বোচ্চ ৬০টা বার্তা পাঠাতে পারে।
- প্রতিটা খেলোয়াড়ের অবস্থার তথ্য সর্বোচ্চ ৪ KB।
- লগইন নেই: লিঙ্ক যার কাছে আছে, সে-ই রুমে ঢুকতে পারে।

---

# Cloudflare Workers-এ deploy

রিপোর মূল ফোল্ডারে থাকা `wrangler.jsonc` দুটো জিনিস যুক্ত করে:
- **`ASSETS`:** `index.html` (গেমের পাতা)। `.assetsignore` বাকি সব ফাইল লুকিয়ে রাখে।
- **`GAME`:** Durable Object (`GameRoom`, কোড আছে `cloudflare/src/worker.js`-এ)। এটাই `/ws`-এ লবি আর সব রুম চালায়। SQLite-ভিত্তিক বলে free plan-এও চলে।

## GitHub থেকে (Workers Builds)
Cloudflare ড্যাশবোর্ডে Worker-এর Settings → Build-এ এগুলো দাও:
- **Root directory:** ফাঁকা রাখো (রিপোর মূল ফোল্ডার)
- **Build command:** ফাঁকা রাখো
- **Deploy command:** `npx wrangler deploy`

`main`-এ push করলেই নতুন সংস্করণ deploy হবে। Worker-এর Bindings-এ `GAME` আর `ASSETS` দেখা যাওয়া উচিত।

## নিজের কম্পিউটার থেকে
```bash
npm install
npx wrangler login
npm run cf:dev      # http://127.0.0.1:8787 এ পরীক্ষা
npm run cf:deploy   # deploy
```

## নীলফামারী ম্যাপ

`nilphamari.html` আলাদা একটা পাতা: কালীতলা ব্রিজের চারপাশে প্রায় ২.৫ কিমি, আসল রাস্তা আর বাড়ির নকশা দিয়ে, যেদিকে খুশি চালানো যায়। তথ্য থাকে `nilphamari.json` ফাইলে। এই ম্যাপের রুম কোড `0` দিয়ে শুরু হয়।

জায়গা, দোকান বা নাম বদলাতে `tools/nilphamari-places.txt` ঠিক করে আবার বানাও:

```
python3 tools/build-nilphamari.py extract.json buildings.json nilphamari.json
```

`extract.json` (OpenStreetMap) আর `buildings.json` (Overture Maps) কীভাবে নামাতে হয়, তা `tools/build-nilphamari.py` ফাইলের শুরুতে লেখা আছে।

ম্যাপের তথ্য © OpenStreetMap contributors, Overture Maps Foundation (Microsoft, Google Open Buildings), ODbL লাইসেন্স। পাতার ভেতরের এই ক্রেডিট সরানো যাবে না।
