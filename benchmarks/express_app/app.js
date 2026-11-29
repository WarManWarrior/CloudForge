"use strict";

const crypto = require("crypto");
const express = require("express");

const app = express();
const APP_ENV = process.env.APP_ENV || "benchmark";

app.get("/health", (req, res) => {
  res.json({ status: "ok", env: APP_ENV });
});

app.get("/pbkdf2", (req, res) => {
  const derived = crypto.pbkdf2Sync("bench-secret", "bench-salt", 15000, 32, "sha256");
  res.json({ derived: derived.toString("hex") });
});

app.get("/matrix", (req, res) => {
  const mat = [];
  for (let i = 0; i < 40; i += 1) {
    const row = [];
    for (let j = 0; j < 40; j += 1) {
      row.push((i * 17 + j * 31) % 997);
    }
    mat.push(row);
  }
  const encoded = JSON.stringify(mat);
  res.json({ rows: mat.length, bytes: encoded.length });
});

app.get("/buffer", (req, res) => {
  const buf = Buffer.alloc(4 * 1024 * 1024);
  let total = 0;
  for (let idx = 0; idx < buf.length; idx += 4096) {
    buf[idx] = Math.floor(idx / 4096) % 251;
    total += buf[idx];
  }
  res.json({ bytes: buf.length, checksum: total });
});

const port = Number(process.env.PORT || 3000);
app.listen(port, "0.0.0.0", () => {
  console.log(`Express benchmark listening on ${port}`);
});
