"use strict";

const crypto = require("crypto");
const express = require("express");

const app = express();
app.use(express.json());

const APP_ENV = process.env.APP_ENV || "sprint1-holdout";

function primeCount(limit) {
  let count = 0;
  for (let n = 2; n < limit; n += 1) {
    let isPrime = true;
    const bound = Math.floor(Math.sqrt(n));
    for (let d = 2; d <= bound; d += 1) {
      if (n % d === 0) {
        isPrime = false;
        break;
      }
    }
    if (isPrime) {
      count += 1;
    }
  }
  return count;
}

function signRounds(secret, msg, rounds) {
  let tag = Buffer.from(msg);
  for (let i = 0; i < rounds; i += 1) {
    tag = crypto.createHmac("sha256", secret).update(tag).digest();
  }
  return tag.toString("hex");
}

function chunkMemory(chunkBytes, repeats) {
  let total = 0;
  for (let r = 0; r < repeats; r += 1) {
    const block = Buffer.alloc(chunkBytes);
    block[0] = r % 251;
    total += block.length + block[0];
  }
  return { total_bytes: total };
}

app.get("/health", (req, res) => {
  res.json({ status: "ok", env: APP_ENV });
});

app.get("/version", (req, res) => {
  res.json({ api: "holdout-express", version: "2.0.0" });
});

app.post("/user-normalize", (req, res) => {
  const username = String((req.body && req.body.username) || "").trim().toLowerCase();
  const role = String((req.body && req.body.role) || "viewer").toLowerCase();
  res.json({ username, role });
});

app.get("/csv-format", (req, res) => {
  const rows = [];
  for (let i = 0; i < 80; i += 1) {
    rows.push(`${i},item-${i},${i * 3}`);
  }
  const encoded = JSON.stringify(rows);
  res.json({ rows: rows.length, bytes: encoded.length });
});

app.get("/fibonacci-iter", (req, res) => {
  let a = 0;
  let b = 1;
  for (let i = 0; i < 500; i += 1) {
    const next = (a + b) % 1000000007;
    a = b;
    b = next;
  }
  res.json({ fib: a });
});

app.get("/prime-sieve", (req, res) => {
  const primes = primeCount(1200);
  const encoded = JSON.stringify({ limit: 1200, primes });
  res.json({ primes, len: encoded.length });
});

app.get("/hmac-sign", (req, res) => {
  res.json({ signature: signRounds("holdout-key", "payload", 300) });
});

app.get("/scrypt-derive", (req, res) => {
  const derived = crypto.scryptSync("cloudforge-holdout", "holdout-salt", 64, {
    N: 4096,
    r: 8,
    p: 1,
  });
  res.json({ derived: derived.toString("hex") });
});

app.get("/chunk-concat-md", (req, res) => {
  res.json(chunkMemory(512 * 1024, 3));
});

app.get("/chunk-concat-lg", (req, res) => {
  const result = chunkMemory(1024 * 1024, 6);
  const encoded = JSON.stringify(result);
  res.json({ total_bytes: result.total_bytes, encoded_len: encoded.length });
});

const port = Number(process.env.PORT || 3000);
app.listen(port, "0.0.0.0", () => {
  console.log(`Express holdout listening on ${port}`);
});
